"""
Dashboard Package
Dashboard widgets and panels
"""

from .stats_panel import StatsPanel
from .live_chart import LiveChart
from .history_viewer import HistoryViewer
from .control_panel import ControlPanel

__all__ = ['StatsPanel', 'LiveChart', 'HistoryViewer', 'ControlPanel']
