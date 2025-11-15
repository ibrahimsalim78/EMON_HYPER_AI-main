"""
DNN Predictor - Deep Neural Network model for Mines prediction
Complete production-ready implementation with advanced features
"""

import logging
from typing import Dict, Any, Optional, Tuple, List
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.optim import Adam, SGD
from torch.optim.lr_scheduler import ReduceLROnPlateau, CosineAnnealingLR
from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler
from pathlib import Path
import json
import time
from dataclasses import dataclass, asdict

from ...__interfaces__ import INeuralNetwork


@dataclass
class TrainingMetrics:
    """Container for training metrics"""
    epoch: int
    train_loss: float
    val_loss: float
    train_accuracy: float
    val_accuracy: float
    learning_rate: float
    timestamp: float


class DNNModel(nn.Module):
    """
    Deep Neural Network architecture with residual connections and batch normalization
    Optimized for Mines game prediction
    """
    
    def __init__(
        self, 
        input_size: int = 35, 
        hidden_sizes: List[int] = None,
        dropout: float = 0.3,
        use_residual: bool = True
    ):
        """
        Initialize DNN model with advanced architecture
        
        Args:
            input_size: Input feature size (25 board + 10 context)
            hidden_sizes: List of hidden layer sizes
            dropout: Dropout rate for regularization
            use_residual: Whether to use residual connections
        """
        super(DNNModel, self).__init__()
        
        if hidden_sizes is None:
            hidden_sizes = [512, 256, 128, 64]
        
        self.input_size = input_size
        self.hidden_sizes = hidden_sizes
        self.dropout_rate = dropout
        self.use_residual = use_residual
        
        # Input projection
        self.input_proj = nn.Sequential(
            nn.Linear(input_size, hidden_sizes[0]),
            nn.BatchNorm1d(hidden_sizes[0]),
            nn.ReLU(),
            nn.Dropout(dropout)
        )
        
        # Hidden layers with residual connections
        self.hidden_layers = nn.ModuleList()
        for i in range(len(hidden_sizes) - 1):
            layer = nn.Sequential(
                nn.Linear(hidden_sizes[i], hidden_sizes[i + 1]),
                nn.BatchNorm1d(hidden_sizes[i + 1]),
                nn.ReLU(),
                nn.Dropout(dropout)
            )
            self.hidden_layers.append(layer)
        
        # Residual projections (for skip connections)
        if use_residual:
            self.residual_projs = nn.ModuleList()
            for i in range(len(hidden_sizes) - 1):
                if hidden_sizes[i] != hidden_sizes[i + 1]:
                    self.residual_projs.append(
                        nn.Linear(hidden_sizes[i], hidden_sizes[i + 1])
                    )
                else:
                    self.residual_projs.append(nn.Identity())
        
        # Output head with multi-task structure
        self.output_head = nn.Sequential(
            nn.Linear(hidden_sizes[-1], 128),
            nn.ReLU(),
            nn.Dropout(dropout / 2),
            nn.Linear(128, 64),
            nn.ReLU(),
            nn.Dropout(dropout / 2),
            nn.Linear(64, 25),
            nn.Sigmoid()
        )
        
        # Auxiliary heads for multi-task learning
        self.confidence_head = nn.Sequential(
            nn.Linear(hidden_sizes[-1], 32),
            nn.ReLU(),
            nn.Linear(32, 1),
            nn.Sigmoid()
        )
        
        self.risk_head = nn.Sequential(
            nn.Linear(hidden_sizes[-1], 32),
            nn.ReLU(),
            nn.Linear(32, 1),
            nn.Sigmoid()
        )
        
        # Initialize weights
        self._initialize_weights()
    
    def _initialize_weights(self):
        """Initialize network weights using Xavier initialization"""
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.xavier_uniform_(m.weight)
                if m.bias is not None:
                    nn.init.constant_(m.bias, 0)
            elif isinstance(m, nn.BatchNorm1d):
                nn.init.constant_(m.weight, 1)
                nn.init.constant_(m.bias, 0)
    
    def forward(self, x: torch.Tensor, return_auxiliary: bool = False):
        """
        Forward pass through the network
        
        Args:
            x: Input tensor (batch_size, input_size)
            return_auxiliary: Whether to return auxiliary outputs
            
        Returns:
            Primary output (probabilities) and optionally auxiliary outputs
        """
        # Input projection
        out = self.input_proj(x)
        
        # Hidden layers with residual connections
        for i, layer in enumerate(self.hidden_layers):
            identity = out
            out = layer(out)
            
            if self.use_residual:
                identity = self.residual_projs[i](identity)
                out = out + identity
        
        # Store features for auxiliary tasks
        features = out
        
        # Primary output
        probabilities = self.output_head(out)
        
        if return_auxiliary:
            confidence = self.confidence_head(features)
            risk = self.risk_head(features)
            return probabilities, confidence, risk
        
        return probabilities
    
    def get_embeddings(self, x: torch.Tensor) -> torch.Tensor:
        """Extract feature embeddings from the network"""
        out = self.input_proj(x)
        for layer in self.hidden_layers:
            out = layer(out)
        return out


