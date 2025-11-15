"""
Event Manager - Event-driven architecture support
"""

import logging
from typing import Dict, List, Callable, Any, Optional, Tuple
import threading
from dataclasses import dataclass
from collections import defaultdict
import time


@dataclass
class Event:
    """Event data container"""
    name: str
    data: Any
    timestamp: float = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()


class EventManager:
    """
    Event manager for pub-sub pattern
    """
    
    def __init__(self):
        """Initialize event manager"""
        self.logger = logging.getLogger(__name__)
        self._listeners: Dict[str, List[Callable]] = {}
        self._lock = threading.RLock()
        self._event_history: List[Event] = []
        self._max_history = 1000
    
    def on(self, event_name: str, callback: Callable):
        """
        Register event listener
        
        Args:
            event_name: Event to listen for
            callback: Function to call when event occurs
        """
        with self._lock:
            if event_name not in self._listeners:
                self._listeners[event_name] = []
            
            self._listeners[event_name].append(callback)
            self.logger.debug(f"Registered listener for {event_name}")
    
    def off(self, event_name: str, callback: Callable):
        """
        Unregister event listener
        
        Args:
            event_name: Event name
            callback: Callback to remove
        """
        with self._lock:
            if event_name in self._listeners:
                if callback in self._listeners[event_name]:
                    self._listeners[event_name].remove(callback)
                    self.logger.debug(f"Unregistered listener for {event_name}")
    
    def emit(self, event_name: str, data: Any = None):
        """
        Emit an event
        
        Args:
            event_name: Event to emit
            data: Event data
        """
        event = Event(event_name, data)
        
        # Add to history
        with self._lock:
            self._event_history.append(event)
            if len(self._event_history) > self._max_history:
                self._event_history = self._event_history[-self._max_history:]
        
        # Get listeners
        listeners = self._listeners.get(event_name, [])
        
        # Call listeners
        for listener in listeners:
            try:
                listener(data)
            except Exception as e:
                self.logger.error(f"Error in event listener for {event_name}: {e}")
        
        self.logger.debug(f"Emitted event: {event_name}")
    
    def emit_async(self, event_name: str, data: Any = None):
        """Emit event asynchronously"""
        thread = threading.Thread(target=self.emit, args=(event_name, data))
        thread.daemon = True
        thread.start()
    
    def clear_listeners(self, event_name: Optional[str] = None):
        """Clear event listeners"""
        with self._lock:
            if event_name:
                self._listeners[event_name] = []
            else:
                self._listeners.clear()
    
    def get_listener_count(self, event_name: str) -> int:
        """Get number of listeners for event"""
        return len(self._listeners.get(event_name, []))
    
    def get_all_event_names(self) -> List[str]:
        """Get list of all registered event names"""
        with self._lock:
            return list(self._listeners.keys())
    
    def has_listeners(self, event_name: str) -> bool:
        """Check if event has any listeners"""
        return self.get_listener_count(event_name) > 0
    
    def get_event_history(self, event_name: Optional[str] = None, limit: int = 10) -> List[Event]:
        """Get event history"""
        with self._lock:
            history = self._event_history
            
            if event_name:
                history = [e for e in history if e.name == event_name]
            
            return history[-limit:]
    
    def get_event_count(self, event_name: Optional[str] = None) -> int:
        """
        Get count of events
        
        Args:
            event_name: Optional event name to count. If None, returns total.
            
        Returns:
            Event count
        """
        with self._lock:
            if event_name:
                return sum(1 for e in self._event_history if e.name == event_name)
            else:
                return len(self._event_history)
    
    def get_event_statistics(self) -> Dict[str, Any]:
        """
        Get event statistics
        
        Returns:
            Dictionary with event statistics
        """
        with self._lock:
            # Count events by name
            event_counts = {}
            for event in self._event_history:
                event_counts[event.name] = event_counts.get(event.name, 0) + 1
            
            # Get listener counts
            listener_counts = {
                name: len(listeners)
                for name, listeners in self._listeners.items()
            }
            
            return {
                'total_events': len(self._event_history),
                'unique_event_types': len(event_counts),
                'event_counts': event_counts,
                'listener_counts': listener_counts,
                'total_listeners': sum(listener_counts.values()),
            }
    
    def clear_history(self):
        """Clear event history"""
        with self._lock:
            self._event_history.clear()
            self.logger.info("Event history cleared")
    
    def once(self, event_name: str, callback: Callable):
        """
        Register one-time event listener (auto-removes after first call)
        
        Args:
            event_name: Event to listen for
            callback: Function to call when event occurs
        """
        def wrapper(data):
            try:
                callback(data)
            finally:
                # Remove after execution
                self.off(event_name, wrapper)
        
        self.on(event_name, wrapper)
    
    def emit_with_delay(self, event_name: str, data: Any = None, delay: float = 0):
        """
        Emit event after a delay
        
        Args:
            event_name: Event to emit
            data: Event data
            delay: Delay in seconds
        """
        def delayed_emit():
            time.sleep(delay)
            self.emit(event_name, data)
        
        thread = threading.Thread(target=delayed_emit, daemon=True)
        thread.start()
    
    def wait_for_event(self, event_name: str, timeout: Optional[float] = None) -> Optional[Any]:
        """
        Wait for an event to occur
        
        Args:
            event_name: Event name to wait for
            timeout: Maximum time to wait (seconds)
            
        Returns:
            Event data or None if timeout
        """
        result = []
        event_occurred = threading.Event()
        
        def handler(data):
            result.append(data)
            event_occurred.set()
        
        # Register temporary listener
        self.once(event_name, handler)
        
        # Wait for event
        event_occurred.wait(timeout)
        
        return result[0] if result else None
    
    def filter_history(self, predicate: Callable[[Event], bool]) -> List[Event]:
        """
        Filter event history by predicate
        
        Args:
            predicate: Function that returns True for events to include
            
        Returns:
            Filtered list of events
        """
        with self._lock:
            return [e for e in self._event_history if predicate(e)]
    
    def get_recent_events(self, seconds: float = 60) -> List[Event]:
        """
        Get events from last N seconds
        
        Args:
            seconds: Time window in seconds
            
        Returns:
            List of recent events
        """
        cutoff_time = time.time() - seconds
        return self.filter_history(lambda e: e.timestamp >= cutoff_time)
    
    def add_event_middleware(self, middleware: Callable[[Event], Event]):
        """
        Add middleware to transform events before delivery
        
        Args:
            middleware: Function that takes an event and returns modified event
        """
        if not hasattr(self, '_middlewares'):
            self._middlewares = []
        
        self._middlewares.append(middleware)
        self.logger.debug("Event middleware added")
    
    def _apply_middlewares(self, event: Event) -> Event:
        """Apply all middlewares to an event"""
        if not hasattr(self, '_middlewares'):
            return event
        
        modified_event = event
        for middleware in self._middlewares:
            try:
                modified_event = middleware(modified_event)
            except Exception as e:
                self.logger.error(f"Middleware error: {e}")
        
        return modified_event
    
    def emit_batch(self, events: List[Tuple[str, Any]]):
        """
        Emit multiple events in batch
        
        Args:
            events: List of (event_name, data) tuples
        """
        for event_name, data in events:
            self.emit(event_name, data)
        
        self.logger.debug(f"Emitted batch of {len(events)} events")
    
    def set_rate_limit(self, event_name: str, max_per_second: float):
        """
        Set rate limit for an event
        
        Args:
            event_name: Event name
            max_per_second: Maximum events per second
        """
        if not hasattr(self, '_rate_limits'):
            self._rate_limits = {}
            self._rate_limit_trackers = {}
        
        self._rate_limits[event_name] = max_per_second
        self._rate_limit_trackers[event_name] = []
        self.logger.info(f"Rate limit set for {event_name}: {max_per_second}/s")
    
    def _check_rate_limit(self, event_name: str) -> bool:
        """Check if event is within rate limit"""
        if not hasattr(self, '_rate_limits'):
            return True
        
        if event_name not in self._rate_limits:
            return True
        
        max_per_second = self._rate_limits[event_name]
        tracker = self._rate_limit_trackers[event_name]
        
        # Clean old entries
        current_time = time.time()
        tracker[:] = [t for t in tracker if current_time - t < 1.0]
        
        if len(tracker) >= max_per_second:
            self.logger.warning(f"Rate limit exceeded for {event_name}")
            return False
        
        tracker.append(current_time)
        return True
    
    def emit_with_rate_limit(self, event_name: str, data: Any = None) -> bool:
        """
        Emit event with rate limit check
        
        Args:
            event_name: Event to emit
            data: Event data
            
        Returns:
            True if event was emitted
        """
        if not self._check_rate_limit(event_name):
            return False
        
        self.emit(event_name, data)
        return True
    
    def create_event_group(self, group_name: str, event_names: List[str]):
        """
        Create a group of related events
        
        Args:
            group_name: Group identifier
            event_names: List of event names in group
        """
        if not hasattr(self, '_event_groups'):
            self._event_groups = {}
        
        self._event_groups[group_name] = event_names
        self.logger.info(f"Event group '{group_name}' created with {len(event_names)} events")
    
    def emit_to_group(self, group_name: str, data: Any = None):
        """
        Emit to all events in a group
        
        Args:
            group_name: Group identifier
            data: Event data
        """
        if not hasattr(self, '_event_groups'):
            return
        
        event_names = self._event_groups.get(group_name, [])
        for event_name in event_names:
            self.emit(event_name, data)
    
    def get_event_frequency(self, event_name: str, window_seconds: float = 60) -> float:
        """
        Get event frequency (events per second)
        
        Args:
            event_name: Event name
            window_seconds: Time window to analyze
            
        Returns:
            Events per second
        """
        recent_events = self.get_recent_events(window_seconds)
        matching_events = [e for e in recent_events if e.name == event_name]
        
        if not matching_events or window_seconds == 0:
            return 0.0
        
        return len(matching_events) / window_seconds
    
    def add_event_validator(self, event_name: str, validator: Callable[[Any], bool]):
        """
        Add validator for event data
        
        Args:
            event_name: Event name
            validator: Function that returns True if data is valid
        """
        if not hasattr(self, '_validators'):
            self._validators = defaultdict(list)
        
        self._validators[event_name].append(validator)
        self.logger.debug(f"Validator added for {event_name}")
    
    def _validate_event_data(self, event_name: str, data: Any) -> bool:
        """Validate event data"""
        if not hasattr(self, '_validators'):
            return True
        
        validators = self._validators.get(event_name, [])
        
        for validator in validators:
            try:
                if not validator(data):
                    self.logger.warning(f"Validation failed for {event_name}")
                    return False
            except Exception as e:
                self.logger.error(f"Validator error for {event_name}: {e}")
                return False
        
        return True
    
    def emit_validated(self, event_name: str, data: Any = None) -> bool:
        """
        Emit event only if data passes validation
        
        Args:
            event_name: Event to emit
            data: Event data
            
        Returns:
            True if event was emitted
        """
        if not self._validate_event_data(event_name, data):
            return False
        
        self.emit(event_name, data)
        return True
    
    def save_history_to_file(self, filepath: str):
        """
        Save event history to file
        
        Args:
            filepath: Path to save file
        """
        import json
        
        with self._lock:
            history_data = [
                {
                    'name': e.name,
                    'timestamp': e.timestamp,
                    'data': str(e.data) if e.data else None
                }
                for e in self._event_history
            ]
            
            try:
                with open(filepath, 'w') as f:
                    json.dump(history_data, f, indent=2)
                self.logger.info(f"Event history saved to {filepath}")
            except Exception as e:
                self.logger.error(f"Failed to save event history: {e}")
    
    def replay_events(self, start_time: float = None, end_time: float = None):
        """
        Replay historical events
        
        Args:
            start_time: Start timestamp (None = from beginning)
            end_time: End timestamp (None = to end)
        """
        with self._lock:
            events_to_replay = self._event_history.copy()
            
            if start_time:
                events_to_replay = [e for e in events_to_replay if e.timestamp >= start_time]
            
            if end_time:
                events_to_replay = [e for e in events_to_replay if e.timestamp <= end_time]
            
            self.logger.info(f"Replaying {len(events_to_replay)} events")
            
            for event in events_to_replay:
                self.emit(event.name, event.data)
    
    def get_event_patterns(self) -> Dict[str, Any]:
        """
        Analyze event patterns
        
        Returns:
            Dictionary with pattern analysis
        """
        with self._lock:
            if not self._event_history:
                return {}
            
            # Most common events
            event_counts = defaultdict(int)
            for event in self._event_history:
                event_counts[event.name] += 1
            
            # Event sequences
            sequences = defaultdict(int)
            for i in range(len(self._event_history) - 1):
                seq = (self._event_history[i].name, self._event_history[i + 1].name)
                sequences[seq] += 1
            
            return {
                'total_events': len(self._event_history),
                'unique_events': len(event_counts),
                'most_common': dict(sorted(event_counts.items(), key=lambda x: x[1], reverse=True)[:10]),
                'common_sequences': dict(sorted(sequences.items(), key=lambda x: x[1], reverse=True)[:5]),
            }
    
    def clear_old_history(self, older_than_seconds: float):
        """
        Clear events older than specified time
        
        Args:
            older_than_seconds: Age threshold in seconds
        """
        cutoff_time = time.time() - older_than_seconds
        
        with self._lock:
            initial_count = len(self._event_history)
            self._event_history = [e for e in self._event_history if e.timestamp >= cutoff_time]
            removed = initial_count - len(self._event_history)
            
            if removed > 0:
                self.logger.info(f"Cleared {removed} old events")
    
    def get_listener_info(self) -> Dict[str, Any]:
        """
        Get detailed listener information
        
        Returns:
            Dictionary with listener details
        """
        with self._lock:
            return {
                'total_listeners': sum(len(listeners) for listeners in self._listeners.values()),
                'events_with_listeners': len(self._listeners),
                'listener_counts': {
                    name: len(listeners)
                    for name, listeners in self._listeners.items()
                },
            }
