"""
GPU Optimizer - GPU acceleration and memory management
Optimizes GPU usage for machine learning and compute-intensive tasks
"""

import logging
import os
import platform
import subprocess
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
import psutil


class GPUBackend(Enum):
    """GPU backend types"""
    CUDA = "cuda"
    OPENCL = "opencl"
    METAL = "metal"
    CPU_FALLBACK = "cpu"


class GPUMemoryStrategy(Enum):
    """GPU memory allocation strategies"""
    PREALLOCATE = "preallocate"
    DYNAMIC_GROWTH = "dynamic_growth"
    CONSERVATIVE = "conservative"
    AGGRESSIVE = "aggressive"


@dataclass
class GPUInfo:
    """GPU device information"""
    device_id: int
    name: str
    total_memory: int  # in MB
    available_memory: int  # in MB
    compute_capability: Optional[str] = None
    driver_version: Optional[str] = None
    cuda_version: Optional[str] = None
    utilization: float = 0.0
    temperature: Optional[int] = None
    power_usage: Optional[float] = None
    is_available: bool = True

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'device_id': self.device_id,
            'name': self.name,
            'total_memory_mb': self.total_memory,
            'available_memory_mb': self.available_memory,
            'memory_usage_percent': round((1 - self.available_memory / self.total_memory) * 100, 2) if self.total_memory > 0 else 0,
            'compute_capability': self.compute_capability,
            'driver_version': self.driver_version,
            'cuda_version': self.cuda_version,
            'utilization': self.utilization,
            'temperature': self.temperature,
            'power_usage': self.power_usage,
            'is_available': self.is_available
        }


