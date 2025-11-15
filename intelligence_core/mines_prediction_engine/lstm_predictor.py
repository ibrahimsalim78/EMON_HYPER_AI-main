"""
LSTM Predictor - Long Short-Term Memory network for sequence prediction
COMPREHENSIVE PRODUCTION IMPLEMENTATION WITH TEMPORAL FEATURES
"""

import logging
from typing import Dict, Any, Optional, Tuple, List
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.optim import Adam, AdamW
from torch.optim.lr_scheduler import ReduceLROnPlateau, CosineAnnealingLR
from torch.utils.data import DataLoader, TensorDataset
from collections import deque
import time
import pickle
from pathlib import Path

from ...__interfaces__ import INeuralNetwork


class LSTMModel(nn.Module):
    """LSTM architecture for Mines prediction"""
    
    def __init__(
        self,
        input_size: int = 35,
        hidden_size: int = 128,
        num_layers: int = 3,
        bidirectional: bool = True
    ):
        """
        Initialize LSTM model
        
        Args:
            input_size: Input feature size
            hidden_size: LSTM hidden size
            num_layers: Number of LSTM layers
            bidirectional: Use bidirectional LSTM
        """
        super(LSTMModel, self).__init__()
        
        self.hidden_size = hidden_size
        self.num_layers = num_layers
        self.bidirectional = bidirectional
        self.num_directions = 2 if bidirectional else 1
        
        # LSTM layers
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=0.3,
            bidirectional=bidirectional
        )
        
        # Attention mechanism
        self.attention = nn.MultiheadAttention(
            embed_dim=hidden_size * self.num_directions,
            num_heads=8,
            dropout=0.1
        )
        
        # Output layers
        self.fc1 = nn.Linear(hidden_size * self.num_directions, 128)
        self.dropout = nn.Dropout(0.3)
        self.fc2 = nn.Linear(128, 25)
        
    def forward(self, x, hidden=None):
        """Forward pass"""
        batch_size = x.size(0)
        
        # Reshape for sequence (treat 5x5 grid as sequence)
        x = x.view(batch_size, 5, -1)  # (batch, seq_len=5, features)
        
        # LSTM forward
        lstm_out, (h_n, c_n) = self.lstm(x, hidden)
        
        # Apply attention
        attn_out, _ = self.attention(lstm_out, lstm_out, lstm_out)
        
        # Global pooling
        pooled = torch.mean(attn_out, dim=1)
        
        # Output layers
        out = F.relu(self.fc1(pooled))
        out = self.dropout(out)
        out = torch.sigmoid(self.fc2(out))
        
        return out
    
    def init_hidden(self, batch_size, device):
        """Initialize hidden state"""
        h0 = torch.zeros(
            self.num_layers * self.num_directions,
            batch_size,
            self.hidden_size
        ).to(device)
        
        c0 = torch.zeros(
            self.num_layers * self.num_directions,
            batch_size,
            self.hidden_size
        ).to(device)
        
        return h0, c0


