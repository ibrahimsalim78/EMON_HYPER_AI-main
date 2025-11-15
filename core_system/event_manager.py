"""
Event Manager - Event-driven architecture support
"""

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Event:
    """Event data container."""

    name: str
    data: Any
    timestamp: float = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()


class EventManager:
    """Lightweight publish/subscribe event manager."""

    def __init__(self, max_history: int = 1000):
        self.logger = logging.getLogger(__name__)
        self._listeners: Dict[str, List[Callable]] = {}
        self._lock = threading.RLock()
        self._event_history: List[Event] = []
        self._max_history = max_history

    def on(self, event_name: str, callback: Callable):
        """Register a listener for an event."""
        with self._lock:
            self._listeners.setdefault(event_name, []).append(callback)
            self.logger.debug("Listener registered for %s", event_name)

    def off(self, event_name: str, callback: Callable):
        """Remove a listener from an event."""
        with self._lock:
            listeners = self._listeners.get(event_name, [])
            if callback in listeners:
                listeners.remove(callback)
                if not listeners:
                    self._listeners.pop(event_name, None)
                self.logger.debug("Listener removed for %s", event_name)

    def emit(self, event_name: str, data: Any = None):
        """Emit an event synchronously."""
        event = Event(event_name, data)
        with self._lock:
            self._event_history.append(event)
            if len(self._event_history) > self._max_history:
                self._event_history = self._event_history[-self._max_history :]
            listeners = list(self._listeners.get(event_name, []))

        for listener in listeners:
            try:
                listener(data)
            except Exception as exc:  # pragma: no cover - defensive logging
                self.logger.error("Listener error for %s: %s", event_name, exc)

    def emit_async(self, event_name: str, data: Any = None):
        """Emit an event on a background thread."""
        thread = threading.Thread(target=self.emit, args=(event_name, data), daemon=True)
        thread.start()

    def clear_listeners(self, event_name: Optional[str] = None):
        """Remove all listeners, or only those for a given event."""
        with self._lock:
            if event_name:
                self._listeners.pop(event_name, None)
            else:
                self._listeners.clear()

    def get_listener_count(self, event_name: str) -> int:
        """Return the number of listeners attached to an event."""
        with self._lock:
            return len(self._listeners.get(event_name, []))

    def get_event_history(self, event_name: Optional[str] = None, limit: int = 10) -> List[Event]:
        """Return the most recent events, optionally filtered by name."""
        with self._lock:
            history = (
                self._event_history
                if event_name is None
                else [event for event in self._event_history if event.name == event_name]
            )
            return history[-limit:]
