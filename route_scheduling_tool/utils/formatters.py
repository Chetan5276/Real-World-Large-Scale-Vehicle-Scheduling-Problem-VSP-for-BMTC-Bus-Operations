"""
Data formatting utilities.
"""

from typing import Optional
from datetime import datetime, time


def format_time_range(start_time: str, end_time: str) -> str:
    """
    Format time range for display.
    
    Args:
        start_time: Start time string (HH:MM:SS)
        end_time: End time string (HH:MM:SS)
        
    Returns:
        Formatted time range string
    """
    try:
        # Extract just HH:MM for display
        start = start_time[:5] if len(start_time) >= 5 else start_time
        end = end_time[:5] if len(end_time) >= 5 else end_time
        return f"{start} - {end}"
    except:
        return f"{start_time} - {end_time}"


def format_percentage(value: float, decimals: int = 0) -> str:
    """
    Format percentage value for display.
    
    Args:
        value: Percentage value (0.0 to 1.0 or 0 to 100)
        decimals: Number of decimal places
        
    Returns:
        Formatted percentage string
    """
    # If value is between 0 and 1, assume it's a fraction
    if 0 <= value <= 1:
        value = value * 100
    
    symbol = "+" if value > 0 else ""
    return f"{symbol}{value:.{decimals}f}%"


def format_depot_name(depot: str) -> str:
    """
    Format depot name for display.
    
    Args:
        depot: Depot identifier (e.g., "Depot-08")
        
    Returns:
        Formatted depot name
    """
    return depot.replace("Depot-", "Depot ")


def format_datetime_for_display(dt: datetime) -> str:
    """
    Format datetime for display in tables/charts.
    
    Args:
        dt: Datetime object
        
    Returns:
        Formatted datetime string
    """
    return dt.strftime("%Y-%m-%d %H:%M:%S")

