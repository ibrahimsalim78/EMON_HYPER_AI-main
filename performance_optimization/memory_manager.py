"""
Memory Manager - System memory optimization and monitoring
Manages memory usage, garbage collection, and prevents memory leaks
"""

import logging
import gc
import os
import sys
import time
import threading
import tracemalloc
import psutil
from typing import Dict, Any, List, Optional, Callable, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import deque
import weakref


class MemoryStrategy(Enum):
    """Memory management strategies"""
    CONSERVATIVE = "conservative"  # Aggressive cleanup
    BALANCED = "balanced"  # Moderate cleanup
    AGGRESSIVE = "aggressive"  # Minimal cleanup, max performance


class MemoryPriority(Enum):
    """Memory allocation priority"""
    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


@dataclass
class MemorySnapshot:
    """Memory usage snapshot"""
    timestamp: float
    total_memory: int  # Total system memory in MB
    available_memory: int  # Available memory in MB
    used_memory: int  # Used memory in MB
    used_percent: float  # Memory usage percentage
    process_memory: int  # Current process memory in MB
    process_percent: float  # Process memory percentage
    gc_stats: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'timestamp': self.timestamp,
            'total_memory_mb': self.total_memory,
            'available_memory_mb': self.available_memory,
            'used_memory_mb': self.used_memory,
            'used_percent': round(self.used_percent, 2),
            'process_memory_mb': self.process_memory,
            'process_percent': round(self.process_percent, 2),
            'gc_stats': self.gc_stats
        }


@dataclass
class MemoryAlert:
    """Memory alert information"""
    alert_type: str
    severity: str
    message: str
    timestamp: float
    memory_percent: float
    threshold: float


class MemoryPool:
    """Simple memory pool for object reuse"""

    def __init__(self, factory: Callable, max_size: int = 100):
        """
        Initialize memory pool

        Args:
            factory: Object factory function
            max_size: Maximum pool size
        """
        self.factory = factory
        self.max_size = max_size
        self.pool: deque = deque()
        self._lock = threading.RLock()
        self.created_count = 0
        self.reused_count = 0

    def acquire(self):
        """Acquire object from pool"""
        with self._lock:
            if self.pool:
                self.reused_count += 1
                return self.pool.pop()
            else:
                self.created_count += 1
                return self.factory()

    def release(self, obj):
        """Release object back to pool"""
        with self._lock:
            if len(self.pool) < self.max_size:
                self.pool.append(obj)

    def clear(self):
        """Clear the pool"""
        with self._lock:
            self.pool.clear()

    def get_stats(self) -> Dict[str, Any]:
        """Get pool statistics"""
        with self._lock:
            return {
                'size': len(self.pool),
                'max_size': self.max_size,
                'created': self.created_count,
                'reused': self.reused_count,
                'reuse_rate': self.reused_count / max(1, self.created_count + self.reused_count)
            }


class MemoryMonitor:
    """Background memory monitoring thread"""

    def __init__(self, interval: float = 1.0, callback: Optional[Callable] = None):
        """
        Initialize memory monitor

        Args:
            interval: Monitoring interval in seconds
            callback: Callback function for snapshots
        """
        self.logger = logging.getLogger(__name__)
        self.interval = interval
        self.callback = callback
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.snapshots: deque = deque(maxlen=1000)
        self._lock = threading.RLock()

    def start(self):
        """Start monitoring"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._monitor_loop, daemon=True)
            self.thread.start()
            self.logger.info("Memory monitoring started")

    def stop(self):
        """Stop monitoring"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        self.logger.info("Memory monitoring stopped")

    def _monitor_loop(self):
        """Monitoring loop"""
        while self.running:
            try:
                snapshot = self._take_snapshot()

                with self._lock:
                    self.snapshots.append(snapshot)

                if self.callback:
                    try:
                        self.callback(snapshot)
                    except Exception:
                        pass

                time.sleep(self.interval)

            except Exception:
                self.logger.exception("Error in memory monitor")

    def _take_snapshot(self) -> MemorySnapshot:
        """Take memory snapshot"""
        vm = psutil.virtual_memory()
        process = psutil.Process()
        process_mem = process.memory_info()

        # GC stats
        gc_stats = {
            'collections_gen0': gc.get_count()[0],
            'collections_gen1': gc.get_count()[1],
            'collections_gen2': gc.get_count()[2],
            'garbage_objects': len(gc.garbage)
        }

        return MemorySnapshot(
            timestamp=time.time(),
            total_memory=vm.total // (1024 * 1024),
            available_memory=vm.available // (1024 * 1024),
            used_memory=vm.used // (1024 * 1024),
            used_percent=vm.percent,
            process_memory=process_mem.rss // (1024 * 1024),
            process_percent=process.memory_percent(),
            gc_stats=gc_stats
        )

    def get_snapshots(self, limit: int = 100) -> List[MemorySnapshot]:
        """Get recent snapshots"""
        with self._lock:
            return list(self.snapshots)[-limit:]


