"""
Orchestrator - Component coordination and management
(FIXED VERSION)
"""

import logging
import threading
import time
import heapq
from typing import Dict, Any, Optional, List, Callable, Set
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict, deque
import queue
import copy


class ComponentStatus(Enum):
    """Component status enumeration"""
    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    BUSY = "busy"
    ERROR = "error"
    SHUTDOWN = "shutdown"


class ComponentPriority(Enum):
    """Component priority levels"""
    CRITICAL = 1  # Must be running
    HIGH = 2
    NORMAL = 3
    LOW = 4


@dataclass
class ComponentInfo:
    """Component information container"""
    name: str
    component: Any
    status: ComponentStatus
    last_health_check: float
    error_count: int = 0
    priority: ComponentPriority = ComponentPriority.NORMAL
    dependencies: List[str] = field(default_factory=list)
    start_time: Optional[float] = None
    total_errors: int = 0
    last_error: Optional[str] = None
    restart_count: int = 0
    metrics: Dict[str, Any] = field(default_factory=dict)


class Orchestrator:
    """
    System orchestrator for component coordination
    Manages component lifecycle, dependencies, and health monitoring
    """

    def __init__(self):
        """Initialize orchestrator"""
        self.logger = logging.getLogger(__name__)
        self.components: Dict[str, ComponentInfo] = {}
        self._lock = threading.RLock()
        self._health_check_interval = 30  # seconds
        self._health_thread: Optional[threading.Thread] = None
        self._stop_health_check = threading.Event()

        # Dependency graph: component -> list of dependencies
        self._dependency_graph: Dict[str, List[str]] = defaultdict(list)

        # Event callbacks
        self._event_callbacks: Dict[str, List[Callable]] = defaultdict(list)

        # Component state change queue (reserved for future use)
        self._state_queue = queue.Queue()

        # Performance metrics
        self._metrics = {
            'total_restarts': 0,
            'total_failures': 0,
            'uptime_start': time.time(),
        }

        self.logger.info("Orchestrator initialized")

    # --------------------
    # Registration & lookup
    # --------------------

    def register_component(
        self,
        name: str,
        component: Any,
        priority: ComponentPriority = ComponentPriority.NORMAL,
        dependencies: List[str] = None
    ):
        """
        Register a component with the orchestrator

        Args:
            name: Component identifier
            component: Component instance
            priority: Component priority level
            dependencies: List of component names this component depends on
        """
        with self._lock:
            if name in self.components:
                self.logger.warning(f"Component {name} already registered, updating...")

            if dependencies is None:
                dependencies = []

            self.components[name] = ComponentInfo(
                name=name,
                component=component,
                status=ComponentStatus.UNINITIALIZED,  # not marked READY until started
                last_health_check=time.time(),
                priority=priority,
                dependencies=list(dependencies),
                start_time=None
            )

            # Update dependency graph
            self._dependency_graph[name] = list(dependencies)

            self.logger.info(f"Registered component: {name} (priority: {priority.name})")

        # Trigger registration callbacks outside lock
        self._trigger_event('component_registered', {'name': name, 'component': component})

    def unregister_component(self, name: str):
        """
        Unregister a component

        Args:
            name: Component identifier
        """
        with self._lock:
            if name in self.components:
                # Check if any other components depend on this
                dependents = self._get_dependents(name)
                if dependents:
                    self.logger.warning(
                        f"Component {name} has dependents: {dependents}. They may fail after unregistration."
                    )

                del self.components[name]
                if name in self._dependency_graph:
                    del self._dependency_graph[name]

                self.logger.info(f"Unregistered component: {name}")

        self._trigger_event('component_unregistered', {'name': name})

    def get_component(self, name: str) -> Optional[Any]:
        """
        Get component by name

        Args:
            name: Component identifier

        Returns:
            Component instance or None
        """
        with self._lock:
            info = self.components.get(name)
            return info.component if info else None

    def get_component_info(self, name: str) -> Optional[ComponentInfo]:
        """Get complete component information (a shallow copy to avoid external mutation)"""
        with self._lock:
            info = self.components.get(name)
            return copy.copy(info) if info else None

    def get_component_status(self, name: str) -> Optional[ComponentStatus]:
        """Get component status"""
        with self._lock:
            info = self.components.get(name)
            return info.status if info else None

    def set_component_status(self, name: str, status: ComponentStatus):
        """Set component status"""
        trigger_data = None
        with self._lock:
            if name in self.components:
                old_status = self.components[name].status
                self.components[name].status = status
                self.logger.debug(f"Component {name} status: {status.value}")

                # Trigger status change callbacks
                if old_status != status:
                    trigger_data = {
                        'name': name,
                        'old_status': old_status,
                        'new_status': status
                    }
        
        # Trigger event outside lock
        if trigger_data:
            self._trigger_event('status_changed', trigger_data)

    # --------------------
    # Dependency helpers
    # --------------------

    def _get_dependents(self, component_name: str) -> List[str]:
        """Get list of components that depend on given component (Must be called inside a lock)"""
        dependents = []
        for name, deps in self._dependency_graph.items():
            if component_name in deps:
                dependents.append(name)
        return dependents

    def _check_dependencies_ready(self, component_name: str) -> bool:
        """Check if all dependencies of a component are ready (Must be called inside a lock)"""
        dependencies = self._dependency_graph.get(component_name, [])
        for dep in dependencies:
            dep_info = self.components.get(dep)
            if not dep_info or dep_info.status != ComponentStatus.READY:
                return False
        return True

    # --------------------
    # Startup / Shutdown
    # --------------------

    def start_all(self):
        """Start all registered components in dependency order"""
        self.logger.info("Starting all components...")

        sorted_components = self._get_startup_order()

        for name in sorted_components:
            component = None
            dependencies_ready = False
            with self._lock:
                info = self.components.get(name)
                if not info:
                    continue
                component = info.component
                dependencies_ready = self._check_dependencies_ready(name)

            if not dependencies_ready:
                self.logger.warning(f"Dependencies not ready for {name}, skipping start")
                continue

            try:
                # Call start outside of lock
                if hasattr(component, 'start'):
                    component.start()

                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.READY
                        info_ref.start_time = time.time()
                self.logger.info(f"Started component: {name}")

            except Exception as e:
                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.ERROR
                        info_ref.error_count += 1
                        info_ref.total_errors += 1
                        info_ref.last_error = str(e)
                        self._metrics['total_failures'] += 1
                self.logger.error(f"Failed to start {name}: {e}", exc_info=True)

        # Start health check thread
        self.start_health_check()

    def _get_startup_order(self) -> List[str]:
        """
        Get component startup order based on dependencies and priority
        Uses Kahn's topological sort with priority tie-break
        (FIXED: This is now fully atomic inside a lock to prevent race conditions)
        """
        with self._lock:
            # Build in-degree map
            in_degree = {name: 0 for name in self.components.keys()}
            for name, deps in self._dependency_graph.items():
                # Only count dependencies that are actually registered
                for dep in deps:
                    if dep in in_degree:
                        in_degree[name] = in_degree.get(name, 0) + 1

            # Min-heap by (priority, name) for deterministic ordering
            heap: List[tuple] = []
            for name, degree in in_degree.items():
                if degree == 0:
                    info = self.components.get(name)
                    if info:
                        heapq.heappush(heap, (info.priority.value, name))

            result = []

            # Process the heap inside the lock
            while heap:
                _, name = heapq.heappop(heap)
                
                if name in result: # Should not happen with correct graph, but safe to check
                    continue
                result.append(name)

                # For each dependent, decrement in-degree
                for dependent in self._get_dependents(name):
                    in_degree[dependent] = in_degree.get(dependent, 1) - 1
                    if in_degree[dependent] == 0:
                        info = self.components.get(dependent)
                        if info:
                            heapq.heappush(heap, (info.priority.value, dependent))

            if len(result) != len(self.components):
                # Find missing components (potential cycle)
                missing = set(self.components.keys()) - set(result)
                self.logger.warning(
                    f"Startup order incomplete. Possible dependency cycle or missing components. Missing: {missing}"
                )
        return result


    def stop_all(self):
        """Stop all registered components in reverse dependency order"""
        self.logger.info("Stopping all components...")

        # Stop health check first
        self.stop_health_check()

        # Get reverse startup order
        stop_order = list(reversed(self._get_startup_order()))

        for name in stop_order:
            component = None
            with self._lock:
                info = self.components.get(name)
                if not info:
                    continue
                component = info.component

            try:
                # Call stop outside of lock
                if hasattr(component, 'stop'):
                    component.stop()

                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.SHUTDOWN
                self.logger.info(f"Stopped component: {name}")

            except Exception as e:
                self.logger.error(f"Failed to stop {name}: {e}", exc_info=True)

    # --------------------
    # Health checking
    # --------------------

    def start_health_check(self):
        """Start health check thread"""
        with self._lock:
            if self._health_thread and self._health_thread.is_alive():
                return
            self._stop_health_check.clear()
            self._health_thread = threading.Thread(target=self._health_check_loop, daemon=True)
            self._health_thread.start()
            self.logger.info("Health check started")

    def stop_health_check(self):
        """Stop health check thread"""
        with self._lock:
            if self._health_thread:
                self._stop_health_check.set()
                self._health_thread.join(timeout=5)
                self.logger.info("Health check stopped")
                self._health_thread = None

    def _health_check_loop(self):
        """Health check loop running in separate thread"""
        while not self._stop_health_check.wait(self._health_check_interval):
            try:
                self.check_all_health()
            except Exception:
                self.logger.exception("Health check loop error")

    def check_all_health(self) -> Dict[str, bool]:
        """
        Check health of all components

        Returns:
            Dictionary of component health status
        """
        health_status = {}
        with self._lock:
            # Create a snapshot to check
            items = list(self.components.values())

        for info in items:
            is_healthy = self._check_component_health(info)
            health_status[info.name] = is_healthy
            
            # Auto-restart logic
            should_restart = False
            with self._lock:
                # Get a fresh reference to info inside lock
                info_ref = self.components.get(info.name)
                if not info_ref:
                    continue
                    
                info_ref.last_health_check = time.time()
                if not is_healthy:
                    info_ref.error_count += 1
                    if info_ref.error_count > 3: # Configurable threshold
                        self.logger.error(f"Component {info.name} repeatedly failing health checks")
                        if info_ref.priority == ComponentPriority.CRITICAL:
                            # Mark for restart
                            should_restart = True
                            info_ref.error_count = 0 # Reset count after deciding to restart
                else:
                    info_ref.error_count = 0
            
            if should_restart:
                self.logger.info(f"Auto-restarting critical component: {info.name}")
                try:
                    # Run restart in a new thread to avoid blocking health check
                    threading.Thread(target=self.restart_component, args=(info.name,), daemon=True).start()
                except Exception:
                    self.logger.exception("Failed to start restart thread")

        return health_status

    def _check_component_health(self, info: ComponentInfo) -> bool:
        """Check individual component health"""
        try:
            # If component is not ready, it's not healthy
            if info.status != ComponentStatus.READY:
                return False
                
            component = info.component
            if hasattr(component, 'health_check'):
                return bool(component.health_check())
            elif hasattr(component, 'is_healthy'):
                return bool(component.is_healthy())
            else:
                # Assume healthy if ready and no health check method
                return True
        except Exception:
            self.logger.exception(f"Health check failed for {info.name}")
            return False

    # --------------------
    # System status & metrics
    # --------------------

    def get_system_status(self) -> Dict[str, Any]:
        """Get complete system status"""
        with self._lock:
            uptime = time.time() - self._metrics['uptime_start']
            
            # Create a deep copy of components for safe iteration
            components_copy = copy.deepcopy(self.components)

            return {
                'total_components': len(components_copy),
                'healthy_components': sum(
                    1 for info in components_copy.values()
                    if info.status == ComponentStatus.READY
                ),
                'error_components': sum(
                    1 for info in components_copy.values()
                    if info.status == ComponentStatus.ERROR
                ),
                'uptime_seconds': uptime,
                'total_restarts': self._metrics['total_restarts'],
                'total_failures': self._metrics['total_failures'],
                'components': {
                    name: {
                        'status': info.status.value,
                        'priority': info.priority.name,
                        'last_health_check': info.last_health_check,
                        'error_count': info.error_count,
                        'total_errors': info.total_errors,
                        'restart_count': info.restart_count,
                        'dependencies': info.dependencies,
                        'uptime': time.time() - info.start_time if info.start_time else 0,
                    }
                    for name, info in components_copy.items()
                }
            }

    def restart_component(self, name: str) -> bool:
        """
        Restart a component

        Args:
            name: Component identifier

        Returns:
            True if successful
        """
        component = None
        with self._lock:
            info = self.components.get(name)
            if not info:
                self.logger.error(f"Cannot restart non-existent component: {name}")
                return False
            component = info.component
            # Set status to BUSY to prevent health checks during restart
            info.status = ComponentStatus.BUSY

        # Perform stop/start outside lock to avoid blocking orchestrator
        try:
            self.logger.info(f"Restarting component: {name}...")
            if hasattr(component, 'stop'):
                component.stop()
            time.sleep(0.5) # Give it a moment
            if hasattr(component, 'start'):
                component.start()
        except Exception as e:
            self.logger.exception(f"Failed to restart {name}")
            with self._lock:
                info_ref = self.components.get(name)
                if info_ref:
                    info_ref.status = ComponentStatus.ERROR
                    info_ref.last_error = f"restart_failed: {e}"
                    info_ref.total_errors += 1
            return False

        with self._lock:
            info_ref = self.components.get(name)
            if info_ref:
                info_ref.status = ComponentStatus.READY
                info_ref.error_count = 0
                info_ref.restart_count += 1
                info_ref.start_time = time.time()
                self._metrics['total_restarts'] += 1

        # (FIXED: Trigger event outside the lock to prevent deadlock)
        self._trigger_event('component_restarted', {'name': name})
        self.logger.info(f"Successfully restarted component: {name}")
        return True

    # --------------------
    # Events
    # --------------------

    def on_event(self, event_name: str, callback: Callable):
        """Register event callback"""
        with self._lock:
            self._event_callbacks[event_name].append(callback)

    def _trigger_event(self, event_name: str, data: Dict[str, Any]):
        """Trigger event callbacks (Should be called OUTSIDE main lock)"""
        with self._lock:
            callbacks = list(self._event_callbacks.get(event_name, []))
        
        for callback in callbacks:
            try:
                # Run callback in a new thread to avoid blocking
                threading.Thread(target=callback, args=(data,), daemon=True).start()
            except Exception:
                self.logger.exception("Event callback error for %s", event_name)

    # --------------------
    # Utility & diagnostics
    # --------------------

    def get_metrics(self) -> Dict[str, Any]:
        """Get orchestrator metrics"""
        with self._lock:
            return copy.deepcopy(self._metrics)

    def reset_metrics(self):
        """Reset metrics"""
        with self._lock:
            self._metrics = {
                'total_restarts': 0,
                'total_failures': 0,
                'uptime_start': time.time(),
            }

    def detect_circular_dependencies(self) -> List[List[str]]:
        """
        Detect circular dependencies in component graph

        Returns:
            List of dependency cycles found
        """
        with self._lock:
            graph = dict(self._dependency_graph)
            nodes = list(self.components.keys())

        cycles: List[List[str]] = []
        visited: Set[str] = set()
        rec_stack: Set[str] = set()

        def dfs(node: str, path: List[str]):
            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    dfs(neighbor, path.copy())
                elif neighbor in rec_stack:
                    # Found cycle
                    try:
                        cycle_start = path.index(neighbor)
                        cycle = path[cycle_start:] + [neighbor]
                    except ValueError:
                        cycle = path + [neighbor]
                    cycles.append(cycle)
            rec_stack.remove(node)

        for comp in nodes:
            if comp not in visited:
                dfs(comp, [])

        if cycles:
            self.logger.warning(f"Circular dependencies detected: {cycles}")

        return cycles

    def validate_dependencies(self) -> Dict[str, List[str]]:
        """
        Validate all component dependencies exist

        Returns:
            Dictionary of components with missing dependencies
        """
        missing_deps = {}
        with self._lock:
            for name, deps in self._dependency_graph.items():
                missing = [dep for dep in deps if dep not in self.components]
                if missing:
                    missing_deps[name] = missing
                    self.logger.error(f"Component {name} has missing dependencies: {missing}")
        return missing_deps

    def get_component_depth(self, name: str) -> int:
        """
        Get dependency depth of a component
        Returns:
            Depth in dependency tree (0 = no dependencies), -1 if not present
        """
        with self._lock:
            if name not in self.components:
                return -1

            visited: Set[str] = set()

            def calculate_depth(comp_name: str) -> int:
                if comp_name in visited:
                    return 0  # Circular dependency or already counted
                visited.add(comp_name)
                deps = [d for d in self._dependency_graph.get(comp_name, []) if d in self.components]
                if not deps:
                    return 0
                depths = [calculate_depth(dep) for dep in deps]
                return 1 + max(depths) if depths else 0

            return calculate_depth(name)

    def pause_component(self, name: str) -> bool:
        """
        Pause a component
        """
        component = None
        with self._lock:
            info = self.components.get(name)
            if not info:
                return False
            component = info.component

        try:
            if hasattr(component, 'pause'):
                component.pause() # Call outside lock
                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.BUSY
                self.logger.info(f"Paused component: {name}")
                return True
            else:
                self.logger.warning(f"Component {name} does not support pause")
                return False
        except Exception:
            self.logger.exception(f"Failed to pause {name}")
            return False

    def resume_component(self, name: str) -> bool:
        """
        Resume a paused component
        """
        component = None
        with self._lock:
            info = self.components.get(name)
            if not info:
                return False
            component = info.component

        try:
            if hasattr(component, 'resume'):
                component.resume() # Call outside lock
                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.READY
                self.logger.info(f"Resumed component: {name}")
                return True
            else:
                self.logger.warning(f"Component {name} does not support resume")
                return False
        except Exception:
            self.logger.exception(f"Failed to resume {name}")
            return False

    def get_component_resource_usage(self, name: str) -> Dict[str, Any]:
        """
        Get resource usage for a component
        """
        with self._lock:
            info = self.components.get(name)
            if not info:
                return {}
            # Create a copy for safe access
            info_copy = copy.copy(info)
            component = info_copy.component

        usage = {
            'uptime': time.time() - info_copy.start_time if info_copy.start_time else 0,
            'error_count': info_copy.error_count,
            'total_errors': info_copy.total_errors,
            'restart_count': info_copy.restart_count,
        }

        # Try to get component-specific metrics
        if hasattr(component, 'get_resource_usage'):
            try:
                usage.update(component.get_resource_usage())
            except Exception:
                self.logger.exception(f"Failed to get resource usage for {name}")

        return usage

    def get_all_resource_usage(self) -> Dict[str, Dict[str, Any]]:
        """Get resource usage for all components"""
        with self._lock:
            names = list(self.components.keys())
        return {name: self.get_component_resource_usage(name) for name in names}

    def bulk_register_components(self, components: List[Dict[str, Any]]):
        """
        Register multiple components at once
        Each dict should have: name, component, priority (optional), dependencies (optional)
        """
        count = 0
        for comp_config in components:
            try:
                name = comp_config['name']
                component = comp_config['component']
                priority = comp_config.get('priority', ComponentPriority.NORMAL)
                dependencies = comp_config.get('dependencies', [])
                self.register_component(name, component, priority, dependencies)
                count += 1
            except KeyError:
                self.logger.error("Invalid component config in bulk register: missing 'name' or 'component'", exc_info=True)
                continue
            except Exception:
                self.logger.error(f"Failed to register component {comp_config.get('name')} during bulk load", exc_info=True)
                continue
        self.logger.info(f"Bulk registered {count} components")

    def get_critical_components(self) -> List[str]:
        """Get list of critical priority components"""
        with self._lock:
            return [name for name, info in self.components.items() if info.priority == ComponentPriority.CRITICAL]

    def verify_system_health(self) -> bool:
        """
        Verify entire system health
        Returns True if all critical components are healthy
        """
        with self._lock:
            critical_components = [name for name, info in self.components.items() if info.priority == ComponentPriority.CRITICAL]
            if not critical_components:
                return True  # No critical components
            
            for comp_name in critical_components:
                info = self.components.get(comp_name)
                if not info or info.status != ComponentStatus.READY:
                    self.logger.error(f"Critical component {comp_name} is unhealthy (Status: {info.status.value if info else 'Missing'})")
                    return False
        return True


    def emergency_shutdown(self):
        """
        Emergency shutdown of all components
        Faster than normal shutdown, may skip cleanup
        """
        self.logger.warning("Emergency shutdown initiated")

        # Stop health check immediately
        self._stop_health_check.set()

        with self._lock:
            components_by_priority = sorted(self.components.items(), key=lambda x: x[1].priority.value, reverse=True)

        for name, info in components_by_priority:
            try:
                comp = info.component
                if hasattr(comp, 'emergency_stop'):
                    comp.emergency_stop()
                elif hasattr(comp, 'stop'):
                    comp.stop()
                with self._lock:
                    info_ref = self.components.get(name)
                    if info_ref:
                        info_ref.status = ComponentStatus.SHUTDOWN
                self.logger.info(f"Emergency stopped: {name}")
            except Exception:
                self.logger.exception(f"Error during emergency stop of {name}")

    def export_configuration(self) -> Dict[str, Any]:
        """
        Export orchestrator configuration
        """
        with self._lock:
            return {
                'components': {
                    name: {
                        'priority': info.priority.name,
                        'dependencies': list(info.dependencies),
                        'status': info.status.value,
                    }
                    for name, info in self.components.items()
                },
                'metrics': self.get_metrics(),
                'health_check_interval': self._health_check_interval,
            }

    def import_configuration(self, config: Dict[str, Any]):
        """
        Import orchestrator configuration
        """
        if 'health_check_interval' in config:
            self._health_check_interval = int(config['health_check_interval'])
        self.logger.info("Configuration imported")
        
    def set_health_check_interval(self, interval_seconds: int):
        """Set a new health check interval"""
        self._health_check_interval = interval_seconds
        self.logger.info(f"Health check interval set to {interval_seconds}s")


    def get_component_logs(self, name: str, lines: int = 100) -> List[str]:
        """
        Get recent logs for a component
        """
        with self._lock:
            info = self.components.get(name)
        if not info:
            return []

        comp = info.component
        if hasattr(comp, 'get_logs'):
            try:
                return comp.get_logs(lines)
            except Exception:
                self.logger.exception(f"Failed to get logs for {name}")
        return []

    def diagnose_component(self, name: str) -> Dict[str, Any]:
        """
        Run comprehensive diagnostics on a component
        """
        with self._lock:
            info = self.components.get(name)
            if not info:
                return {'error': 'Component not found'}
            info_copy = copy.copy(info)
            component = info_copy.component
            
            dependency_health = {}
            for dep in info_copy.dependencies:
                dep_info = self.components.get(dep)
                dependency_health[dep] = (dep_info.status.value if dep_info else 'missing')

        diagnostics = {
            'name': name,
            'status': info_copy.status.value,
            'priority': info_copy.priority.name,
            'health': self._check_component_health(info_copy),
            'uptime': time.time() - info_copy.start_time if info_copy.start_time else 0,
            'error_count': info_copy.error_count,
            'total_errors': info_copy.total_errors,
            'restart_count': info_copy.restart_count,
            'last_error': info_copy.last_error,
            'dependencies': list(info_copy.dependencies),
            'dependency_health': dependency_health,
        }

        if hasattr(component, 'diagnose'):
            try:
                diagnostics['component_diagnostics'] = component.diagnose()
            except Exception:
                diagnostics['component_diagnostics_error'] = 'diagnose_failed'
                self.logger.exception(f"Component diagnose() failed for {name}")

        return diagnostics