"""
Data loading utilities with caching and error handling.
"""

from pathlib import Path
from typing import Tuple, Optional, List
import pandas as pd
import streamlit as st
import logging

from pathlib import Path
import sys

# Add project root to path for pipeline imports
current_file = Path(__file__)
project_root = current_file.parent.parent.parent
sys.path.insert(0, str(project_root))

from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS

# Import config using relative import
import importlib.util
config_path = current_file.parent.parent / 'config' / 'ui_config.py'
spec = importlib.util.spec_from_file_location("ui_config", config_path)
ui_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_config)
Constants = ui_config.Constants

logger = logging.getLogger(__name__)


@st.cache_data(ttl=3600)  # Cache for 1 hour
def load_route_master() -> Optional[pd.DataFrame]:
    """
    Load route master Excel file with caching.
    
    Returns:
        DataFrame with route master data, or None if loading fails
    """
    try:
        route_master_path = DEFAULT_DATA_PATHS.get('route_master')
        if not route_master_path or not Path(route_master_path).exists():
            logger.warning(f"Route Master file not found at: {route_master_path}")
            return None
        
        route_master = pd.read_excel(
            route_master_path,
            skiprows=Constants.ROUTE_MASTER_SKIP_ROWS,
            skipfooter=Constants.ROUTE_MASTER_SKIP_FOOTER
        )
        
        # Change the second column name to 'Route Number'
        cols = route_master.columns.tolist()
        if len(cols) > Constants.ROUTE_MASTER_COLUMN_INDEX:
            cols[Constants.ROUTE_MASTER_COLUMN_INDEX] = "Route Number"
            route_master.columns = cols
        
        logger.info(f"Route Master loaded: {len(route_master)} rows")
        return route_master
        
    except Exception as e:
        logger.error(f"Could not load route master: {e}", exc_info=True)
        return None


@st.cache_data(ttl=3600)  # Cache for 1 hour
def load_actual_trips() -> Optional[pd.DataFrame]:
    """
    Load actual trips CSV file with caching.
    
    Returns:
        DataFrame with actual trips data, or None if loading fails
    """
    try:
        actual_trips_path = DEFAULT_DATA_PATHS.get('actual_trips')
        if not actual_trips_path or not Path(actual_trips_path).exists():
            logger.warning(f"Actual trips file not found at: {actual_trips_path}")
            return None
        
        actual_trips = pd.read_csv(actual_trips_path)
        logger.info(f"Actual trips loaded: {len(actual_trips)} rows")
        return actual_trips
        
    except Exception as e:
        logger.error(f"Could not load actual trips: {e}", exc_info=True)
        return None


def check_data_files() -> Tuple[bool, List[Tuple[str, str]], str]:
    """
    Check if all required data files exist and provide specific error messages.
    
    Returns:
        Tuple of (all_files_exist: bool, missing_files: List[Tuple[description, path]], error_message: str)
    """
    missing_files = []
    file_descriptions = {
        'active_form4': 'Active Form IV Excel file',
        'gtfs_routes': 'GTFS routes.txt file',
        'gtfs_trips': 'GTFS trips.txt file',
        'gtfs_stop_times': 'GTFS stop_times.txt file',
        'gtfs_stops': 'GTFS stops.txt file'
    }
    
    for key, path in DEFAULT_DATA_PATHS.items():
        if key in file_descriptions:
            file_path = Path(path)
            if not file_path.exists():
                missing_files.append((file_descriptions[key], str(file_path)))
    
    if missing_files:
        error_msg = "**Missing Required Data Files:**\n\n"
        error_msg += "The following data files are required but not found:\n\n"
        for desc, path in missing_files:
            error_msg += f"- **{desc}**: `{path}`\n"
        error_msg += "\n**Please ensure all data files are present in the correct locations.**"
        return False, missing_files, error_msg
    
    return True, [], ""