class GPUOptimizer:
    """
    GPU optimization and management system

    Features:
    - Automatic GPU detection and selection
    - Memory pool management
    - Dynamic memory growth control
    - Multi-GPU support
    - Framework-agnostic optimization (TensorFlow, PyTorch)
    - GPU utilization monitoring
    - Automatic fallback to CPU
    """

    def __init__(
        self,
        memory_fraction: float = 0.8,
        allow_growth: bool = True,
        preferred_device: Optional[int] = None,
        auto_select: bool = True
    ):
        """
        Initialize GPU Optimizer

        Args:
            memory_fraction: Fraction of GPU memory to allocate (0.0-1.0)
            allow_growth: Allow dynamic memory growth
            preferred_device: Preferred GPU device ID
            auto_select: Automatically select best available GPU
        """
        self.logger = logging.getLogger(__name__)
        self.memory_fraction = max(0.1, min(1.0, memory_fraction))
        self.allow_growth = allow_growth
        self.preferred_device = preferred_device
        self.auto_select = auto_select

        # State
        self.available_gpus: List[GPUInfo] = []
        self.selected_device: Optional[int] = None
        self.backend: GPUBackend = GPUBackend.CPU_FALLBACK
        self.is_initialized = False

        # Framework detection
        self.tensorflow_available = False
        self.pytorch_available = False
        self.jax_available = False

        # Initialize
        self._detect_frameworks()
        self._detect_gpus()
        self._select_device()
        self._configure_gpu()

        self.logger.info(f"GPUOptimizer initialized: backend={self.backend.value}, device={self.selected_device}")

    def _detect_frameworks(self):
        """Detect available ML frameworks"""
        try:
            import tensorflow as tf
            self.tensorflow_available = True
            self.logger.info(f"TensorFlow detected: {tf.__version__}")
        except ImportError:
            pass

        try:
            import torch
            self.pytorch_available = True
            self.logger.info(f"PyTorch detected: {torch.__version__}")
        except ImportError:
            pass

        try:
            import jax
            self.jax_available = True
            self.logger.info(f"JAX detected: {jax.__version__}")
        except ImportError:
            pass

    def _detect_gpus(self):
        """Detect available GPU devices"""
        self.available_gpus = []

        # Try NVIDIA GPUs (CUDA)
        if self._detect_cuda_gpus():
            self.backend = GPUBackend.CUDA
            return

        # Try AMD GPUs (OpenCL/ROCm)
        if self._detect_opencl_gpus():
            self.backend = GPUBackend.OPENCL
            return

        # Try Apple Metal (macOS)
        if platform.system() == "Darwin" and self._detect_metal():
            self.backend = GPUBackend.METAL
            return

        # Fallback to CPU
        self.backend = GPUBackend.CPU_FALLBACK
        self.logger.warning("No GPU detected, falling back to CPU")

    def _detect_cuda_gpus(self) -> bool:
        """Detect NVIDIA CUDA GPUs"""
        try:
            # Try nvidia-smi
            result = subprocess.run(
                ['nvidia-smi', '--query-gpu=index,name,memory.total,memory.free,driver_version,compute_cap',
                 '--format=csv,noheader,nounits'],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode == 0:
                for line in result.stdout.strip().split('\n'):
                    if line:
                        parts = [p.strip() for p in line.split(',')]
                        if len(parts) >= 6:
                            gpu_info = GPUInfo(
                                device_id=int(parts[0]),
                                name=parts[1],
                                total_memory=int(float(parts[2])),
                                available_memory=int(float(parts[3])),
                                driver_version=parts[4],
                                compute_capability=parts[5]
                            )
                            self.available_gpus.append(gpu_info)

                if self.available_gpus:
                    self.logger.info(f"Detected {len(self.available_gpus)} CUDA GPU(s)")
                    return True

        except (FileNotFoundError, subprocess.TimeoutExpired, Exception) as e:
            self.logger.debug(f"nvidia-smi not available: {e}")

        # Try PyTorch CUDA detection
        if self.pytorch_available:
            try:
                import torch
                if torch.cuda.is_available():
                    for i in range(torch.cuda.device_count()):
                        props = torch.cuda.get_device_properties(i)
                        mem_free, mem_total = torch.cuda.mem_get_info(i)

                        gpu_info = GPUInfo(
                            device_id=i,
                            name=props.name,
                            total_memory=mem_total // (1024 * 1024),
                            available_memory=mem_free // (1024 * 1024),
                            compute_capability=f"{props.major}.{props.minor}"
                        )
                        self.available_gpus.append(gpu_info)

                    if self.available_gpus:
                        self.logger.info(f"Detected {len(self.available_gpus)} GPU(s) via PyTorch")
                        return True
            except Exception as e:
                self.logger.debug(f"PyTorch GPU detection failed: {e}")

        # Try TensorFlow GPU detection
        if self.tensorflow_available:
            try:
                import tensorflow as tf
                gpus = tf.config.list_physical_devices('GPU')
                if gpus:
                    for i, gpu in enumerate(gpus):
                        gpu_info = GPUInfo(
                            device_id=i,
                            name=gpu.name,
                            total_memory=0,  # TF doesn't easily expose this
                            available_memory=0
                        )
                        self.available_gpus.append(gpu_info)

                    if self.available_gpus:
                        self.logger.info(f"Detected {len(self.available_gpus)} GPU(s) via TensorFlow")
                        return True
            except Exception as e:
                self.logger.debug(f"TensorFlow GPU detection failed: {e}")

        return False

    def _detect_opencl_gpus(self) -> bool:
        """Detect OpenCL GPUs"""
        try:
            import pyopencl as cl
            platforms = cl.get_platforms()
            gpu_count = 0

            for platform in platforms:
                devices = platform.get_devices(device_type=cl.device_type.GPU)
                for i, device in enumerate(devices):
                    gpu_info = GPUInfo(
                        device_id=gpu_count,
                        name=device.name,
                        total_memory=device.global_mem_size // (1024 * 1024),
                        available_memory=device.global_mem_size // (1024 * 1024)
                    )
                    self.available_gpus.append(gpu_info)
                    gpu_count += 1

            if self.available_gpus:
                self.logger.info(f"Detected {len(self.available_gpus)} OpenCL GPU(s)")
                return True

        except ImportError:
            self.logger.debug("PyOpenCL not available")
        except Exception as e:
            self.logger.debug(f"OpenCL detection failed: {e}")

        return False

    def _detect_metal(self) -> bool:
        """Detect Apple Metal GPUs"""
        if platform.system() != "Darwin":
            return False

        try:
            # Metal is available on macOS
            # TensorFlow-Metal or PyTorch-MPS can use it
            if self.tensorflow_available:
                # Check for Metal plugin
                import tensorflow as tf
                if hasattr(tf.config, 'list_physical_devices'):
                    devices = tf.config.list_physical_devices()
                    metal_devices = [d for d in devices if 'GPU' in d.device_type or 'Metal' in str(d)]
                    if metal_devices:
                        self.logger.info("Metal GPU support detected via TensorFlow")
                        return True

            if self.pytorch_available:
                import torch
                if hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
                    self.logger.info("Metal Performance Shaders (MPS) detected via PyTorch")
                    return True

        except Exception as e:
            self.logger.debug(f"Metal detection failed: {e}")

        return False

    def _select_device(self):
        """Select best GPU device"""
        if not self.available_gpus:
            self.selected_device = None
            return

        # Use preferred device if specified
        if self.preferred_device is not None:
            if 0 <= self.preferred_device < len(self.available_gpus):
                self.selected_device = self.preferred_device
                self.logger.info(f"Using preferred GPU device {self.preferred_device}")
                return
            else:
                self.logger.warning(f"Preferred device {self.preferred_device} not available")

        # Auto-select best GPU
        if self.auto_select and self.available_gpus:
            # Select GPU with most available memory
            best_gpu = max(self.available_gpus, key=lambda g: g.available_memory)
            self.selected_device = best_gpu.device_id
            self.logger.info(f"Auto-selected GPU {self.selected_device}: {best_gpu.name}")
        else:
            # Default to first GPU
            self.selected_device = 0

    def _configure_gpu(self):
        """Configure GPU settings for frameworks"""
        if not self.available_gpus or self.selected_device is None:
            return

        # Configure TensorFlow
        if self.tensorflow_available:
            self._configure_tensorflow()

        # Configure PyTorch
        if self.pytorch_available:
            self._configure_pytorch()

        # Configure JAX
        if self.jax_available:
            self._configure_jax()

        self.is_initialized = True

    def _configure_tensorflow(self):
        """Configure TensorFlow GPU settings"""
        try:
            import tensorflow as tf

            gpus = tf.config.list_physical_devices('GPU')
            if gpus:
                try:
                    # Select specific GPU
                    if self.selected_device < len(gpus):
                        tf.config.set_visible_devices(gpus[self.selected_device], 'GPU')

                    # Configure memory growth
                    for gpu in gpus:
                        if self.allow_growth:
                            tf.config.experimental.set_memory_growth(gpu, True)
                        else:
                            # Set memory limit
                            tf.config.set_logical_device_configuration(
                                gpu,
                                [tf.config.LogicalDeviceConfiguration(
                                    memory_limit=int(self.available_gpus[0].total_memory * self.memory_fraction)
                                )]
                            )

                    self.logger.info("TensorFlow GPU configured successfully")

                except RuntimeError as e:
                    self.logger.error(f"TensorFlow GPU configuration failed: {e}")

        except Exception as e:
            self.logger.error(f"TensorFlow configuration error: {e}")

    def _configure_pytorch(self):
        """Configure PyTorch GPU settings"""
        try:
            import torch

            if torch.cuda.is_available():
                # Set default device
                if self.selected_device is not None:
                    torch.cuda.set_device(self.selected_device)

                # Configure memory allocation
                if not self.allow_growth:
                    # Set memory fraction
                    os.environ['PYTORCH_CUDA_ALLOC_CONF'] = f'max_split_size_mb:{int(self.memory_fraction * 1024)}'

                self.logger.info(f"PyTorch GPU configured: device {self.selected_device}")

        except Exception as e:
            self.logger.error(f"PyTorch configuration error: {e}")

    def _configure_jax(self):
        """Configure JAX GPU settings"""
        try:
            import jax

            # JAX GPU configuration via environment variables
            if self.selected_device is not None:
                os.environ['CUDA_VISIBLE_DEVICES'] = str(self.selected_device)

            if self.allow_growth:
                os.environ['XLA_PYTHON_CLIENT_PREALLOCATE'] = 'false'
            else:
                os.environ['XLA_PYTHON_CLIENT_MEM_FRACTION'] = str(self.memory_fraction)

            self.logger.info("JAX GPU configured")

        except Exception as e:
            self.logger.error(f"JAX configuration error: {e}")

    def get_gpu_info(self, device_id: Optional[int] = None) -> Optional[GPUInfo]:
        """
        Get information about a specific GPU

        Args:
            device_id: GPU device ID (None = selected device)

        Returns:
            GPUInfo object or None
        """
        if device_id is None:
            device_id = self.selected_device

        if device_id is not None and 0 <= device_id < len(self.available_gpus):
            return self.available_gpus[device_id]

        return None

    def get_all_gpus(self) -> List[GPUInfo]:
        """Get information about all available GPUs"""
        return self.available_gpus.copy()

    def get_utilization(self, device_id: Optional[int] = None) -> Optional[float]:
        """
        Get GPU utilization percentage

        Args:
            device_id: GPU device ID (None = selected device)

        Returns:
            Utilization percentage (0-100) or None
        """
        if device_id is None:
            device_id = self.selected_device

        if device_id is None:
            return None

        try:
            # Try nvidia-smi for CUDA GPUs
            if self.backend == GPUBackend.CUDA:
                result = subprocess.run(
                    ['nvidia-smi', f'--id={device_id}', '--query-gpu=utilization.gpu',
                     '--format=csv,noheader,nounits'],
                    capture_output=True,
                    text=True,
                    timeout=2
                )

                if result.returncode == 0:
                    return float(result.stdout.strip())

        except Exception as e:
            self.logger.debug(f"Failed to get GPU utilization: {e}")

        return None

    def get_memory_usage(self, device_id: Optional[int] = None) -> Optional[Dict[str, int]]:
        """
        Get GPU memory usage

        Args:
            device_id: GPU device ID (None = selected device)

        Returns:
            Dict with 'used', 'free', 'total' in MB
        """
        if device_id is None:
            device_id = self.selected_device

        if device_id is None:
            return None

        try:
            # PyTorch
            if self.pytorch_available and self.backend == GPUBackend.CUDA:
                import torch
                if device_id < torch.cuda.device_count():
                    free, total = torch.cuda.mem_get_info(device_id)
                    used = total - free
                    return {
                        'used': used // (1024 * 1024),
                        'free': free // (1024 * 1024),
                        'total': total // (1024 * 1024)
                    }

            # nvidia-smi
            if self.backend == GPUBackend.CUDA:
                result = subprocess.run(
                    ['nvidia-smi', f'--id={device_id}', '--query-gpu=memory.used,memory.free,memory.total',
                     '--format=csv,noheader,nounits'],
                    capture_output=True,
                    text=True,
                    timeout=2
                )

                if result.returncode == 0:
                    parts = result.stdout.strip().split(',')
                    if len(parts) == 3:
                        return {
                            'used': int(float(parts[0])),
                            'free': int(float(parts[1])),
                            'total': int(float(parts[2]))
                        }

        except Exception as e:
            self.logger.debug(f"Failed to get memory usage: {e}")

        return None

    def clear_memory(self, device_id: Optional[int] = None):
        """
        Clear GPU memory cache

        Args:
            device_id: GPU device ID (None = selected device)
        """
        if device_id is None:
            device_id = self.selected_device

        try:
            # PyTorch
            if self.pytorch_available:
                import torch
                if device_id is not None and device_id < torch.cuda.device_count():
                    with torch.cuda.device(device_id):
                        torch.cuda.empty_cache()
                        torch.cuda.synchronize()
                    self.logger.info(f"Cleared PyTorch GPU {device_id} memory cache")

            # TensorFlow
            if self.tensorflow_available:
                import tensorflow as tf
                from tensorflow.python.framework import ops
                ops.reset_default_graph()
                import gc
                gc.collect()
                self.logger.info("Cleared TensorFlow memory")

        except Exception as e:
            self.logger.error(f"Failed to clear GPU memory: {e}")

    def set_memory_fraction(self, fraction: float):
        """
        Set GPU memory fraction

        Args:
            fraction: Memory fraction (0.0-1.0)
        """
        self.memory_fraction = max(0.1, min(1.0, fraction))
        self.logger.info(f"GPU memory fraction set to {self.memory_fraction:.2f}")

        # Reconfigure if needed
        if self.is_initialized:
            self._configure_gpu()

    def enable_mixed_precision(self):
        """Enable mixed precision (FP16) training"""
        try:
            # TensorFlow
            if self.tensorflow_available:
                import tensorflow as tf
                policy = tf.keras.mixed_precision.Policy('mixed_float16')
                tf.keras.mixed_precision.set_global_policy(policy)
                self.logger.info("TensorFlow mixed precision enabled")

            # PyTorch
            if self.pytorch_available:
                # PyTorch AMP is enabled per-model, just log
                self.logger.info("PyTorch: Use torch.cuda.amp for mixed precision")

        except Exception as e:
            self.logger.error(f"Failed to enable mixed precision: {e}")

    def get_status(self) -> Dict[str, Any]:
        """Get GPU optimizer status"""
        return {
            'backend': self.backend.value,
            'selected_device': self.selected_device,
            'available_gpus': len(self.available_gpus),
            'memory_fraction': self.memory_fraction,
            'allow_growth': self.allow_growth,
            'is_initialized': self.is_initialized,
            'frameworks': {
                'tensorflow': self.tensorflow_available,
                'pytorch': self.pytorch_available,
                'jax': self.jax_available
            },
            'gpus': [gpu.to_dict() for gpu in self.available_gpus]
        }

    def __repr__(self) -> str:
        return f"GPUOptimizer(backend={self.backend.value}, device={self.selected_device}, gpus={len(self.available_gpus)})"
