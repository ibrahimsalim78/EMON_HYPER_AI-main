"""
Transformer Model - Self-attention based predictor
State-of-the-art architecture for pattern recognition
COMPREHENSIVE PRODUCTION IMPLEMENTATION
"""

import logging
from typing import Dict, Any, Optional, Tuple
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR
from torch.utils.data import DataLoader, TensorDataset
import math
import time

from ...__interfaces__ import INeuralNetwork


class PositionalEncoding(nn.Module):
    """Positional encoding for transformer"""
    
    def __init__(self, d_model: int, max_len: int = 25):
        super().__init__()
        
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        
        div_term = torch.exp(torch.arange(0, d_model, 2).float() * 
                           (-math.log(10000.0) / d_model))
        
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        
        self.register_buffer('pe', pe)
    
    def forward(self, x):
        return x + self.pe[:x.size(1)]


class TransformerBlock(nn.Module):
    """Single transformer block"""
    
    def __init__(self, d_model: int, n_heads: int, d_ff: int, dropout: float):
        super().__init__()
        
        self.attention = nn.MultiheadAttention(d_model, n_heads, dropout=dropout)
        self.norm1 = nn.LayerNorm(d_model)
        
        self.feed_forward = nn.Sequential(
            nn.Linear(d_model, d_ff),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(d_ff, d_model)
        )
        self.norm2 = nn.LayerNorm(d_model)
        
        self.dropout = nn.Dropout(dropout)
    
    def forward(self, x):
        # Self-attention
        attn_out, _ = self.attention(x, x, x)
        x = self.norm1(x + self.dropout(attn_out))
        
        # Feed forward
        ff_out = self.feed_forward(x)
        x = self.norm2(x + self.dropout(ff_out))
        
        return x