class DNNPredictor(INeuralNetwork):
    """
    Deep Neural Network Predictor
    Primary ML model for Mines game prediction with advanced training features
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize DNN Predictor with comprehensive configuration
        
        Args:
            config: Model configuration dictionary containing:
                - hidden_layers: List of layer sizes
                - learning_rate: Initial learning rate
                - batch_size: Training batch size
                - dropout: Dropout rate
                - use_residual: Whether to use residual connections
                - weight_decay: L2 regularization strength
                - scheduler_type: LR scheduler type
        """
        self.logger = logging.getLogger(__name__)
        self.config = config
        
        # Model hyperparameters
        self.input_size = 35  # 25 board + 10 context features
        self.hidden_sizes = config.get('hidden_layers', [512, 256, 128, 64])
        self.learning_rate = config.get('learning_rate', 0.001)
        self.batch_size = config.get('batch_size', 32)
        self.dropout = config.get('dropout', 0.3)
        self.use_residual = config.get('use_residual', True)
        self.weight_decay = config.get('weight_decay', 1e-5)
        
        # Device configuration
        self.device = self._setup_device()
        
        # Initialize model
        self.model = DNNModel(
            input_size=self.input_size,
            hidden_sizes=self.hidden_sizes,
            dropout=self.dropout,
            use_residual=self.use_residual
        ).to(self.device)
        
        # Optimizer setup
        optimizer_type = config.get('optimizer', 'adam').lower()
        if optimizer_type == 'adam':
            self.optimizer = Adam(
                self.model.parameters(),
                lr=self.learning_rate,
                weight_decay=self.weight_decay,
                betas=(0.9, 0.999)
            )
        elif optimizer_type == 'sgd':
            self.optimizer = SGD(
                self.model.parameters(),
                lr=self.learning_rate,
                momentum=0.9,
                weight_decay=self.weight_decay,
                nesterov=True
            )
        else:
            self.optimizer = Adam(self.model.parameters(), lr=self.learning_rate)
        
        # Learning rate scheduler
        scheduler_type = config.get('scheduler_type', 'plateau')
        if scheduler_type == 'plateau':
            self.scheduler = ReduceLROnPlateau(
                self.optimizer,
                mode='min',
                factor=0.5,
                patience=5,
                verbose=True
            )
        elif scheduler_type == 'cosine':
            self.scheduler = CosineAnnealingLR(
                self.optimizer,
                T_max=config.get('epochs', 100),
                eta_min=1e-6
            )
        else:
            self.scheduler = None
        
        # Loss functions
        self.criterion = nn.BCELoss()
        self.criterion_confidence = nn.MSELoss()
        self.criterion_risk = nn.MSELoss()
        
        # Training history
        self.training_history: List[TrainingMetrics] = []
        self.best_val_loss = float('inf')
        self.epochs_without_improvement = 0
        
        # Performance metrics
        self.prediction_count = 0
        self.total_inference_time = 0.0
        
        self.logger.info(
            f"DNNPredictor initialized: {self.get_parameter_count():,} parameters "
            f"on {self.device}"
        )
    
    def _setup_device(self) -> torch.device:
        """Setup computation device"""
        if torch.cuda.is_available():
            device = torch.device('cuda')
            self.logger.info(f"Using CUDA: {torch.cuda.get_device_name(0)}")
            
            # Set CUDA optimizations
            torch.backends.cudnn.benchmark = True
            torch.backends.cudnn.enabled = True
        elif hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
            device = torch.device('mps')
            self.logger.info("Using Apple MPS")
        else:
            device = torch.device('cpu')
            self.logger.info("Using CPU")
        
        return device
    
    def predict(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Make prediction for current board state
        
        Args:
            board_state: 5x5 numpy array representing the board
                         0=unknown, 1=diamond, -1=mine
            context: Game context dictionary with additional features
            
        Returns:
            np.ndarray: 25 probabilities for each cell being a diamond
        """
        start_time = time.time()
        
        # Validate input
        if board_state.shape != (5, 5):
            raise ValueError(f"Invalid board shape: {board_state.shape}, expected (5, 5)")
        
        self.model.eval()
        
        with torch.no_grad():
            # Prepare features
            features = self._prepare_features(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            # Forward pass
            output = self.model(features_tensor)
            probabilities = output.cpu().numpy()[0]
            
            # Apply board state masking
            probabilities = self._apply_board_mask(probabilities, board_state)
            
            # Normalize probabilities
            if probabilities.sum() > 0:
                probabilities = probabilities / probabilities.sum()
            
            # Update metrics
            inference_time = time.time() - start_time
            self.prediction_count += 1
            self.total_inference_time += inference_time
            
            return probabilities
    
    def _prepare_features(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Prepare comprehensive feature vector from board and context
        
        Args:
            board_state: 5x5 board array
            context: Game context dictionary
            
        Returns:
            Feature vector of size 35
        """
        # Board features (25 features)
        board_features = board_state.flatten().astype(np.float32)
        
        # Normalize board values to [-1, 1] range
        board_features = np.clip(board_features, -1, 1)
        
        # Context features (10 features) - normalized to [0, 1]
        context_features = np.array([
            min(context.get('diamonds_found', 0) / 25.0, 1.0),
            min(context.get('moves_made', 0) / 25.0, 1.0),
            min(context.get('remaining_diamonds', 12) / 25.0, 1.0),
            np.clip(context.get('game_phase', 0.0), 0.0, 1.0),
            min(context.get('win_streak', 0) / 10.0, 1.0),
            min(context.get('loss_streak', 0) / 10.0, 1.0),
            np.tanh(context.get('total_profit', 0) / 1000.0),
            min(context.get('current_bet', 10) / 100.0, 1.0),
            min(context.get('bankroll', 1000) / 10000.0, 1.0),
            min(context.get('session_time', 0) / 3600.0, 1.0),
        ], dtype=np.float32)
        
        # Combine all features
        features = np.concatenate([board_features, context_features])
        
        # Add small noise for robustness (during training)
        if self.model.training:
            noise = np.random.normal(0, 0.01, features.shape).astype(np.float32)
            features = features + noise
        
        return features
    
    def _apply_board_mask(self, probabilities: np.ndarray, board_state: np.ndarray) -> np.ndarray:
        """
        Apply mask to exclude already revealed cells
        
        Args:
            probabilities: Predicted probabilities
            board_state: Current board state
            
        Returns:
            Masked probabilities
        """
        flat_board = board_state.flatten()
        masked_probs = probabilities.copy()
        
        # Set probability to 0 for revealed cells
        for i, cell_value in enumerate(flat_board):
            if cell_value != 0:  # Cell is revealed
                masked_probs[i] = 0.0
        
        return masked_probs
    
    def train(
        self,
        X: np.ndarray,
        y: np.ndarray,
        validation_data: Optional[Tuple[np.ndarray, np.ndarray]] = None,
        epochs: int = 1,
        verbose: bool = True
    ):
        """
        Train the DNN model with advanced training loop
        
        Args:
            X: Training features (N, 35)
            y: Training labels (N, 25)
            validation_data: Optional tuple of (X_val, y_val)
            epochs: Number of training epochs
            verbose: Whether to print training progress
        """
        self.logger.info(f"Starting training for {epochs} epochs")
        
        # Create data loaders
        train_loader = self._create_dataloader(X, y, shuffle=True)
        
        if validation_data is not None:
            val_loader = self._create_dataloader(
                validation_data[0],
                validation_data[1],
                shuffle=False
            )
        else:
            val_loader = None
        
        # Training loop
        for epoch in range(epochs):
            epoch_start = time.time()
            
            # Train one epoch
            train_loss, train_acc = self._train_epoch(train_loader)
            
            # Validation
            if val_loader is not None:
                val_loss, val_acc = self._validate_epoch(val_loader)
                
                # Update scheduler
                if self.scheduler is not None:
                    if isinstance(self.scheduler, ReduceLROnPlateau):
                        self.scheduler.step(val_loss)
                    else:
                        self.scheduler.step()
                
                # Early stopping check
                if val_loss < self.best_val_loss:
                    self.best_val_loss = val_loss
                    self.epochs_without_improvement = 0
                else:
                    self.epochs_without_improvement += 1
                
                if verbose:
                    current_lr = self.optimizer.param_groups[0]['lr']
                    elapsed = time.time() - epoch_start
                    self.logger.info(
                        f"Epoch {epoch+1}/{epochs}: "
                        f"train_loss={train_loss:.4f}, train_acc={train_acc:.4f}, "
                        f"val_loss={val_loss:.4f}, val_acc={val_acc:.4f}, "
                        f"lr={current_lr:.6f}, time={elapsed:.2f}s"
                    )
                
                # Save metrics
                metrics = TrainingMetrics(
                    epoch=epoch,
                    train_loss=train_loss,
                    val_loss=val_loss,
                    train_accuracy=train_acc,
                    val_accuracy=val_acc,
                    learning_rate=self.optimizer.param_groups[0]['lr'],
                    timestamp=time.time()
                )
                self.training_history.append(metrics)
            else:
                if verbose:
                    elapsed = time.time() - epoch_start
                    self.logger.info(
                        f"Epoch {epoch+1}/{epochs}: "
                        f"train_loss={train_loss:.4f}, train_acc={train_acc:.4f}, "
                        f"time={elapsed:.2f}s"
                    )
    
    def _create_dataloader(
        self,
        X: np.ndarray,
        y: np.ndarray,
        shuffle: bool = True
    ) -> DataLoader:
        """Create PyTorch DataLoader"""
        dataset = TensorDataset(
            torch.FloatTensor(X),
            torch.FloatTensor(y)
        )
        
        return DataLoader(
            dataset,
            batch_size=self.batch_size,
            shuffle=shuffle,
            num_workers=0,
            pin_memory=True if self.device.type == 'cuda' else False
        )
    
    def _train_epoch(self, train_loader: DataLoader) -> Tuple[float, float]:
        """Train for one epoch"""
        self.model.train()
        
        total_loss = 0.0
        correct_predictions = 0
        total_predictions = 0
        
        for batch_x, batch_y in train_loader:
            batch_x = batch_x.to(self.device)
            batch_y = batch_y.to(self.device)
            
            # Forward pass
            self.optimizer.zero_grad()
            output = self.model(batch_x)
            
            # Calculate loss
            loss = self.criterion(output, batch_y)
            
            # Backward pass
            loss.backward()
            
            # Gradient clipping
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            
            # Optimizer step
            self.optimizer.step()
            
            # Metrics
            total_loss += loss.item() * batch_x.size(0)
            predictions = (output > 0.5).float()
            correct_predictions += (predictions == batch_y).sum().item()
            total_predictions += batch_y.numel()
        
        avg_loss = total_loss / len(train_loader.dataset)
        accuracy = correct_predictions / total_predictions
        
        return avg_loss, accuracy
    
    def _validate_epoch(self, val_loader: DataLoader) -> Tuple[float, float]:
        """Validate for one epoch"""
        self.model.eval()
        
        total_loss = 0.0
        correct_predictions = 0
        total_predictions = 0
        
        with torch.no_grad():
            for batch_x, batch_y in val_loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                # Forward pass
                output = self.model(batch_x)
                
                # Calculate loss
                loss = self.criterion(output, batch_y)
                
                # Metrics
                total_loss += loss.item() * batch_x.size(0)
                predictions = (output > 0.5).float()
                correct_predictions += (predictions == batch_y).sum().item()
                total_predictions += batch_y.numel()
        
        avg_loss = total_loss / len(val_loader.dataset)
        accuracy = correct_predictions / total_predictions
        
        return avg_loss, accuracy
    
    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """
        Evaluate model performance on test data
        
        Args:
            X: Test features
            y: Test labels
            
        Returns:
            Dictionary of evaluation metrics
        """
        self.model.eval()
        
        test_loader = self._create_dataloader(X, y, shuffle=False)
        
        total_loss = 0.0
        all_predictions = []
        all_targets = []
        
        with torch.no_grad():
            for batch_x, batch_y in test_loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                output = self.model(batch_x)
                loss = self.criterion(output, batch_y)
                
                total_loss += loss.item() * batch_x.size(0)
                all_predictions.append(output.cpu().numpy())
                all_targets.append(batch_y.cpu().numpy())
        
        # Concatenate all batches
        predictions = np.concatenate(all_predictions, axis=0)
        targets = np.concatenate(all_targets, axis=0)
        
        # Calculate metrics
        avg_loss = total_loss / len(test_loader.dataset)
        binary_predictions = (predictions > 0.5).astype(float)
        accuracy = (binary_predictions == targets).mean()
        mae = np.abs(predictions - targets).mean()
        rmse = np.sqrt(((predictions - targets) ** 2).mean())
        
        # Per-cell metrics
        cell_accuracies = (binary_predictions == targets).mean(axis=0)
        
        metrics = {
            'loss': float(avg_loss),
            'accuracy': float(accuracy),
            'mae': float(mae),
            'rmse': float(rmse),
            'min_cell_accuracy': float(cell_accuracies.min()),
            'max_cell_accuracy': float(cell_accuracies.max()),
            'avg_cell_accuracy': float(cell_accuracies.mean()),
        }
        
        self.logger.info(f"Evaluation metrics: {metrics}")
        
        return metrics
    
    def save_model(self, path: str):
        """
        Save complete model state to disk
        
        Args:
            path: Path to save the model
        """
        save_path = Path(path)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        
        checkpoint = {
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'config': self.config,
            'training_history': [asdict(m) for m in self.training_history],
            'best_val_loss': self.best_val_loss,
            'prediction_count': self.prediction_count,
            'total_inference_time': self.total_inference_time,
        }
        
        if self.scheduler is not None:
            checkpoint['scheduler_state_dict'] = self.scheduler.state_dict()
        
        torch.save(checkpoint, path)
        
        # Also save config as JSON for easy inspection
        config_path = save_path.with_suffix('.json')
        with open(config_path, 'w') as f:
            json.dump(self.config, f, indent=2)
        
        self.logger.info(f"Model saved to {path}")
    
    def load_model(self, path: str) -> bool:
        """
        Load model state from disk
        
        Args:
            path: Path to load the model from
            
        Returns:
            True if successful, False otherwise
        """
        try:
            checkpoint = torch.load(path, map_location=self.device)
            
            self.model.load_state_dict(checkpoint['model_state_dict'])
            self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
            
            if 'scheduler_state_dict' in checkpoint and self.scheduler is not None:
                self.scheduler.load_state_dict(checkpoint['scheduler_state_dict'])
            
            # Restore training history
            if 'training_history' in checkpoint:
                self.training_history = [
                    TrainingMetrics(**m) for m in checkpoint['training_history']
                ]
            
            self.best_val_loss = checkpoint.get('best_val_loss', float('inf'))
            self.prediction_count = checkpoint.get('prediction_count', 0)
            self.total_inference_time = checkpoint.get('total_inference_time', 0.0)
            
            self.logger.info(f"Model loaded successfully from {path}")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to load model from {path}: {e}")
            return False
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get comprehensive model information"""
        avg_inference_time = (
            self.total_inference_time / self.prediction_count
            if self.prediction_count > 0
            else 0.0
        )
        
        return {
            'name': 'DNNPredictor',
            'architecture': 'Deep Neural Network with Residual Connections',
            'input_size': self.input_size,
            'hidden_layers': self.hidden_sizes,
            'total_parameters': self.get_parameter_count(),
            'trainable_parameters': sum(
                p.numel() for p in self.model.parameters() if p.requires_grad
            ),
            'device': str(self.device),
            'dropout_rate': self.dropout,
            'use_residual': self.use_residual,
            'optimizer': self.optimizer.__class__.__name__,
            'learning_rate': self.learning_rate,
            'prediction_count': self.prediction_count,
            'avg_inference_time_ms': avg_inference_time * 1000,
            'best_val_loss': self.best_val_loss,
            'training_epochs': len(self.training_history),
        }
    
    def get_architecture(self) -> Dict[str, Any]:
        """Get detailed network architecture information"""
        return {
            'type': 'Dense Neural Network',
            'layers': self.hidden_sizes,
            'activation': 'ReLU',
            'dropout': self.dropout,
            'batch_normalization': True,
            'residual_connections': self.use_residual,
            'optimizer': self.optimizer.__class__.__name__,
            'learning_rate': self.learning_rate,
            'weight_decay': self.weight_decay,
            'scheduler': self.scheduler.__class__.__name__ if self.scheduler else None,
        }
    
    def get_parameter_count(self) -> int:
        """Get total number of model parameters"""
        return sum(p.numel() for p in self.model.parameters())
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward pass for interface compliance
        
        Args:
            x: Input tensor
            
        Returns:
            Output tensor
        """
        return self.model(x)
    
    def get_training_history(self) -> List[Dict[str, Any]]:
        """Get training history as list of dictionaries"""
        return [asdict(m) for m in self.training_history]
    
    def reset_training_history(self):
        """Reset training history"""
        self.training_history = []
        self.best_val_loss = float('inf')
        self.epochs_without_improvement = 0
        self.logger.info("Training history reset")
