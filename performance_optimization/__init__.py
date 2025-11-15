"""
Performance Optimization Package
High-performance optimization utilities for parallel processing, GPU acceleration, and memory management
"""

from .parallel_processor import (
    ParallelProcessor,
    ExecutionMode,
    TaskPriority,
    TaskStatus,
    TaskResult,
    Task,
    parallel_map,
    parallel_filter,
    parallel_reduce
)

from .gpu_optimizer import (
    GPUOptimizer,
    GPUInfo,
    GPUBackend,
    GPUMemoryStrategy
)

from .memory_manager import (
    MemoryManager,
    MemoryStrategy,
    MemoryPriority,
    MemorySnapshot,
    MemoryAlert,
    MemoryPool,
    get_process_memory,
    get_system_memory,
    check_low_memory
)

__all__ = [
    # Parallel Processing
    'ParallelProcessor',
    'ExecutionMode',
    'TaskPriority',
    'TaskStatus',
    'TaskResult',
    'Task',
    'parallel_map',
    'parallel_filter',
    'parallel_reduce',

    # GPU Optimization
    'GPUOptimizer',
    'GPUInfo',
    'GPUBackend',
    'GPUMemoryStrategy',

    # Memory Management
    'MemoryManager',
    'MemoryStrategy',
    'MemoryPriority',
    'MemorySnapshot',
    'MemoryAlert',
    'MemoryPool',
    'get_process_memory',
    'get_system_memory',
    'check_low_memory',
]

__version__ = '1.0.0'
