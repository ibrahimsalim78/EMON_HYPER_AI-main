"""
Session Manager - Session lifecycle management
"""

import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
import threading
import time
import uuid


@dataclass
class Session:
    """Session data container"""
    id: str
    start_time: float
    bankroll: float = 1000.0
    initial_bankroll: float = 1000.0
    games_played: int = 0
    games_won: int = 0
    total_profit: float = 0.0
    win_streak: int = 0
    loss_streak: int = 0
    max_win_streak: int = 0
    max_loss_streak: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    is_active: bool = True
    
    def get_win_rate(self) -> float:
        """Calculate win rate"""
        if self.games_played == 0:
            return 0.0
        return self.games_won / self.games_played
    
    def get_roi(self) -> float:
        """Calculate return on investment"""
        if self.initial_bankroll == 0:
            return 0.0
        return ((self.bankroll - self.initial_bankroll) / self.initial_bankroll) * 100
    
    def get_session_duration(self) -> float:
        """Get session duration in seconds"""
        return time.time() - self.start_time


class SessionManager:
    """
    Session lifecycle manager
    Manages game sessions, statistics, and persistence
    """
    
    def __init__(self):
        """Initialize session manager"""
        self.logger = logging.getLogger(__name__)
        self.sessions: Dict[str, Session] = {}
        self._lock = threading.RLock()
        self.logger.info("SessionManager initialized")
    
    def create_session(self, config: Dict[str, Any]) -> Session:
        """
        Create a new session
        
        Args:
            config: Session configuration
                - bankroll: Initial bankroll amount
                - mode: Session mode (gui, headless, etc.)
                - metadata: Additional metadata
        
        Returns:
            Created session object
        """
        with self._lock:
            session_id = str(uuid.uuid4())
            bankroll = config.get('bankroll', 1000.0)
            
            session = Session(
                id=session_id,
                start_time=time.time(),
                bankroll=bankroll,
                initial_bankroll=bankroll,
                metadata=config.get('metadata', {})
            )
            
            self.sessions[session_id] = session
            
            self.logger.info(f"Session created: {session_id} (Bankroll: ${bankroll:.2f})")
            
            return session
    
    def get_session(self, session_id: str) -> Optional[Session]:
        """
        Get session by ID
        
        Args:
            session_id: Session identifier
            
        Returns:
            Session object or None if not found
        """
        with self._lock:
            return self.sessions.get(session_id)
    
    def update_session(self, session_id: str, updates: Dict[str, Any]):
        """
        Update session data
        
        Args:
            session_id: Session identifier
            updates: Dictionary of fields to update
        """
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                self.logger.warning(f"Session not found: {session_id}")
                return
            
            # Update fields
            for key, value in updates.items():
                if hasattr(session, key):
                    setattr(session, key, value)
            
            self.logger.debug(f"Session updated: {session_id}")
    
    def end_session(self, session_id: str):
        """
        End a session
        
        Args:
            session_id: Session identifier
        """
        with self._lock:
            session = self.sessions.get(session_id)
            if session:
                session.is_active = False
                
                # Log final stats
                self.logger.info(
                    f"Session ended: {session_id} "
                    f"(Duration: {session.get_session_duration():.0f}s, "
                    f"Games: {session.games_played}, "
                    f"Win Rate: {session.get_win_rate():.2%}, "
                    f"Profit: ${session.total_profit:.2f}, "
                    f"ROI: {session.get_roi():.2f}%)"
                )
    
    def delete_session(self, session_id: str):
        """
        Delete a session from memory
        
        Args:
            session_id: Session identifier
        """
        with self._lock:
            if session_id in self.sessions:
                del self.sessions[session_id]
                self.logger.info(f"Session deleted: {session_id}")
    
    def get_session_stats(self, session_id: str) -> Dict[str, Any]:
        """
        Get session statistics
        
        Args:
            session_id: Session identifier
            
        Returns:
            Dictionary of session statistics
        """
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {}
            
            return {
                'session_id': session.id,
                'start_time': session.start_time,
                'duration_seconds': session.get_session_duration(),
                'bankroll_initial': session.initial_bankroll,
                'bankroll_current': session.bankroll,
                'total_profit': session.total_profit,
                'games_played': session.games_played,
                'games_won': session.games_won,
                'win_rate': session.get_win_rate(),
                'roi': session.get_roi(),
                'win_streak': session.win_streak,
                'loss_streak': session.loss_streak,
                'max_win_streak': session.max_win_streak,
                'max_loss_streak': session.max_loss_streak,
                'is_active': session.is_active,
                'metadata': session.metadata,
            }
    
    def record_game_result(self, session_id: str, won: bool, profit: float, bet_amount: float):
        """
        Record a game result
        
        Args:
            session_id: Session identifier
            won: Whether the game was won
            profit: Profit/loss amount
            bet_amount: Bet amount
        """
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                self.logger.warning(f"Session not found: {session_id}")
                return
            
            # Update game counts
            session.games_played += 1
            if won:
                session.games_won += 1
                session.win_streak += 1
                session.loss_streak = 0
                session.max_win_streak = max(session.max_win_streak, session.win_streak)
            else:
                session.loss_streak += 1
                session.win_streak = 0
                session.max_loss_streak = max(session.max_loss_streak, session.loss_streak)
            
            # Update bankroll and profit
            session.bankroll += profit
            session.total_profit += profit
            
            self.logger.debug(
                f"Game result recorded: {session_id} "
                f"({'Win' if won else 'Loss'}, Profit: ${profit:.2f})"
            )
    
    def get_active_sessions(self) -> List[str]:
        """
        Get list of active session IDs
        
        Returns:
            List of active session IDs
        """
        with self._lock:
            return [
                session_id for session_id, session in self.sessions.items()
                if session.is_active
            ]
    
    def get_all_sessions(self) -> List[str]:
        """
        Get all session IDs
        
        Returns:
            List of all session IDs
        """
        with self._lock:
            return list(self.sessions.keys())
    
    def get_session_count(self) -> Dict[str, int]:
        """
        Get session counts
        
        Returns:
            Dictionary with active and total counts
        """
        with self._lock:
            active_count = sum(1 for s in self.sessions.values() if s.is_active)
            return {
                'active': active_count,
                'total': len(self.sessions),
                'inactive': len(self.sessions) - active_count,
            }
    
    def cleanup_old_sessions(self, max_age_hours: int = 24):
        """
        Clean up old inactive sessions
        
        Args:
            max_age_hours: Maximum age in hours before cleanup
        """
        with self._lock:
            current_time = time.time()
            max_age_seconds = max_age_hours * 3600
            
            sessions_to_delete = []
            
            for session_id, session in self.sessions.items():
                if not session.is_active:
                    age = current_time - session.start_time
                    if age > max_age_seconds:
                        sessions_to_delete.append(session_id)
            
            for session_id in sessions_to_delete:
                del self.sessions[session_id]
            
            if sessions_to_delete:
                self.logger.info(f"Cleaned up {len(sessions_to_delete)} old sessions")
    
    def health_check(self) -> bool:
        """
        Check if session manager is healthy
        
        Returns:
            True if functioning properly
        """
        try:
            # Simple health check - can access sessions
            with self._lock:
                _ = len(self.sessions)
            return True
        except Exception as e:
            self.logger.error(f"Session manager health check failed: {e}")
            return False
    
    def save_sessions_to_disk(self, filepath: str):
        """
        Save all sessions to disk
        
        Args:
            filepath: Path to save file
        """
        import pickle
        
        with self._lock:
            session_data = {
                session_id: {
                    'id': s.id,
                    'start_time': s.start_time,
                    'bankroll': s.bankroll,
                    'initial_bankroll': s.initial_bankroll,
                    'games_played': s.games_played,
                    'games_won': s.games_won,
                    'total_profit': s.total_profit,
                    'win_streak': s.win_streak,
                    'loss_streak': s.loss_streak,
                    'max_win_streak': s.max_win_streak,
                    'max_loss_streak': s.max_loss_streak,
                    'metadata': s.metadata,
                    'is_active': s.is_active,
                }
                for session_id, s in self.sessions.items()
            }
            
            try:
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                with open(filepath, 'wb') as f:
                    pickle.dump(session_data, f)
                self.logger.info(f"Saved {len(session_data)} sessions to {filepath}")
            except Exception as e:
                self.logger.error(f"Failed to save sessions: {e}")
    
    def load_sessions_from_disk(self, filepath: str) -> int:
        """
        Load sessions from disk
        
        Args:
            filepath: Path to load file
            
        Returns:
            Number of sessions loaded
        """
        import pickle
        
        if not os.path.exists(filepath):
            self.logger.warning(f"Session file not found: {filepath}")
            return 0
        
        try:
            with open(filepath, 'rb') as f:
                session_data = pickle.load(f)
            
            with self._lock:
                for session_id, data in session_data.items():
                    session = Session(
                        id=data['id'],
                        start_time=data['start_time'],
                        bankroll=data['bankroll'],
                        initial_bankroll=data['initial_bankroll'],
                        games_played=data['games_played'],
                        games_won=data['games_won'],
                        total_profit=data['total_profit'],
                        win_streak=data['win_streak'],
                        loss_streak=data['loss_streak'],
                        max_win_streak=data['max_win_streak'],
                        max_loss_streak=data['max_loss_streak'],
                        metadata=data['metadata'],
                        is_active=data['is_active'],
                    )
                    self.sessions[session_id] = session
            
            self.logger.info(f"Loaded {len(session_data)} sessions from {filepath}")
            return len(session_data)
        except Exception as e:
            self.logger.error(f"Failed to load sessions: {e}")
            return 0
    
    def get_session_report(self, session_id: str) -> str:
        """
        Generate detailed session report
        
        Args:
            session_id: Session identifier
            
        Returns:
            Formatted report string
        """
        stats = self.get_session_stats(session_id)
        if not stats:
            return "Session not found"
        
        report = []
        report.append(f"Session Report: {session_id}")
        report.append("=" * 50)
        report.append(f"Status: {'Active' if stats['is_active'] else 'Ended'}")
        report.append(f"Duration: {stats['duration_seconds']:.1f}s ({stats['duration_seconds']/60:.1f}m)")
        report.append(f"Bankroll: ${stats['bankroll_initial']:.2f} → ${stats['bankroll_current']:.2f}")
        report.append(f"Profit/Loss: ${stats['total_profit']:.2f} ({stats['roi']:.2f}% ROI)")
        report.append(f"Games: {stats['games_played']} played, {stats['games_won']} won ({stats['win_rate']:.1%} win rate)")
        report.append(f"Streaks: {stats['win_streak']} current win, {stats['max_win_streak']} max win")
        report.append(f"        {stats['loss_streak']} current loss, {stats['max_loss_streak']} max loss")
        
        return "\n".join(report)
    
    def get_aggregate_stats(self) -> Dict[str, Any]:
        """
        Get aggregate statistics across all sessions
        
        Returns:
            Dictionary with aggregate statistics
        """
        with self._lock:
            if not self.sessions:
                return {}
            
            total_games = sum(s.games_played for s in self.sessions.values())
            total_wins = sum(s.games_won for s in self.sessions.values())
            total_profit = sum(s.total_profit for s in self.sessions.values())
            total_bankroll = sum(s.bankroll for s in self.sessions.values())
            
            active_sessions = [s for s in self.sessions.values() if s.is_active]
            
            return {
                'total_sessions': len(self.sessions),
                'active_sessions': len(active_sessions),
                'total_games': total_games,
                'total_wins': total_wins,
                'overall_win_rate': total_wins / total_games if total_games > 0 else 0.0,
                'total_profit': total_profit,
                'total_bankroll': total_bankroll,
                'avg_profit_per_session': total_profit / len(self.sessions),
            }
    
    def find_best_session(self) -> Optional[str]:
        """
        Find session with highest ROI
        
        Returns:
            Session ID or None
        """
        with self._lock:
            if not self.sessions:
                return None
            
            best_session = max(
                self.sessions.values(),
                key=lambda s: s.get_roi()
            )
            
            return best_session.id
    
    def find_worst_session(self) -> Optional[str]:
        """
        Find session with lowest ROI
        
        Returns:
            Session ID or None
        """
        with self._lock:
            if not self.sessions:
                return None
            
            worst_session = min(
                self.sessions.values(),
                key=lambda s: s.get_roi()
            )
            
            return worst_session.id
    
    def get_sessions_by_profit(self, min_profit: float = None, max_profit: float = None) -> List[str]:
        """
        Get sessions filtered by profit range
        
        Args:
            min_profit: Minimum profit (None = no minimum)
            max_profit: Maximum profit (None = no maximum)
            
        Returns:
            List of session IDs
        """
        with self._lock:
            filtered = []
            
            for session_id, session in self.sessions.items():
                if min_profit is not None and session.total_profit < min_profit:
                    continue
                if max_profit is not None and session.total_profit > max_profit:
                    continue
                filtered.append(session_id)
            
            return filtered
    
    def export_sessions_csv(self, filepath: str):
        """
        Export sessions to CSV file
        
        Args:
            filepath: Path to CSV file
        """
        import csv
        
        with self._lock:
            try:
                with open(filepath, 'w', newline='') as f:
                    writer = csv.writer(f)
                    
                    # Header
                    writer.writerow([
                        'Session ID', 'Start Time', 'Duration (s)', 
                        'Initial Bankroll', 'Current Bankroll', 'Profit',
                        'ROI %', 'Games Played', 'Games Won', 'Win Rate %',
                        'Max Win Streak', 'Max Loss Streak', 'Active'
                    ])
                    
                    # Data
                    for session in self.sessions.values():
                        stats = self.get_session_stats(session.id)
                        writer.writerow([
                            session.id,
                            session.start_time,
                            stats['duration_seconds'],
                            stats['bankroll_initial'],
                            stats['bankroll_current'],
                            stats['total_profit'],
                            stats['roi'],
                            stats['games_played'],
                            stats['games_won'],
                            stats['win_rate'] * 100,
                            stats['max_win_streak'],
                            stats['max_loss_streak'],
                            stats['is_active'],
                        ])
                
                self.logger.info(f"Exported {len(self.sessions)} sessions to {filepath}")
            except Exception as e:
                self.logger.error(f"Failed to export sessions: {e}")
    
    def merge_sessions(self, session_ids: List[str], new_session_config: Dict[str, Any]) -> Optional[Session]:
        """
        Merge multiple sessions into one
        
        Args:
            session_ids: List of session IDs to merge
            new_session_config: Configuration for new merged session
            
        Returns:
            New merged session or None
        """
        with self._lock:
            sessions_to_merge = [self.sessions.get(sid) for sid in session_ids if sid in self.sessions]
            
            if not sessions_to_merge:
                return None
            
            # Create new session
            merged_session = self.create_session(new_session_config)
            
            # Aggregate stats
            merged_session.games_played = sum(s.games_played for s in sessions_to_merge)
            merged_session.games_won = sum(s.games_won for s in sessions_to_merge)
            merged_session.total_profit = sum(s.total_profit for s in sessions_to_merge)
            merged_session.max_win_streak = max(s.max_win_streak for s in sessions_to_merge)
            merged_session.max_loss_streak = max(s.max_loss_streak for s in sessions_to_merge)
            
            self.logger.info(f"Merged {len(sessions_to_merge)} sessions into {merged_session.id}")
            
            return merged_session
