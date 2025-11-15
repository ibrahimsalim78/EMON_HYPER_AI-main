"""
Logger Configuration - Advanced Centralized Logging System
Provides comprehensive logging capabilities with multiple handlers, formatters,
filters, and advanced features for production-grade applications.

Features:
- Multiple output handlers (console, file, syslog, email, slack)
- Advanced formatters (colored, JSON, structured, custom)
- Log filtering and sampling
- Performance metrics tracking
- Distributed tracing support
- Log aggregation and buffering
- Automatic log rotation and archival
- Real-time log streaming
- Log level management per module
- Security and audit logging
- Exception tracking and reporting
- Memory-efficient logging
"""

import logging
import logging.handlers
import sys
import os
import traceback
import threading
import queue
import time
from pathlib import Path
from typing import Dict, Any, Optional, List, Callable, Set
from datetime import datetime, timedelta
from collections import deque, defaultdict
import json
import hashlib
import socket


class LogFilter(logging.Filter):
    """Custom log filter with pattern matching and rate limiting"""
    
    def __init__(self, patterns: Optional[List[str]] = None, 
                 rate_limit: Optional[int] = None):
        super().__init__()
        self.patterns = patterns or []
        self.rate_limit = rate_limit
        self.message_counts = defaultdict(int)
        self.last_reset = time.time()
    
    def filter(self, record: logging.LogRecord) -> bool:
        # Pattern matching
        if self.patterns:
            message = record.getMessage()
            if not any(pattern in message for pattern in self.patterns):
                return False
        
        # Rate limiting
        if self.rate_limit:
            current_time = time.time()
            if current_time - self.last_reset > 60:  # Reset every minute
                self.message_counts.clear()
                self.last_reset = current_time
            
            message_hash = hashlib.md5(record.getMessage().encode()).hexdigest()
            self.message_counts[message_hash] += 1
            
            if self.message_counts[message_hash] > self.rate_limit:
                return False
        
        return True


class SamplingFilter(logging.Filter):
    """Sample logs to reduce volume"""
    
    def __init__(self, sample_rate: float = 0.1):
        super().__init__()
        self.sample_rate = sample_rate
        self.counter = 0
    
    def filter(self, record: logging.LogRecord) -> bool:
        self.counter += 1
        return (self.counter % int(1 / self.sample_rate)) == 0


class ColoredFormatter(logging.Formatter):
    """Advanced colored formatter with customizable colors and styles"""
    
    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m',  # Magenta
    }
    BOLD = '\033[1m'
    RESET = '\033[0m'
    
    def __init__(self, *args, use_bold: bool = False, show_time: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self.use_bold = use_bold
        self.show_time = show_time
    
    def format(self, record):
        log_color = self.COLORS.get(record.levelname, self.RESET)
        
        # Add bold if enabled
        if self.use_bold:
            log_color = self.BOLD + log_color
        
        # Colorize level name
        record.levelname = f"{log_color}{record.levelname}{self.RESET}"
        
        # Optionally colorize the entire message for errors
        if record.levelno >= logging.ERROR:
            original_msg = record.getMessage()
            record.msg = f"{self.COLORS['ERROR']}{original_msg}{self.RESET}"
        
        return super().format(record)


class JSONFormatter(logging.Formatter):
    """Advanced JSON formatter with structured logging support"""
    
    def __init__(self, include_hostname: bool = True, include_process: bool = True):
        super().__init__()
        self.include_hostname = include_hostname
        self.include_process = include_process
        self.hostname = socket.gethostname() if include_hostname else None
    
    def format(self, record):
        log_obj = {
            'timestamp': datetime.utcnow().isoformat() + 'Z',
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
            'thread': record.thread,
            'thread_name': record.threadName,
        }
        
        # Add hostname
        if self.include_hostname:
            log_obj['hostname'] = self.hostname
        
        # Add process info
        if self.include_process:
            log_obj['process'] = record.process
            log_obj['process_name'] = record.processName
        
        # Add exception info
        if record.exc_info:
            log_obj['exception'] = {
                'type': record.exc_info[0].__name__,
                'message': str(record.exc_info[1]),
                'traceback': self.formatException(record.exc_info)
            }
        
        # Add stack info
        if hasattr(record, 'stack_info') and record.stack_info:
            log_obj['stack_info'] = record.stack_info
        
        # Add extra data
        if hasattr(record, 'extra_data'):
            log_obj['extra'] = record.extra_data
        
        # Add custom fields
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'created', 'filename', 'funcName',
                          'levelname', 'levelno', 'lineno', 'module', 'msecs',
                          'message', 'pathname', 'process', 'processName', 'relativeCreated',
                          'thread', 'threadName', 'exc_info', 'exc_text', 'stack_info',
                          'extra_data']:
                log_obj[key] = value
        
        return json.dumps(log_obj)


