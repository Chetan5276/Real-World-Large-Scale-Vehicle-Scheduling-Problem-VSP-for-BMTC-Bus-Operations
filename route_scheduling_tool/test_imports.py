#!/usr/bin/env python3
"""
Test script to verify all imports work correctly.
Run this before starting the Streamlit app to check for import issues.
"""

import sys
from pathlib import Path

# Add project root to path
current_dir = Path(__file__).parent
project_root = current_dir.parent
sys.path.insert(0, str(project_root))

print("Testing imports...")

try:
    # Test config imports
    import importlib.util
    
    config_path = current_dir / 'config' / 'ui_config.py'
    spec = importlib.util.spec_from_file_location("ui_config", config_path)
    ui_config_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui_config_module)
    print("✓ Config module imported")
    
    session_state_path = current_dir / 'config' / 'session_state.py'
    spec = importlib.util.spec_from_file_location("session_state", session_state_path)
    session_state_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(session_state_module)
    print("✓ SessionStateManager imported")
    
    # Test utils imports
    data_loader_path = current_dir / 'utils' / 'data_loader.py'
    spec = importlib.util.spec_from_file_location("data_loader", data_loader_path)
    data_loader_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(data_loader_module)
    print("✓ Data loader module imported")
    
    validators_path = current_dir / 'utils' / 'validators.py'
    spec = importlib.util.spec_from_file_location("validators", validators_path)
    validators_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validators_module)
    print("✓ Validators module imported")
    
    # Test handlers imports
    route_handler_path = current_dir / 'handlers' / 'route_handler.py'
    spec = importlib.util.spec_from_file_location("route_handler", route_handler_path)
    route_handler_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(route_handler_module)
    print("✓ RouteHandler imported")
    
    vsp_handler_path = current_dir / 'handlers' / 'vsp_handler.py'
    spec = importlib.util.spec_from_file_location("vsp_handler", vsp_handler_path)
    vsp_handler_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vsp_handler_module)
    print("✓ VSPHandler imported")
    
    print("\n✅ All imports successful! You can now run the Streamlit app.")
    
except Exception as e:
    print(f"\n❌ Import error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

