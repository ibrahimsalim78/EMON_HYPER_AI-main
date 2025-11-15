"""
Orchestrator - Component coordination and management
"""

import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional


class ComponentStatus(Enum):
    """Component status enumeration."""

    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    BUSY = "busy"
    ERROR = "error"
    SHUTDOWN = "shutdown"


@dataclass
class ComponentInfo:
    """Component information container."""

    name: str
    component: Any
    status: ComponentStatus
    last_health_check: float
    error_count: int = 0


class Orchestrator:
    """System orchestrator for component coordination."""

    def __init__(self, health_interval: int = 30):
        self.logger = logging.getLogger(__name__)
        self.components: Dict[str, ComponentInfo] = {}
        self._lock = threading.RLock()
        self._health_check_interval = health_interval
        self._health_thread: Optional[threading.Thread] = None
        self._stop_health_check = threading.Event()

    def register_component(self, name: str, component: Any):
        """Register or update a component."""
        with self._lock:
            self.components[name] = ComponentInfo(
                name=name,
                component=component,
                status=ComponentStatus.READY,
                last_health_check=time.time(),
            )
            self.logger.info("Registered component: %s", name)

    def unregister_component(self, name: str):
        """Remove a component from orchestration."""
        with self._lock:
            if self.components.pop(name, None):
                self.logger.info("Unregistered component: %s", name)

    def get_component(self, name: str) -> Optional[Any]:
        """Return a component instance by name."""
        with self._lock:
            info = self.components.get(name)
            return info.component if info else None

    def get_component_status(self, name: str) -> Optional[ComponentStatus]:
        """Return the current status for a component."""
        with self._lock:
            info = self.components.get(name)
            return info.status if info else None

    def set_component_status(self, name: str, status: ComponentStatus):
        """Explicitly override a component status."""
        with self._lock:
            if name in self.components:
                self.components[name].status = status
                self.logger.debug("Component %s status => %s", name, status.value)

    def start_all(self):
        """Invoke start on all registered components."""
        self.logger.info("Starting all components...")
        with self._lock:
            for name, info in self.components.items():
                try:
                    if hasattr(info.component, "start"):
                        info.component.start()
                    info.status = ComponentStatus.READY
                except Exception as exc:
                    self.logger.error("Failed to start %s: %s", name, exc)
                    info.status = ComponentStatus.ERROR
                    info.error_count += 1
        self.start_health_check()

    def stop_all(self):
        """Stop all components and halt health checks."""
        self.logger.info("Stopping all components...")
        self.stop_health_check()
        with self._lock:
            for name, info in self.components.items():
                try:
                    if hasattr(info.component, "stop"):
                        info.component.stop()
                    info.status = ComponentStatus.SHUTDOWN
                except Exception as exc:
                    self.logger.error("Failed to stop %s: %s", name, exc)

    def start_health_check(self):
        """Launch the background health monitor."""
        if self._health_thread and self._health_thread.is_alive():
            return
        self._stop_health_check.clear()
        self._health_thread = threading.Thread(target=self._health_check_loop, daemon=True)
        self._health_thread.start()
        self.logger.info("Health check thread started")

    def stop_health_check(self):
        """Stop the health monitor thread."""
        if self._health_thread:
            self._stop_health_check.set()
            self._health_thread.join(timeout=5)
            self._health_thread = None
            self.logger.info("Health check thread stopped")

    def _health_check_loop(self):
        """Background thread loop for health checks."""
        while not self._stop_health_check.is_set():
            try:
                self.check_all_health()
            except Exception as exc:  # pragma: no cover - defensive logging
                self.logger.error("Health check error: %s", exc)
            finally:
                self._stop_health_check.wait(self._health_check_interval)

    def check_all_health(self) -> Dict[str, bool]:
        """Run health checks for all components."""
        results: Dict[str, bool] = {}
        with self._lock:
            for name, info in self.components.items():
                healthy = self._check_component_health(info)
                results[name] = healthy
                info.last_health_check = time.time()
                if healthy:
                    info.error_count = 0
                else:
                    info.error_count += 1
                    info.status = ComponentStatus.ERROR
        return results

    def _check_component_health(self, info: ComponentInfo) -> bool:
        """Delegate to component health hooks when present."""
        try:
            component = info.component
            if hasattr(component, "health_check"):
                return bool(component.health_check())
            if hasattr(component, "is_healthy"):
                return bool(component.is_healthy())
            return info.status == ComponentStatus.READY
        except Exception as exc:
            self.logger.error("Health check failed for %s: %s", info.name, exc)
            return False

    def get_system_status(self) -> Dict[str, Any]:
        """Return aggregate component information."""
        with self._lock:
            return {
                "total_components": len(self.components),
                "healthy_components": sum(1 for info in self.components.values() if info.status == ComponentStatus.READY),
                "error_components": sum(1 for info in self.components.values() if info.status == ComponentStatus.ERROR),
                "components": {
                    name: {
                        "status": info.status.value,
                        "last_health_check": info.last_health_check,
                        "error_count": info.error_count,
                    }
                    for name, info in self.components.items()
                },
            }

    def restart_component(self, name: str) -> bool:
        """Attempt to restart a component by name."""
        with self._lock:
            info = self.components.get(name)
            if not info:
                return False
            try:
                if hasattr(info.component, "stop"):
                    info.component.stop()
                if hasattr(info.component, "start"):
                    info.component.start()
                info.status = ComponentStatus.READY
                info.error_count = 0
                self.logger.info("Restarted component: %s", name)
                return True
            except Exception as exc:
                self.logger.error("Failed to restart %s: %s", name, exc)
                info.status = ComponentStatus.ERROR
                info.error_count += 1
                return False
