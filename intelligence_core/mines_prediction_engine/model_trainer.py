"""
Model Trainer - Comprehensive training infrastructure for all ML models
Handles training, validation, optimization, and model management
"""

import logging
from typing import Dict, Any, List, Optional, Tuple, Callable
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset, random_split
from torch.optim import Adam, AdamW, SGD
from torch.optim.lr_scheduler import ReduceLROnPlateau, CosineAnnealingLR, StepLR
import json
from pathlib import Path
import time
from collections import defaultdict
import pickle


class TrainingMetrics:
    """Container for training metrics"""
    def __init__(self):
        self.train_losses = []
        self.val_losses = []
        self.train_accuracies = []
        self.val_accuracies = []
        self.learning_rates = []
        self.epoch_times = []
        self.best_val_loss = float('inf')
        self.best_epoch = 0


class EarlyStopping:
    """Early stopping mechanism"""
    def __init__(self, patience: int = 10, min_delta: float = 0.0001):
        self.patience = patience
        self.min_delta = min_delta
        self.counter = 0
        self.best_score = None
        self.early_stop = False
        
    def __call__(self, val_loss):
        score = -val_loss
        
        if self.best_score is None:
            self.best_score = score
        elif score < self.best_score + self.min_delta:
            self.counter += 1
            if self.counter >= self.patience:
                self.early_stop = True
        else:
            self.best_score = score
            self.counter = 0
        
        return self.early_stop


