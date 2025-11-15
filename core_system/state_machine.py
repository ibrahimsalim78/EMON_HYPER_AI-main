"""
State Machine - System state management
"""

import logging
from enum import Enum
from typing import Optional, Dict, Set, Callable, List, Any, Tuple
import threading
import time
from collections import defaultdict


class SystemState(Enum):
    """System states enumeration"""
    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    PREDICTING = "predicting"
    PROCESSING = "processing"
    ERROR = "error"
    SHUTDOWN = "shutdown"


class StateMachine:
    """
    State machine for system state management
    """
    
    def __init__(self):
        """Initialize state machine"""
        self.logger = logging.getLogger(__name__)
        self._current_state = SystemState.UNINITIALIZED
        self._lock = threading.RLock()
        self._state_history = []
        self._max_history = 100
        
        # State transition rules
        self._transitions: Dict[SystemState, Set[SystemState]] = {
            SystemState.UNINITIALIZED: {
                SystemState.INITIALIZING,
                SystemState.SHUTDOWN
            },
            SystemState.INITIALIZING: {
                SystemState.READY,
                SystemState.ERROR,
                SystemState.SHUTDOWN
            },
            SystemState.READY: {
                SystemState.PREDICTING,
                SystemState.PROCESSING,
                SystemState.ERROR,
                SystemState.SHUTDOWN
            },
            SystemState.PREDICTING: {
                SystemState.READY,
                SystemState.ERROR,
                SystemState.SHUTDOWN
            },
            SystemState.PROCESSING: {
                SystemState.READY,
                SystemState.ERROR,
                SystemState.SHUTDOWN
            },
            SystemState.ERROR: {
                SystemState.READY,
                SystemState.SHUTDOWN
            },
            SystemState.SHUTDOWN: set()  # Terminal state
        }
        
        # State callbacks
        self._state_callbacks: Dict[SystemState, list] = {
            state: [] for state in SystemState
        }
    
    def get_current_state(self) -> SystemState:
        """Get current state"""
        with self._lock:
            return self._current_state
    
    def transition_to(self, new_state: SystemState) -> bool:
        """
        Transition to new state
        
        Args:
            new_state: Target state
            
        Returns:
            True if transition successful
        """
        with self._lock:
            if not self._can_transition(self._current_state, new_state):
                self.logger.warning(
                    f"Invalid transition: {self._current_state.value} -> {new_state.value}"
                )
                return False
            
            old_state = self._current_state
            self._current_state = new_state
            
            # Add to history
            self._state_history.append({
                'from': old_state,
                'to': new_state,
                'timestamp': time.time()
            })
            
            # Limit history size
            if len(self._state_history) > self._max_history:
                self._state_history = self._state_history[-self._max_history:]
            
            self.logger.info(f"State transition: {old_state.value} -> {new_state.value}")
            
            # Trigger callbacks
            self._trigger_callbacks(new_state)
            
            return True
    
    def _can_transition(self, from_state: SystemState, to_state: SystemState) -> bool:
        """Check if transition is valid"""
        return to_state in self._transitions.get(from_state, set())
    
    def register_callback(self, state: SystemState, callback: Callable):
        """
        Register callback for state entry
        
        Args:
            state: State to monitor
            callback: Function to call on state entry
        """
        with self._lock:
            self._state_callbacks[state].append(callback)
    
    def unregister_callback(self, state: SystemState, callback: Callable):
        """Unregister callback"""
        with self._lock:
            if callback in self._state_callbacks[state]:
                self._state_callbacks[state].remove(callback)
    
    def _trigger_callbacks(self, state: SystemState):
        """Trigger callbacks for state"""
        callbacks = self._state_callbacks.get(state, [])
        for callback in callbacks:
            try:
                callback(state)
            except Exception as e:
                self.logger.error(f"Callback error for state {state.value}: {e}")
    
    def get_state_history(self, limit: int = 10) -> list:
        """Get state transition history"""
        with self._lock:
            return self._state_history[-limit:]
    
    def is_in_state(self, *states: SystemState) -> bool:
        """Check if current state is one of given states"""
        with self._lock:
            return self._current_state in states
    
    def can_transition_to(self, state: SystemState) -> bool:
        """
        Check if transition to given state is possible
        
        Args:
            state: Target state
            
        Returns:
            True if transition is allowed
        """
        with self._lock:
            return self._can_transition(self._current_state, state)
    
    def get_allowed_transitions(self) -> Set[SystemState]:
        """
        Get all allowed transitions from current state
        
        Returns:
            Set of allowed target states
        """
        with self._lock:
            return self._transitions.get(self._current_state, set()).copy()
    
    def get_state_duration(self) -> float:
        """
        Get duration in current state (seconds)
        
        Returns:
            Time spent in current state
        """
        with self._lock:
            if not self._state_history:
                return 0.0
            
            last_transition = self._state_history[-1]
            return time.time() - last_transition['timestamp']
    
    def get_state_statistics(self) -> Dict[str, Any]:
        """
        Get statistics about state transitions
        
        Returns:
            Dictionary with state statistics
        """
        with self._lock:
            if not self._state_history:
                return {
                    'total_transitions': 0,
                    'states_visited': [],
                    'average_duration': 0.0,
                    'current_state': self._current_state.value,
                    'current_duration': 0.0,
                }
            
            # Count transitions per state
            state_counts = defaultdict(int)
            state_durations = defaultdict(list)
            
            for i, transition in enumerate(self._state_history):
                from_state = transition['from']
                state_counts[from_state.value] += 1
                
                # Calculate duration if not last transition
                if i < len(self._state_history) - 1:
                    duration = (
                        self._state_history[i + 1]['timestamp'] - 
                        transition['timestamp']
                    )
                    state_durations[from_state.value].append(duration)
            
            # Calculate averages
            average_durations = {}
            for state, durations in state_durations.items():
                if durations:
                    average_durations[state] = sum(durations) / len(durations)
            
            return {
                'total_transitions': len(self._state_history),
                'states_visited': list(state_counts.keys()),
                'transition_counts': dict(state_counts),
                'average_durations': average_durations,
                'current_state': self._current_state.value,
                'current_duration': self.get_state_duration(),
            }
    
    def force_transition(self, new_state: SystemState):
        """
        Force transition to new state without validation
        USE WITH CAUTION - bypasses transition rules
        
        Args:
            new_state: Target state
        """
        with self._lock:
            old_state = self._current_state
            self._current_state = new_state
            
            # Add to history
            self._state_history.append({
                'from': old_state,
                'to': new_state,
                'timestamp': time.time(),
                'forced': True
            })
            
            # Limit history size
            if len(self._state_history) > self._max_history:
                self._state_history = self._state_history[-self._max_history:]
            
            self.logger.warning(
                f"Forced state transition: {old_state.value} -> {new_state.value}"
            )
            
            # Trigger callbacks
            self._trigger_callbacks(new_state)
    
    def clear_history(self):
        """Clear state transition history"""
        with self._lock:
            self._state_history.clear()
            self.logger.info("State history cleared")
    
    def export_history(self) -> List[Dict[str, Any]]:
        """
        Export state history for analysis
        
        Returns:
            List of transition dictionaries
        """
        with self._lock:
            return [
                {
                    'from': t['from'].value if hasattr(t['from'], 'value') else str(t['from']),
                    'to': t['to'].value if hasattr(t['to'], 'value') else str(t['to']),
                    'timestamp': t['timestamp'],
                    'forced': t.get('forced', False)
                }
                for t in self._state_history
            ]
    
    def reset(self):
        """Reset state machine"""
        with self._lock:
            self._current_state = SystemState.UNINITIALIZED
            self._state_history.clear()
            self._state_callbacks = {state: [] for state in SystemState}
            self.logger.info("State machine reset")
    
    def add_transition_guard(self, from_state: SystemState, to_state: SystemState, guard: Callable[[], bool]):
        """
        Add a guard function that must return True for transition to proceed
        
        Args:
            from_state: Source state
            to_state: Target state
            guard: Function that returns True if transition should proceed
        """
        guard_key = (from_state, to_state)
        if not hasattr(self, '_guards'):
            self._guards = {}
        
        if guard_key not in self._guards:
            self._guards[guard_key] = []
        
        self._guards[guard_key].append(guard)
        self.logger.debug(f"Added guard for transition {from_state.value} -> {to_state.value}")
    
    def _check_guards(self, from_state: SystemState, to_state: SystemState) -> bool:
        """Check if all guards allow the transition"""
        if not hasattr(self, '_guards'):
            return True
        
        guard_key = (from_state, to_state)
        guards = self._guards.get(guard_key, [])
        
        for guard in guards:
            try:
                if not guard():
                    self.logger.debug(f"Guard blocked transition {from_state.value} -> {to_state.value}")
                    return False
            except Exception as e:
                self.logger.error(f"Guard error for {from_state.value} -> {to_state.value}: {e}")
                return False
        
        return True
    
    def transition_to_with_guards(self, new_state: SystemState) -> bool:
        """
        Transition to new state with guard checking
        
        Args:
            new_state: Target state
            
        Returns:
            True if transition successful
        """
        with self._lock:
            if not self._can_transition(self._current_state, new_state):
                self.logger.warning(
                    f"Invalid transition: {self._current_state.value} -> {new_state.value}"
                )
                return False
            
            if not self._check_guards(self._current_state, new_state):
                self.logger.warning(
                    f"Guards blocked transition: {self._current_state.value} -> {new_state.value}"
                )
                return False
            
            return self.transition_to(new_state)
    
    def save_to_disk(self, filepath: str):
        """
        Save state machine state to disk
        
        Args:
            filepath: Path to save file
        """
        import pickle
        
        with self._lock:
            state_data = {
                'current_state': self._current_state,
                'history': self._state_history,
            }
            
            try:
                with open(filepath, 'wb') as f:
                    pickle.dump(state_data, f)
                self.logger.info(f"State saved to {filepath}")
            except Exception as e:
                self.logger.error(f"Failed to save state: {e}")
    
    def load_from_disk(self, filepath: str) -> bool:
        """
        Load state machine state from disk
        
        Args:
            filepath: Path to load file
            
        Returns:
            True if successful
        """
        import pickle
        import os
        
        if not os.path.exists(filepath):
            self.logger.warning(f"State file not found: {filepath}")
            return False
        
        try:
            with open(filepath, 'rb') as f:
                state_data = pickle.load(f)
            
            with self._lock:
                self._current_state = state_data['current_state']
                self._state_history = state_data['history']
            
            self.logger.info(f"State loaded from {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load state: {e}")
            return False
    
    def create_snapshot(self) -> Dict[str, Any]:
        """
        Create a snapshot of current state
        
        Returns:
            Snapshot dictionary
        """
        with self._lock:
            return {
                'state': self._current_state,
                'timestamp': time.time(),
                'history_size': len(self._state_history),
            }
    
    def restore_snapshot(self, snapshot: Dict[str, Any]):
        """
        Restore state from snapshot
        
        Args:
            snapshot: Snapshot dictionary
        """
        with self._lock:
            self._current_state = snapshot['state']
            self.logger.info(f"State restored from snapshot to {self._current_state.value}")
    
    def get_transition_count(self, from_state: SystemState = None, to_state: SystemState = None) -> int:
        """
        Count transitions matching criteria
        
        Args:
            from_state: Filter by source state
            to_state: Filter by target state
            
        Returns:
            Count of matching transitions
        """
        with self._lock:
            count = 0
            for transition in self._state_history:
                if from_state and transition['from'] != from_state:
                    continue
                if to_state and transition['to'] != to_state:
                    continue
                count += 1
            return count
    
    def get_average_state_duration(self, state: SystemState) -> float:
        """
        Get average duration spent in a specific state
        
        Args:
            state: State to analyze
            
        Returns:
            Average duration in seconds
        """
        with self._lock:
            durations = []
            
            for i, transition in enumerate(self._state_history):
                if transition['from'] == state and i < len(self._state_history) - 1:
                    next_transition = self._state_history[i + 1]
                    duration = next_transition['timestamp'] - transition['timestamp']
                    durations.append(duration)
            
            if not durations:
                return 0.0
            
            return sum(durations) / len(durations)
    
    def get_state_transition_matrix(self) -> Dict[Tuple[str, str], int]:
        """
        Get transition count matrix
        
        Returns:
            Dictionary mapping (from_state, to_state) to count
        """
        with self._lock:
            matrix = defaultdict(int)
            
            for transition in self._state_history:
                key = (transition['from'].value, transition['to'].value)
                matrix[key] += 1
            
            return dict(matrix)
    
    def validate_state_integrity(self) -> List[str]:
        """
        Validate state machine integrity
        
        Returns:
            List of integrity issues found
        """
        issues = []
        
        with self._lock:
            # Check if current state is valid
            if not isinstance(self._current_state, SystemState):
                issues.append(f"Invalid current state type: {type(self._current_state)}")
            
            # Check transition rules
            for from_state, to_states in self._transitions.items():
                if not isinstance(from_state, SystemState):
                    issues.append(f"Invalid from_state in transitions: {from_state}")
                
                for to_state in to_states:
                    if not isinstance(to_state, SystemState):
                        issues.append(f"Invalid to_state in transitions: {to_state}")
            
            # Check history integrity
            for i, transition in enumerate(self._state_history):
                if 'from' not in transition or 'to' not in transition:
                    issues.append(f"Invalid transition at index {i}: missing from/to")
                
                if 'timestamp' not in transition:
                    issues.append(f"Invalid transition at index {i}: missing timestamp")
        
        if issues:
            self.logger.warning(f"State integrity issues found: {issues}")
        
        return issues
    
    def register_state_change_listener(self, listener: Callable[[SystemState, SystemState], None]):
        """
        Register a listener for any state change
        
        Args:
            listener: Function called with (from_state, to_state)
        """
        if not hasattr(self, '_change_listeners'):
            self._change_listeners = []
        
        self._change_listeners.append(listener)
    
    def _notify_change_listeners(self, from_state: SystemState, to_state: SystemState):
        """Notify all change listeners"""
        if not hasattr(self, '_change_listeners'):
            return
        
        for listener in self._change_listeners:
            try:
                listener(from_state, to_state)
            except Exception as e:
                self.logger.error(f"Change listener error: {e}")
    
    def get_longest_state_duration(self) -> Tuple[Optional[SystemState], float]:
        """
        Get the state with longest single duration
        
        Returns:
            Tuple of (state, duration in seconds)
        """
        with self._lock:
            max_duration = 0.0
            max_state = None
            
            for i, transition in enumerate(self._state_history[:-1]):
                next_transition = self._state_history[i + 1]
                duration = next_transition['timestamp'] - transition['timestamp']
                
                if duration > max_duration:
                    max_duration = duration
                    max_state = transition['from']
            
            return (max_state, max_duration)
    
    def clear_callbacks(self):
        """Clear all registered callbacks"""
        with self._lock:
            self._state_callbacks = {state: [] for state in SystemState}
            if hasattr(self, '_change_listeners'):
                self._change_listeners.clear()
            self.logger.info("All callbacks cleared")