def setup_logger(config: Dict[str, Any]) -> logging.Logger:
    """
    Setup centralized logger
    
    Args:
        config: Logging configuration
        
    Returns:
        Configured root logger
    """
    # Get configuration
    log_level = config.get('level', 'INFO')
    log_format = config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # Create root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level))
    
    # Remove existing handlers
    root_logger.handlers = []
    
    # Console handler
    if config.get('console', {}).get('enabled', True):
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, log_level))
        
        if config.get('console', {}).get('colorize', True):
            console_formatter = ColoredFormatter(log_format)
        else:
            console_formatter = logging.Formatter(log_format)
        
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)
    
    # File handler
    if config.get('file', {}).get('enabled', True):
        log_file = config.get('file', {}).get('path', 'logs/emon_intelligence.log')
        
        # Create log directory if not exists
        log_dir = Path(log_file).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        
        # Rotating file handler
        file_handler = logging.handlers.RotatingFileHandler(
            filename=log_file,
            maxBytes=config.get('file', {}).get('max_size_mb', 100) * 1024 * 1024,
            backupCount=config.get('file', {}).get('backup_count', 10),
        )
        
        file_handler.setLevel(getattr(logging, log_level))
        
        # Use JSON formatter for files if specified
        if config.get('file', {}).get('json_format', False):
            file_formatter = JSONFormatter()
        else:
            file_formatter = logging.Formatter(log_format)
        
        file_handler.setFormatter(file_formatter)
        root_logger.addHandler(file_handler)
    
    # Performance logging
    if config.get('performance', {}).get('enabled', True):
        perf_logger = setup_performance_logger(config.get('performance', {}))
    
    # Set specific logger levels
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('matplotlib').setLevel(logging.WARNING)
    
    root_logger.info("Logger initialized")
    
    return root_logger


def setup_performance_logger(config: Dict[str, Any]) -> logging.Logger:
    """Setup performance-specific logger"""
    perf_logger = logging.getLogger('performance')
    perf_logger.setLevel(logging.DEBUG)
    
    # Create performance log file
    perf_file = 'logs/performance.log'
    Path(perf_file).parent.mkdir(parents=True, exist_ok=True)
    
    handler = logging.handlers.RotatingFileHandler(
        filename=perf_file,
        maxBytes=50 * 1024 * 1024,
        backupCount=5,
    )
    
    handler.setFormatter(JSONFormatter())
    perf_logger.addHandler(handler)
    
    return perf_logger


def log_performance(func_name: str, latency_ms: float, **kwargs):
    """Log performance metrics"""
    perf_logger = logging.getLogger('performance')
    
    perf_logger.info(
        f"Performance metric",
        extra={
            'extra_data': {
                'function': func_name,
                'latency_ms': latency_ms,
                **kwargs
            }
        }
    )


class LoggerContext:
    """Context manager for logging"""
    
    def __init__(self, operation: str, logger: Optional[logging.Logger] = None):
        self.operation = operation
        self.logger = logger or logging.getLogger()
        self.start_time = None
    
    def __enter__(self):
        self.start_time = datetime.now()
        self.logger.info(f"Starting: {self.operation}")
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        elapsed = (datetime.now() - self.start_time).total_seconds()
        
        if exc_type:
            self.logger.error(
                f"Failed: {self.operation} after {elapsed:.2f}s - {exc_val}"
            )
        else:
            self.logger.info(
                f"Completed: {self.operation} in {elapsed:.2f}s"
            )


# ============================================================================
# ADVANCED LOGGING FEATURES
# ============================================================================

