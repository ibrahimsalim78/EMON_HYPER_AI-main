"""
Confidence Calculator - Calculate prediction confidence scores
Critical for decision making and risk assessment
Complete production implementation with comprehensive analysis
"""

import logging
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
from scipy import stats
from collections import deque
import time


class ConfidenceMetrics:
    """Container for confidence metrics"""
    def __init__(self):
        self.max_probability = 0.0
        self.probability_spread = 0.0
        self.entropy = 0.0
        self.model_agreement = 0.0
        self.historical_accuracy = 0.0
        self.context_reliability = 0.0
        self.pattern_strength = 0.0
        self.temporal_consistency = 0.0
        self.spatial_coherence = 0.0
        self.uncertainty_estimate = 0.0


class ConfidenceCalculator:
    """
    Calculate confidence scores for predictions
    Multi-factor confidence analysis with advanced metrics
    
    Features:
    - Multi-factor confidence scoring
    - Historical accuracy tracking
    - Temporal consistency analysis
    - Spatial coherence evaluation
    - Uncertainty quantification
    - Risk-adjusted confidence
    - Calibration mechanisms
    """
    
    def __init__(self, config: Dict[str, Any] = None):
        """
        Initialize Confidence Calculator
        
        Args:
            config: Configuration dictionary
        """
        self.logger = logging.getLogger(__name__)
        self.config = config or {}
        
        # Confidence weights - adjustable based on importance
        self.weights = {
            'max_probability': 0.25,
            'probability_spread': 0.15,
            'model_agreement': 0.20,
            'historical_accuracy': 0.15,
            'context_reliability': 0.10,
            'pattern_strength': 0.05,
            'temporal_consistency': 0.05,
            'spatial_coherence': 0.05,
        }
        
        # Normalize weights
        self._normalize_weights()
        
        # Historical tracking
        self.prediction_history: deque = deque(maxlen=1000)
        self.accuracy_history: deque = deque(maxlen=1000)
        self.confidence_history: deque = deque(maxlen=1000)
        
        # Performance metrics
        self.calibration_data = []
        self.total_predictions = 0
        self.correct_predictions = 0
        
        # Thresholds
        self.high_confidence_threshold = 0.75
        self.low_confidence_threshold = 0.40
        
        self.logger.info("ConfidenceCalculator initialized")
    
    def _normalize_weights(self):
        """Normalize confidence weights to sum to 1"""
        total = sum(self.weights.values())
        if total > 0:
            self.weights = {k: v/total for k, v in self.weights.items()}
    
    def calculate(
        self,
        predictions: Dict[str, Any],
        context: Dict[str, Any],
        historical_accuracy: float = 0.75
    ) -> Dict[str, Any]:
        """
        Calculate comprehensive confidence score
        
        Args:
            predictions: Model predictions dictionary
            context: Game context
            historical_accuracy: Past prediction accuracy
            
        Returns:
            Confidence analysis dictionary with detailed metrics
        """
        start_time = time.time()
        
        try:
            # Get ensemble probabilities
            probabilities = predictions.get('ensemble_probabilities', np.zeros(25))
            
            if len(probabilities) == 0:
                return self._get_default_confidence()
            
            # Calculate individual confidence factors
            metrics = ConfidenceMetrics()
            
            # Core metrics
            metrics.max_probability = self._calculate_max_probability_confidence(probabilities)
            metrics.probability_spread = self._calculate_probability_spread_confidence(probabilities)
            metrics.entropy = self._calculate_entropy_confidence(probabilities)
            metrics.model_agreement = predictions.get('model_agreement', 0.5)
            
            # Historical and contextual metrics
            metrics.historical_accuracy = self._calculate_historical_confidence(historical_accuracy)
            metrics.context_reliability = self._calculate_context_reliability(context)
            metrics.pattern_strength = self._calculate_pattern_strength(probabilities, context)
            
            # Advanced metrics
            metrics.temporal_consistency = self._calculate_temporal_consistency(probabilities)
            metrics.spatial_coherence = self._calculate_spatial_coherence(probabilities)
            metrics.uncertainty_estimate = self._calculate_uncertainty(probabilities)
            
            # Weighted combination
            overall_confidence = self._combine_confidence_factors(metrics)
            
            # Apply confidence adjustments and calibration
            adjusted_confidence = self._apply_confidence_adjustments(
                overall_confidence,
                context,
                metrics
            )
            
            # Risk-adjusted confidence
            risk_adjusted_confidence = self._apply_risk_adjustment(
                adjusted_confidence,
                context,
                metrics
            )
            
            # Determine confidence level
            confidence_level = self._determine_confidence_level(risk_adjusted_confidence)
            
            # Calculate confidence bounds
            lower_bound, upper_bound = self._calculate_confidence_bounds(
                risk_adjusted_confidence,
                metrics
            )
            
            # Get recommendation quality
            quality_score = self._calculate_recommendation_quality(
                probabilities,
                risk_adjusted_confidence,
                metrics
            )
            
            # Store in history
            self._update_history(probabilities, risk_adjusted_confidence, context)
            
            # Build comprehensive result
            result = {
                'overall_confidence': float(np.clip(risk_adjusted_confidence, 0.0, 1.0)),
                'confidence_level': confidence_level,
                'confidence_bounds': {
                    'lower': float(lower_bound),
                    'upper': float(upper_bound),
                },
                'components': {
                    'max_probability': float(metrics.max_probability),
                    'probability_spread': float(metrics.probability_spread),
                    'entropy': float(metrics.entropy),
                    'model_agreement': float(metrics.model_agreement),
                    'historical_accuracy': float(metrics.historical_accuracy),
                    'context_reliability': float(metrics.context_reliability),
                    'pattern_strength': float(metrics.pattern_strength),
                    'temporal_consistency': float(metrics.temporal_consistency),
                    'spatial_coherence': float(metrics.spatial_coherence),
                },
                'uncertainty': {
                    'estimate': float(metrics.uncertainty_estimate),
                    'epistemic': float(self._calculate_epistemic_uncertainty(metrics)),
                    'aleatoric': float(self._calculate_aleatoric_uncertainty(probabilities)),
                },
                'quality_score': float(quality_score),
                'weights_used': self.weights.copy(),
                'recommendations': self._generate_confidence_recommendations(
                    risk_adjusted_confidence,
                    metrics
                ),
                'latency_ms': (time.time() - start_time) * 1000,
            }
            
            return result
            
        except Exception as e:
            self.logger.error(f"Error calculating confidence: {e}")
            return self._get_default_confidence()
    
    def _calculate_max_probability_confidence(self, probabilities: np.ndarray) -> float:
        """Calculate confidence based on maximum probability"""
        if len(probabilities) == 0:
            return 0.0
        max_prob = np.max(probabilities)
        # Normalize to 0-1 scale with sigmoid-like curve
        return float(1 / (1 + np.exp(-10 * (max_prob - 0.5))))
    
    def _calculate_probability_spread_confidence(self, probabilities: np.ndarray) -> float:
        """Calculate confidence based on probability distribution spread"""
        if len(probabilities) == 0:
            return 0.0
        
        # Calculate standard deviation
        std = np.std(probabilities)
        
        # Higher std means more concentrated distribution = higher confidence
        # Normalize to 0-1
        normalized_std = std / (np.max(probabilities) + 1e-10)
        
        return float(np.clip(normalized_std * 2, 0.0, 1.0))
    
    def _calculate_entropy_confidence(self, probabilities: np.ndarray) -> float:
        """Calculate confidence based on entropy (lower entropy = higher confidence)"""
        if len(probabilities) == 0:
            return 0.0
        
        # Normalize probabilities
        probs = probabilities / (probabilities.sum() + 1e-10)
        
        # Calculate entropy
        entropy = -np.sum(probs * np.log(probs + 1e-10))
        
        # Normalize by max entropy (log(25) for 25 cells)
        max_entropy = np.log(25)
        normalized_entropy = entropy / max_entropy
        
        # Invert (low entropy = high confidence)
        return float(1.0 - normalized_entropy)
    
    def _calculate_historical_confidence(self, historical_accuracy: float) -> float:
        """Calculate confidence based on historical accuracy"""
        # Apply sigmoid transformation for smooth scaling
        return float(1 / (1 + np.exp(-10 * (historical_accuracy - 0.5))))
    
    def _calculate_context_reliability(self, context: Dict[str, Any]) -> float:
        """Calculate confidence based on context reliability"""
        # Factors that affect context reliability
        game_phase = context.get('game_phase', 0.5)
        moves_made = context.get('moves_made', 0)
        diamonds_found = context.get('diamonds_found', 0)
        
        # More information = more reliable
        information_factor = min((diamonds_found + moves_made) / 15, 1.0)
        
        # Middle game phase is most reliable
        phase_factor = 1.0 - abs(game_phase - 0.5) * 2
        
        # Combine factors
        reliability = 0.6 * information_factor + 0.4 * phase_factor
        
        return float(np.clip(reliability, 0.0, 1.0))
    
    def _calculate_pattern_strength(
        self,
        probabilities: np.ndarray,
        context: Dict[str, Any]
    ) -> float:
        """Calculate confidence based on pattern strength"""
        if len(probabilities) == 0:
            return 0.0
        
        # Look for clustering in probabilities
        top_k = 5
        top_indices = np.argsort(probabilities)[-top_k:]
        
        # Calculate spatial clustering
        clustering = 0.0
        for i, idx1 in enumerate(top_indices):
            row1, col1 = idx1 // 5, idx1 % 5
            for idx2 in top_indices[i+1:]:
                row2, col2 = idx2 // 5, idx2 % 5
                distance = abs(row1 - row2) + abs(col1 - col2)
                if distance <= 2:
                    clustering += 1.0
        
        # Normalize
        max_clustering = (top_k * (top_k - 1)) / 2
        if max_clustering > 0:
            clustering /= max_clustering
        
        return float(np.clip(clustering, 0.0, 1.0))
    
    def _calculate_temporal_consistency(self, probabilities: np.ndarray) -> float:
        """Calculate confidence based on temporal consistency with history"""
        if len(self.prediction_history) < 2:
            return 0.5  # Neutral when no history
        
        # Compare with recent predictions
        recent_preds = list(self.prediction_history)[-5:]
        
        consistencies = []
        for past_pred in recent_preds:
            # Calculate correlation
            if len(past_pred) == len(probabilities):
                correlation = np.corrcoef(past_pred, probabilities)[0, 1]
                if not np.isnan(correlation):
                    consistencies.append(correlation)
        
        if consistencies:
            avg_consistency = np.mean(consistencies)
            # Map from [-1, 1] to [0, 1]
            return float((avg_consistency + 1) / 2)
        
        return 0.5
    
    def _calculate_spatial_coherence(self, probabilities: np.ndarray) -> float:
        """Calculate confidence based on spatial coherence of predictions"""
        if len(probabilities) != 25:
            return 0.0
        
        # Reshape to 5x5 grid
        grid = probabilities.reshape(5, 5)
        
        # Calculate local variance (lower variance = higher coherence)
        coherence_scores = []
        for i in range(5):
            for j in range(5):
                # Get neighbors
                neighbors = []
                for di in [-1, 0, 1]:
                    for dj in [-1, 0, 1]:
                        if 0 <= i+di < 5 and 0 <= j+dj < 5 and (di != 0 or dj != 0):
                            neighbors.append(grid[i+di, j+dj])
                
                if neighbors:
                    # Calculate local variance
                    local_var = np.var(neighbors)
                    coherence_scores.append(1.0 / (1.0 + local_var))
        
        return float(np.mean(coherence_scores) if coherence_scores else 0.5)
    
    def _calculate_uncertainty(self, probabilities: np.ndarray) -> float:
        """Calculate overall uncertainty estimate"""
        if len(probabilities) == 0:
            return 1.0  # Maximum uncertainty
        
        # Combine multiple uncertainty measures
        entropy_uncertainty = -np.sum(probabilities * np.log(probabilities + 1e-10))
        entropy_uncertainty /= np.log(25)  # Normalize
        
        variance_uncertainty = np.var(probabilities)
        
        # Weighted combination
        total_uncertainty = 0.6 * entropy_uncertainty + 0.4 * variance_uncertainty
        
        return float(np.clip(total_uncertainty, 0.0, 1.0))
    
    def _calculate_epistemic_uncertainty(self, metrics: ConfidenceMetrics) -> float:
        """Calculate epistemic (model) uncertainty"""
        # Uncertainty due to model disagreement
        return float(1.0 - metrics.model_agreement)
    
    def _calculate_aleatoric_uncertainty(self, probabilities: np.ndarray) -> float:
        """Calculate aleatoric (data) uncertainty"""
        # Uncertainty inherent in the data
        return float(1.0 - self._calculate_max_probability_confidence(probabilities))
    
    def _combine_confidence_factors(self, metrics: ConfidenceMetrics) -> float:
        """Combine all confidence factors using weights"""
        combined = (
            self.weights['max_probability'] * metrics.max_probability +
            self.weights['probability_spread'] * metrics.probability_spread +
            self.weights['model_agreement'] * metrics.model_agreement +
            self.weights['historical_accuracy'] * metrics.historical_accuracy +
            self.weights['context_reliability'] * metrics.context_reliability +
            self.weights['pattern_strength'] * metrics.pattern_strength +
            self.weights['temporal_consistency'] * metrics.temporal_consistency +
            self.weights['spatial_coherence'] * metrics.spatial_coherence
        )
        
        return float(np.clip(combined, 0.0, 1.0))
    
    def _apply_confidence_adjustments(
        self,
        confidence: float,
        context: Dict[str, Any],
        metrics: ConfidenceMetrics
    ) -> float:
        """Apply contextual adjustments to confidence"""
        adjusted = confidence
        
        # Adjust based on game phase
        game_phase = context.get('game_phase', 0.5)
        if game_phase < 0.2:
            # Early game - reduce confidence
            adjusted *= 0.9
        elif game_phase > 0.8:
            # Late game - potentially boost confidence if consistent
            if metrics.temporal_consistency > 0.7:
                adjusted *= 1.05
        
        # Adjust based on recent performance
        if len(self.accuracy_history) > 10:
            recent_accuracy = np.mean(list(self.accuracy_history)[-10:])
            if recent_accuracy < 0.5:
                adjusted *= 0.85  # Reduce confidence if recent poor performance
            elif recent_accuracy > 0.8:
                adjusted *= 1.1  # Boost if recent excellent performance
        
        return float(np.clip(adjusted, 0.0, 1.0))
    
    def _apply_risk_adjustment(
        self,
        confidence: float,
        context: Dict[str, Any],
        metrics: ConfidenceMetrics
    ) -> float:
        """Apply risk-based adjustment to confidence"""
        # High uncertainty = reduce confidence
        uncertainty_penalty = metrics.uncertainty_estimate * 0.2
        
        # Low model agreement = reduce confidence
        agreement_penalty = (1.0 - metrics.model_agreement) * 0.15
        
        # Apply penalties
        risk_adjusted = confidence * (1.0 - uncertainty_penalty) * (1.0 - agreement_penalty)
        
        return float(np.clip(risk_adjusted, 0.0, 1.0))
    
    def _determine_confidence_level(self, confidence: float) -> str:
        """Determine categorical confidence level"""
        if confidence >= self.high_confidence_threshold:
            return "high"
        elif confidence >= self.low_confidence_threshold:
            return "medium"
        else:
            return "low"
    
    def _calculate_confidence_bounds(
        self,
        confidence: float,
        metrics: ConfidenceMetrics
    ) -> Tuple[float, float]:
        """Calculate confidence interval bounds"""
        # Use uncertainty to determine bounds width
        uncertainty = metrics.uncertainty_estimate
        margin = uncertainty * 0.3
        
        lower = max(0.0, confidence - margin)
        upper = min(1.0, confidence + margin)
        
        return lower, upper
    
    def _calculate_recommendation_quality(
        self,
        probabilities: np.ndarray,
        confidence: float,
        metrics: ConfidenceMetrics
    ) -> float:
        """Calculate overall recommendation quality score"""
        # Combine confidence with other quality indicators
        quality = (
            0.4 * confidence +
            0.2 * metrics.max_probability +
            0.2 * metrics.model_agreement +
            0.1 * metrics.spatial_coherence +
            0.1 * metrics.pattern_strength
        )
        
        return float(np.clip(quality, 0.0, 1.0))
    
    def _generate_confidence_recommendations(
        self,
        confidence: float,
        metrics: ConfidenceMetrics
    ) -> List[str]:
        """Generate recommendations based on confidence analysis"""
        recommendations = []
        
        if confidence < self.low_confidence_threshold:
            recommendations.append("Low confidence - consider additional analysis")
            recommendations.append("Use conservative betting strategy")
        
        if metrics.model_agreement < 0.5:
            recommendations.append("Low model agreement - predictions may be unstable")
        
        if metrics.uncertainty_estimate > 0.7:
            recommendations.append("High uncertainty - proceed with caution")
        
        if metrics.temporal_consistency < 0.4:
            recommendations.append("Low temporal consistency - pattern may be changing")
        
        if confidence >= self.high_confidence_threshold:
            recommendations.append("High confidence prediction")
            if metrics.spatial_coherence > 0.7:
                recommendations.append("Strong spatial pattern detected")
        
        if not recommendations:
            recommendations.append("Medium confidence - standard approach recommended")
        
        return recommendations
    
    def _update_history(
        self,
        probabilities: np.ndarray,
        confidence: float,
        context: Dict[str, Any]
    ):
        """Update prediction and confidence history"""
        self.prediction_history.append(probabilities.copy())
        self.confidence_history.append(confidence)
        self.total_predictions += 1
    
    def update_accuracy(self, was_correct: bool):
        """Update accuracy tracking after outcome is known"""
        self.accuracy_history.append(1.0 if was_correct else 0.0)
        if was_correct:
            self.correct_predictions += 1
    
    def get_overall_accuracy(self) -> float:
        """Get overall prediction accuracy"""
        if self.total_predictions == 0:
            return 0.75  # Default
        return self.correct_predictions / self.total_predictions
    
    def get_calibration_metrics(self) -> Dict[str, Any]:
        """Get confidence calibration metrics"""
        if len(self.confidence_history) < 10:
            return {'status': 'insufficient_data'}
        
        # Calculate calibration (how well confidence matches actual accuracy)
        confidence_bins = np.linspace(0, 1, 11)
        calibration_data = []
        
        for i in range(len(confidence_bins) - 1):
            bin_min, bin_max = confidence_bins[i], confidence_bins[i + 1]
            
            # Find predictions in this confidence range
            in_bin = [
                (conf, acc) for conf, acc in 
                zip(self.confidence_history, self.accuracy_history)
                if bin_min <= conf < bin_max
            ]
            
            if in_bin:
                avg_confidence = np.mean([c for c, _ in in_bin])
                avg_accuracy = np.mean([a for _, a in in_bin])
                calibration_data.append({
                    'bin': f"{bin_min:.1f}-{bin_max:.1f}",
                    'avg_confidence': float(avg_confidence),
                    'avg_accuracy': float(avg_accuracy),
                    'count': len(in_bin)
                })
        
        return {
            'status': 'ok',
            'calibration_data': calibration_data,
            'total_predictions': self.total_predictions,
            'overall_accuracy': self.get_overall_accuracy()
        }
    
    def _get_default_confidence(self) -> Dict[str, Any]:
        """Return default confidence when calculation fails"""
        return {
            'overall_confidence': 0.5,
            'confidence_level': 'medium',
            'confidence_bounds': {'lower': 0.3, 'upper': 0.7},
            'components': {},
            'uncertainty': {'estimate': 0.5, 'epistemic': 0.5, 'aleatoric': 0.5},
            'quality_score': 0.5,
            'recommendations': ['Unable to calculate confidence - using default'],
            'error': True
        }
    
    def reset_history(self):
        """Reset all history tracking"""
        self.prediction_history.clear()
        self.accuracy_history.clear()
        self.confidence_history.clear()
        self.calibration_data.clear()
        self.total_predictions = 0
        self.correct_predictions = 0
        self.logger.info("Confidence calculator history reset")
