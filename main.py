#!/usr/bin/env python3
"""
Emon Intelligence Core - Main Entry Point
Version: 1.0.0
Author: Emon Intelligence Team
"""

import sys
import os
import argparse
import logging
import signal
import json
import traceback
from pathlib import Path
from typing import Optional, Dict, Any

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import PyQt6 components
try:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt, QThread, pyqtSignal
    PYQT_AVAILABLE = True
except ImportError:
    PYQT_AVAILABLE = False
    print("WARNING: PyQt6 not available. GUI mode will not work.")

# Import core components
from core_system.core_engine import CoreEngine
from core_system.orchestrator import Orchestrator
from utils_config.config_loader import ConfigLoader
from utils_config.logger_config import setup_logger

# Global variables
app: Optional[Any] = None
engine: Optional[CoreEngine] = None
main_window: Optional[Any] = None
config: Dict[str, Any] = {}
logger: Optional[logging.Logger] = None


class InitializationThread(QThread if PYQT_AVAILABLE else object):
    """Thread for initializing core components"""
    
    if PYQT_AVAILABLE:
        progress = pyqtSignal(int, str)
        finished = pyqtSignal(bool, str)
    
    def __init__(self, config: dict):
        if PYQT_AVAILABLE:
            super().__init__()
        self.config = config
        self.engine = None
        
    def run(self):
        """Initialize components in background"""
        try:
            # Step 1: Initialize logger
            if PYQT_AVAILABLE:
                self.progress.emit(10, "Initializing logger...")
            global logger
            logger = setup_logger(self.config['logging'])
            logger.info("=== Emon Intelligence Core Starting ===")
            
            # Step 2: Initialize Core Engine
            if PYQT_AVAILABLE:
                self.progress.emit(30, "Initializing Core Engine...")
            self.engine = CoreEngine(self.config)
            
            # Step 3: Validate initialization
            if PYQT_AVAILABLE:
                self.progress.emit(50, "Validating components...")
            if not self.engine.validate():
                raise RuntimeError("Core Engine validation failed")
            
            # Step 4: Load ML models
            if PYQT_AVAILABLE:
                self.progress.emit(70, "Loading ML models...")
            models_loaded = self.engine.intelligence_core.load_all_models()
            if not models_loaded:
                logger.warning("Failed to load ML models - using fallback mode")
            
            # Step 5: Connect to database
            if PYQT_AVAILABLE:
                self.progress.emit(85, "Connecting to database...")
            if not self.engine.database_manager.connect():
                raise RuntimeError("Database connection failed")
            
            # Step 6: Initialize cache
            if PYQT_AVAILABLE:
                self.progress.emit(95, "Initializing cache...")
            self.engine.cache_manager.load_from_disk()
            
            # Success
            if PYQT_AVAILABLE:
                self.progress.emit(100, "Initialization complete!")
                self.finished.emit(True, "System ready")
            
        except Exception as e:
            error_msg = f"Initialization failed: {str(e)}"
            if logger:
                logger.error(error_msg, exc_info=True)
            if PYQT_AVAILABLE:
                self.finished.emit(False, error_msg)


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Emon Intelligence Core v1.0.0',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument(
        '--mode',
        choices=['gui', 'headless', 'test'],
        default='gui',
        help='Execution mode (default: gui)'
    )
    
    parser.add_argument(
        '--config',
        type=str,
        default='config.yaml',
        help='Path to configuration file (default: config.yaml)'
    )
    
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug mode'
    )
    
    parser.add_argument(
        '--no-gpu',
        action='store_true',
        help='Disable GPU acceleration'
    )
    
    parser.add_argument(
        '--session',
        type=str,
        help='Resume from session ID'
    )
    
    parser.add_argument(
        '--export',
        action='store_true',
        help='Export session data'
    )
    
    parser.add_argument(
        '--health',
        action='store_true',
        help='Run health check and exit'
    )
    
    return parser.parse_args()


def load_configuration(config_path: str) -> Dict[str, Any]:
    """Load configuration from file"""
    try:
        loader = ConfigLoader()
        config = loader.load(config_path)
        
        # Validate required sections
        required_sections = [
            'engine', 'models', 'database', 
            'logging', 'gui', 'strategy'
        ]
        
        for section in required_sections:
            if section not in config:
                raise ValueError(f"Missing required config section: {section}")
        
        return config
        
    except Exception as e:
        print(f"ERROR: Failed to load configuration: {e}")
        sys.exit(1)