class TransformerModel(INeuralNetwork):
    """
    Transformer-based predictor using self-attention
    Most advanced model for complex pattern recognition
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize Transformer Model
        
        Args:
            config: Model configuration
        """
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.config = config
        
        # Model parameters
        self.d_model = config.get('d_model', 128)
        self.n_heads = config.get('n_heads', 8)
        self.n_layers = config.get('n_layers', 4)
        self.d_ff = config.get('d_ff', 512)
        self.dropout = config.get('dropout', 0.1)
        self.learning_rate = config.get('learning_rate', 0.0001)
        self.batch_size = config.get('batch_size', 32)
        
        # Device
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        
        # Build model
        self._build_model()
        
        # Optimizer with scheduler
        self.optimizer = AdamW(self.parameters(), lr=self.learning_rate, weight_decay=0.01)
        self.scheduler = CosineAnnealingLR(self.optimizer, T_max=100)
        self.criterion = nn.BCELoss()
        
        # Move to device
        self.to(self.device)
        
        self.logger.info(f"TransformerModel initialized on {self.device}")
    
    def _build_model(self):
        """Build transformer architecture"""
        # Input embedding
        self.input_projection = nn.Linear(35, self.d_model)
        
        # Positional encoding
        self.pos_encoding = PositionalEncoding(self.d_model)
        
        # Transformer blocks
        self.transformer_blocks = nn.ModuleList([
            TransformerBlock(self.d_model, self.n_heads, self.d_ff, self.dropout)
            for _ in range(self.n_layers)
        ])
        
        # Output layers
        self.output_norm = nn.LayerNorm(self.d_model)
        self.output_projection = nn.Sequential(
            nn.Linear(self.d_model, 256),
            nn.ReLU(),
            nn.Dropout(self.dropout),
            nn.Linear(256, 128),
            nn.ReLU(),
            nn.Dropout(self.dropout),
            nn.Linear(128, 25),
            nn.Sigmoid()
        )
        
        # Cell interaction matrix (learnable)
        self.interaction_matrix = nn.Parameter(torch.randn(25, 25) * 0.01)
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward pass through transformer
        
        Args:
            x: Input tensor (batch_size, 35)
            
        Returns:
            Output probabilities (batch_size, 25)
        """
        batch_size = x.size(0)
        
        # Project to d_model dimension
        x = self.input_projection(x)  # (batch, d_model)
        
        # Reshape for sequence processing
        x = x.view(batch_size, 1, self.d_model)  # (batch, seq_len=1, d_model)
        
        # Add positional encoding
        x = self.pos_encoding(x)
        
        # Transpose for transformer (seq_len, batch, d_model)
        x = x.transpose(0, 1)
        
        # Pass through transformer blocks
        for block in self.transformer_blocks:
            x = block(x)
        
        # Transpose back and normalize
        x = x.transpose(0, 1)  # (batch, seq_len, d_model)
        x = self.output_norm(x)
        
        # Global pooling
        x = x.mean(dim=1)  # (batch, d_model)
        
        # Output projection
        output = self.output_projection(x)  # (batch, 25)
        
        # Apply cell interaction matrix
        interaction_effect = torch.sigmoid(output @ self.interaction_matrix)
        output = 0.8 * output + 0.2 * interaction_effect
        
        return output
    
    def predict(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Make prediction using transformer
        
        Args:
            board_state: 5x5 numpy array
            context: Game context
            
        Returns:
            25 probabilities
        """
        self.eval()
        
        with torch.no_grad():
            # Prepare features with attention to spatial relationships
            features = self._prepare_features_with_attention(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            # Forward pass
            output = self.forward(features_tensor)
            probabilities = output.cpu().numpy()[0]
            
            # Apply spatial attention mask
            spatial_mask = self._compute_spatial_attention(board_state)
            probabilities = probabilities * spatial_mask
            
            # Mask revealed cells
            flat_board = board_state.flatten()
            for i, cell in enumerate(flat_board):
                if cell != 0:
                    probabilities[i] = 0
            
            # Normalize
            if probabilities.sum() > 0:
                probabilities = probabilities / probabilities.sum()
            
            return probabilities
    
    def _prepare_features_with_attention(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """Prepare features with spatial attention encoding"""
        # Basic board features
        board_features = board_state.flatten()
        
        # Enhanced context features
        context_features = np.array([
            context.get('diamonds_found', 0) / 25,
            context.get('moves_made', 0) / 25,
            context.get('remaining_diamonds', 12) / 25,
            context.get('game_phase', 0.0),
            context.get('win_streak', 0) / 10,
            context.get('loss_streak', 0) / 10,
            context.get('total_profit', 0) / 1000,
            context.get('current_bet', 10) / 100,
            context.get('bankroll', 1000) / 10000,
            np.exp(-context.get('moves_made', 0) / 10),  # Decay factor
        ])
        
        # Combine all features
        features = np.concatenate([board_features, context_features])
        
        return features.astype(np.float32)
    
    def _compute_spatial_attention(self, board_state: np.ndarray) -> np.ndarray:
        """Compute spatial attention weights based on board state"""
        attention = np.ones(25)
        
        for i in range(25):
            row, col = i // 5, i % 5
            
            # Increase attention near revealed cells
            for r in range(5):
                for c in range(5):
                    if board_state[r, c] != 0:
                        distance = abs(r - row) + abs(c - col)
                        if distance <= 2:
                            attention[i] *= (1.2 - distance * 0.1)
        
        # Normalize
        attention = attention / attention.max()
        
        return attention
    
    def train(self, X: np.ndarray, y: np.ndarray, validation_data: Optional[Tuple] = None):
        """Train transformer model"""
        self.train()
        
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
            
            # Forward pass
            self.optimizer.zero_grad()
            output = self.forward(batch_x)
            loss = self.criterion(output, batch_y)
            
            # Add L2 regularization on interaction matrix
            reg_loss = 0.001 * torch.norm(self.interaction_matrix, p=2)
            total_loss = loss + reg_loss
            
            # Backward pass
            total_loss.backward()
            torch.nn.utils.clip_grad_norm_(self.parameters(), max_norm=1.0)
            self.optimizer.step()
            
            epoch_loss += loss.item()
        
        # Update learning rate
        self.scheduler.step()
        
        avg_loss = epoch_loss / len(loader)
        
        if validation_data:
            val_loss = self._validate(validation_data[0], validation_data[1])
            self.logger.info(f"Transformer - Train Loss: {avg_loss:.4f}, Val Loss: {val_loss:.4f}")
        else:
            self.logger.info(f"Transformer - Train Loss: {avg_loss:.4f}")
    
    def _validate(self, X_val: np.ndarray, y_val: np.ndarray) -> float:
        """Validate model"""
        self.eval()
        
        with torch.no_grad():
            X_tensor = torch.FloatTensor(X_val).to(self.device)
            y_tensor = torch.FloatTensor(y_val).to(self.device)
            
            output = self.forward(X_tensor)
            loss = self.criterion(output, y_tensor)
            
            return loss.item()
    
    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """Evaluate model performance"""
        self.eval()
        
        with torch.no_grad():
            X_tensor = torch.FloatTensor(X).to(self.device)
            y_tensor = torch.FloatTensor(y).to(self.device)
            
            output = self.forward(X_tensor)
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
            'model_state_dict': self.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'scheduler_state_dict': self.scheduler.state_dict(),
            'config': self.config,
        }, path)
        self.logger.info(f"Transformer model saved to {path}")
    
    def load_model(self, path: str) -> bool:
        """Load model from disk"""
        try:
            checkpoint = torch.load(path, map_location=self.device)
            self.load_state_dict(checkpoint['model_state_dict'])
            self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
            self.scheduler.load_state_dict(checkpoint['scheduler_state_dict'])
            
            self.logger.info(f"Transformer model loaded from {path}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load Transformer model: {e}")
            return False
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get model information"""
        return {
            'name': 'TransformerModel',
            'architecture': 'Multi-Head Self-Attention Transformer',
            'd_model': self.d_model,
            'n_heads': self.n_heads,
            'n_layers': self.n_layers,
            'parameters': self.get_parameter_count(),
            'device': str(self.device),
        }
    
    def get_architecture(self) -> Dict[str, Any]:
        """Get network architecture details"""
        return {
            'type': 'Transformer',
            'd_model': self.d_model,
            'n_heads': self.n_heads,
            'n_layers': self.n_layers,
            'd_ff': self.d_ff,
            'dropout': self.dropout,
            'positional_encoding': 'Sinusoidal',
            'optimizer': 'AdamW with Cosine Annealing',
        }
    
    def get_parameter_count(self) -> int:
        """Get total parameter count"""
        return sum(p.numel() for p in self.parameters())
    
    def predict_with_attention_weights(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Make prediction and return attention weights for interpretability
        
        Args:
            board_state: 5x5 board
            context: Game context
            
        Returns:
            Tuple of (probabilities, attention_info)
        """
        self.eval()
        
        with torch.no_grad():
            features = self._prepare_features_with_attention(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            # Forward pass with attention tracking
            batch_size = features_tensor.size(0)
            x = self.input_projection(features_tensor)
            x = x.view(batch_size, 1, self.d_model)
            x = self.pos_encoding(x)
            x = x.transpose(0, 1)
            
            # Collect attention weights from each layer
            attention_weights = []
            for block in self.transformer_blocks:
                attn_out, attn_weights = block.attention(x, x, x, need_weights=True)
                attention_weights.append(attn_weights.cpu().numpy())
                x = block.norm1(x + block.dropout(attn_out))
                ff_out = block.feed_forward(x.transpose(0, 1))
                x = x.transpose(0, 1)
                x = block.norm2(x + block.dropout(ff_out))
                x = x.transpose(0, 1)
            
            x = x.transpose(0, 1)
            x = self.output_norm(x)
            x = x.mean(dim=1)
            output = self.output_projection(x)
            
            probabilities = output.cpu().numpy()[0]
            
            # Apply spatial attention
            spatial_mask = self._compute_spatial_attention(board_state)
            probabilities = probabilities * spatial_mask
            
            # Mask revealed cells
            flat_board = board_state.flatten()
            for i, cell in enumerate(flat_board):
                if cell != 0:
                    probabilities[i] = 0
            
            # Normalize
            if probabilities.sum() > 0:
                probabilities = probabilities / probabilities.sum()
            
            attention_info = {
                'layer_attentions': attention_weights,
                'spatial_mask': spatial_mask,
                'num_layers': len(attention_weights)
            }
            
            return probabilities, attention_info
    
    def analyze_attention_patterns(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Analyze attention patterns for debugging/interpretation
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Analysis dictionary
        """
        probabilities, attention_info = self.predict_with_attention_weights(board_state, context)
        
        analysis = {
            'top_predictions': np.argsort(probabilities)[::-1][:5].tolist(),
            'attention_entropy': [],
            'attention_focus': [],
        }
        
        for layer_idx, attn_weights in enumerate(attention_info['layer_attentions']):
            # Calculate entropy of attention distribution
            attn_flat = attn_weights.flatten()
            attn_flat = attn_flat / (attn_flat.sum() + 1e-10)
            entropy = -np.sum(attn_flat * np.log(attn_flat + 1e-10))
            analysis['attention_entropy'].append(float(entropy))
            
            # Find most attended positions
            max_attn_idx = np.argmax(attn_weights)
            analysis['attention_focus'].append(int(max_attn_idx))
        
        return analysis
    
    def get_embedding_visualization(self, board_state: np.ndarray, context: Dict[str, Any]) -> np.ndarray:
        """
        Get embedding vectors for visualization
        
        Args:
            board_state: Board state
            context: Context
            
        Returns:
            Embedding vectors
        """
        self.eval()
        
        with torch.no_grad():
            features = self._prepare_features_with_attention(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            # Get embeddings before output projection
            x = self.input_projection(features_tensor)
            x = x.view(1, 1, self.d_model)
            x = self.pos_encoding(x)
            x = x.transpose(0, 1)
            
            for block in self.transformer_blocks:
                x = block(x)
            
            x = x.transpose(0, 1)
            embeddings = self.output_norm(x).cpu().numpy()[0, 0]
            
            return embeddings
    
    def incremental_training(
        self,
        X_new: np.ndarray,
        y_new: np.ndarray,
        n_epochs: int = 10,
        lr_factor: float = 0.1
    ):
        """
        Incremental training on new data (fine-tuning)
        
        Args:
            X_new: New training data
            y_new: New labels
            n_epochs: Number of epochs
            lr_factor: Learning rate reduction factor
        """
        self.train()
        
        # Reduce learning rate for fine-tuning
        for param_group in self.optimizer.param_groups:
            param_group['lr'] *= lr_factor
        
        # Create data loader
        dataset = TensorDataset(
            torch.FloatTensor(X_new),
            torch.FloatTensor(y_new)
        )
        loader = DataLoader(dataset, batch_size=min(16, len(X_new)), shuffle=True)
        
        self.logger.info(f"Starting incremental training for {n_epochs} epochs")
        
        for epoch in range(n_epochs):
            epoch_loss = 0
            for batch_x, batch_y in loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                self.optimizer.zero_grad()
                output = self.forward(batch_x)
                loss = self.criterion(output, batch_y)
                loss.backward()
                
                torch.nn.utils.clip_grad_norm_(self.parameters(), max_norm=1.0)
                self.optimizer.step()
                
                epoch_loss += loss.item()
            
            if epoch % 5 == 0:
                avg_loss = epoch_loss / len(loader)
                self.logger.info(f"Incremental training epoch {epoch}/{n_epochs}, Loss: {avg_loss:.4f}")
    
    def freeze_encoder(self):
        """Freeze encoder layers for transfer learning"""
        for block in self.transformer_blocks[:-1]:  # Keep last layer trainable
            for param in block.parameters():
                param.requires_grad = False
        
        self.logger.info("Froze encoder layers (except last)")
    
    def unfreeze_all(self):
        """Unfreeze all layers"""
        for param in self.parameters():
            param.requires_grad = True
        
        self.logger.info("Unfroze all layers")
    
    def get_layer_activations(
        self,
        board_state: np.ndarray,
        context: Dict[str, Any],
        layer_idx: int = -1
    ) -> np.ndarray:
        """
        Get activations from specific layer
        
        Args:
            board_state: Board state
            context: Context
            layer_idx: Layer index (-1 for last layer)
            
        Returns:
            Layer activations
        """
        self.eval()
        
        with torch.no_grad():
            features = self._prepare_features_with_attention(board_state, context)
            features_tensor = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            
            x = self.input_projection(features_tensor)
            x = x.view(1, 1, self.d_model)
            x = self.pos_encoding(x)
            x = x.transpose(0, 1)
            
            # Forward through blocks
            target_layer = layer_idx if layer_idx >= 0 else len(self.transformer_blocks) + layer_idx
            for idx, block in enumerate(self.transformer_blocks):
                x = block(x)
                if idx == target_layer:
                    return x.transpose(0, 1).cpu().numpy()[0, 0]
            
            return x.transpose(0, 1).cpu().numpy()[0, 0]
    
    def compute_gradient_norm(self) -> float:
        """
        Compute total gradient norm
        
        Returns:
            Gradient norm
        """
        total_norm = 0.0
        for p in self.parameters():
            if p.grad is not None:
                param_norm = p.grad.data.norm(2)
                total_norm += param_norm.item() ** 2
        total_norm = total_norm ** 0.5
        
        return total_norm
    
    def reset_parameters(self):
        """Reset all model parameters"""
        def init_weights(m):
            if isinstance(m, nn.Linear):
                torch.nn.init.xavier_uniform_(m.weight)
                if m.bias is not None:
                    torch.nn.init.zeros_(m.bias)
            elif isinstance(m, nn.LayerNorm):
                torch.nn.init.ones_(m.weight)
                torch.nn.init.zeros_(m.bias)
        
        self.apply(init_weights)
        self.logger.info("Reset all model parameters")
    
    def export_onnx(self, filepath: str, input_shape: Tuple[int, ...] = (1, 35)):
        """
        Export model to ONNX format
        
        Args:
            filepath: Output file path
            input_shape: Input tensor shape
        """
        try:
            dummy_input = torch.randn(input_shape).to(self.device)
            torch.onnx.export(
                self,
                dummy_input,
                filepath,
                export_params=True,
                opset_version=11,
                input_names=['input'],
                output_names=['output'],
                dynamic_axes={'input': {0: 'batch_size'}, 'output': {0: 'batch_size'}}
            )
            self.logger.info(f"Model exported to ONNX: {filepath}")
        except Exception as e:
            self.logger.error(f"ONNX export failed: {e}")
    
    def get_training_statistics(self) -> Dict[str, Any]:
        """
        Get comprehensive training statistics
        
        Returns:
            Statistics dictionary
        """
        stats = {
            'parameter_count': self.get_parameter_count(),
            'trainable_params': sum(p.numel() for p in self.parameters() if p.requires_grad),
            'model_size_mb': self.get_parameter_count() * 4 / (1024 * 1024),  # Assuming float32
            'architecture': self.get_architecture(),
            'device': str(self.device),
            'optimizer': type(self.optimizer).__name__,
            'scheduler': type(self.scheduler).__name__,
        }
        
        return stats
    
    def benchmark_inference(self, n_iterations: int = 100) -> Dict[str, float]:
        """
        Benchmark inference performance
        
        Args:
            n_iterations: Number of iterations
            
        Returns:
            Performance metrics
        """
        self.eval()
        
        dummy_input = torch.randn(1, 35).to(self.device)
        
        # Warmup
        with torch.no_grad():
            for _ in range(10):
                _ = self.forward(dummy_input)
        
        # Benchmark
        times = []
        with torch.no_grad():
            for _ in range(n_iterations):
                start = time.time()
                _ = self.forward(dummy_input)
                times.append((time.time() - start) * 1000)  # Convert to ms
        
        return {
            'mean_latency_ms': float(np.mean(times)),
            'std_latency_ms': float(np.std(times)),
            'min_latency_ms': float(np.min(times)),
            'max_latency_ms': float(np.max(times)),
            'throughput_per_sec': 1000.0 / np.mean(times),
        }
    
    def __repr__(self) -> str:
        """String representation"""
        return (
            f"TransformerModel("
            f"d_model={self.d_model}, "
            f"n_heads={self.n_heads}, "
            f"n_layers={self.n_layers}, "
            f"params={self.get_parameter_count():,})"
        )
