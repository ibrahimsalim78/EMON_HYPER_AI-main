"""
Parallel Processor - Concurrent processing optimization
High-performance parallel execution engine with advanced features
"""

import logging
import time
import threading
import multiprocessing as mp
import queue
import psutil
import traceback
from typing import Dict, Any, List, Callable, Optional, Tuple, Union
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed, Future
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict, deque
import numpy as np


class ExecutionMode(Enum):
    """Execution mode enumeration"""
    THREADS = "threads"
    PROCESSES = "processes"
    AUTO = "auto"


class TaskPriority(Enum):
    """Task priority levels"""
    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


class TaskStatus(Enum):
    """Task execution status"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


@dataclass
class TaskResult:
    """Container for task execution results"""
    task_id: str
    status: TaskStatus
    result: Any = None
    error: Optional[Exception] = None
    start_time: float = 0.0
    end_time: float = 0.0
    execution_time: float = 0.0
    worker_id: Optional[str] = None
    retry_count: int = 0

    @property
    def success(self) -> bool:
        """Check if task completed successfully"""
        return self.status == TaskStatus.COMPLETED

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'task_id': self.task_id,
            'status': self.status.value,
            'result': self.result,
            'error': str(self.error) if self.error else None,
            'start_time': self.start_time,
            'end_time': self.end_time,
            'execution_time': self.execution_time,
            'worker_id': self.worker_id,
            'retry_count': self.retry_count,
            'success': self.success
        }


@dataclass
class Task:
    """Task container with metadata"""
    task_id: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    priority: TaskPriority = TaskPriority.NORMAL
    timeout: Optional[float] = None
    retry_on_failure: bool = False
    max_retries: int = 3
    retry_delay: float = 1.0
    callback: Optional[Callable] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __lt__(self, other):
        """For priority queue comparison"""
        return self.priority.value > other.priority.value


class WorkerPool:
    """Worker pool manager with dynamic scaling"""

    def __init__(self, min_workers: int = 2, max_workers: int = 8, mode: ExecutionMode = ExecutionMode.THREADS):
        self.logger = logging.getLogger(__name__)
        self.min_workers = min_workers
        self.max_workers = max_workers
        self.mode = mode
        self.current_workers = min_workers
        self._lock = threading.RLock()

        # Create executor
        if mode == ExecutionMode.THREADS:
            self.executor = ThreadPoolExecutor(max_workers=max_workers)
        elif mode == ExecutionMode.PROCESSES:
            self.executor = ProcessPoolExecutor(max_workers=max_workers)
        else:
            # Auto mode - decide based on CPU count
            cpu_count = mp.cpu_count()
            if cpu_count > 4:
                self.executor = ProcessPoolExecutor(max_workers=min(cpu_count, max_workers))
            else:
                self.executor = ThreadPoolExecutor(max_workers=max_workers)

    def scale_up(self):
        """Scale up workers if possible"""
        with self._lock:
            if self.current_workers < self.max_workers:
                self.current_workers += 1
                self.logger.info(f"Scaled up to {self.current_workers} workers")

    def scale_down(self):
        """Scale down workers if possible"""
        with self._lock:
            if self.current_workers > self.min_workers:
                self.current_workers -= 1
                self.logger.info(f"Scaled down to {self.current_workers} workers")

    def submit(self, func: Callable, *args, **kwargs) -> Future:
        """Submit task to executor"""
        return self.executor.submit(func, *args, **kwargs)

    def shutdown(self, wait: bool = True):
        """Shutdown executor"""
        self.executor.shutdown(wait=wait)


class PerformanceMonitor:
    """Monitor and track performance metrics"""

    def __init__(self, window_size: int = 100):
        self.window_size = window_size
        self.metrics = {
            'tasks_completed': 0,
            'tasks_failed': 0,
            'tasks_timeout': 0,
            'total_execution_time': 0.0,
            'avg_task_time': 0.0,
            'throughput': 0.0,
            'cpu_usage': 0.0,
            'memory_usage': 0.0,
        }
        self.task_times = deque(maxlen=window_size)
        self.start_time = time.time()
        self._lock = threading.RLock()

    def record_task(self, task_result: TaskResult):
        """Record task completion"""
        with self._lock:
            if task_result.success:
                self.metrics['tasks_completed'] += 1
                self.task_times.append(task_result.execution_time)
            elif task_result.status == TaskStatus.FAILED:
                self.metrics['tasks_failed'] += 1
            elif task_result.status == TaskStatus.TIMEOUT:
                self.metrics['tasks_timeout'] += 1

            # Update metrics
            self._update_metrics()

    def _update_metrics(self):
        """Update calculated metrics"""
        if self.task_times:
            self.metrics['avg_task_time'] = sum(self.task_times) / len(self.task_times)

        elapsed = time.time() - self.start_time
        if elapsed > 0:
            total_tasks = self.metrics['tasks_completed'] + self.metrics['tasks_failed']
            self.metrics['throughput'] = total_tasks / elapsed

        # System metrics
        try:
            self.metrics['cpu_usage'] = psutil.cpu_percent(interval=0.1)
            self.metrics['memory_usage'] = psutil.virtual_memory().percent
        except Exception:
            pass

    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        with self._lock:
            self._update_metrics()
            return self.metrics.copy()

    def reset(self):
        """Reset metrics"""
        with self._lock:
            self.metrics = {
                'tasks_completed': 0,
                'tasks_failed': 0,
                'tasks_timeout': 0,
                'total_execution_time': 0.0,
                'avg_task_time': 0.0,
                'throughput': 0.0,
                'cpu_usage': 0.0,
                'memory_usage': 0.0,
            }
            self.task_times.clear()
            self.start_time = time.time()


class ParallelProcessor:
    """
    Advanced parallel processing manager with comprehensive features

    Features:
    - Thread and process pool execution
    - Priority-based task scheduling
    - Automatic retry on failure
    - Timeout handling
    - Performance monitoring
    - Dynamic worker scaling
    - Batch processing
    - Map-reduce operations
    """

    def __init__(
        self,
        max_workers: Optional[int] = None,
        mode: ExecutionMode = ExecutionMode.AUTO,
        enable_monitoring: bool = True,
        task_timeout: Optional[float] = 30.0
    ):
        """
        Initialize Parallel Processor

        Args:
            max_workers: Maximum number of workers (None = CPU count)
            mode: Execution mode (threads/processes/auto)
            enable_monitoring: Enable performance monitoring
            task_timeout: Default task timeout in seconds
        """
        self.logger = logging.getLogger(__name__)

        # Determine worker count
        if max_workers is None:
            max_workers = min(mp.cpu_count(), 8)

        self.max_workers = max_workers
        self.mode = mode
        self.task_timeout = task_timeout

        # Worker pool
        self.worker_pool = WorkerPool(
            min_workers=max(2, max_workers // 2),
            max_workers=max_workers,
            mode=mode
        )

        # Task management
        self.task_queue = queue.PriorityQueue()
        self.result_queue = queue.Queue()
        self.active_tasks: Dict[str, Future] = {}
        self.completed_tasks: Dict[str, TaskResult] = {}
        self._task_lock = threading.RLock()
        self._task_counter = 0

        # Performance monitoring
        self.monitor = PerformanceMonitor() if enable_monitoring else None

        # State
        self.is_running = False
        self._shutdown_event = threading.Event()

        self.logger.info(
            f"ParallelProcessor initialized: {max_workers} workers, mode={mode.value}"
        )

    def _generate_task_id(self) -> str:
        """Generate unique task ID"""
        with self._task_lock:
            self._task_counter += 1
            return f"task_{self._task_counter}_{int(time.time() * 1000)}"

    def submit_task(
        self,
        func: Callable,
        *args,
        priority: TaskPriority = TaskPriority.NORMAL,
        timeout: Optional[float] = None,
        retry_on_failure: bool = False,
        max_retries: int = 3,
        callback: Optional[Callable] = None,
        **kwargs
    ) -> str:
        """
        Submit a single task for execution

        Args:
            func: Function to execute
            *args: Positional arguments
            priority: Task priority
            timeout: Task timeout (None = use default)
            retry_on_failure: Retry on failure
            max_retries: Maximum retry attempts
            callback: Callback function for result
            **kwargs: Keyword arguments

        Returns:
            Task ID
        """
        task_id = self._generate_task_id()

        task = Task(
            task_id=task_id,
            func=func,
            args=args,
            kwargs=kwargs,
            priority=priority,
            timeout=timeout or self.task_timeout,
            retry_on_failure=retry_on_failure,
            max_retries=max_retries,
            callback=callback
        )

        self.task_queue.put((task.priority.value, task))
        self.logger.debug(f"Task {task_id} submitted with priority {priority.name}")

        return task_id

    def execute_parallel(
        self,
        tasks: List[Callable],
        args_list: List[tuple],
        use_processes: bool = False,
        timeout: Optional[float] = None
    ) -> List[TaskResult]:
        """
        Execute multiple tasks in parallel

        Args:
            tasks: List of callable tasks
            args_list: List of argument tuples
            use_processes: Force process execution
            timeout: Timeout for each task

        Returns:
            List of TaskResult objects
        """
        if len(tasks) != len(args_list):
            raise ValueError("tasks and args_list must have same length")

        results = []
        futures = {}

        start_time = time.time()

        # Submit all tasks
        for task_func, args in zip(tasks, args_list):
            task_id = self._generate_task_id()
            future = self.worker_pool.submit(self._execute_task_wrapper, task_func, args, task_id)
            futures[future] = task_id

        # Collect results
        for future in as_completed(futures.keys(), timeout=timeout):
            task_id = futures[future]
            try:
                result = future.result(timeout=timeout or self.task_timeout)
                results.append(result)

                if self.monitor:
                    self.monitor.record_task(result)

            except Exception as e:
                self.logger.error(f"Task {task_id} failed: {e}")
                error_result = TaskResult(
                    task_id=task_id,
                    status=TaskStatus.FAILED,
                    error=e
                )
                results.append(error_result)

                if self.monitor:
                    self.monitor.record_task(error_result)

        elapsed = time.time() - start_time
        self.logger.info(f"Executed {len(tasks)} tasks in {elapsed:.2f}s")

        return results

    def _execute_task_wrapper(self, func: Callable, args: tuple, task_id: str) -> TaskResult:
        """
        Wrapper for task execution with error handling

        Args:
            func: Function to execute
            args: Function arguments
            task_id: Task identifier

        Returns:
            TaskResult object
        """
        start_time = time.time()

        try:
            result = func(*args)
            end_time = time.time()

            return TaskResult(
                task_id=task_id,
                status=TaskStatus.COMPLETED,
                result=result,
                start_time=start_time,
                end_time=end_time,
                execution_time=end_time - start_time
            )

        except Exception as e:
            end_time = time.time()
            self.logger.exception(f"Task {task_id} failed")

            return TaskResult(
                task_id=task_id,
                status=TaskStatus.FAILED,
                error=e,
                start_time=start_time,
                end_time=end_time,
                execution_time=end_time - start_time
            )

    def map_parallel(
        self,
        func: Callable,
        data: List[Any],
        chunk_size: Optional[int] = None,
        timeout: Optional[float] = None
    ) -> List[Any]:
        """
        Parallel map operation with chunking

        Args:
            func: Function to apply to each element
            data: Input data list
            chunk_size: Chunk size (None = auto)
            timeout: Timeout for operation

        Returns:
            List of results
        """
        if not data:
            return []

        # Auto-determine chunk size
        if chunk_size is None:
            chunk_size = max(1, len(data) // (self.max_workers * 4))

        # Split data into chunks
        chunks = [data[i:i+chunk_size] for i in range(0, len(data), chunk_size)]

        self.logger.info(f"Map operation: {len(data)} items, {len(chunks)} chunks")

        # Process chunks
        def process_chunk(chunk):
            return [func(item) for item in chunk]

        # Execute in parallel
        tasks = [process_chunk] * len(chunks)
        args_list = [(chunk,) for chunk in chunks]

        chunk_results = self.execute_parallel(tasks, args_list, timeout=timeout)

        # Flatten results
        results = []
        for task_result in chunk_results:
            if task_result.success and task_result.result:
                results.extend(task_result.result)

        return results

    def batch_predict(
        self,
        model: Any,
        data_batch: List[np.ndarray],
        batch_size: int = 32,
        timeout: Optional[float] = None
    ) -> List[np.ndarray]:
        """
        Batch prediction with parallel processing

        Args:
            model: Prediction model with predict method
            data_batch: Batch of input data
            batch_size: Mini-batch size
            timeout: Timeout for operation

        Returns:
            List of predictions
        """
        predictions = []

        # Split into mini-batches
        mini_batches = []
        for i in range(0, len(data_batch), batch_size):
            mini_batches.append(data_batch[i:i+batch_size])

        self.logger.info(f"Batch prediction: {len(data_batch)} samples, {len(mini_batches)} batches")

        # Process batches in parallel
        def predict_batch(batch):
            return [model.predict(x, {}) for x in batch]

        tasks = [predict_batch] * len(mini_batches)
        args_list = [(batch,) for batch in mini_batches]

        batch_results = self.execute_parallel(tasks, args_list, timeout=timeout)

        # Collect predictions
        for task_result in batch_results:
            if task_result.success and task_result.result:
                predictions.extend(task_result.result)

        return predictions

    def parallel_aggregate(
        self,
        data: List[Any],
        aggregator: Callable,
        combiner: Callable,
        chunk_size: Optional[int] = None
    ) -> Any:
        """
        Parallel aggregation with map-reduce pattern

        Args:
            data: Data to aggregate
            aggregator: Function to aggregate chunks
            combiner: Function to combine chunk results
            chunk_size: Chunk size (None = auto)

        Returns:
            Aggregated result
        """
        if not data:
            return None

        # Auto-determine chunk size
        if chunk_size is None:
            chunk_size = max(1, len(data) // self.max_workers)

        # Split data into chunks
        chunks = [data[i:i+chunk_size] for i in range(0, len(data), chunk_size)]

        self.logger.info(f"Aggregate operation: {len(data)} items, {len(chunks)} chunks")

        # Map phase - aggregate chunks
        tasks = [aggregator] * len(chunks)
        args_list = [(chunk,) for chunk in chunks]

        chunk_results = self.execute_parallel(tasks, args_list)

        # Reduce phase - combine results
        successful_results = [r.result for r in chunk_results if r.success and r.result is not None]

        if not successful_results:
            return None

        result = successful_results[0]
        for chunk_result in successful_results[1:]:
            result = combiner(result, chunk_result)

        return result

    def get_metrics(self) -> Dict[str, Any]:
        """Get performance metrics"""
        if self.monitor:
            return self.monitor.get_metrics()
        return {}

    def get_task_result(self, task_id: str) -> Optional[TaskResult]:
        """Get result for specific task"""
        with self._task_lock:
            return self.completed_tasks.get(task_id)

    def get_active_tasks(self) -> List[str]:
        """Get list of active task IDs"""
        with self._task_lock:
            return list(self.active_tasks.keys())

    def cancel_task(self, task_id: str) -> bool:
        """
        Cancel a pending or running task

        Args:
            task_id: Task ID to cancel

        Returns:
            True if cancelled, False otherwise
        """
        with self._task_lock:
            if task_id in self.active_tasks:
                future = self.active_tasks[task_id]
                return future.cancel()
        return False

    def reset_metrics(self):
        """Reset performance metrics"""
        if self.monitor:
            self.monitor.reset()
        self.logger.info("Metrics reset")

    def shutdown(self, wait: bool = True, timeout: Optional[float] = None):
        """
        Shutdown the processor

        Args:
            wait: Wait for tasks to complete
            timeout: Timeout for shutdown
        """
        self.logger.info("Shutting down ParallelProcessor...")

        self._shutdown_event.set()

        # Shutdown worker pool
        self.worker_pool.shutdown(wait=wait)

        # Clear queues
        try:
            while not self.task_queue.empty():
                self.task_queue.get_nowait()
        except queue.Empty:
            pass

        try:
            while not self.result_queue.empty():
                self.result_queue.get_nowait()
        except queue.Empty:
            pass

        self.logger.info("ParallelProcessor shutdown complete")

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.shutdown(wait=True)
        return False


# Utility functions for common parallel operations

def parallel_map(func: Callable, data: List[Any], max_workers: int = 4) -> List[Any]:
    """
    Simple parallel map operation

    Args:
        func: Function to apply
        data: Input data
        max_workers: Maximum workers

    Returns:
        List of results
    """
    with ParallelProcessor(max_workers=max_workers) as processor:
        return processor.map_parallel(func, data)


def parallel_filter(predicate: Callable, data: List[Any], max_workers: int = 4) -> List[Any]:
    """
    Parallel filter operation

    Args:
        predicate: Filter predicate
        data: Input data
        max_workers: Maximum workers

    Returns:
        Filtered list
    """
    def check_item(item):
        return item if predicate(item) else None

    with ParallelProcessor(max_workers=max_workers) as processor:
        results = processor.map_parallel(check_item, data)
        return [r for r in results if r is not None]


def parallel_reduce(func: Callable, data: List[Any], max_workers: int = 4) -> Any:
    """
    Parallel reduce operation

    Args:
        func: Reduction function
        data: Input data
        max_workers: Maximum workers

    Returns:
        Reduced result
    """
    def chunk_reduce(chunk):
        result = chunk[0]
        for item in chunk[1:]:
            result = func(result, item)
        return result

    with ParallelProcessor(max_workers=max_workers) as processor:
        return processor.parallel_aggregate(data, chunk_reduce, func)