def signal_handler(sig, frame):
    """Handle shutdown signals"""
    global engine, app, logger
    
    if logger:
        logger.info("Shutdown signal received")
    
    print("\n⚠️  Shutting down gracefully...")
    
    # Shutdown engine
    if engine:
        engine.shutdown()
    
    # Quit application
    if app:
        app.quit()
    
    sys.exit(0)


def run_health_check(config: dict) -> bool:
    """Run system health check"""
    print("🔍 Running health check...")
    
    checks = {
        "Python Version": sys.version_info >= (3, 8),
        "PyQt6 Import": PYQT_AVAILABLE,
        "Config Loaded": bool(config),
        "Models Directory": Path("models").exists(),
        "Data Directory": Path("data").exists(),
    }
    
    # Try importing critical modules
    try:
        import torch
        checks["PyTorch Import"] = True
        checks["CUDA Available"] = torch.cuda.is_available()
    except ImportError:
        checks["PyTorch Import"] = False
        checks["CUDA Available"] = False
        
    try:
        import numpy
        checks["NumPy Import"] = True
    except ImportError:
        checks["NumPy Import"] = False
    
    # Print results
    print("\n📊 Health Check Results:")
    print("-" * 40)
    
    all_passed = True
    for check, passed in checks.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{check:.<30} {status}")
        if not passed:
            all_passed = False
    
    print("-" * 40)
    print(f"Overall: {'✅ HEALTHY' if all_passed else '⚠️ ISSUES FOUND'}")
    
    return all_passed


def run_gui_mode(config: dict, args: argparse.Namespace):
    """Run application in GUI mode"""
    global app, engine, main_window, logger
    
    if not PYQT_AVAILABLE:
        print("ERROR: PyQt6 is not installed. Cannot run GUI mode.")
        print("Install it with: pip install PyQt6")
        sys.exit(1)
    
    from gui_interface.windows.main_window import MainWindow
    
    # Create Qt Application
    app = QApplication(sys.argv)
    app.setApplicationName("Emon Intelligence Core")
    app.setOrganizationName("Emon Intelligence")
    
    # Set application style
    app.setStyle('Fusion')
    
    # Create main window
    main_window = MainWindow(config)
    
    # Create initialization thread
    init_thread = InitializationThread(config)
    
    # Connect signals
    def on_progress(value: int, message: str):
        main_window.update_loading_progress(value, message)
    
    def on_finished(success: bool, message: str):
        if success:
            global engine
            engine = init_thread.engine
            main_window.set_engine(engine)
            main_window.show_main_interface()
            logger.info("GUI mode started successfully")
        else:
            main_window.show_error(message)
            if logger:
                logger.error(f"Initialization failed: {message}")
    
    init_thread.progress.connect(on_progress)
    init_thread.finished.connect(on_finished)
    
    # Show window and start initialization
    main_window.show()
    main_window.show_loading_screen()
    init_thread.start()
    
    # Run application
    sys.exit(app.exec())


def run_headless_mode(config: dict, args: argparse.Namespace):
    """Run application in headless mode"""
    global engine, logger
    
    print("🤖 Starting in headless mode...")
    
    # Setup logger
    logger = setup_logger(config['logging'])
    logger.info("Starting headless mode")
    
    # Initialize engine
    print("Initializing Core Engine...")
    engine = CoreEngine(config)
    
    if not engine.validate():
        logger.error("Engine validation failed")
        sys.exit(1)
    
    # Start session
    session_id = engine.start_session({
        'bankroll': config['strategy']['initial_bankroll'],
        'mode': 'headless'
    })
    
    print(f"✅ Session started: {session_id}")
    print("System ready. Press Ctrl+C to stop.")
    
    # Keep running
    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down...")
        engine.shutdown()


def main():
    """Main entry point"""
    global config
    
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Parse arguments
    args = parse_arguments()
    
    # Load configuration
    config = load_configuration(args.config)
    
    # Apply command line overrides
    if args.debug:
        config['logging']['level'] = 'DEBUG'
    
    if args.no_gpu:
        config['models']['use_gpu'] = False
    
    # Run health check if requested
    if args.health:
        success = run_health_check(config)
        sys.exit(0 if success else 1)
    
    # Run based on mode
    try:
        if args.mode == 'gui':
            run_gui_mode(config, args)
        elif args.mode == 'headless':
            run_headless_mode(config, args)
        elif args.mode == 'test':
            print("Running tests...")
            import pytest
            sys.exit(pytest.main(['tests/', '-v']))
        
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        if config.get('logging', {}).get('level') == 'DEBUG':
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
