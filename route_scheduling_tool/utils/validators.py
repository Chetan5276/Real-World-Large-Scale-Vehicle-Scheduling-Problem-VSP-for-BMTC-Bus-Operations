"""
Input validation utilities.
"""

import re
from typing import Tuple, Optional
import logging

from pathlib import Path
import sys
from datetime import datetime

# Add project root to path for pipeline imports
current_file = Path(__file__)
project_root = current_file.parent.parent.parent
sys.path.insert(0, str(project_root))

# Import config using relative import
import importlib.util
config_path = current_file.parent.parent / 'config' / 'ui_config.py'
spec = importlib.util.spec_from_file_location("ui_config", config_path)
ui_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_config)
Constants = ui_config.Constants

logger = logging.getLogger(__name__)


def validate_route_query(query: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate and sanitize route query input.
    
    Args:
        query: User input string for route query
        
    Returns:
        Tuple of (is_valid: bool, sanitized_query: str, error_message: Optional[str])
        - is_valid: True if query is valid
        - sanitized_query: Cleaned and sanitized query string
        - error_message: Error message if validation fails, None otherwise
    """
    if not query:
        return True, "", None
    
    # Remove leading/trailing whitespace
    sanitized = query.strip()
    
    # Check length
    if len(sanitized) > Constants.MAX_QUERY_LENGTH:
        sanitized = sanitized[:Constants.MAX_QUERY_LENGTH]
        return False, sanitized, f"Query too long. Maximum {Constants.MAX_QUERY_LENGTH} characters allowed. Query truncated."
    
    # Remove potentially dangerous characters
    dangerous_patterns = [
        r'[<>"\']',  # HTML/script injection
        r'[;{}]',    # Code injection
        r'[\\\/]',   # Path traversal
    ]
    
    original_sanitized = sanitized
    for pattern in dangerous_patterns:
        sanitized = re.sub(pattern, '', sanitized)
    
    # Log if dangerous characters were removed
    if sanitized != original_sanitized:
        logger.warning(f"Removed dangerous characters from route query: '{query}' -> '{sanitized}'")
    
    # Check minimum length
    if len(sanitized) == 0:
        return False, "", "Route query cannot be empty after sanitization."
    
    # Check if query contains only valid characters
    if not re.match(r'^[a-zA-Z0-9\s\-_]+$', sanitized):
        return False, sanitized, "Route query contains invalid characters. Only letters, numbers, spaces, hyphens, and underscores are allowed."
    
    return True, sanitized, None


def validate_departure_time_range(
    departure_time: str,
    schedule_types: list,
    schedule_timing: dict
) -> Tuple[bool, Optional[str]]:
    """
    Validate departure time is within schedule time range.
    
    Args:
        departure_time: Departure time string (HH:MM:SS)
        schedule_types: List of schedule type names
        schedule_timing: Dictionary mapping schedule types to timing info
        
    Returns:
        Tuple of (is_valid: bool, error_message: Optional[str])
    """
    try:
        departure_time_obj = datetime.strptime(departure_time, Constants.TIME_FORMAT).time()
        time_within_range = False
        
        for schedule_type in schedule_types:
            if schedule_type in schedule_timing:
                start_time_str = schedule_timing[schedule_type]["start_time"]
                end_time_str = schedule_timing[schedule_type]["end_time"]
                
                start_time_obj = datetime.strptime(start_time_str, Constants.TIME_FORMAT).time()
                end_time_obj = datetime.strptime(end_time_str, Constants.TIME_FORMAT).time()
                
                if start_time_obj <= departure_time_obj <= end_time_obj:
                    time_within_range = True
                    break
        
        if not time_within_range and schedule_types:
            schedule_list = ", ".join(schedule_types)
            return False, f"Departure time '{departure_time}' is out of the specified time range for schedule type(s): {schedule_list}."
        
        return True, None
        
    except ValueError as e:
        return False, f"Invalid time format: {str(e)}"
    except Exception as e:
        logger.error(f"Error validating departure time: {e}", exc_info=True)
        return False, f"Error validating departure time: {str(e)}"