class BufferedHandler(logging.Handler):
    """Buffer log records and flush periodically or when buffer is full"""
    
    def __init__(self, target_handler: logging.Handler, capacity: int = 100, 
                 flush_interval: float = 5.0):
        super().__init__()
        self.target_handler = target_handler
        self.capacity = capacity
        self.flush_interval = flush_interval
        self.buffer = []
        self.last_flush = time.time()
        self.lock = threading.Lock()
        
        # Start flush thread
        self.flush_thread = threading.Thread(target=self._auto_flush, daemon=True)
        self.flush_thread.start()
    
    def emit(self, record):
        with self.lock:
            self.buffer.append(record)
            
            # Flush if buffer is full
            if len(self.buffer) >= self.capacity:
                self.flush()
    
    def flush(self):
        with self.lock:
            for record in self.buffer:
                self.target_handler.emit(record)
            self.buffer.clear()
            self.last_flush = time.time()
    
    def _auto_flush(self):
        while True:
            time.sleep(self.flush_interval)
            if time.time() - self.last_flush >= self.flush_interval:
                self.flush()


class LogAggregator:
    """Aggregate and summarize logs"""
    
    def __init__(self, window_size: int = 100):
        self.window_size = window_size
        self.records = deque(maxlen=window_size)
        self.stats = defaultdict(int)
        self.lock = threading.Lock()
    
    def add_record(self, record: logging.LogRecord):
        with self.lock:
            self.records.append(record)
            self.stats[record.levelname] += 1
    
    def get_summary(self) -> Dict[str, Any]:
        with self.lock:
            return {
                'total_logs': len(self.records),
                'by_level': dict(self.stats),
                'error_rate': self.stats.get('ERROR', 0) / max(len(self.records), 1),
                'recent_errors': [
                    {'message': r.getMessage(), 'time': r.created}
                    for r in list(self.records)[-10:]
                    if r.levelno >= logging.ERROR
                ]
            }
    
    def clear(self):
        with self.lock:
            self.records.clear()
            self.stats.clear()


class MetricsLogger:
    """Track and log application metrics"""
    
    def __init__(self):
        self.metrics = defaultdict(list)
        self.counters = defaultdict(int)
        self.timers = {}
        self.lock = threading.Lock()
    
    def record_metric(self, name: str, value: float, tags: Optional[Dict] = None):
        """Record a metric value"""
        with self.lock:
            self.metrics[name].append({
                'value': value,
                'timestamp': time.time(),
                'tags': tags or {}
            })
    
    def increment_counter(self, name: str, value: int = 1):
        """Increment a counter"""
        with self.lock:
            self.counters[name] += value
    
    def start_timer(self, name: str):
        """Start a timer"""
        self.timers[name] = time.time()
    
    def stop_timer(self, name: str) -> Optional[float]:
        """Stop a timer and record the duration"""
        if name in self.timers:
            duration = time.time() - self.timers[name]
            self.record_metric(f"{name}_duration", duration)
            del self.timers[name]
            return duration
        return None
    
    def get_metrics(self, name: Optional[str] = None) -> Dict[str, Any]:
        """Get metric statistics"""
        with self.lock:
            if name:
                values = [m['value'] for m in self.metrics.get(name, [])]
                if values:
                    return {
                        'count': len(values),
                        'sum': sum(values),
                        'avg': sum(values) / len(values),
                        'min': min(values),
                        'max': max(values)
                    }
                return {}
            else:
                return {
                    name: self.get_metrics(name)
                    for name in self.metrics.keys()
                }
    
    def get_counters(self) -> Dict[str, int]:
        """Get all counter values"""
        with self.lock:
            return dict(self.counters)
    
    def reset(self):
        """Reset all metrics"""
        with self.lock:
            self.metrics.clear()
            self.counters.clear()
            self.timers.clear()


class StructuredLogger:
    """Wrapper for structured logging with automatic context"""
    
    def __init__(self, name: str, context: Optional[Dict[str, Any]] = None):
        self.logger = logging.getLogger(name)
        self.context = context or {}
    
    def _add_context(self, extra: Optional[Dict] = None) -> Dict:
        """Add context to log extra data"""
        combined = self.context.copy()
        if extra:
            combined.update(extra)
        return {'extra_data': combined}
    
    def debug(self, message: str, **kwargs):
        self.logger.debug(message, extra=self._add_context(kwargs))
    
    def info(self, message: str, **kwargs):
        self.logger.info(message, extra=self._add_context(kwargs))
    
    def warning(self, message: str, **kwargs):
        self.logger.warning(message, extra=self._add_context(kwargs))
    
    def error(self, message: str, **kwargs):
        self.logger.error(message, extra=self._add_context(kwargs))
    
    def critical(self, message: str, **kwargs):
        self.logger.critical(message, extra=self._add_context(kwargs))
    
    def with_context(self, **kwargs) -> 'StructuredLogger':
        """Create a new logger with additional context"""
        new_context = self.context.copy()
        new_context.update(kwargs)
        return StructuredLogger(self.logger.name, new_context)


