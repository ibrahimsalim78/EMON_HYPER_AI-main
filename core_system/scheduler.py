"""
Scheduler - Task scheduling and timing system
"""

import logging
from typing import Dict, Any, Callable, Optional, List
from dataclasses import dataclass
import threading
import time
import uuid
from enum import Enum


class TaskStatus(Enum):
    """Task status enumeration"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ScheduledTask:
    """Scheduled task container"""
    id: str
    name: str
    func: Callable
    args: tuple
    kwargs: dict
    interval: Optional[float]  # None for one-time tasks, seconds for recurring
    next_run: float
    status: TaskStatus = TaskStatus.PENDING
    last_run: Optional[float] = None
    run_count: int = 0
    error_count: int = 0


class Scheduler:
    """
    Task scheduler for periodic and delayed operations
    """
    
    def __init__(self):
        """Initialize scheduler"""
        self.logger = logging.getLogger(__name__)
        self.tasks: Dict[str, ScheduledTask] = {}
        self._lock = threading.RLock()
        self._scheduler_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._is_running = False
        
        self.logger.info("Scheduler initialized")
    
    def start(self):
        """Start the scheduler"""
        if self._is_running:
            self.logger.warning("Scheduler already running")
            return
        
        self._stop_event.clear()
        self._scheduler_thread = threading.Thread(target=self._run_loop)
        self._scheduler_thread.daemon = True
        self._scheduler_thread.start()
        self._is_running = True
        
        self.logger.info("Scheduler started")
    
    def stop(self):
        """Stop the scheduler"""
        if not self._is_running:
            return
        
        self._stop_event.set()
        if self._scheduler_thread:
            self._scheduler_thread.join(timeout=5)
        
        self._is_running = False
        self.logger.info("Scheduler stopped")
    
    def schedule_once(
        self,
        name: str,
        func: Callable,
        delay: float = 0,
        args: tuple = (),
        kwargs: dict = None
    ) -> str:
        """
        Schedule a one-time task
        
        Args:
            name: Task name
            func: Function to execute
            delay: Delay in seconds before execution
            args: Function arguments
            kwargs: Function keyword arguments
            
        Returns:
            Task ID
        """
        if kwargs is None:
            kwargs = {}
        
        task_id = str(uuid.uuid4())
        next_run = time.time() + delay
        
        task = ScheduledTask(
            id=task_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs,
            interval=None,  # One-time task
            next_run=next_run
        )
        
        with self._lock:
            self.tasks[task_id] = task
        
        self.logger.info(f"Scheduled one-time task: {name} (delay: {delay}s)")
        
        return task_id
    
    def schedule_recurring(
        self,
        name: str,
        func: Callable,
        interval: float,
        args: tuple = (),
        kwargs: dict = None,
        start_delay: float = 0
    ) -> str:
        """
        Schedule a recurring task
        
        Args:
            name: Task name
            func: Function to execute
            interval: Interval in seconds between executions
            args: Function arguments
            kwargs: Function keyword arguments
            start_delay: Initial delay before first execution
            
        Returns:
            Task ID
        """
        if kwargs is None:
            kwargs = {}
        
        task_id = str(uuid.uuid4())
        next_run = time.time() + start_delay
        
        task = ScheduledTask(
            id=task_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs,
            interval=interval,
            next_run=next_run
        )
        
        with self._lock:
            self.tasks[task_id] = task
        
        self.logger.info(f"Scheduled recurring task: {name} (interval: {interval}s)")
        
        return task_id
    
    def cancel_task(self, task_id: str) -> bool:
        """
        Cancel a scheduled task
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was cancelled
        """
        with self._lock:
            task = self.tasks.get(task_id)
            if task:
                task.status = TaskStatus.CANCELLED
                self.logger.info(f"Cancelled task: {task.name}")
                return True
        
        return False
    
    def remove_task(self, task_id: str) -> bool:
        """
        Remove a task from scheduler
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was removed
        """
        with self._lock:
            if task_id in self.tasks:
                task = self.tasks[task_id]
                del self.tasks[task_id]
                self.logger.info(f"Removed task: {task.name}")
                return True
        
        return False
    
    def get_task(self, task_id: str) -> Optional[ScheduledTask]:
        """Get task by ID"""
        with self._lock:
            return self.tasks.get(task_id)
    
    def get_all_tasks(self) -> List[ScheduledTask]:
        """Get all scheduled tasks"""
        with self._lock:
            return list(self.tasks.values())
    
    def _run_loop(self):
        """Main scheduler loop"""
        while not self._stop_event.is_set():
            try:
                current_time = time.time()
                tasks_to_run = []
                
                # Find tasks that need to run
                with self._lock:
                    for task in self.tasks.values():
                        if (task.status == TaskStatus.PENDING and 
                            task.next_run <= current_time):
                            tasks_to_run.append(task)
                
                # Execute tasks
                for task in tasks_to_run:
                    self._execute_task(task)
                
                # Sleep briefly to avoid busy waiting
                time.sleep(0.1)
                
            except Exception as e:
                self.logger.error(f"Scheduler loop error: {e}")
    
    def _execute_task(self, task: ScheduledTask):
        """Execute a scheduled task"""
        try:
            with self._lock:
                task.status = TaskStatus.RUNNING
            
            # Run the task function
            task.func(*task.args, **task.kwargs)
            
            with self._lock:
                task.status = TaskStatus.COMPLETED
                task.last_run = time.time()
                task.run_count += 1
                
                # Reschedule if recurring
                if task.interval is not None:
                    task.next_run = time.time() + task.interval
                    task.status = TaskStatus.PENDING
                else:
                    # One-time task completed - can be removed
                    pass
            
            self.logger.debug(f"Task executed: {task.name}")
            
        except Exception as e:
            self.logger.error(f"Task execution failed: {task.name} - {e}")
            
            with self._lock:
                task.status = TaskStatus.FAILED
                task.error_count += 1
                
                # Reschedule if recurring (even after failure)
                if task.interval is not None:
                    task.next_run = time.time() + task.interval
                    task.status = TaskStatus.PENDING
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get scheduler statistics
        
        Returns:
            Dictionary of scheduler statistics
        """
        with self._lock:
            return {
                'total_tasks': len(self.tasks),
                'pending_tasks': sum(
                    1 for t in self.tasks.values()
                    if t.status == TaskStatus.PENDING
                ),
                'running_tasks': sum(
                    1 for t in self.tasks.values()
                    if t.status == TaskStatus.RUNNING
                ),
                'completed_tasks': sum(
                    1 for t in self.tasks.values()
                    if t.status == TaskStatus.COMPLETED
                ),
                'failed_tasks': sum(
                    1 for t in self.tasks.values()
                    if t.status == TaskStatus.FAILED
                ),
                'is_running': self._is_running,
            }
    
    def clear_completed_tasks(self):
        """Remove completed one-time tasks"""
        with self._lock:
            completed_ids = [
                task_id for task_id, task in self.tasks.items()
                if task.status == TaskStatus.COMPLETED and task.interval is None
            ]
            
            for task_id in completed_ids:
                del self.tasks[task_id]
            
            if completed_ids:
                self.logger.info(f"Cleared {len(completed_ids)} completed tasks")
    
    def health_check(self) -> bool:
        """
        Check if scheduler is healthy
        
        Returns:
            True if functioning properly
        """
        try:
            return self._is_running and self._scheduler_thread.is_alive()
        except Exception as e:
            self.logger.error(f"Scheduler health check failed: {e}")
            return False
    
    def schedule_with_retry(
        self,
        name: str,
        func: Callable,
        interval: float = None,
        max_retries: int = 3,
        retry_delay: float = 5,
        args: tuple = (),
        kwargs: dict = None
    ) -> str:
        """
        Schedule task with automatic retry on failure
        
        Args:
            name: Task name
            func: Function to execute
            interval: Interval for recurring (None = one-time)
            max_retries: Maximum retry attempts
            retry_delay: Delay between retries
            args: Function arguments
            kwargs: Function keyword arguments
            
        Returns:
            Task ID
        """
        if kwargs is None:
            kwargs = {}
        
        retry_count = {'count': 0}
        
        def wrapper_with_retry():
            while retry_count['count'] < max_retries:
                try:
                    func(*args, **kwargs)
                    break  # Success
                except Exception as e:
                    retry_count['count'] += 1
                    if retry_count['count'] < max_retries:
                        self.logger.warning(
                            f"Task {name} failed (attempt {retry_count['count']}), retrying in {retry_delay}s: {e}"
                        )
                        time.sleep(retry_delay)
                    else:
                        self.logger.error(f"Task {name} failed after {max_retries} attempts: {e}")
                        raise
        
        if interval:
            return self.schedule_recurring(name, wrapper_with_retry, interval)
        else:
            return self.schedule_once(name, wrapper_with_retry)
    
    def schedule_with_timeout(
        self,
        name: str,
        func: Callable,
        timeout: float,
        interval: float = None,
        args: tuple = (),
        kwargs: dict = None
    ) -> str:
        """
        Schedule task with timeout
        
        Args:
            name: Task name
            func: Function to execute
            timeout: Timeout in seconds
            interval: Interval for recurring
            args: Function arguments
            kwargs: Function keyword arguments
            
        Returns:
            Task ID
        """
        import signal
        
        if kwargs is None:
            kwargs = {}
        
        def handler(signum, frame):
            raise TimeoutError(f"Task {name} timed out after {timeout}s")
        
        def wrapper_with_timeout():
            # Set timeout
            signal.signal(signal.SIGALRM, handler)
            signal.alarm(int(timeout))
            
            try:
                result = func(*args, **kwargs)
                signal.alarm(0)  # Cancel alarm
                return result
            except TimeoutError as e:
                self.logger.error(str(e))
                raise
            finally:
                signal.alarm(0)  # Ensure alarm is cancelled
        
        if interval:
            return self.schedule_recurring(name, wrapper_with_timeout, interval)
        else:
            return self.schedule_once(name, wrapper_with_timeout)
    
    def schedule_cron(self, name: str, func: Callable, cron_expr: str, args: tuple = (), kwargs: dict = None) -> str:
        """
        Schedule task with cron-like expression
        Simple implementation: "minute hour day month weekday"
        
        Args:
            name: Task name
            func: Function to execute
            cron_expr: Cron expression (simplified)
            args: Function arguments
            kwargs: Function keyword arguments
            
        Returns:
            Task ID
        """
        if kwargs is None:
            kwargs = {}
        
        def calculate_next_run(cron_parts: List[str]) -> float:
            """Calculate next run time from cron expression"""
            import datetime
            
            now = datetime.datetime.now()
            next_run = now + datetime.timedelta(minutes=1)  # Default: next minute
            
            # This is a simplified implementation
            # Full cron would need much more complex parsing
            return next_run.timestamp()
        
        # Parse cron expression
        cron_parts = cron_expr.split()
        
        # Schedule with calculated interval
        # For simplicity, using 60 seconds as base interval
        return self.schedule_recurring(name, func, 60, args, kwargs)
    
    def get_task_result(self, task_id: str) -> Optional[Any]:
        """
        Get result of completed task
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task result or None
        """
        task = self.get_task(task_id)
        if not task:
            return None
        
        return task.metrics.get('last_result')
    
    def get_task_performance(self, task_id: str) -> Dict[str, Any]:
        """
        Get performance metrics for task
        
        Args:
            task_id: Task identifier
            
        Returns:
            Performance metrics
        """
        task = self.get_task(task_id)
        if not task:
            return {}
        
        total_duration = sum(task.metrics.get('durations', []))
        avg_duration = total_duration / task.run_count if task.run_count > 0 else 0
        
        return {
            'run_count': task.run_count,
            'error_count': task.error_count,
            'avg_duration': avg_duration,
            'total_duration': total_duration,
            'success_rate': (task.run_count - task.error_count) / task.run_count if task.run_count > 0 else 0,
        }
    
    def pause_task(self, task_id: str) -> bool:
        """
        Pause a task
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if successful
        """
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                return False
            
            task.status = TaskStatus.CANCELLED
            self.logger.info(f"Paused task: {task.name}")
            return True
    
    def resume_task(self, task_id: str) -> bool:
        """
        Resume a paused task
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if successful
        """
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                return False
            
            task.status = TaskStatus.PENDING
            task.next_run = time.time()  # Run immediately
            self.logger.info(f"Resumed task: {task.name}")
            return True
    
    def get_running_tasks(self) -> List[ScheduledTask]:
        """Get list of currently running tasks"""
        with self._lock:
            return [
                task for task in self.tasks.values()
                if task.status == TaskStatus.RUNNING
            ]
    
    def get_failed_tasks(self) -> List[ScheduledTask]:
        """Get list of failed tasks"""
        with self._lock:
            return [
                task for task in self.tasks.values()
                if task.status == TaskStatus.FAILED
            ]
    
    def retry_failed_tasks(self):
        """Retry all failed tasks"""
        failed_tasks = self.get_failed_tasks()
        
        for task in failed_tasks:
            with self._lock:
                task.status = TaskStatus.PENDING
                task.next_run = time.time()
                task.error_count = 0
        
        self.logger.info(f"Retrying {len(failed_tasks)} failed tasks")
    
    def export_schedule(self) -> Dict[str, Any]:
        """
        Export schedule configuration
        
        Returns:
            Schedule configuration
        """
        with self._lock:
            return {
                'tasks': {
                    task_id: {
                        'name': task.name,
                        'interval': task.interval,
                        'next_run': task.next_run,
                        'status': task.status.value,
                        'run_count': task.run_count,
                        'error_count': task.error_count,
                    }
                    for task_id, task in self.tasks.items()
                },
                'is_running': self._is_running,
            }
    
    def get_task_history(self, task_id: str) -> List[Dict[str, Any]]:
        """
        Get execution history for task
        
        Args:
            task_id: Task identifier
            
        Returns:
            List of execution records
        """
        task = self.get_task(task_id)
        if not task:
            return []
        
        return task.metrics.get('history', [])
    
    def set_task_priority(self, task_id: str, priority: int):
        """
        Set task priority (lower number = higher priority)
        
        Args:
            task_id: Task identifier
            priority: Priority value
        """
        with self._lock:
            task = self.tasks.get(task_id)
            if task:
                task.metrics['priority'] = priority
                self.logger.debug(f"Set priority {priority} for task {task.name}")
