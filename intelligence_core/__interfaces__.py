"""
Intelligence Core Interfaces
Abstract base classes for ML models
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
import torch


class IPredictor(ABC):
    """Base interface for all predictors"""
    
    @abstractmethod
    def predict(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Make prediction for board state
        
        Args:
            board_state: 5x5 numpy array
            context: Game context dictionary
            
        Returns:
            Array of 25 probabilities (0.0-1.0)
        """
        pass
    
    @abstractmethod
    def train(self, X: np.ndarray, y: np.ndarray, validation_data: Optional[Tuple] = None):
        """
        Train the model
        
        Args:
            X: Training features
            y: Training labels
            validation_data: Optional validation data
        """
        pass
    
    @abstractmethod
    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """
        Evaluate model performance
        
        Args:
            X: Test features
            y: Test labels
            
        Returns:
            Dictionary of metrics
        """
        pass
    
    @abstractmethod
    def save_model(self, path: str):
        """Save model to disk"""
        pass
    
    @abstractmethod
    def load_model(self, path: str) -> bool:
        """
        Load model from disk
        
        Returns:
            True if successful
        """
        pass
    
    @abstractmethod
    def get_model_info(self) -> Dict[str, Any]:
        """Get model information"""
        pass


class INeuralNetwork(IPredictor):
    """Interface for neural network models"""
    
    @abstractmethod
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass"""
        pass
    
    @abstractmethod
    def get_architecture(self) -> Dict[str, Any]:
        """Get network architecture details"""
        pass
    
    @abstractmethod
    def get_parameter_count(self) -> int:
        """Get total parameter count"""
        pass


class IPatternAnalyzer(ABC):
    """Interface for pattern analysis components"""
    
    @abstractmethod
    def analyze(self, data: np.ndarray) -> Dict[str, Any]:
        """
        Analyze patterns in data
        
        Args:
            data: Input data
            
        Returns:
            Analysis results
        """
        pass
    
    @abstractmethod
    def extract_features(self, data: np.ndarray) -> np.ndarray:
        """Extract features from data"""
        pass


class IEnsemble(ABC):
    """Interface for ensemble models"""
    
    @abstractmethod
    def add_model(self, model: IPredictor, weight: float = 1.0):
        """
        Add model to ensemble
        
        Args:
            model: Predictor model
            weight: Model weight in ensemble
        """
        pass
    
    @abstractmethod
    def remove_model(self, model_name: str):
        """Remove model from ensemble"""
        pass
    
    @abstractmethod
    def predict_ensemble(self, board_state: np.ndarray, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Make ensemble prediction
        
        Returns:
            Dictionary with ensemble predictions and metadata
        """
        pass


class IProbabilityEngine(ABC):
    """Interface for probability calculation engines"""
    
    @abstractmethod
    def calculate_probability(self, features: np.ndarray) -> float:
        """Calculate probability for features"""
        pass
    
    @abstractmethod
    def calculate_distribution(self, features: np.ndarray) -> np.ndarray:
        """Calculate probability distribution"""
        pass
    
    @abstractmethod
    def update_beliefs(self, evidence: Dict[str, Any]):
        """Update probability beliefs based on evidence"""
        pass


class IFraudDetector(ABC):
    """Interface for fraud detection components"""
    
    @abstractmethod
    def detect_anomaly(self, behavior_data: Dict[str, Any]) -> Tuple[bool, float]:
        """
        Detect anomalous behavior
        
        Returns:
            Tuple of (is_anomaly, confidence_score)
        """
        pass
    
    @abstractmethod
    def validate_pattern(self, pattern: np.ndarray) -> bool:
        """Validate if pattern is legitimate"""
        pass
    
    @abstractmethod
    def get_risk_score(self, session_data: Dict[str, Any]) -> float:
        """Calculate risk score for session"""
        pass
