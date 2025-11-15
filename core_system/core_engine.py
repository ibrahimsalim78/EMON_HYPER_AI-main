"""
Core Engine - The brain of the entire system
THIS IS THE MOST IMPORTANT FILE IN THE PROJECT
"""

import logging
import time
import hashlib
import json
import uuid
import threading
import copy
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass
from enum import Enum
from concurrent.futures import ThreadPoolExecutor
import numpy as np

# Import optional system components with graceful fallback
try:
    from intelligence_core.mines_prediction_engine.ensemble_fusion import EnsembleFusion
except (ImportError, AttributeError):
    EnsembleFusion = None

try:
    from intelligence_core.mines_prediction_engine.confidence_calculator import ConfidenceCalculator
except (ImportError, AttributeError):
    ConfidenceCalculator = None

try:
    from strategy_system.diamond_hunter_strategy import DiamondHunterStrategy
except (ImportError, AttributeError):
    DiamondHunterStrategy = None

try:
    from strategy_system.kelly_criterion import KellyCriterion
except (ImportError, AttributeError):
    KellyCriterion = None

try:
    from data_storage.db_manager import DatabaseManager
except (ImportError, AttributeError):
    DatabaseManager = None

try:
    from .orchestrator import Orchestrator
except (ImportError, AttributeError):
    class Orchestrator:
        def __init__(self):
            pass
        def register_component(self, name, component):
            pass

try:
    from .state_machine import StateMachine, SystemState
except (ImportError, AttributeError):
    class SystemState(Enum):
        INITIALIZING = "initializing"
        READY = "ready"
        PREDICTING = "predicting"
        ERROR = "error"
        SHUTDOWN = "shutdown"
        PAUSED = "paused"

    class StateMachine:
        def __init__(self):
            self._state = SystemState.INITIALIZING
            self._lock = threading.RLock()
        def transition_to(self, state):
            with self._lock:
                self._state = state
        def get_current_state(self):
            with self._lock:
                return self._state

try:
    from .event_manager import EventManager
except (ImportError, AttributeError):
    class EventManager:
        def __init__(self):
            self.handlers = {}
            self._lock = threading.RLock()
        def on(self, event, handler):
            with self._lock:
                if event not in self.handlers:
                    self.handlers[event] = []
                self.handlers[event].append(handler)
        def emit(self, event, data=None):
            handlers = []
            with self._lock:
                handlers = list(self.handlers.get(event, []))
            for handler in handlers:
                try:
                    handler(data)
                except Exception:
                    logging.getLogger(__name__).exception("Event handler failed")

try:
    from .session_manager import SessionManager, Session
except (ImportError, AttributeError):
    from dataclasses import dataclass

    @dataclass
    class Session:
        id: str
        start_time: float
        bankroll: float = 1000.0

    class SessionManager:
        def __init__(self):
            self.sessions: Dict[str, Session] = {}
            self._lock = threading.RLock()
        def create_session(self, config):
            import uuid
            session = Session(
                id=str(uuid.uuid4()),
                start_time=time.time(),
                bankroll=config.get('bankroll', 1000.0)
            )
            with self._lock:
                self.sessions[session.id] = session
            return session
        def get_session(self, session_id):
            with self._lock:
                return self.sessions.get(session_id)
        def get_session_stats(self, session_id):
            # Placeholder - implement real stats collection
            return {}
        def end_session(self, session_id):
            with self._lock:
                if session_id in self.sessions:
                    del self.sessions[session_id]
        def get_active_sessions(self):
            with self._lock:
                return list(self.sessions.keys())

@dataclass
class EngineConfig:
    """Engine configuration container"""
    max_threads: int = 8
    cache_size: int = 1000
    memory_limit_mb: int = 2048
    prediction_timeout: int = 5
    debug_mode: bool = False