def setup_audit_logger(audit_file: str = 'logs/audit.log') -> logging.Logger:
    """Setup audit logger for security events"""
    audit_logger = logging.getLogger('audit')
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False
    
    # Create audit log directory
    Path(audit_file).parent.mkdir(parents=True, exist_ok=True)
    
    # Use rotating file handler
    handler = logging.handlers.RotatingFileHandler(
        filename=audit_file,
        maxBytes=100 * 1024 * 1024,  # 100MB
        backupCount=50,
    )
    
    # Use JSON formatter for audit logs
    handler.setFormatter(JSONFormatter(include_hostname=True, include_process=True))
    audit_logger.addHandler(handler)
    
    return audit_logger


def setup_error_handler(email_config: Optional[Dict[str, Any]] = None) -> Optional[logging.Handler]:
    """Setup email handler for critical errors"""
    if not email_config or not email_config.get('enabled', False):
        return None
    
    try:
        handler = logging.handlers.SMTPHandler(
            mailhost=(email_config['smtp_host'], email_config.get('smtp_port', 587)),
            fromaddr=email_config['from_addr'],
            toaddrs=email_config['to_addrs'],
            subject=email_config.get('subject', 'Application Error'),
            credentials=(email_config.get('username'), email_config.get('password')),
            secure=()
        )
        handler.setLevel(logging.ERROR)
        return handler
    except Exception as e:
        logging.getLogger(__name__).warning(f"Failed to setup email handler: {e}")
        return None


def setup_syslog_handler(syslog_config: Optional[Dict[str, Any]] = None) -> Optional[logging.Handler]:
    """Setup syslog handler for centralized logging"""
    if not syslog_config or not syslog_config.get('enabled', False):
        return None
    
    try:
        handler = logging.handlers.SysLogHandler(
            address=(syslog_config['host'], syslog_config.get('port', 514))
        )
        handler.setLevel(logging.INFO)
        return handler
    except Exception as e:
        logging.getLogger(__name__).warning(f"Failed to setup syslog handler: {e}")
        return None


def configure_module_loggers(module_levels: Dict[str, str]):
    """Configure log levels for specific modules"""
    for module_name, level in module_levels.items():
        logger = logging.getLogger(module_name)
        logger.setLevel(getattr(logging, level.upper()))


def get_logger_statistics() -> Dict[str, Any]:
    """Get statistics about current logging configuration"""
    root_logger = logging.getLogger()
    
    stats = {
        'root_level': logging.getLevelName(root_logger.level),
        'handlers': [
            {
                'type': type(h).__name__,
                'level': logging.getLevelName(h.level),
                'formatter': type(h.formatter).__name__ if h.formatter else None
            }
            for h in root_logger.handlers
        ],
        'logger_count': len(logging.Logger.manager.loggerDict),
        'top_loggers': list(logging.Logger.manager.loggerDict.keys())[:20]
    }
    
    return stats


def cleanup_old_logs(log_dir: str, days_to_keep: int = 30):
    """Clean up old log files"""
    log_path = Path(log_dir)
    if not log_path.exists():
        return
    
    cutoff_time = time.time() - (days_to_keep * 86400)
    cleaned_count = 0
    
    for log_file in log_path.glob('*.log*'):
        if log_file.stat().st_mtime < cutoff_time:
            try:
                log_file.unlink()
                cleaned_count += 1
            except Exception as e:
                logging.getLogger(__name__).warning(f"Failed to delete {log_file}: {e}")
    
    if cleaned_count > 0:
        logging.getLogger(__name__).info(f"Cleaned up {cleaned_count} old log files")


def create_logger_with_context(name: str, **context) -> StructuredLogger:
    """Create a structured logger with context"""
    return StructuredLogger(name, context)


# Global metrics logger instance
_metrics_logger = MetricsLogger()

def get_metrics_logger() -> MetricsLogger:
    """Get global metrics logger instance"""
    return _metrics_logger
