"""
Validation handling logic.
"""

from typing import List, Dict, Tuple, Optional
from datetime import datetime
import streamlit as st
import logging

from pathlib import Path
import sys

# Add project root to path for pipeline imports
current_file = Path(__file__)
project_root = current_file.parent.parent.parent
sys.path.insert(0, str(project_root))

from pipelines.data_pipeline_config import SCHEDULE_TIMING

# Import utils using relative import
import importlib.util
validators_path = current_file.parent.parent / 'utils' / 'validators.py'
spec = importlib.util.spec_from_file_location("validators", validators_path)
validators_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validators_module)
validate_route_query = validators_module.validate_route_query
validate_departure_time_range = validators_module.validate_departure_time_range

# Import config using relative import
config_path = current_file.parent.parent / 'config' / 'ui_config.py'
spec = importlib.util.spec_from_file_location("ui_config", config_path)
ui_config_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_config_module)
Constants = ui_config_module.Constants

logger = logging.getLogger(__name__)


class ValidationHandler:
    """Handles input validation."""
    
    @staticmethod
    def validate_mandatory_trip(
        direction: str,
        departure_time: str,
        duration: int,
        depot: str,
        selected_route: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Validate mandatory trip input.
        
        Args:
            direction: Trip direction (UP/DOWN)
            departure_time: Departure time (HH:MM:SS)
            duration: Duration in minutes
            depot: Depot identifier
            selected_route: Optional route identifier for schedule timing validation
            
        Returns:
            Tuple of (is_valid: bool, error_message: Optional[str])
        """
        # Validate depot
        if depot == "Select":
            return False, "Please select a depot from the dropdown menu."
        
        # Validate time format
        try:
            time_parts = departure_time.split(':')
            if len(time_parts) != 3:
                return False, "Invalid time format. Please use HH:MM:SS (e.g., 09:15:00)"
            
            hour, minute, second = map(int, time_parts)
            if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
                return False, "Invalid time range. Hours must be 0-23, minutes and seconds must be 0-59."
        except ValueError:
            return False, "Invalid time format. Please use HH:MM:SS (e.g., 09:15:00)"
        
        # Validate duration
        if duration < Constants.MIN_DURATION_MINUTES:
            return False, f"Duration must be at least {Constants.MIN_DURATION_MINUTES} minutes."
        if duration > Constants.MAX_DURATION_MINUTES:
            return False, f"Duration cannot exceed {Constants.MAX_DURATION_MINUTES} minutes."
        
        # Validate departure time is within schedule range
        if selected_route:
            # Import SessionStateManager using relative import
            import importlib.util
            session_state_path = Path(__file__).parent.parent / 'config' / 'session_state.py'
            spec = importlib.util.spec_from_file_location("session_state", session_state_path)
            session_state_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(session_state_module)
            SessionStateManager = session_state_module.SessionStateManager
            schedule_types = SessionStateManager.get_schedule_types(selected_route)
            
            if schedule_types:
                is_valid, error_msg = validate_departure_time_range(
                    departure_time,
                    schedule_types,
                    SCHEDULE_TIMING
                )
                if not is_valid:
                    return False, f"**Out of specified time range:** {error_msg}"
        
        return True, None
    
    @staticmethod
    def validate_route_selection(route: Optional[str]) -> Tuple[bool, Optional[str]]:
        """
        Validate route selection.
        
        Args:
            route: Route identifier
            
        Returns:
            Tuple of (is_valid: bool, error_message: Optional[str])
        """
        if not route:
            return False, "Please select a route from Route Master."
        return True, None