class MemoryManager:
    """
    Comprehensive memory management system

    Features:
    - Real-time memory monitoring
    - Automatic garbage collection optimization
    - Memory leak detection
    - Memory pool management
    - Low memory handling
    - Memory usage alerts
    - Cache management
    """

    def __init__(
        self,
        strategy: MemoryStrategy = MemoryStrategy.BALANCED,
        low_memory_threshold: float = 80.0,
        critical_memory_threshold: float = 90.0,
        gc_interval: int = 300,
        enable_monitoring: bool = True
    ):
        """
        Initialize Memory Manager

        Args:
            strategy: Memory management strategy
            low_memory_threshold: Low memory warning threshold (%)
            critical_memory_threshold: Critical memory threshold (%)
            gc_interval: Garbage collection interval in seconds
            enable_monitoring: Enable background monitoring
        """
        self.logger = logging.getLogger(__name__)
        self.strategy = strategy
        self.low_memory_threshold = low_memory_threshold
        self.critical_memory_threshold = critical_memory_threshold
        self.gc_interval = gc_interval

        # Memory pools
        self.pools: Dict[str, MemoryPool] = {}
        self._pools_lock = threading.RLock()

        # Monitoring
        self.monitor: Optional[MemoryMonitor] = None
        if enable_monitoring:
            self.monitor = MemoryMonitor(interval=1.0, callback=self._on_memory_snapshot)
            self.monitor.start()

        # Alerts
        self.alerts: deque = deque(maxlen=100)
        self.alert_callbacks: List[Callable] = []
        self._alerts_lock = threading.RLock()

        # GC configuration
        self._configure_gc()

        # Leak detection
        self.leak_detection_enabled = False
        self.tracked_objects: weakref.WeakValueDictionary = weakref.WeakValueDictionary()

        # Stats
        self.stats = {
            'gc_runs': 0,
            'memory_cleared_mb': 0,
            'alerts_raised': 0,
            'peak_memory_mb': 0
        }

        # Background GC thread
        self.gc_thread: Optional[threading.Thread] = None
        self.gc_running = False

        if self.gc_interval > 0:
            self._start_gc_thread()

        self.logger.info(f"MemoryManager initialized: strategy={strategy.value}")

    def _configure_gc(self):
        """Configure garbage collector"""
        gc.enable()

        # Set GC thresholds based on strategy
        if self.strategy == MemoryStrategy.CONSERVATIVE:
            # Aggressive collection
            gc.set_threshold(500, 5, 5)
        elif self.strategy == MemoryStrategy.BALANCED:
            # Default thresholds
            gc.set_threshold(700, 10, 10)
        else:  # AGGRESSIVE
            # Minimal collection
            gc.set_threshold(1000, 15, 15)

        self.logger.info(f"GC configured: thresholds={gc.get_threshold()}")

    def _start_gc_thread(self):
        """Start background GC thread"""
        self.gc_running = True
        self.gc_thread = threading.Thread(target=self._gc_loop, daemon=True)
        self.gc_thread.start()
        self.logger.info("Background GC thread started")

    def _gc_loop(self):
        """Background garbage collection loop"""
        while self.gc_running:
            try:
                time.sleep(self.gc_interval)
                self.run_gc()
            except Exception:
                self.logger.exception("Error in GC loop")

    def _on_memory_snapshot(self, snapshot: MemorySnapshot):
        """Handle memory snapshot"""
        # Update peak memory
        if snapshot.process_memory > self.stats['peak_memory_mb']:
            self.stats['peak_memory_mb'] = snapshot.process_memory

        # Check thresholds
        if snapshot.used_percent >= self.critical_memory_threshold:
            self._raise_alert(
                'critical_memory',
                'critical',
                f"Critical memory usage: {snapshot.used_percent:.1f}%",
                snapshot.used_percent,
                self.critical_memory_threshold
            )
            # Trigger aggressive cleanup
            self.cleanup(aggressive=True)

        elif snapshot.used_percent >= self.low_memory_threshold:
            self._raise_alert(
                'low_memory',
                'warning',
                f"Low memory warning: {snapshot.used_percent:.1f}%",
                snapshot.used_percent,
                self.low_memory_threshold
            )
            # Trigger normal cleanup
            self.cleanup(aggressive=False)

    def _raise_alert(self, alert_type: str, severity: str, message: str, memory_percent: float, threshold: float):
        """Raise memory alert"""
        alert = MemoryAlert(
            alert_type=alert_type,
            severity=severity,
            message=message,
            timestamp=time.time(),
            memory_percent=memory_percent,
            threshold=threshold
        )

        with self._alerts_lock:
            self.alerts.append(alert)
            self.stats['alerts_raised'] += 1

            # Call alert callbacks
            for callback in self.alert_callbacks:
                try:
                    callback(alert)
                except Exception:
                    pass

        self.logger.warning(f"Memory alert [{severity}]: {message}")

    def register_alert_callback(self, callback: Callable):
        """Register callback for memory alerts"""
        with self._alerts_lock:
            if callback not in self.alert_callbacks:
                self.alert_callbacks.append(callback)

    def get_memory_info(self) -> Dict[str, Any]:
        """Get current memory information"""
        vm = psutil.virtual_memory()
        process = psutil.Process()
        process_mem = process.memory_info()

        return {
            'system': {
                'total_mb': vm.total // (1024 * 1024),
                'available_mb': vm.available // (1024 * 1024),
                'used_mb': vm.used // (1024 * 1024),
                'used_percent': vm.percent,
                'free_mb': vm.free // (1024 * 1024)
            },
            'process': {
                'rss_mb': process_mem.rss // (1024 * 1024),
                'vms_mb': process_mem.vms // (1024 * 1024),
                'percent': process.memory_percent(),
                'num_threads': process.num_threads()
            },
            'gc': {
                'enabled': gc.isenabled(),
                'thresholds': gc.get_threshold(),
                'counts': gc.get_count(),
                'garbage_count': len(gc.garbage)
            }
        }

    def run_gc(self, generation: int = 2) -> int:
        """
        Run garbage collection

        Args:
            generation: GC generation (0, 1, or 2)

        Returns:
            Number of objects collected
        """
        before_mem = psutil.Process().memory_info().rss

        collected = gc.collect(generation)

        after_mem = psutil.Process().memory_info().rss
        freed_mb = (before_mem - after_mem) // (1024 * 1024)

        self.stats['gc_runs'] += 1
        self.stats['memory_cleared_mb'] += max(0, freed_mb)

        self.logger.debug(f"GC gen{generation}: collected {collected} objects, freed ~{freed_mb}MB")

        return collected

    def cleanup(self, aggressive: bool = False):
        """
        Perform memory cleanup

        Args:
            aggressive: Perform aggressive cleanup
        """
        self.logger.info(f"Running memory cleanup (aggressive={aggressive})")

        # Clear all memory pools
        with self._pools_lock:
            for pool in self.pools.values():
                pool.clear()

        # Run garbage collection
        if aggressive:
            # Full GC sweep
            for gen in range(3):
                self.run_gc(gen)
        else:
            # Normal GC
            self.run_gc(0)

        self.logger.info("Memory cleanup complete")

    def create_pool(self, name: str, factory: Callable, max_size: int = 100) -> MemoryPool:
        """
        Create a memory pool

        Args:
            name: Pool name
            factory: Object factory function
            max_size: Maximum pool size

        Returns:
            MemoryPool instance
        """
        with self._pools_lock:
            if name in self.pools:
                self.logger.warning(f"Pool '{name}' already exists")
                return self.pools[name]

            pool = MemoryPool(factory, max_size)
            self.pools[name] = pool
            self.logger.info(f"Created memory pool '{name}' with max_size={max_size}")
            return pool

    def get_pool(self, name: str) -> Optional[MemoryPool]:
        """Get memory pool by name"""
        with self._pools_lock:
            return self.pools.get(name)

    def enable_leak_detection(self):
        """Enable memory leak detection"""
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            self.leak_detection_enabled = True
            self.logger.info("Memory leak detection enabled")

    def disable_leak_detection(self):
        """Disable memory leak detection"""
        if tracemalloc.is_tracing():
            tracemalloc.stop()
            self.leak_detection_enabled = False
            self.logger.info("Memory leak detection disabled")

    def get_top_memory_usage(self, limit: int = 10) -> List[Tuple[str, int]]:
        """
        Get top memory usage statistics

        Args:
            limit: Number of entries to return

        Returns:
            List of (description, size_in_bytes) tuples
        """
        if not tracemalloc.is_tracing():
            return []

        snapshot = tracemalloc.take_snapshot()
        top_stats = snapshot.statistics('lineno')

        results = []
        for stat in top_stats[:limit]:
            results.append((str(stat), stat.size))

        return results

    def get_memory_diff(self, previous_snapshot=None) -> Optional[List[Any]]:
        """Get memory difference since last snapshot"""
        if not tracemalloc.is_tracing():
            return None

        current = tracemalloc.take_snapshot()

        if previous_snapshot is None:
            return current.statistics('lineno')[:10]

        diff = current.compare_to(previous_snapshot, 'lineno')
        return diff[:10]

    def get_alerts(self, limit: int = 100) -> List[MemoryAlert]:
        """Get recent memory alerts"""
        with self._alerts_lock:
            return list(self.alerts)[-limit:]

    def get_stats(self) -> Dict[str, Any]:
        """Get memory manager statistics"""
        pool_stats = {}
        with self._pools_lock:
            for name, pool in self.pools.items():
                pool_stats[name] = pool.get_stats()

        return {
            **self.stats,
            'pools': pool_stats,
            'leak_detection_enabled': self.leak_detection_enabled,
            'monitoring_enabled': self.monitor is not None
        }

    def get_snapshots(self, limit: int = 100) -> List[MemorySnapshot]:
        """Get memory snapshots"""
        if self.monitor:
            return self.monitor.get_snapshots(limit)
        return []

    def set_strategy(self, strategy: MemoryStrategy):
        """Change memory management strategy"""
        self.strategy = strategy
        self._configure_gc()
        self.logger.info(f"Memory strategy changed to {strategy.value}")

    def shutdown(self):
        """Shutdown memory manager"""
        self.logger.info("Shutting down MemoryManager...")

        # Stop monitoring
        if self.monitor:
            self.monitor.stop()

        # Stop GC thread
        self.gc_running = False
        if self.gc_thread:
            self.gc_thread.join(timeout=2)

        # Final cleanup
        self.cleanup(aggressive=True)

        # Disable leak detection
        if self.leak_detection_enabled:
            self.disable_leak_detection()

        self.logger.info("MemoryManager shutdown complete")

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.shutdown()
        return False


# Utility functions

def get_process_memory() -> Dict[str, int]:
    """Get current process memory usage in MB"""
    process = psutil.Process()
    mem_info = process.memory_info()

    return {
        'rss_mb': mem_info.rss // (1024 * 1024),
        'vms_mb': mem_info.vms // (1024 * 1024),
        'percent': process.memory_percent()
    }


def get_system_memory() -> Dict[str, int]:
    """Get system memory information in MB"""
    vm = psutil.virtual_memory()

    return {
        'total_mb': vm.total // (1024 * 1024),
        'available_mb': vm.available // (1024 * 1024),
        'used_mb': vm.used // (1024 * 1024),
        'free_mb': vm.free // (1024 * 1024),
        'percent': vm.percent
    }


def check_low_memory(threshold: float = 80.0) -> bool:
    """Check if system is low on memory"""
    return psutil.virtual_memory().percent >= threshold