class LSTMPredictor(INeuralNetwork):
    """
    LSTM Predictor for sequential pattern analysis
    Treats the board as a sequence for temporal patterns
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize LSTM Predictor
        
        Args:
            config: Model configuration
        """
        self.logger = logging.getLogger(__name__)
        self.config = config
        
        # Model parameters
        self.input_size = 35
        self.hidden_size = config.get('hidden_size', 128)
        self.num_layers = config.get('num_layers', 3)
        self.bidirectional = config.get('bidirectional', True)
        self.learning_rate = config.get('learning_rate', 0.001)
        self.batch_size = config.get('batch_size', 32)
        
        # Device
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        
        # Initialize model
        self.model = LSTMModel(
            self.input_size,
            self.hidden_size,
            self.num_layers,
            self.bidirectional
        ).to(self.device)
        
        self.optimizer = Adam(self.model.parameters(), lr=self.learning_rate)
        self.criterion = nn.BCELoss()
        
        # Sequence memory (for temporal patterns)
        self.sequence_memory: List[np.ndarray] = []
        self.max_sequence_length = 10
        
        self.logger.info(f"LSTMPredictor initialized on {self.device}")
    
    def predict(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Make prediction using LSTM
        
        Args:
            board_state: 5x5 numpy array
            context: Game context
            
        Returns:
            25 probabilities
        """
        self.model.eval()
        
        with torch.no_grad():
            # Prepare features
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            # Initialize hidden state
            hidden = self.model.init_hidden(1, self.device)
            
            # Predict
            output = self.model(features_tensor, hidden)
            probabilities = output.cpu().numpy()[0]
            
            # Add temporal smoothing from sequence memory
            if self.sequence_memory:
                temporal_probs = self._apply_temporal_smoothing(probabilities)
                probabilities = 0.7 * probabilities + 0.3 * temporal_probs
            
            # Update sequence memory
            self._update_sequence_memory(probabilities)
            
            # Mask revealed cells
            flat_board = board_state.flatten()
            for i, cell in enumerate(flat_board):
                if cell != 0:
                    probabilities[i] = 0
            
            # Normalize
            if probabilities.sum() > 0:
                probabilities = probabilities / probabilities.sum()
            
            return probabilities
    
    def _prepare_features(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """Prepare feature vector with temporal encoding"""
        # Basic features
        board_features = board_state.flatten()
        
        # Add positional encoding
        position_encoding = self._get_position_encoding()
        
        # Context with temporal features
        context_features = np.array([
            context.get('diamonds_found', 0) / 25,
            context.get('moves_made', 0) / 25,
            context.get('remaining_diamonds', 12) / 25,
            context.get('game_phase', 0.0),
            context.get('win_streak', 0) / 10,
            context.get('loss_streak', 0) / 10,
            np.sin(context.get('moves_made', 0) * np.pi / 25),  # Temporal sin
            np.cos(context.get('moves_made', 0) * np.pi / 25),  # Temporal cos
            context.get('current_bet', 10) / 100,
            context.get('bankroll', 1000) / 10000,
        ])
        
        # Combine all features
        features = np.concatenate([board_features, context_features])
        
        return features.astype(np.float32)
    
    def _get_position_encoding(self) -> np.ndarray:
        """Generate position encoding for board positions"""
        positions = np.arange(25).reshape(5, 5)
        encoding = np.zeros(25)
        
        for i in range(5):
            for j in range(5):
                # Distance from center
                dist_from_center = np.sqrt((i - 2) ** 2 + (j - 2) ** 2)
                encoding[positions[i, j]] = dist_from_center / np.sqrt(8)
        
        return encoding
    
    def _apply_temporal_smoothing(self, current_probs: np.ndarray) -> np.ndarray:
        """Apply temporal smoothing from sequence memory"""
        if not self.sequence_memory:
            return current_probs
        
        # Weighted average of recent predictions
        weights = np.exp(-np.arange(len(self.sequence_memory)))
        weights = weights / weights.sum()
        
        smoothed = np.zeros_like(current_probs)
        for weight, past_probs in zip(weights, self.sequence_memory):
            smoothed += weight * past_probs
        
        return smoothed
    
    def _update_sequence_memory(self, probabilities: np.ndarray):
        """Update sequence memory with new predictions"""
        self.sequence_memory.append(probabilities.copy())
        
        if len(self.sequence_memory) > self.max_sequence_length:
            self.sequence_memory.pop(0)
    
    def train(self, X: np.ndarray, y: np.ndarray, validation_data: Optional[Tuple] = None):
        """Train LSTM model"""
        self.model.train()
        
        # Create data loader
        dataset = TensorDataset(
            torch.FloatTensor(X),
            torch.FloatTensor(y)
        )
        loader = DataLoader(dataset, batch_size=self.batch_size, shuffle=True)
        
        epoch_loss = 0
        for batch_x, batch_y in loader:
            batch_x = batch_x.to(self.device)
            batch_y = batch_y.to(self.device)
            
            # Initialize hidden state
            hidden = self.model.init_hidden(batch_x.size(0), self.device)
            
            # Forward pass
            self.optimizer.zero_grad()
            output = self.model(batch_x, hidden)
            loss = self.criterion(output, batch_y)
            
            # Backward pass
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()
            
            epoch_loss += loss.item()
        
        avg_loss = epoch_loss / len(loader)
        
        if validation_data:
            val_loss = self._validate(validation_data[0], validation_data[1])
            self.logger.info(f"LSTM - Train Loss: {avg_loss:.4f}, Val Loss: {val_loss:.4f}")
        else:
            self.logger.info(f"LSTM - Train Loss: {avg_loss:.4f}")
    
    def _validate(self, X_val: np.ndarray, y_val: np.ndarray) -> float:
        """Validate model"""
        self.model.eval()
        
        with torch.no_grad():
            X_tensor = torch.FloatTensor(X_val).to(self.device)
            y_tensor = torch.FloatTensor(y_val).to(self.device)
            
            hidden = self.model.init_hidden(X_tensor.size(0), self.device)
            output = self.model(X_tensor, hidden)
            loss = self.criterion(output, y_tensor)
            
            return loss.item()
    
    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """Evaluate model performance"""
        self.model.eval()
        
        with torch.no_grad():
            X_tensor = torch.FloatTensor(X).to(self.device)
            y_tensor = torch.FloatTensor(y).to(self.device)
            
            hidden = self.model.init_hidden(X_tensor.size(0), self.device)
            output = self.model(X_tensor, hidden)
            
            loss = self.criterion(output, y_tensor).item()
            predictions = (output > 0.5).float()
            accuracy = (predictions == y_tensor).float().mean().item()
            
            return {
                'loss': loss,
                'accuracy': accuracy,
                'mae': F.l1_loss(output, y_tensor).item(),
            }
    
    def save_model(self, path: str):
        """Save model to disk"""
        torch.save({
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'config': self.config,
            'sequence_memory': self.sequence_memory,
        }, path)
        self.logger.info(f"LSTM model saved to {path}")
    
    def load_model(self, path: str) -> bool:
        """Load model from disk"""
        try:
            checkpoint = torch.load(path, map_location=self.device)
            self.model.load_state_dict(checkpoint['model_state_dict'])
            self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
            self.sequence_memory = checkpoint.get('sequence_memory', [])
            
            self.logger.info(f"LSTM model loaded from {path}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load LSTM model: {e}")
            return False
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get model information"""
        return {
            'name': 'LSTMPredictor',
            'architecture': 'Bidirectional LSTM with Attention',
            'hidden_size': self.hidden_size,
            'num_layers': self.num_layers,
            'bidirectional': self.bidirectional,
            'parameters': self.get_parameter_count(),
            'device': str(self.device),
        }
    
    def get_architecture(self) -> Dict[str, Any]:
        """Get network architecture details"""
        return {
            'type': 'LSTM',
            'hidden_size': self.hidden_size,
            'num_layers': self.num_layers,
            'bidirectional': self.bidirectional,
            'attention': 'Multi-head (8 heads)',
            'dropout': 0.3,
        }
    
    def get_parameter_count(self) -> int:
        """Get total parameter count"""
        return sum(p.numel() for p in self.model.parameters())
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass for interface compliance"""
        hidden = self.model.init_hidden(x.size(0), self.device)
        return self.model(x, hidden)
    
    def predict_sequence(
        self,
        board_sequence: List[np.ndarray],
        context_sequence: List[Dict[str, Any]]
    ) -> List[np.ndarray]:
        """
        Predict on a sequence of board states for temporal analysis
        
        Args:
            board_sequence: List of board states
            context_sequence: List of contexts
            
        Returns:
            List of predictions
        """
        self.model.eval()
        predictions = []
        
        with torch.no_grad():
            for board, context in zip(board_sequence, context_sequence):
                pred = self.predict(board, context)
                predictions.append(pred)
        
        return predictions
    
    def predict_with_hidden_states(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> Tuple[np.ndarray, Tuple[torch.Tensor, torch.Tensor]]:
        """
        Predict and return hidden states for analysis
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Tuple of (predictions, (h_n, c_n))
        """
        self.model.eval()
        
        with torch.no_grad():
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).unsqueeze(0).to(self.device)
            
            # Get hidden states
            batch_size = 1
            h_0 = torch.zeros(
                self.model.num_layers * self.model.num_directions,
                batch_size,
                self.model.hidden_size
            ).to(self.device)
            c_0 = torch.zeros(
                self.model.num_layers * self.model.num_directions,
                batch_size,
                self.model.hidden_size
            ).to(self.device)
            
            # Forward pass
            lstm_out, (h_n, c_n) = self.model.lstm(features_tensor, (h_0, c_0))
            
            # Apply attention
            attn_weights = self.model.attention(lstm_out)
            attn_applied = torch.bmm(attn_weights.unsqueeze(1), lstm_out).squeeze(1)
            
            # Output
            output = self.model.output_layers(attn_applied)
            probabilities = output.cpu().numpy()[0]
            
            return probabilities, (h_n, c_n)
    
    def analyze_temporal_patterns(
        self,
        board_sequence: List[np.ndarray],
        context_sequence: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Analyze temporal patterns in predictions
        
        Args:
            board_sequence: Sequence of boards
            context_sequence: Sequence of contexts
            
        Returns:
            Temporal analysis
        """
        predictions = self.predict_sequence(board_sequence, context_sequence)
        
        if len(predictions) < 2:
            return {'insufficient_data': True}
        
        # Calculate prediction stability
        pred_array = np.array(predictions)
        pred_std = np.std(pred_array, axis=0)
        stability = 1.0 - np.mean(pred_std)
        
        # Calculate trend
        trend = np.mean(pred_array[-1] - pred_array[0])
        
        # Find consistently high probability cells
        avg_probs = np.mean(pred_array, axis=0)
        top_consistent = np.argsort(avg_probs)[::-1][:5]
        
        return {
            'stability_score': float(stability),
            'trend': float(trend),
            'top_consistent_cells': top_consistent.tolist(),
            'prediction_variance': float(np.mean(pred_std)),
            'sequence_length': len(predictions),
        }
    
    def get_attention_visualization(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> np.ndarray:
        """
        Get attention weights for visualization
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Attention weights
        """
        self.model.eval()
        
        with torch.no_grad():
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).unsqueeze(0).to(self.device)
            
            hidden = self.model.init_hidden(1, self.device)
            lstm_out, _ = self.model.lstm(features_tensor, hidden)
            
            attn_weights = self.model.attention(lstm_out)
            
            return attn_weights.cpu().numpy()[0]
    
    def incremental_update(
        self,
        X_new: np.ndarray,
        y_new: np.ndarray,
        n_epochs: int = 5
    ):
        """
        Incrementally update model with new data
        
        Args:
            X_new: New training data
            y_new: New labels
            n_epochs: Number of epochs
        """
        self.logger.info("Starting incremental update...")
        
        # Reduce learning rate for fine-tuning
        for param_group in self.optimizer.param_groups:
            param_group['lr'] *= 0.1
        
        # Train
        dataset = TensorDataset(
            torch.FloatTensor(X_new),
            torch.FloatTensor(y_new)
        )
        loader = DataLoader(dataset, batch_size=16, shuffle=True)
        
        for epoch in range(n_epochs):
            self.model.train()
            epoch_loss = 0
            
            for batch_x, batch_y in loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                # Add sequence dimension
                batch_x = batch_x.unsqueeze(1)
                
                self.optimizer.zero_grad()
                hidden = self.model.init_hidden(batch_x.size(0), self.device)
                output = self.model(batch_x, hidden)
                
                loss = self.criterion(output, batch_y)
                loss.backward()
                
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
                self.optimizer.step()
                
                epoch_loss += loss.item()
            
            self.logger.info(f"Incremental update epoch {epoch+1}/{n_epochs}, Loss: {epoch_loss/len(loader):.4f}")
    
    def get_cell_importance(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> np.ndarray:
        """
        Calculate importance of each cell using gradient-based attribution
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Cell importance scores
        """
        self.model.eval()
        
        features = self._prepare_features(board_state, context)
        features_tensor = torch.FloatTensor(features).unsqueeze(0).unsqueeze(0).to(self.device)
        features_tensor.requires_grad = True
        
        hidden = self.model.init_hidden(1, self.device)
        output = self.model(features_tensor, hidden)
        
        # Calculate gradients
        importance = torch.zeros(25)
        for i in range(25):
            if output[0, i] > 0:
                output[0, i].backward(retain_graph=True)
                if features_tensor.grad is not None:
                    importance[i] = features_tensor.grad[0, 0, :25].abs().sum().item()
                features_tensor.grad.zero_()
        
        # Normalize
        if importance.sum() > 0:
            importance = importance / importance.sum()
        
        return importance.numpy()
    
    def predict_with_uncertainty(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any],
        n_samples: int = 10
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Predict with uncertainty estimation using MC Dropout
        
        Args:
            board_state: Board state
            context: Context
            n_samples: Number of MC samples
            
        Returns:
            Tuple of (mean_prediction, uncertainty)
        """
        self.model.train()  # Keep dropout active
        
        predictions = []
        
        with torch.no_grad():
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).unsqueeze(0).to(self.device)
            
            for _ in range(n_samples):
                hidden = self.model.init_hidden(1, self.device)
                output = self.model(features_tensor, hidden)
                predictions.append(output.cpu().numpy()[0])
        
        predictions = np.array(predictions)
        mean_pred = np.mean(predictions, axis=0)
        uncertainty = np.std(predictions, axis=0)
        
        self.model.eval()
        
        return mean_pred, uncertainty
    
    def detect_anomalies(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any],
        threshold: float = 0.5
    ) -> Dict[str, Any]:
        """
        Detect anomalous patterns in board state
        
        Args:
            board_state: Board state
            context: Context
            threshold: Anomaly threshold
            
        Returns:
            Anomaly detection results
        """
        # Get prediction with uncertainty
        mean_pred, uncertainty = self.predict_with_uncertainty(board_state, context)
        
        # High uncertainty indicates potential anomaly
        avg_uncertainty = np.mean(uncertainty)
        is_anomalous = avg_uncertainty > threshold
        
        # Find most uncertain cells
        uncertain_cells = np.argsort(uncertainty)[::-1][:5]
        
        return {
            'is_anomalous': bool(is_anomalous),
            'avg_uncertainty': float(avg_uncertainty),
            'max_uncertainty': float(np.max(uncertainty)),
            'uncertain_cells': uncertain_cells.tolist(),
            'confidence_score': float(1.0 - avg_uncertainty),
        }
    
    def get_layer_outputs(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> Dict[str, np.ndarray]:
        """
        Get outputs from each layer for debugging
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Dictionary of layer outputs
        """
        self.model.eval()
        
        with torch.no_grad():
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).unsqueeze(0).to(self.device)
            
            hidden = self.model.init_hidden(1, self.device)
            
            # LSTM output
            lstm_out, (h_n, c_n) = self.model.lstm(features_tensor, hidden)
            
            # Attention output
            attn_weights = self.model.attention(lstm_out)
            attn_applied = torch.bmm(attn_weights.unsqueeze(1), lstm_out).squeeze(1)
            
            # Final output
            final_out = self.model.output_layers(attn_applied)
            
            return {
                'lstm_output': lstm_out.cpu().numpy()[0],
                'attention_weights': attn_weights.cpu().numpy()[0],
                'attention_applied': attn_applied.cpu().numpy()[0],
                'final_output': final_out.cpu().numpy()[0],
                'hidden_state': h_n.cpu().numpy(),
                'cell_state': c_n.cpu().numpy(),
            }
    
    def benchmark_performance(self, n_iterations: int = 100) -> Dict[str, float]:
        """
        Benchmark model performance
        
        Args:
            n_iterations: Number of iterations
            
        Returns:
            Performance metrics
        """
        self.model.eval()
        
        dummy_input = torch.randn(1, 1, 35).to(self.device)
        hidden = self.model.init_hidden(1, self.device)
        
        # Warmup
        with torch.no_grad():
            for _ in range(10):
                _ = self.model(dummy_input, hidden)
        
        # Benchmark
        times = []
        with torch.no_grad():
            for _ in range(n_iterations):
                start = time.time()
                _ = self.model(dummy_input, hidden)
                times.append((time.time() - start) * 1000)
        
        return {
            'mean_latency_ms': float(np.mean(times)),
            'std_latency_ms': float(np.std(times)),
            'min_latency_ms': float(np.min(times)),
            'max_latency_ms': float(np.max(times)),
            'throughput_per_sec': 1000.0 / np.mean(times),
        }
    
    def export_for_deployment(self, export_dir: str):
        """
        Export model for deployment
        
        Args:
            export_dir: Export directory
        """
        export_path = Path(export_dir)
        export_path.mkdir(parents=True, exist_ok=True)
        
        # Save model
        model_path = export_path / 'lstm_model.pth'
        self.save_model(str(model_path))
        
        # Save config
        config_path = export_path / 'config.pkl'
        with open(config_path, 'wb') as f:
            pickle.dump(self.config, f)
        
        # Save metadata
        metadata = {
            'model_type': 'LSTM',
            'architecture': self.get_architecture(),
            'parameter_count': self.get_parameter_count(),
            'export_timestamp': time.time(),
        }
        metadata_path = export_path / 'metadata.pkl'
        with open(metadata_path, 'wb') as f:
            pickle.dump(metadata, f)
        
        self.logger.info(f"Model exported to {export_dir}")
    
    def reset_model(self):
        """Reset model to initial state"""
        self.model = LSTMModel(
            input_size=35,
            hidden_size=self.hidden_size,
            num_layers=self.num_layers,
            bidirectional=self.bidirectional
        ).to(self.device)
        
        self.optimizer = Adam(self.model.parameters(), lr=self.learning_rate)
        self.criterion = nn.BCELoss()
        
        self.logger.info("Model reset to initial state")
    
    def get_training_diagnostics(self) -> Dict[str, Any]:
        """
        Get comprehensive training diagnostics
        
        Returns:
            Diagnostics dictionary
        """
        return {
            'parameter_count': self.get_parameter_count(),
            'trainable_params': sum(p.numel() for p in self.model.parameters() if p.requires_grad),
            'model_size_mb': self.get_parameter_count() * 4 / (1024 * 1024),
            'architecture': self.get_architecture(),
            'device': str(self.device),
            'optimizer': type(self.optimizer).__name__,
            'learning_rate': self.learning_rate,
            'hidden_size': self.hidden_size,
            'num_layers': self.num_layers,
            'bidirectional': self.bidirectional,
        }
    
    def __repr__(self) -> str:
        """String representation"""
        return (
            f"LSTMPredictor("
            f"hidden_size={self.hidden_size}, "
            f"layers={self.num_layers}, "
            f"bidirectional={self.bidirectional}, "
            f"params={self.get_parameter_count():,})"
        )
