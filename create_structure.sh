#!/bin/bash

# Create all directories without numbers
mkdir -p gui_interface/{components,dashboard,windows,assets/themes}
mkdir -p core_system
mkdir -p vision_system
mkdir -p intelligence_core/{mines_prediction_engine,pattern_recognition,probability_system,fraud_detection}
mkdir -p stealth_system
mkdir -p strategy_system
mkdir -p data_storage
mkdir -p performance_optimization
mkdir -p utils_config
mkdir -p tests

# Create __init__.py files for all Python packages
touch gui_interface/__init__.py
touch gui_interface/components/__init__.py
touch gui_interface/dashboard/__init__.py
touch gui_interface/windows/__init__.py

touch core_system/__init__.py
touch vision_system/__init__.py

touch intelligence_core/__init__.py
touch intelligence_core/mines_prediction_engine/__init__.py
touch intelligence_core/pattern_recognition/__init__.py
touch intelligence_core/probability_system/__init__.py
touch intelligence_core/fraud_detection/__init__.py

touch stealth_system/__init__.py
touch strategy_system/__init__.py
touch data_storage/__init__.py
touch performance_optimization/__init__.py
touch utils_config/__init__.py
touch tests/__init__.py

echo "✅ Directory structure created successfully!"
