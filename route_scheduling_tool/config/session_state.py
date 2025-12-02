"""
Session State Management.

Centralized management of Streamlit session state to prevent key collisions
and ensure consistent state handling.
"""

from typing import List, Dict, Optional, Any
import streamlit as st


class SessionStateManager:
    """
    Centralized session state management for Route Scheduling Tool.
    
    Provides type-safe access to session state with consistent key naming.
    Prevents key collisions and makes state management more maintainable.
    """
    
    # Key prefixes
    PREFIX_SCHEDULE_TYPES = 'selected_schedule_types_'
    PREFIX_FLEET_SIZES = 'fleet_sizes_'
    PREFIX_MATCHED_ROUTE = 'matched_route_id_'
    
    @staticmethod
    def get_schedule_types_key(route: str) -> str:
        """Get session state key for schedule types."""
        return f'{SessionStateManager.PREFIX_SCHEDULE_TYPES}{route}'
    
    @staticmethod
    def get_schedule_types(route: str) -> List[str]:
        """
        Get selected schedule types for a route.
        
        Args:
            route: Route identifier
            
        Returns:
            List of selected schedule types, empty list if not set
        """
        key = SessionStateManager.get_schedule_types_key(route)
        value = st.session_state.get(key, [])
        return value if isinstance(value, list) else []
    
    @staticmethod
    def set_schedule_types(route: str, types: List[str]) -> None:
        """
        Set selected schedule types for a route.
        
        Args:
            route: Route identifier
            types: List of schedule type names
        """
        key = SessionStateManager.get_schedule_types_key(route)
        st.session_state[key] = types
    
    @staticmethod
    def get_fleet_sizes_key(route: str, schedule_types: Optional[List[str]] = None) -> str:
        """Get session state key for fleet sizes."""
        if schedule_types:
            schedule_str = "_".join(sorted(schedule_types))
            return f'{SessionStateManager.PREFIX_FLEET_SIZES}{route}_{schedule_str}'
        return f'{SessionStateManager.PREFIX_FLEET_SIZES}{route}'
    
    @staticmethod
    def get_fleet_sizes(route: str, schedule_types: Optional[List[str]] = None) -> Optional[Dict[str, int]]:
        """
        Get cached fleet sizes for a route.
        
        Args:
            route: Route identifier
            schedule_types: Optional list of schedule types
            
        Returns:
            Dictionary mapping depot names to fleet sizes, or None if not cached
        """
        key = SessionStateManager.get_fleet_sizes_key(route, schedule_types)
        return st.session_state.get(key)
    
    @staticmethod
    def set_fleet_sizes(route: str, fleet_sizes: Dict[str, int], schedule_types: Optional[List[str]] = None) -> None:
        """
        Cache fleet sizes for a route.
        
        Args:
            route: Route identifier
            fleet_sizes: Dictionary mapping depot names to fleet sizes
            schedule_types: Optional list of schedule types
        """
        key = SessionStateManager.get_fleet_sizes_key(route, schedule_types)
        st.session_state[key] = fleet_sizes
    
    @staticmethod
    def get_matched_route_key(direction: str) -> str:
        """Get session state key for matched route ID."""
        return f'{SessionStateManager.PREFIX_MATCHED_ROUTE}{direction.lower()}'
    
    @staticmethod
    def get_matched_route(direction: str) -> Optional[str]:
        """
        Get matched route ID for a direction.
        
        Args:
            direction: 'up' or 'down'
            
        Returns:
            Matched route ID or None
        """
        key = SessionStateManager.get_matched_route_key(direction)
        return st.session_state.get(key)
    
    @staticmethod
    def set_matched_route(direction: str, route_id: str) -> None:
        """
        Set matched route ID for a direction.
        
        Args:
            direction: 'up' or 'down'
            route_id: Matched route identifier
        """
        key = SessionStateManager.get_matched_route_key(direction)
        st.session_state[key] = route_id
    
    @staticmethod
    def get_vsp_parameter(param_name: str, default: Any = None) -> Any:
        """
        Get a VSP parameter from session state.
        
        Args:
            param_name: Parameter name (e.g., 'base_inter_departure_time')
            default: Default value if not set
            
        Returns:
            Parameter value or default
        """
        return st.session_state.get(param_name, default)
    
    @staticmethod
    def set_vsp_parameter(param_name: str, value: Any) -> None:
        """
        Set a VSP parameter in session state.
        
        Args:
            param_name: Parameter name
            value: Parameter value
        """
        st.session_state[param_name] = value
    
    @staticmethod
    def clear_route_state(route: str) -> None:
        """
        Clear all session state related to a specific route.
        
        Args:
            route: Route identifier
        """
        keys_to_remove = []
        for key in st.session_state.keys():
            if key.startswith(f'{SessionStateManager.PREFIX_SCHEDULE_TYPES}{route}') or \
               key.startswith(f'{SessionStateManager.PREFIX_FLEET_SIZES}{route}'):
                keys_to_remove.append(key)
        
        for key in keys_to_remove:
            if key in st.session_state:
                del st.session_state[key]
    
    @staticmethod
    def initialize_defaults() -> None:
        """Initialize default session state values."""
        defaults = {
            'base_inter_departure_time': 15,
            'extra_vehicles': 0,
            'dedication_threshold': 0.60,
            'mandatory_trips': [],
            'interval_adjustments': {
                "NonPeak1": 0,
                "MorningPeak": 0,
                "InterPeak": 0,
                "EveningPeak": 0,
                "NonPeak2": 0
            },
            'run_vsp': False
        }
        
        for key, value in defaults.items():
            if key not in st.session_state:
                st.session_state[key] = value