class ModelTrainer:
    """
    Comprehensive training system for ML models
    
    Features:
    - Multiple optimizer support (Adam, AdamW, SGD)
    - Learning rate scheduling
    - Early stopping
    - Cross-validation
    - Checkpoint management
    - Training history tracking
    - Performance visualization
    - Hyperparameter optimization
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize Model Trainer
        
        Args:
            config: Training configuration
        """
        self.logger = logging.getLogger(__name__)
        self.config = config
        
        # Training parameters
        self.batch_size = config.get('batch_size', 32)
        self.learning_rate = config.get('learning_rate', 0.001)
        self.num_epochs = config.get('num_epochs', 100)
        self.validation_split = config.get('validation_split', 0.2)
        
        # Optimizer configuration
        self.optimizer_type = config.get('optimizer', 'adam')
        self.weight_decay = config.get('weight_decay', 0.0001)
        
        # Scheduler configuration  
        self.scheduler_type = config.get('scheduler', 'plateau')
        self.scheduler_patience = config.get('scheduler_patience', 5)
        
        # Early stopping
        self.use_early_stopping = config.get('early_stopping', True)
        self.early_stopping_patience = config.get('early_stopping_patience', 10)
        
        # Device
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        
        # Metrics tracking
        self.metrics = TrainingMetrics()
        self.training_history = []
        
        # Checkpoint management
        self.checkpoint_dir = Path(config.get('checkpoint_dir', 'checkpoints'))
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.save_best_only = config.get('save_best_only', True)
        
        self.logger.info(f"ModelTrainer initialized on {self.device}")
    
    def train(
        self,
        model: nn.Module,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray] = None,
        y_val: Optional[np.ndarray] = None,
        verbose: bool = True
    ) -> Dict[str, Any]:
        """
        Train a model
        
        Args:
            model: PyTorch model to train
            X_train: Training features
            y_train: Training labels
            X_val: Validation features (optional)
            y_val: Validation labels (optional)
            verbose: Print training progress
            
        Returns:
            Training results dictionary
        """
        self.logger.info("Starting model training...")
        start_time = time.time()
        
        # Prepare data
        train_loader, val_loader = self._prepare_data(
            X_train, y_train, X_val, y_val
        )
        
        # Setup optimizer and scheduler
        optimizer = self._get_optimizer(model)
        scheduler = self._get_scheduler(optimizer)
        
        # Setup early stopping
        early_stopping = None
        if self.use_early_stopping:
            early_stopping = EarlyStopping(
                patience=self.early_stopping_patience
            )
        
        # Training loop
        for epoch in range(self.num_epochs):
            epoch_start = time.time()
            
            # Train
            train_loss, train_acc = self._train_epoch(
                model, train_loader, optimizer
            )
            
            # Validate
            val_loss, val_acc = self._validate_epoch(model, val_loader)
            
            # Update scheduler
            if scheduler is not None:
                if isinstance(scheduler, ReduceLROnPlateau):
                    scheduler.step(val_loss)
                else:
                    scheduler.step()
            
            # Record metrics
            self.metrics.train_losses.append(train_loss)
            self.metrics.val_losses.append(val_loss)
            self.metrics.train_accuracies.append(train_acc)
            self.metrics.val_accuracies.append(val_acc)
            self.metrics.learning_rates.append(optimizer.param_groups[0]['lr'])
            self.metrics.epoch_times.append(time.time() - epoch_start)
            
            # Save best model
            if val_loss < self.metrics.best_val_loss:
                self.metrics.best_val_loss = val_loss
                self.metrics.best_epoch = epoch
                if self.save_best_only:
                    self._save_checkpoint(model, optimizer, epoch, val_loss, is_best=True)
            
            # Print progress
            if verbose and (epoch + 1) % 10 == 0:
                self.logger.info(
                    f"Epoch {epoch+1}/{self.num_epochs} - "
                    f"Train Loss: {train_loss:.4f}, Val Loss: {val_loss:.4f}, "
                    f"Train Acc: {train_acc:.4f}, Val Acc: {val_acc:.4f}"
                )
            
            # Early stopping check
            if early_stopping is not None:
                if early_stopping(val_loss):
                    self.logger.info(f"Early stopping triggered at epoch {epoch+1}")
                    break
        
        total_time = time.time() - start_time
        
        # Build results
        results = {
            'best_epoch': self.metrics.best_epoch,
            'best_val_loss': self.metrics.best_val_loss,
            'final_train_loss': self.metrics.train_losses[-1],
            'final_val_loss': self.metrics.val_losses[-1],
            'final_train_acc': self.metrics.train_accuracies[-1],
            'final_val_acc': self.metrics.val_accuracies[-1],
            'total_epochs': len(self.metrics.train_losses),
            'total_time_seconds': total_time,
            'avg_epoch_time': np.mean(self.metrics.epoch_times),
        }
        
        self.logger.info(f"Training completed in {total_time:.2f}s")
        return results
    
    def _prepare_data(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray],
        y_val: Optional[np.ndarray]
    ) -> Tuple[DataLoader, DataLoader]:
        """Prepare data loaders"""
        # Convert to tensors
        X_train_tensor = torch.FloatTensor(X_train)
        y_train_tensor = torch.FloatTensor(y_train)
        
        # Create validation set if not provided
        if X_val is None or y_val is None:
            dataset = TensorDataset(X_train_tensor, y_train_tensor)
            
            val_size = int(len(dataset) * self.validation_split)
            train_size = len(dataset) - val_size
            
            train_dataset, val_dataset = random_split(
                dataset, [train_size, val_size]
            )
        else:
            train_dataset = TensorDataset(X_train_tensor, y_train_tensor)
            val_dataset = TensorDataset(
                torch.FloatTensor(X_val),
                torch.FloatTensor(y_val)
            )
        
        # Create data loaders
        train_loader = DataLoader(
            train_dataset,
            batch_size=self.batch_size,
            shuffle=True,
            num_workers=0
        )
        
        val_loader = DataLoader(
            val_dataset,
            batch_size=self.batch_size,
            shuffle=False,
            num_workers=0
        )
        
        return train_loader, val_loader
    
    def _get_optimizer(self, model: nn.Module):
        """Get optimizer instance"""
        if self.optimizer_type == 'adam':
            return Adam(
                model.parameters(),
                lr=self.learning_rate,
                weight_decay=self.weight_decay
            )
        elif self.optimizer_type == 'adamw':
            return AdamW(
                model.parameters(),
                lr=self.learning_rate,
                weight_decay=self.weight_decay
            )
        elif self.optimizer_type == 'sgd':
            return SGD(
                model.parameters(),
                lr=self.learning_rate,
                momentum=0.9,
                weight_decay=self.weight_decay
            )
        else:
            self.logger.warning(f"Unknown optimizer: {self.optimizer_type}, using Adam")
            return Adam(model.parameters(), lr=self.learning_rate)
    
    def _get_scheduler(self, optimizer):
        """Get learning rate scheduler"""
        if self.scheduler_type == 'plateau':
            return ReduceLROnPlateau(
                optimizer,
                mode='min',
                factor=0.5,
                patience=self.scheduler_patience,
                verbose=True
            )
        elif self.scheduler_type == 'cosine':
            return CosineAnnealingLR(
                optimizer,
                T_max=self.num_epochs
            )
        elif self.scheduler_type == 'step':
            return StepLR(
                optimizer,
                step_size=30,
                gamma=0.1
            )
        elif self.scheduler_type == 'none':
            return None
        else:
            self.logger.warning(f"Unknown scheduler: {self.scheduler_type}")
            return None
    
    def _train_epoch(
        self,
        model: nn.Module,
        train_loader: DataLoader,
        optimizer
    ) -> Tuple[float, float]:
        """Train for one epoch"""
        model.train()
        total_loss = 0
        correct = 0
        total = 0
        
        for batch_x, batch_y in train_loader:
            batch_x = batch_x.to(self.device)
            batch_y = batch_y.to(self.device)
            
            # Forward pass
            optimizer.zero_grad()
            outputs = model(batch_x)
            
            # Calculate loss
            if hasattr(model, 'criterion'):
                loss = model.criterion(outputs, batch_y)
            else:
                loss = nn.BCELoss()(outputs, batch_y)
            
            # Backward pass
            loss.backward()
            
            # Gradient clipping
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            
            optimizer.step()
            
            # Track metrics
            total_loss += loss.item()
            predictions = (outputs > 0.5).float()
            correct += (predictions == batch_y).float().sum().item()
            total += batch_y.numel()
        
        avg_loss = total_loss / len(train_loader)
        accuracy = correct / total if total > 0 else 0.0
        
        return avg_loss, accuracy
    
    def _validate_epoch(
        self,
        model: nn.Module,
        val_loader: DataLoader
    ) -> Tuple[float, float]:
        """Validate for one epoch"""
        model.eval()
        total_loss = 0
        correct = 0
        total = 0
        
        with torch.no_grad():
            for batch_x, batch_y in val_loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                outputs = model(batch_x)
                
                if hasattr(model, 'criterion'):
                    loss = model.criterion(outputs, batch_y)
                else:
                    loss = nn.BCELoss()(outputs, batch_y)
                
                total_loss += loss.item()
                predictions = (outputs > 0.5).float()
                correct += (predictions == batch_y).float().sum().item()
                total += batch_y.numel()
        
        avg_loss = total_loss / len(val_loader)
        accuracy = correct / total if total > 0 else 0.0
        
        return avg_loss, accuracy
    
    def _save_checkpoint(
        self,
        model: nn.Module,
        optimizer,
        epoch: int,
        val_loss: float,
        is_best: bool = False
    ):
        """Save model checkpoint"""
        checkpoint = {
            'epoch': epoch,
            'model_state_dict': model.state_dict(),
            'optimizer_state_dict': optimizer.state_dict(),
            'val_loss': val_loss,
            'metrics': {
                'train_losses': self.metrics.train_losses,
                'val_losses': self.metrics.val_losses,
                'train_accuracies': self.metrics.train_accuracies,
                'val_accuracies': self.metrics.val_accuracies,
            }
        }
        
        if is_best:
            path = self.checkpoint_dir / 'best_model.pth'
        else:
            path = self.checkpoint_dir / f'checkpoint_epoch_{epoch}.pth'
        
        torch.save(checkpoint, path)
        self.logger.info(f"Checkpoint saved to {path}")
    
    def load_checkpoint(self, model: nn.Module, checkpoint_path: str):
        """Load model checkpoint"""
        try:
            checkpoint = torch.load(checkpoint_path, map_location=self.device)
            model.load_state_dict(checkpoint['model_state_dict'])
            
            # Restore metrics if available
            if 'metrics' in checkpoint:
                self.metrics.train_losses = checkpoint['metrics']['train_losses']
                self.metrics.val_losses = checkpoint['metrics']['val_losses']
                self.metrics.train_accuracies = checkpoint['metrics']['train_accuracies']
                self.metrics.val_accuracies = checkpoint['metrics']['val_accuracies']
            
            self.logger.info(f"Checkpoint loaded from {checkpoint_path}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load checkpoint: {e}")
            return False
    
    def cross_validate(
        self,
        model_class,
        X: np.ndarray,
        y: np.ndarray,
        n_folds: int = 5
    ) -> Dict[str, Any]:
        """
        Perform k-fold cross-validation
        
        Args:
            model_class: Model class to instantiate
            X: Full dataset features
            y: Full dataset labels
            n_folds: Number of folds
            
        Returns:
            Cross-validation results
        """
        self.logger.info(f"Starting {n_folds}-fold cross-validation...")
        
        fold_results = []
        fold_size = len(X) // n_folds
        
        for fold in range(n_folds):
            self.logger.info(f"Training fold {fold + 1}/{n_folds}")
            
            # Split data
            val_start = fold * fold_size
            val_end = val_start + fold_size if fold < n_folds - 1 else len(X)
            
            val_indices = list(range(val_start, val_end))
            train_indices = list(range(0, val_start)) + list(range(val_end, len(X)))
            
            X_train_fold = X[train_indices]
            y_train_fold = y[train_indices]
            X_val_fold = X[val_indices]
            y_val_fold = y[val_indices]
            
            # Create new model instance
            model = model_class(self.config).to(self.device)
            
            # Train
            results = self.train(
                model,
                X_train_fold,
                y_train_fold,
                X_val_fold,
                y_val_fold,
                verbose=False
            )
            
            fold_results.append(results)
        
        # Aggregate results
        cv_results = {
            'mean_val_loss': np.mean([r['final_val_loss'] for r in fold_results]),
            'std_val_loss': np.std([r['final_val_loss'] for r in fold_results]),
            'mean_val_acc': np.mean([r['final_val_acc'] for r in fold_results]),
            'std_val_acc': np.std([r['final_val_acc'] for r in fold_results]),
            'fold_results': fold_results
        }
        
        self.logger.info(
            f"Cross-validation complete - "
            f"Mean Val Loss: {cv_results['mean_val_loss']:.4f} "
            f"(±{cv_results['std_val_loss']:.4f})"
        )
        
        return cv_results
    
    def get_training_history(self) -> Dict[str, List]:
        """Get complete training history"""
        return {
            'train_losses': self.metrics.train_losses,
            'val_losses': self.metrics.val_losses,
            'train_accuracies': self.metrics.train_accuracies,
            'val_accuracies': self.metrics.val_accuracies,
            'learning_rates': self.metrics.learning_rates,
            'epoch_times': self.metrics.epoch_times,
            'best_val_loss': self.metrics.best_val_loss,
            'best_epoch': self.metrics.best_epoch,
        }
    
    def save_training_history(self, path: str):
        """Save training history to file"""
        history = self.get_training_history()
        
        with open(path, 'w') as f:
            json.dump(history, f, indent=2)
        
        self.logger.info(f"Training history saved to {path}")
    
    def reset_metrics(self):
        """Reset all training metrics"""
        self.metrics = TrainingMetrics()
        self.training_history = []
        self.logger.info("Training metrics reset")
