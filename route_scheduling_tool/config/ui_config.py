"""
UI Configuration Constants.

All UI-related constants, magic numbers, and configuration values.
"""

from typing import Dict


class Constants:
    """Application constants."""
    
    # Route Master Excel file parsing
    ROUTE_MASTER_SKIP_ROWS = 7
    ROUTE_MASTER_SKIP_FOOTER = 2
    ROUTE_MASTER_COLUMN_INDEX = 1  # Second column (0-indexed)
    
    # Input validation
    MAX_QUERY_LENGTH = 50
    MAX_MANDATORY_TRIPS = 100
    MAX_DURATION_MINUTES = 300
    MIN_DURATION_MINUTES = 0
    
    # VSP Parameters defaults
    DEFAULT_BASE_INTER_DEPARTURE_TIME = 15
    MIN_BASE_INTER_DEPARTURE_TIME = 5
    MAX_BASE_INTER_DEPARTURE_TIME = 60
    
    DEFAULT_EXTRA_VEHICLES = 0
    MIN_EXTRA_VEHICLES = 0
    MAX_EXTRA_VEHICLES = 20
    
    DEFAULT_DEDICATION_THRESHOLD = 0.60
    MIN_DEDICATION_THRESHOLD = 0.0
    MAX_DEDICATION_THRESHOLD = 1.0
    
    # Interval adjustments
    MIN_INTERVAL_ADJUSTMENT = -50
    MAX_INTERVAL_ADJUSTMENT = 100
    INTERVAL_ADJUSTMENT_STEP = 5
    
    # Table display
    DEFAULT_TABLE_HEIGHT = 200
    MAX_TABLE_ROWS_DISPLAY = 10
    TABLE_ROW_HEIGHT = 35
    
    # Sidebar
    SIDEBAR_WIDTH = "26.25rem"
    
    # Time format
    TIME_FORMAT = "%H:%M:%S"
    DATE_FORMAT = "%Y-%m-%d"
    
    # Gantt chart
    MIN_GANTT_HEIGHT = 600
    MAX_GANTT_HEIGHT = 2000
    GANTT_ROW_HEIGHT = 20
    GANTT_VEHICLE_ROW_HEIGHT = 35


class UIConfig:
    """UI styling and display configuration."""
    
    # Color maps for visualizations
    COLOR_MAP = {
        "Regular-UP": "steelblue",
        "Regular-DOWN": "indianred",
        "Mandatory-UP": "limegreen",
        "Mandatory-DOWN": "gold",
        "Pull-out": "darkgreen",
        "Pull-in": "darkorange"
    }
    
    # Period display information
    PERIOD_INFO: Dict[str, Dict[str, str]] = {
        "NonPeak1": {
            "display_name": "Early Morning (Midnight - 7:00 AM)",
            "time_range": "00:00 - 06:59",
            "description": "Low demand period"
        },
        "MorningPeak": {
            "display_name": "Morning Peak (7:00 AM - 11:00 AM)",
            "time_range": "07:00 - 10:59",
            "description": "High demand - commuter rush"
        },
        "InterPeak": {
            "display_name": "Midday (11:00 AM - 4:30 PM)",
            "time_range": "11:00 - 16:29",
            "description": "Moderate demand period"
        },
        "EveningPeak": {
            "display_name": "Evening Peak (4:30 PM - 9:00 PM)",
            "time_range": "16:30 - 20:59",
            "description": "High demand - evening rush"
        },
        "NonPeak2": {
            "display_name": "Late Night (9:00 PM - Midnight)",
            "time_range": "21:00 - 23:59",
            "description": "Low demand period"
        }
    }
    
    # Default schedule timing (fallback)
    DEFAULT_START_TIME = "07:00:00"
    DEFAULT_END_TIME = "18:00:00"

