"""
State Machine - System state management
"""

import logging
import threading
import time
from enum import Enum
from typing import Callable, Dict, List, Set


class SystemState(Enum):
    """System states enumeration."""

    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    PREDICTING = "predicting"
    PROCESSING = "processing"
    ERROR = "error"
    SHUTDOWN = "shutdown"


class StateMachine:
    """State machine for system state management."""

    def __init__(self, history_limit: int = 100):
        self.logger = logging.getLogger(__name__)
        self._current_state = SystemState.UNINITIALIZED
        self._lock = threading.RLock()
        self._state_history: List[Dict[str, SystemState]] = []
        self._max_history = history_limit
        self._transitions: Dict[SystemState, Set[SystemState]] = {
            SystemState.UNINITIALIZED: {SystemState.INITIALIZING, SystemState.SHUTDOWN},
            SystemState.INITIALIZING: {SystemState.READY, SystemState.ERROR, SystemState.SHUTDOWN},
            SystemState.READY: {SystemState.PREDICTING, SystemState.PROCESSING, SystemState.ERROR, SystemState.SHUTDOWN},
            SystemState.PREDICTING: {SystemState.READY, SystemState.ERROR, SystemState.SHUTDOWN},
            SystemState.PROCESSING: {SystemState.READY, SystemState.ERROR, SystemState.SHUTDOWN},
            SystemState.ERROR: {SystemState.READY, SystemState.SHUTDOWN},
            SystemState.SHUTDOWN: set(),
        }
        self._state_callbacks: Dict[SystemState, List[Callable[[SystemState], None]]] = {
            state: [] for state in SystemState
        }

    def get_current_state(self) -> SystemState:
        """Return the current state."""
        with self._lock:
            return self._current_state

    def transition_to(self, new_state: SystemState) -> bool:
        """Attempt to transition to a new state."""
        with self._lock:
            if not self._can_transition(self._current_state, new_state):
                self.logger.warning("Invalid transition: %s -> %s", self._current_state.value, new_state.value)
                return False

            old_state = self._current_state
            self._current_state = new_state
            self._record_transition(old_state, new_state)
            self.logger.info("State transition: %s -> %s", old_state.value, new_state.value)
        self._trigger_callbacks(new_state)
        return True

    def _record_transition(self, old_state: SystemState, new_state: SystemState):
        entry = {"from": old_state, "to": new_state, "timestamp": time.time()}
        self._state_history.append(entry)
        if len(self._state_history) > self._max_history:
            self._state_history = self._state_history[-self._max_history :]

    def _can_transition(self, from_state: SystemState, to_state: SystemState) -> bool:
        return to_state in self._transitions.get(from_state, set())

    def register_callback(self, state: SystemState, callback: Callable[[SystemState], None]):
        """Register a callback fired when a state is entered."""
        with self._lock:
            self._state_callbacks[state].append(callback)

    def unregister_callback(self, state: SystemState, callback: Callable[[SystemState], None]):
        """Remove a callback for a state."""
        with self._lock:
            callbacks = self._state_callbacks[state]
            if callback in callbacks:
                callbacks.remove(callback)

    def _trigger_callbacks(self, state: SystemState):
        callbacks = list(self._state_callbacks.get(state, []))
        for callback in callbacks:
            try:
                callback(state)
            except Exception as exc:  # pragma: no cover - defensive logging
                self.logger.error("Callback error for state %s: %s", state.value, exc)

    def get_state_history(self, limit: int = 10) -> List[Dict[str, SystemState]]:
        """Return the most recent state transitions."""
        with self._lock:
            return self._state_history[-limit:]

    def is_in_state(self, *states: SystemState) -> bool:
        """Check if the current state matches any provided states."""
        with self._lock:
            return self._current_state in states

    def reset(self):
        """Reset the state machine to UNINITIALIZED."""
        with self._lock:
            self._current_state = SystemState.UNINITIALIZED
            self._state_history.clear()
            self.logger.info("State machine reset")