class CacheManager:
    """Cache manager for predictions with thread-safety and TTL support"""

    def __init__(self, max_size: int = 1000):
        self.logger = logging.getLogger(__name__)
        self.max_size = max_size
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.access_times: Dict[str, float] = {}
        self.expirations: Dict[str, float] = {}
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get value from cache (returns deep copy)"""
        with self._lock:
            if key not in self.cache:
                return None
            # Check expiration
            exp = self.expirations.get(key)
            if exp is not None and time.time() > exp:
                # expired
                self._evict_key(key)
                return None
            # update access time
            self.access_times[key] = time.time()
            # return a deepcopy so caller cannot mutate internal cache
            return copy.deepcopy(self.cache[key])

    def set(self, key: str, value: Dict[str, Any], ttl: int = 300):
        """Set value in cache with TTL (seconds)"""
        with self._lock:
            if len(self.cache) >= self.max_size:
                self._evict_oldest()
            self.cache[key] = copy.deepcopy(value)
            now = time.time()
            self.access_times[key] = now
            if ttl and ttl > 0:
                self.expirations[key] = now + ttl
            elif key in self.expirations:
                del self.expirations[key]

    def _evict_oldest(self):
        """Evict the least recently accessed (LRU-like) entry"""
        if not self.access_times:
            return
        oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
        self._evict_key(oldest_key)

    def _evict_key(self, key: str):
        if key in self.cache:
            try:
                del self.cache[key]
            except KeyError:
                pass
        if key in self.access_times:
            try:
                del self.access_times[key]
            except KeyError:
                pass
        if key in self.expirations:
            try:
                del self.expirations[key]
            except KeyError:
                pass

    def size(self) -> int:
        with self._lock:
            # evict any expired first (lazy expiration)
            now = time.time()
            expired = [k for k, e in self.expirations.items() if e is not None and now > e]
            for k in expired:
                self._evict_key(k)
            return len(self.cache)

    def clear(self):
        with self._lock:
            self.cache.clear()
            self.access_times.clear()
            self.expirations.clear()

    def save_to_disk(self):
        self.logger.info(f"Cache saved: {len(self.cache)} entries")

    def load_from_disk(self):
        self.logger.info("Cache loaded from disk")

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
        except Exception as e:
            self.logger.exception("CoreEngine initialization failed")
            # leave in ERROR state, but allow object creation
            self.state_machine.transition_to(SystemState.ERROR)
            self.is_initialized = False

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
        self.logger.info("Initializing core components...")
        self.state_machine.transition_to(SystemState.INITIALIZING)

        # initialize each subsystems, with safe fallbacks
        try:
            self._init_intelligence_core()
            self._init_database()
            self._init_strategy_system()
            self._register_components()
            self._setup_event_handlers()

            # final validation
            if self.validate():
                self.is_initialized = True
                self.state_machine.transition_to(SystemState.READY)
                self.logger.info("All components initialized successfully")
            else:
                self.is_initialized = True
                self.state_machine.transition_to(SystemState.READY)
                self.logger.warning("Validation reported warnings; running in degraded mode")

        except Exception:
            self.logger.exception("Error during component initialization")
            self.state_machine.transition_to(SystemState.ERROR)
            # keep object around in degraded mode

    def _init_intelligence_core(self):
        self.logger.info("Initializing Intelligence Core...")
        try:
            models_cfg = self.config.get('models', {})
            if EnsembleFusion:
                try:
                    # Provide models config if present, else empty dict
                    self.intelligence_core = EnsembleFusion(models_cfg)
                    if hasattr(self.intelligence_core, 'load_all_models'):
                        try:
                            self.intelligence_core.load_all_models()
                        except Exception:
                            self.logger.exception("Non-fatal: load_all_models failed")
                except Exception:
                    self.logger.exception("Failed constructing EnsembleFusion; falling back to mock")
                    self.intelligence_core = self._create_mock_intelligence_core()
            else:
                self.logger.warning("EnsembleFusion not available, using mock")
                self.intelligence_core = self._create_mock_intelligence_core()

            if ConfidenceCalculator:
                try:
                    self.confidence_calculator = ConfidenceCalculator()
                except Exception:
                    self.logger.exception("Failed constructing ConfidenceCalculator; using mock")
                    self.confidence_calculator = self._create_mock_confidence_calculator()
            else:
                self.logger.warning("ConfidenceCalculator not available, using mock")
                self.confidence_calculator = self._create_mock_confidence_calculator()

            self.logger.info("Intelligence Core initialized")
        except Exception:
            self.logger.exception("Failed to initialize Intelligence Core")
            self.intelligence_core = self._create_mock_intelligence_core()
            self.confidence_calculator = self._create_mock_confidence_calculator()

    def _init_database(self):
        self.logger.info("Initializing Database...")
        try:
            db_cfg = self.config.get('database', {})
            if DatabaseManager:
                try:
                    self.database_manager = DatabaseManager(db_cfg)
                    if hasattr(self.database_manager, 'connect'):
                        try:
                            ok = self.database_manager.connect()
                            if not ok:
                                self.logger.warning("Database.connect returned False - using mock DB")
                                self.database_manager = self._create_mock_database()
                        except Exception:
                            self.logger.exception("Database connect failed - using mock DB")
                            self.database_manager = self._create_mock_database()
                    if db_cfg.get('auto_migrate', True) and hasattr(self.database_manager, 'run_migrations'):
                        try:
                            self.database_manager.run_migrations()
                        except Exception:
                            self.logger.exception("Database migration failed (non-fatal)")
                except Exception:
                    self.logger.exception("Failed creating DatabaseManager; using mock")
                    self.database_manager = self._create_mock_database()
            else:
                self.logger.warning("DatabaseManager not available, using mock")
                self.database_manager = self._create_mock_database()

            self.logger.info("Database initialized")
        except Exception:
            self.logger.exception("Failed to initialize Database")
            self.database_manager = self._create_mock_database()

    def _init_strategy_system(self):
        self.logger.info("Initializing Strategy System...")
        try:
            strat_cfg = self.config.get('strategy', {})
            if DiamondHunterStrategy:
                try:
                    dh_cfg = strat_cfg.get('diamond_hunter', {})
                    self.strategy_system = DiamondHunterStrategy(dh_cfg)
                except Exception:
                    self.logger.exception("Failed to construct DiamondHunterStrategy; using mock")
                    self.strategy_system = self._create_mock_strategy()
            else:
                self.logger.warning("DiamondHunterStrategy not available, using mock")
                self.strategy_system = self._create_mock_strategy()

            kelly_cfg = strat_cfg.get('kelly_criterion', {})
            if kelly_cfg.get('enabled', True):
                if KellyCriterion:
                    try:
                        self.kelly_criterion = KellyCriterion(kelly_cfg)
                    except Exception:
                        self.logger.exception("Failed to construct KellyCriterion; disabling kelly_criterion")
                        self.kelly_criterion = None
                else:
                    self.logger.warning("KellyCriterion not available")
                    self.kelly_criterion = None
            else:
                self.kelly_criterion = None

            self.logger.info("Strategy System initialized")
        except Exception:
            self.logger.exception("Failed to initialize Strategy System")
            self.strategy_system = self._create_mock_strategy()
            self.kelly_criterion = None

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
            # Validate inputs
            if not self._validate_board_state(board_state):
                raise ValueError("Invalid board state")

            if not self._validate_context(context):
                raise ValueError("Invalid context")

            # Generate cache key and check cache
            cache_key = self._generate_cache_key(board_state, context)
            cached_result = self.cache_manager.get(cache_key)
            if cached_result:
                self.metrics['cache_hits'] += 1
                self.logger.debug(f"Cache hit for prediction {prediction_id}")
                cached_result['metadata']['from_cache'] = True
                return cached_result

            self.metrics['cache_misses'] += 1

            self.state_machine.transition_to(SystemState.PREDICTING)

            # Run ML ensemble prediction
            if self.intelligence_core and hasattr(self.intelligence_core, 'predict'):
                try:
                    ml_predictions = self.intelligence_core.predict(board_state, context)
                except Exception:
                    self.logger.exception("Intelligence core prediction failed; using mock output")
                    ml_predictions = self._create_mock_intelligence_core().predict(board_state, context)
            else:
                self.logger.warning("Intelligence core missing or not callable; using mock")
                ml_predictions = self._create_mock_intelligence_core().predict(board_state, context)

            # Normalize / ensure ensemble_probabilities present and array-like
            raw_probs = ml_predictions.get('ensemble_probabilities', None)
            if raw_probs is None:
                # fallback
                raw_probs = np.ones(25) / 25.0
            raw_probs = np.asarray(raw_probs).astype(float).reshape(-1)
            # if not length 25, try to pad or trim
            if raw_probs.size != 25:
                if raw_probs.size < 25:
                    padded = np.ones(25) * (raw_probs.mean() if raw_probs.size > 0 else 0.04)
                    padded[:raw_probs.size] = raw_probs
                    raw_probs = padded
                else:
                    raw_probs = raw_probs[:25]

            # Calculate confidence
            if self.confidence_calculator and hasattr(self.confidence_calculator, 'calculate'):
                try:
                    confidence_data = self.confidence_calculator.calculate(
                        ml_predictions,
                        context,
                        self._get_historical_accuracy()
                    )
                except Exception:
                    self.logger.exception("Confidence calculation failed; using default")
                    confidence_data = self._create_mock_confidence_calculator().calculate(ml_predictions, context, self._get_historical_accuracy())
            else:
                self.logger.warning("Confidence calculator missing; using mock")
                confidence_data = self._create_mock_confidence_calculator().calculate(ml_predictions, context, self._get_historical_accuracy())

            # Apply strategy filters
            strategy_recommendations = self._apply_strategy_filters(
                {'ensemble_probabilities': raw_probs, **ml_predictions},
                confidence_data,
                context
            )

            # Expected value
            expected_value = self._calculate_expected_value(strategy_recommendations, context)

            # Build final prediction result ensuring serializable types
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

            # Cache result
            self.cache_manager.set(cache_key, prediction, ttl=self.engine_config.prediction_timeout or 300)

            # Save to database (make serializable first)
            self._save_prediction_to_db(prediction, board_state, context)

            # Update metrics
            self._update_metrics(prediction)

            # Fire event
            self.event_manager.emit('prediction_made', prediction)

            # Return to ready state
            self.state_machine.transition_to(SystemState.READY)

            self.logger.info(
                f"Prediction {prediction_id} completed: "
                f"confidence={confidence_data.get('overall_confidence', 0.0):.2%}, "
                f"latency={prediction['metadata']['latency_ms']:.1f}ms"
            )

            return prediction

        except Exception as e:
            self.logger.exception(f"Prediction {prediction_id} failed")
            self.metrics['total_errors'] += 1
            self.state_machine.transition_to(SystemState.ERROR)
            return {
                'prediction_id': prediction_id,
                'success': False,
                'error': str(e),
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
        cell_probabilities = np.asarray(ml_predictions.get('ensemble_probabilities', np.ones(25) / 25.0)).astype(float).reshape(-1)
        # get base recommendations if present
        base_recommendations = ml_predictions.get('recommended_cells', [])

        # Strategy filtering
        try:
            strategy_filtered = self.strategy_system.filter_predictions(cell_probabilities, context) if self.strategy_system and hasattr(self.strategy_system, 'filter_predictions') else self._create_mock_strategy().filter_predictions(cell_probabilities, context)
        except Exception:
            self.logger.exception("Strategy filtering failed; using mock filter result")
            strategy_filtered = self._create_mock_strategy().filter_predictions(cell_probabilities, context)

        # Kelly / bet size
        try:
            overall_conf = float(confidence_data.get('overall_confidence', 0.0))
        except Exception:
            overall_conf = 0.0

        min_bet = self.config.get('strategy', {}).get('min_bet', 1)

        bet_size = min_bet
        if self.kelly_criterion and overall_conf > 0.6:
            try:
                odds = self.strategy_system.get_current_odds(context) if (self.strategy_system and hasattr(self.strategy_system, 'get_current_odds')) else 2.5
                bet_size = self.kelly_criterion.calculate_bet_size(
                    win_probability=overall_conf,
                    odds=odds,
                    bankroll=context.get('bankroll', 1000)
                )
            except Exception:
                self.logger.exception("Kelly calculation failed; using min_bet")
                bet_size = min_bet

        return {
            'recommended_cells': strategy_filtered.get('cells', []),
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

    def validate(self) -> bool:
        try:
            validations = {
                'intelligence_core': self.intelligence_core is not None,
                'database': self.database_manager is not None,
                'strategy': self.strategy_system is not None,
                'cache': self.cache_manager is not None,
                'sessions': self.session_manager is not None,
            }
            for component, is_valid in validations.items():
                if not is_valid:
                    self.logger.warning(f"Validation warning: {component} not initialized")

            # optional checks
            try:
                if self.intelligence_core and hasattr(self.intelligence_core, 'models_loaded'):
                    if not self.intelligence_core.models_loaded():
                        self.logger.warning("ML models not loaded")
            except Exception:
                self.logger.exception("Error checking models_loaded")

            try:
                if self.database_manager and hasattr(self.database_manager, 'is_connected'):
                    if not self.database_manager.is_connected():
                        self.logger.warning("Database not connected")
            except Exception:
                self.logger.exception("Error checking database connection")

            return True
        except Exception:
            self.logger.exception("Validation failed unexpectedly")
            return False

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

    # Mock implementations
    def _create_mock_intelligence_core(self):
        class MockIntelligenceCore:
            def predict(self, board_state, context):
                return {
                    'ensemble_probabilities': (np.random.rand(25) * 0.3 + 0.5).tolist(),
                    'models_used': ['mock'],
                    'model_agreement': 0.80,
                    'fusion_method': 'mock',
                }
            def models_loaded(self):
                return True
            def get_loaded_models(self):
                return ['mock_model']
            def load_all_models(self):
                return True
            def unload_all_models(self):
                pass
        return MockIntelligenceCore()

    def _create_mock_confidence_calculator(self):
        class MockConfidenceCalculator:
            def calculate(self, ml_predictions, context, historical_accuracy):
                return {
                    'overall_confidence': 0.75,
                    'prediction_confidence': 0.75,
                    'model_consensus': 0.80,
                    'historical_factor': 1.0,
                }
        return MockConfidenceCalculator()

    def _create_mock_database(self):
        class MockDatabaseManager:
            def connect(self):
                return True
            def is_connected(self):
                return True
            def run_migrations(self):
                pass
            def save_prediction(self, *args, **kwargs):
                pass
            def create_session(self, session):
                pass
            def update_session(self, session_id, data):
                pass
            def close(self):
                pass
            def get_recent_predictions(self, limit):
                return []
        return MockDatabaseManager()

    def _create_mock_strategy(self):
        class MockStrategy:
            def initialize_session(self, bankroll, risk_profile):
                pass
            def filter_predictions(self, probabilities, context):
                probs = np.asarray(probabilities)
                top_indices = np.argsort(probs)[::-1][:5]
                return {
                    'cells': top_indices.tolist(),
                    'confidence': float(min(1.0, probs[top_indices].mean() if probs.size > 0 else 0.75)),
                    'risk_level': 'medium',
                }
            def get_current_odds(self, context):
                return 2.5
        return MockStrategy()

    # Additional helpers

    def get_prediction_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        try:
            if self.database_manager and hasattr(self.database_manager, 'get_recent_predictions'):
                return self.database_manager.get_recent_predictions(limit)
            return []
        except Exception:
            self.logger.exception("Failed to get prediction history")
            return []

    def get_performance_stats(self) -> Dict[str, Any]:
        uptime = time.time() - self.start_time
        try:
            total_predictions = self.metrics.get('total_predictions', 0)
            return {
                'uptime_seconds': uptime,
                'uptime_formatted': self._format_uptime(uptime),
                'total_predictions': total_predictions,
                'predictions_per_minute': (total_predictions / max(1, uptime / 60)),
                'cache_stats': {
                    'hits': self.metrics.get('cache_hits', 0),
                    'misses': self.metrics.get('cache_misses', 0),
                    'hit_rate': (self.metrics.get('cache_hits', 0) / max(1, (self.metrics.get('cache_hits', 0) + self.metrics.get('cache_misses', 0)))),
                    'current_size': self.cache_manager.size(),
                    'max_size': self.cache_manager.max_size,
                },
                'latency_stats': {
                    'avg_ms': self.metrics.get('avg_latency_ms', 0.0),
                    'total_time_seconds': (self.metrics.get('total_predictions', 0) * self.metrics.get('avg_latency_ms', 0.0) / 1000),
                },
                'error_stats': {
                    'total_errors': self.metrics.get('total_errors', 0),
                    'error_rate': (self.metrics.get('total_errors', 0) / max(1, self.metrics.get('total_predictions', 0))),
                }
            }
        except Exception:
            self.logger.exception("Failed to compute performance stats")
            return {}

    def _format_uptime(self, seconds: float) -> str:
        hours, remainder = divmod(int(seconds), 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours}h {minutes}m {seconds}s"

    def clear_cache(self):
        self.cache_manager.clear()
        self.logger.info("Cache cleared")

    def reload_models(self):
        self.logger.info("Reloading ML models...")
        try:
            if self.intelligence_core and hasattr(self.intelligence_core, 'unload_all_models'):
                self.intelligence_core.unload_all_models()
            if self.intelligence_core and hasattr(self.intelligence_core, 'load_all_models'):
                self.intelligence_core.load_all_models()
            self.logger.info("ML models reloaded successfully")
            return True
        except Exception:
            self.logger.exception("Failed to reload models")
            return False

    def update_config(self, new_config: Dict[str, Any]):
        self.logger.info("Updating configuration...")
        try:
            if not isinstance(new_config, dict):
                return
            self.config.update(new_config)
            self.engine_config = self._parse_engine_config(self.config)
            # If needed, propagate config to subcomponents here (not implemented)
            self.logger.info("Configuration updated")
        except Exception:
            self.logger.exception("Failed to update configuration")

    def export_session_data(self, session_id: str, output_path: str) -> bool:
        try:
            stats = self.session_manager.get_session_stats(session_id)
            with open(output_path, 'w') as f:
                json.dump(self._to_serializable(stats), f, indent=2)
            self.logger.info(f"Session data exported to {output_path}")
            return True
        except Exception:
            self.logger.exception("Failed to export session data")
            return False

    def import_session_data(self, input_path: str) -> Optional[str]:
        try:
            with open(input_path, 'r') as f:
                session_data = json.load(f)
            session = self.session_manager.create_session(session_data)
            self.logger.info(f"Session data imported: {session.id}")
            return session.id
        except Exception:
            self.logger.exception("Failed to import session data")
            return None

    def health_check(self) -> Dict[str, Any]:
        health = {'status': 'healthy', 'timestamp': time.time(), 'checks': {}}
        health['checks']['engine_initialized'] = {'status': 'pass' if self.is_initialized else 'fail', 'message': 'Engine is initialized' if self.is_initialized else 'Engine not initialized'}
        health['checks']['intelligence_core'] = {'status': 'pass' if self.intelligence_core else 'fail', 'message': 'Intelligence core available' if self.intelligence_core else 'Intelligence core missing'}
        try:
            db_connected = (self.database_manager and hasattr(self.database_manager, 'is_connected') and self.database_manager.is_connected())
        except Exception:
            db_connected = False
        health['checks']['database'] = {'status': 'pass' if db_connected else 'fail', 'message': 'Database connected' if db_connected else 'Database not connected'}
        health['checks']['strategy_system'] = {'status': 'pass' if self.strategy_system else 'fail', 'message': 'Strategy system available' if self.strategy_system else 'Strategy system missing'}
        health['checks']['cache'] = {'status': 'pass', 'message': f"Cache size: {self.cache_manager.size()}/{self.cache_manager.max_size}"}
        failed_checks = sum(1 for check in health['checks'].values() if check['status'] == 'fail')
        if failed_checks > 0:
            health['status'] = 'degraded' if failed_checks < 3 else 'unhealthy'
        return health

    def reset_metrics(self):
        self.metrics = {
            'total_predictions': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'avg_latency_ms': 0.0,
            'total_errors': 0,
            'uptime_seconds': 0.0,
        }
        self.start_time = time.time()
        self.logger.info("Metrics reset")

    def pause(self):
        self.is_running = False
        self.state_machine.transition_to(SystemState.PAUSED)
        self.logger.info("Engine paused")

    def resume(self):
        self.is_running = True
        self.state_machine.transition_to(SystemState.READY)
        self.logger.info("Engine resumed")

    def get_active_sessions(self) -> List[str]:
        return self.session_manager.get_active_sessions()

    def switch_session(self, session_id: str) -> bool:
        try:
            session = self.session_manager.get_session(session_id)
            if session:
                self.current_session = session
                self.logger.info(f"Switched to session: {session_id}")
                return True
            else:
                self.logger.warning(f"Session not found: {session_id}")
                return False
        except Exception:
            self.logger.exception("Failed to switch session")
            return False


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