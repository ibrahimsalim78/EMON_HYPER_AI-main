"""
Core Engine - The brain of the entire system
THIS IS THE MOST IMPORTANT FILE IN THE PROJECT
"""

import logging
import time
import hashlib
import json
import uuid
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import numpy as np

from intelligence_core.mines_prediction_engine.ensemble_fusion import EnsembleFusion
from intelligence_core.mines_prediction_engine.confidence_calculator import ConfidenceCalculator
from strategy_system.diamond_hunter_strategy import DiamondHunterStrategy
from strategy_system.kelly_criterion import KellyCriterion
from data_storage.db_manager import DatabaseManager
from .orchestrator import Orchestrator
from .state_machine import StateMachine, SystemState
from .event_manager import EventManager
from .cache_manager import CacheManager
from .session_manager import SessionManager, Session

@dataclass
class EngineConfig:
    """Engine configuration container"""
    max_threads: int = 8
    cache_size: int = 1000
    memory_limit_mb: int = 2048
    prediction_timeout: int = 5
    debug_mode: bool = False

class CoreEngine:
    """
    Core Engine - Central control unit
    """

    def __init__(self, config: Dict[str, Any]):
        self.logger = logging.getLogger(__name__)
        self.config = config or {}
        self.engine_config = self._parse_engine_config(self.config)

        # Core components
        self.intelligence_core: Optional[EnsembleFusion] = None
        self.confidence_calculator: Optional[ConfidenceCalculator] = None
        self.database_manager: Optional[DatabaseManager] = None
        self.strategy_system: Optional[DiamondHunterStrategy] = None
        self.kelly_criterion: Optional[KellyCriterion] = None

        # Managers
        self.orchestrator = Orchestrator()
        self.state_machine = StateMachine()
        self.event_manager = EventManager()
        self.cache_manager = CacheManager(self.engine_config.cache_size)
        self.session_manager = SessionManager()

        # Thread pool
        self.executor = ThreadPoolExecutor(max_workers=self.engine_config.max_threads)

        # State
        self.is_initialized = False
        self.is_running = False
        self.current_session: Optional[Session] = None

        # Metrics
        self.metrics = {
            'total_predictions': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'avg_latency_ms': 0.0,
            'total_errors': 0,
            'uptime_seconds': 0.0,
        }

        self.start_time = time.time()

        # Initialize components
        try:
            self._initialize_components()
            self.logger.info("CoreEngine created successfully")
        except Exception as exc:
            self.logger.exception("CoreEngine initialization failed")
            self.state_machine.transition_to(SystemState.ERROR)
            self.is_initialized = False
            raise

    def _parse_engine_config(self, config: Dict[str, Any]) -> EngineConfig:
        engine_cfg = config.get('engine', {}).get('core', {})
        return EngineConfig(
            max_threads=engine_cfg.get('max_threads', 8),
            cache_size=config.get('cache', {}).get('memory', {}).get('max_size', 1000),
            memory_limit_mb=engine_cfg.get('memory_limit_mb', 2048),
            prediction_timeout=config.get('engine', {}).get('prediction', {}).get('timeout_seconds', 5),
            debug_mode=engine_cfg.get('debug_mode', False)
        )

    def _initialize_components(self):
        """Load and validate subsystems before entering READY state."""
        self.logger.info("Initializing core components...")
        self.state_machine.transition_to(SystemState.INITIALIZING)

        self._init_intelligence_core()
        self._init_database()
        self._init_strategy_system()
        self._register_components()
        self._setup_event_handlers()
        self.validate(strict=True)

        self.is_initialized = True
        self.state_machine.transition_to(SystemState.READY)
        self.logger.info("All components initialized successfully")

    def _init_intelligence_core(self):
        self.logger.info("Initializing Intelligence Core...")
        models_cfg = self.config.get('models')
        if not models_cfg:
            raise RuntimeError("Missing 'models' configuration for intelligence core")

        try:
            self.intelligence_core = EnsembleFusion(models_cfg)
            loader = getattr(self.intelligence_core, 'load_all_models', None)
            if callable(loader) and loader() is False:
                raise RuntimeError("Failed to load ML models")
            self.confidence_calculator = ConfidenceCalculator()
        except Exception as exc:
            raise RuntimeError("Intelligence Core initialization failed") from exc

        self.logger.info("Intelligence Core initialized")

    def _init_database(self):
        self.logger.info("Initializing Database...")
        db_cfg = self.config.get('database')
        if not db_cfg:
            raise RuntimeError("Missing 'database' configuration")

        try:
            self.database_manager = DatabaseManager(db_cfg)
            if not self.database_manager.connect():
                raise RuntimeError("Database connection failed")
            if db_cfg.get('auto_migrate', True):
                self.database_manager.run_migrations()
        except Exception as exc:
            raise RuntimeError("Database initialization failed") from exc

        self.logger.info("Database initialized")

    def _init_strategy_system(self):
        self.logger.info("Initializing Strategy System...")
        strategy_cfg = self.config.get('strategy')
        if not strategy_cfg:
            raise RuntimeError("Missing 'strategy' configuration")

        try:
            diamond_cfg = strategy_cfg.get('diamond_hunter')
            if not diamond_cfg:
                raise RuntimeError("Missing 'strategy.diamond_hunter' configuration")
            self.strategy_system = DiamondHunterStrategy(diamond_cfg)

            kelly_cfg = strategy_cfg.get('kelly_criterion', {})
            if kelly_cfg.get('enabled', False):
                self.kelly_criterion = KellyCriterion(kelly_cfg)
            else:
                self.kelly_criterion = None
        except Exception as exc:
            raise RuntimeError("Strategy system initialization failed") from exc

        self.logger.info("Strategy System initialized")

    def _register_components(self):
        try:
            self.orchestrator.register_component('intelligence_core', self.intelligence_core)
            self.orchestrator.register_component('database', self.database_manager)
            self.orchestrator.register_component('strategy', self.strategy_system)
            self.orchestrator.register_component('cache', self.cache_manager)
            self.orchestrator.register_component('sessions', self.session_manager)
            self.logger.info("Components registered with orchestrator")
        except Exception:
            self.logger.exception("Failed to register components")

    def _setup_event_handlers(self):
        try:
            self.event_manager.on('session_started', self._on_session_started)
            self.event_manager.on('session_ended', self._on_session_ended)
            self.event_manager.on('prediction_made', self._on_prediction_made)
            self.event_manager.on('error_occurred', self._on_error_occurred)
            self.logger.info("Event handlers setup complete")
        except Exception:
            self.logger.exception("Failed to setup event handlers")

    def predict(self, board_state: np.ndarray, context: Dict[str, Any]) -> Dict[str, Any]:
        prediction_id = str(uuid.uuid4())
        start_time = time.time()
        self.logger.debug(f"Starting prediction {prediction_id}")

        try:
            if not self.intelligence_core or not hasattr(self.intelligence_core, 'predict'):
                raise RuntimeError('Intelligence core not initialized')
            if not self.confidence_calculator:
                raise RuntimeError('Confidence calculator not initialized')
            if not self.strategy_system:
                raise RuntimeError('Strategy system not initialized')

            if not self._validate_board_state(board_state):
                raise ValueError('Invalid board state')
            if not self._validate_context(context):
                raise ValueError('Invalid context')

            cache_key = self._generate_cache_key(board_state, context)
            cached_result = self.cache_manager.get(cache_key)
            if cached_result:
                self.metrics['cache_hits'] += 1
                cached_result['metadata']['from_cache'] = True
                return cached_result
            self.metrics['cache_misses'] += 1

            self.state_machine.transition_to(SystemState.PREDICTING)
            ml_predictions = self.intelligence_core.predict(board_state, context)
            raw_probs = ml_predictions.get('ensemble_probabilities')
            if raw_probs is None:
                raise RuntimeError("Prediction payload missing 'ensemble_probabilities'")
            raw_probs = np.asarray(raw_probs).astype(float).reshape(-1)
            if raw_probs.size != 25:
                if raw_probs.size < 25:
                    padded = np.ones(25) * (raw_probs.mean() if raw_probs.size > 0 else 0.04)
                    padded[:raw_probs.size] = raw_probs
                    raw_probs = padded
                else:
                    raw_probs = raw_probs[:25]

            confidence_data = self.confidence_calculator.calculate(
                ml_predictions,
                context,
                self._get_historical_accuracy()
            )

            strategy_recommendations = self._apply_strategy_filters(
                {'ensemble_probabilities': raw_probs, **ml_predictions},
                confidence_data,
                context
            )
            expected_value = self._calculate_expected_value(strategy_recommendations, context)

            ml_predictions_serial = dict(ml_predictions)
            ml_predictions_serial['ensemble_probabilities'] = raw_probs.tolist()

            prediction = self._build_prediction_result(
                prediction_id,
                ml_predictions_serial,
                confidence_data,
                strategy_recommendations,
                expected_value,
                start_time
            )

            self.cache_manager.set(cache_key, prediction, ttl=self.engine_config.prediction_timeout or 300)
            self._save_prediction_to_db(prediction, board_state, context)
            self._update_metrics(prediction)
            self.event_manager.emit('prediction_made', prediction)
            self.state_machine.transition_to(SystemState.READY)

            self.logger.info(
                f"Prediction {prediction_id} completed: "
                f"confidence={confidence_data.get('overall_confidence', 0.0):.2%}, "
                f"latency={prediction['metadata']['latency_ms']:.1f}ms"
            )
            return prediction

        except Exception as exc:
            self.logger.exception(f"Prediction {prediction_id} failed")
            self.metrics['total_errors'] += 1
            self.state_machine.transition_to(SystemState.ERROR)
            return {
                'prediction_id': prediction_id,
                'success': False,
                'error': str(exc),
                'confidence': 0.0,
                'recommended_cells': [],
                'cell_probabilities': [0.0] * 25,
                'metadata': {
                    'timestamp': time.time(),
                    'prediction_id': prediction_id,
                    'session_id': self.current_session.id if self.current_session else None,
                    'latency_ms': (time.time() - start_time) * 1000,
                    'from_cache': False,
                }
            }

    def _validate_board_state(self, board: np.ndarray) -> bool:
        try:
            if not isinstance(board, np.ndarray):
                return False
            if board.shape != (5, 5):
                return False
            valid_values = {0, 1, -1}
            unique_values = set(np.unique(board).tolist())
            return unique_values.issubset(valid_values)
        except Exception:
            return False

    def _validate_context(self, context: Dict[str, Any]) -> bool:
        if not isinstance(context, dict):
            return False
        required_fields = [
            'diamonds_found',
            'moves_made',
            'remaining_diamonds',
            'game_phase',
            'bankroll',
        ]
        return all(field in context for field in required_fields)

    def _generate_cache_key(self, board: np.ndarray, context: Dict[str, Any]) -> str:
        board_bytes = board.tobytes()
        board_hash = hashlib.md5(board_bytes).hexdigest()
        context_subset = {
            'diamonds_found': context.get('diamonds_found'),
            'moves_made': context.get('moves_made'),
            'remaining_diamonds': context.get('remaining_diamonds'),
        }
        context_str = json.dumps(context_subset, sort_keys=True)
        context_hash = hashlib.md5(context_str.encode()).hexdigest()
        return f"pred_{board_hash}_{context_hash}"

    def _apply_strategy_filters(
        self,
        ml_predictions: Dict[str, Any],
        confidence_data: Dict[str, Any],
        context: Dict[str, Any]
    ) -> Dict[str, Any]:
        if not self.strategy_system:
            raise RuntimeError('Strategy system not initialized')

        cell_probabilities = np.asarray(ml_predictions.get('ensemble_probabilities', np.ones(25) / 25.0)).astype(float).reshape(-1)
        base_recommendations = ml_predictions.get('recommended_cells', [])

        strategy_filtered = self.strategy_system.filter_predictions(cell_probabilities, context)

        try:
            overall_conf = float(confidence_data.get('overall_confidence', 0.0))
        except Exception:
            overall_conf = 0.0

        min_bet = self.config.get('strategy', {}).get('min_bet', 1)
        bet_size = min_bet
        if self.kelly_criterion and overall_conf > 0.6:
            try:
                odds = self.strategy_system.get_current_odds(context)
                bet_size = self.kelly_criterion.calculate_bet_size(
                    win_probability=overall_conf,
                    odds=odds,
                    bankroll=context.get('bankroll', 1000)
                )
            except Exception:
                self.logger.exception("Kelly calculation failed; using min_bet")
                bet_size = min_bet

        return {
            'recommended_cells': strategy_filtered.get('cells', base_recommendations),
            'bet_size': float(bet_size),
            'strategy_confidence': float(strategy_filtered.get('confidence', 0.0)),
            'risk_level': strategy_filtered.get('risk_level', 'medium'),
        }

    def _calculate_expected_value(self, strategy_recommendations: Dict[str, Any], context: Dict[str, Any]) -> float:
        if not strategy_recommendations.get('recommended_cells'):
            return 0.0
        bet_size = float(strategy_recommendations.get('bet_size', 0.0))
        win_prob = float(strategy_recommendations.get('strategy_confidence', 0.0))
        payout_multiplier = float(context.get('payout_multiplier', 2.5))
        win_amount = bet_size * payout_multiplier
        loss_amount = bet_size
        ev = (win_prob * win_amount) - ((1 - win_prob) * loss_amount)
        return round(float(ev), 2)

    def _build_prediction_result(
        self,
        prediction_id: str,
        ml_predictions: Dict[str, Any],
        confidence_data: Dict[str, Any],
        strategy_recommendations: Dict[str, Any],
        expected_value: float,
        start_time: float
    ) -> Dict[str, Any]:
        latency_ms = (time.time() - start_time) * 1000

        # ensure serializable fields
        cell_probs = ml_predictions.get('ensemble_probabilities', np.ones(25) / 25.0)
        if isinstance(cell_probs, np.ndarray):
            cell_probs = cell_probs.tolist()
        else:
            cell_probs = list(map(float, cell_probs))

        kelly_fraction = self.config.get('strategy', {}).get('kelly_criterion', {}).get('fraction', 0.25)

        return {
            'prediction_id': prediction_id,
            'success': True,
            'confidence': float(confidence_data.get('overall_confidence', 0.0)),
            'recommended_cells': strategy_recommendations.get('recommended_cells', []),
            'cell_probabilities': cell_probs,
            'expected_value': float(expected_value),
            'bet_size': float(strategy_recommendations.get('bet_size', 0.0)),
            'risk_level': strategy_recommendations.get('risk_level', 'medium'),

            'model_info': {
                'ensemble_method': ml_predictions.get('fusion_method', 'weighted'),
                'models_used': ml_predictions.get('models_used', []),
                'model_agreement': float(ml_predictions.get('model_agreement', 0.0)),
                'latency_ms': latency_ms,
            },

            'confidence_breakdown': confidence_data,

            'strategy_info': {
                'strategy_name': 'DiamondHunter',
                'kelly_fraction': float(kelly_fraction),
                'risk_management': 'active',
            },

            'metadata': {
                'timestamp': time.time(),
                'prediction_id': prediction_id,
                'session_id': self.current_session.id if self.current_session else None,
                'latency_ms': latency_ms,
                'from_cache': False,
            }
        }

    def _save_prediction_to_db(self, prediction: Dict[str, Any], board_state: np.ndarray, context: Dict[str, Any]):
        try:
            if not self.database_manager:
                return
            # Prepare serializable objects
            prediction_copy = self._to_serializable(prediction)
            board_list = board_state.tolist() if isinstance(board_state, np.ndarray) else board_state
            if hasattr(self.database_manager, 'save_prediction'):
                try:
                    self.database_manager.save_prediction(
                        prediction_id=prediction_copy.get('prediction_id'),
                        session_id=prediction_copy.get('metadata', {}).get('session_id'),
                        board_state=board_list,
                        prediction_data=prediction_copy,
                        context=self._to_serializable(context)
                    )
                except Exception:
                    self.logger.exception("Failed to save prediction to DB (non-fatal)")
        except Exception:
            self.logger.exception("Unexpected error while saving prediction to DB")

    def _to_serializable(self, obj: Any) -> Any:
        """Convert numpy types and others to JSON-serializable types"""
        try:
            if isinstance(obj, dict):
                return {k: self._to_serializable(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [self._to_serializable(v) for v in obj]
            if isinstance(obj, tuple):
                return tuple(self._to_serializable(v) for v in obj)
            if isinstance(obj, np.ndarray):
                return obj.tolist()
            # numpy scalar types
            try:
                import numpy as _np
                if isinstance(obj, (_np.floating, _np.integer)):
                    return float(obj)
            except Exception:
                pass
            if isinstance(obj, (int, float, str, bool)) or obj is None:
                return obj
            # fallback to string
            return str(obj)
        except Exception:
            return str(obj)

    def _update_metrics(self, prediction: Dict[str, Any]):
        try:
            self.metrics['total_predictions'] += 1
            current_latency = float(prediction.get('metadata', {}).get('latency_ms', 0.0))
            current_avg = self.metrics['avg_latency_ms']
            new_count = self.metrics['total_predictions']
            self.metrics['avg_latency_ms'] = (
                (current_avg * (new_count - 1) + current_latency) / new_count
            )
        except Exception:
            self.logger.exception("Failed to update metrics (non-fatal)")

    def _get_historical_accuracy(self) -> float:
        try:
            if not self.current_session:
                return 0.75
            stats = self.session_manager.get_session_stats(self.current_session.id)
            return float(stats.get('prediction_accuracy', 0.75))
        except Exception:
            return 0.75

    def start_session(self, config: Dict[str, Any]) -> str:
        self.logger.info("Starting new session...")
        session = self.session_manager.create_session(config)
        self.current_session = session

        try:
            if self.strategy_system and hasattr(self.strategy_system, 'initialize_session'):
                self.strategy_system.initialize_session(
                    bankroll=config.get('bankroll', 1000),
                    risk_profile=config.get('risk_profile', 'moderate')
                )
        except Exception:
            self.logger.exception("Failed to initialize strategy session (non-fatal)")

        try:
            if self.database_manager and hasattr(self.database_manager, 'create_session'):
                self.database_manager.create_session(session)
        except Exception:
            self.logger.exception("Failed to save session to DB (non-fatal)")

        self.event_manager.emit('session_started', {'session_id': session.id, 'config': config})
        self.logger.info(f"Session started: {session.id}")
        return session.id

    def end_session(self):
        if not self.current_session:
            return
        self.logger.info(f"Ending session: {self.current_session.id}")
        final_stats = self.session_manager.get_session_stats(self.current_session.id)
        try:
            if self.database_manager and hasattr(self.database_manager, 'update_session'):
                self.database_manager.update_session(self.current_session.id, final_stats)
        except Exception:
            self.logger.exception("Failed to update session in DB (non-fatal)")

        self.event_manager.emit('session_ended', final_stats)
        self.session_manager.end_session(self.current_session.id)
        self.current_session = None
        self.logger.info("Session ended")

    def get_session_stats(self) -> Dict[str, Any]:
        if not self.current_session:
            return {}
        return self.session_manager.get_session_stats(self.current_session.id)

    def validate(self, strict: bool = True) -> bool:
        validations = {
            'intelligence_core': self.intelligence_core is not None,
            'database_manager': self.database_manager is not None,
            'strategy_system': self.strategy_system is not None,
            'cache_manager': self.cache_manager is not None,
            'session_manager': self.session_manager is not None,
        }
        failures = [name for name, ok in validations.items() if not ok]
        if failures:
            message = f"Missing required components: {', '.join(failures)}"
            if strict:
                raise RuntimeError(message)
            self.logger.error(message)
            return False

        if self.intelligence_core and hasattr(self.intelligence_core, 'models_loaded'):
            if not self.intelligence_core.models_loaded():
                message = 'ML models not loaded'
                if strict:
                    raise RuntimeError(message)
                self.logger.error(message)
                return False

        if self.database_manager and hasattr(self.database_manager, 'is_connected'):
            if not self.database_manager.is_connected():
                message = 'Database not connected'
                if strict:
                    raise RuntimeError(message)
                self.logger.error(message)
                return False

        return True

    def get_system_info(self) -> Dict[str, Any]:
        uptime = time.time() - self.start_time
        models_loaded = []
        db_connected = False
        try:
            if self.intelligence_core and hasattr(self.intelligence_core, 'get_loaded_models'):
                try:
                    models_loaded = self.intelligence_core.get_loaded_models() or []
                except Exception:
                    self.logger.exception("get_loaded_models failed")
                    models_loaded = []
            if self.database_manager and hasattr(self.database_manager, 'is_connected'):
                try:
                    db_connected = bool(self.database_manager.is_connected())
                except Exception:
                    db_connected = False
        except Exception:
            self.logger.exception("Error while assembling system info")

        cache_hits = self.metrics.get('cache_hits', 0)
        cache_misses = self.metrics.get('cache_misses', 0)
        total = max(1, cache_hits + cache_misses)
        return {
            'version': self.config.get('engine', {}).get('version', '1.0.0'),
            'status': self.state_machine.get_current_state().value,
            'is_initialized': self.is_initialized,
            'is_running': self.is_running,
            'components': {
                'models_loaded': models_loaded,
                'database_connected': db_connected,
                'cache_size': self.cache_manager.size() if self.cache_manager else 0,
                'active_session': self.current_session.id if self.current_session else None,
            },
            'metrics': {
                **self.metrics,
                'uptime_seconds': uptime,
                'cache_hit_rate': cache_hits / total,
            },
            'config': {
                'max_threads': self.engine_config.max_threads,
                'cache_size': self.engine_config.cache_size,
                'memory_limit_mb': self.engine_config.memory_limit_mb,
                'debug_mode': self.engine_config.debug_mode,
            }
        }

    def shutdown(self):
        self.logger.info("Shutting down CoreEngine...")
        try:
            if self.current_session:
                self.end_session()
            self.cache_manager.save_to_disk()
            if self.database_manager and hasattr(self.database_manager, 'close'):
                try:
                    self.database_manager.close()
                except Exception:
                    self.logger.exception("Database close failed (non-fatal)")
            if self.intelligence_core and hasattr(self.intelligence_core, 'unload_all_models'):
                try:
                    self.intelligence_core.unload_all_models()
                except Exception:
                    self.logger.exception("Failed to unload models (non-fatal)")
            try:
                self.executor.shutdown(wait=True)
            except Exception:
                self.logger.exception("Executor shutdown failed (non-fatal)")
            self.state_machine.transition_to(SystemState.SHUTDOWN)
            self.is_running = False
            self.is_initialized = False
            self.logger.info("CoreEngine shutdown complete")
        except Exception:
            self.logger.exception("Error during shutdown")

    # Event handlers
    def _on_session_started(self, data: Dict[str, Any]):
        self.logger.debug(f"Session started event: {data}")

    def _on_session_ended(self, data: Dict[str, Any]):
        self.logger.debug(f"Session ended event: {data}")

    def _on_prediction_made(self, data: Dict[str, Any]):
        self.logger.debug(f"Prediction made: {data.get('prediction_id') if isinstance(data, dict) else data}")

    def _on_error_occurred(self, data: Dict[str, Any]):
        self.logger.error(f"Error occurred: {data}")
        try:
            self.metrics['total_errors'] += 1
        except Exception:
            pass

# Module-level functions
def create_engine(config: Dict[str, Any]) -> CoreEngine:
    return CoreEngine(config)


def validate_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    required_sections = ['engine', 'models', 'database', 'strategy']
    for section in required_sections:
        if section not in config:
            errors.append(f"Missing required section: {section}")
    if 'engine' in config:
        if 'core' not in config['engine']:
            errors.append("Missing engine.core configuration")
        if 'prediction' not in config['engine']:
            errors.append("Missing engine.prediction configuration")
    if 'models' in config:
        if 'ensemble' not in config['models']:
            errors.append("Missing models.ensemble configuration")
    if 'strategy' in config:
        if 'diamond_hunter' not in config['strategy']:
            errors.append("Missing strategy.diamond_hunter configuration")
        if 'kelly_criterion' not in config['strategy']:
            errors.append("Missing strategy.kelly_criterion configuration")
    is_valid = len(errors) == 0
    return is_valid, errors


def get_version() -> str:
    return "1.0.0"


def get_supported_features() -> List[str]:
    return [
        'ensemble_ml_prediction',
        'confidence_calculation',
        'strategy_filtering',
        'kelly_criterion',
        'diamond_hunter_strategy',
        'session_management',
        'database_storage',
        'caching',
        'performance_metrics',
        'event_system',
        'parallel_processing',
        'graceful_shutdown',
    ]
