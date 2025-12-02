"""
Route handling and analysis logic.
"""

from typing import List, Dict, Optional
import pandas as pd
import streamlit as st
import logging

from pathlib import Path
import sys

# Add project root to path for pipeline imports
current_file = Path(__file__)
project_root = current_file.parent.parent.parent
sys.path.insert(0, str(project_root))

from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
from pipelines.data_analytics_pipeline import ScheduleClassifier
from pipelines.data_pipeline_config import DEDICATION_THRESHOLD

# Import SessionStateManager using relative import
import importlib.util
session_state_path = current_file.parent.parent / 'config' / 'session_state.py'
spec = importlib.util.spec_from_file_location("session_state", session_state_path)
session_state_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session_state_module)
SessionStateManager = session_state_module.SessionStateManager

logger = logging.getLogger(__name__)


class RouteHandler:
    """Handles route-related operations."""
    
    def __init__(self, preprocessor: ScheduleDataPreprocessor, schedule_trip_master: pd.DataFrame):
        """
        Initialize RouteHandler.
        
        Args:
            preprocessor: ScheduleDataPreprocessor instance
            schedule_trip_master: DataFrame with schedule trip master data
        """
        self.preprocessor = preprocessor
        self.schedule_trip_master = schedule_trip_master
    
    def analyze_route(
        self,
        route_prefix: str,
        schedule_types: Optional[List[str]] = None,
        progress_bar=None,
        status_text=None
    ) -> Optional[Dict]:
        """
        Analyze a specific route and return metrics.
        
        Args:
            route_prefix: Route prefix to analyze
            schedule_types: Optional list of schedule types to filter by
            progress_bar: Optional Streamlit progress bar
            status_text: Optional Streamlit status text element
            
        Returns:
            Dictionary with analysis results, or None on error
        """
        try:
            if status_text:
                status_text.text(f"Filtering trips for route {route_prefix}...")
            if progress_bar:
                progress_bar.progress(20)
            
            # Filter by Route Number
            route_trips = self.preprocessor.filter_by_route_number(
                self.schedule_trip_master,
                route_prefix=route_prefix
            )
            
            if route_trips.empty:
                return {
                    'total_trips': 0,
                    'dedicated_schedules': 0,
                    'non_dedicated_schedules': 0,
                    'depots': [],
                    'dedicated_df': pd.DataFrame(),
                    'non_dedicated_df': pd.DataFrame(),
                    'summary_df': pd.DataFrame(),
                    'route_trips': pd.DataFrame(),
                    'available_schedule_types': []
                }
            
            if status_text:
                status_text.text("Filtering by schedule types...")
            if progress_bar:
                progress_bar.progress(40)
            
            # Filter by schedule types if provided
            if schedule_types and len(schedule_types) > 0:
                if 'Schedule Type Identifier' in route_trips.columns:
                    route_trips = route_trips[route_trips['Schedule Type Identifier'].isin(schedule_types)].copy()
            
            if status_text:
                status_text.text("Classifying schedules...")
            if progress_bar:
                progress_bar.progress(60)
            
            # Get dedication threshold from session state
            dedication_threshold = SessionStateManager.get_vsp_parameter('dedication_threshold', DEDICATION_THRESHOLD)
            
            # Classify Schedules by Dedication
            schedule_classifier = ScheduleClassifier(route_trips)
            dedicated_df, non_dedicated_df, summary_df = schedule_classifier.classify_by_dedication(
                route_prefix,
                threshold=dedication_threshold
            )
            
            if status_text:
                status_text.text("Calculating metrics...")
            if progress_bar:
                progress_bar.progress(80)
            
            # Calculate metrics
            total_trips = len(route_trips)
            dedicated_schedules = len(dedicated_df['Schedule Number'].unique()) if not dedicated_df.empty else 0
            non_dedicated_schedules = len(non_dedicated_df['Schedule Number'].unique()) if not non_dedicated_df.empty else 0
            
            # Get unique depots serving this route
            if 'Depot Identifier' in route_trips.columns:
                depots = sorted(route_trips['Depot Identifier'].dropna().unique().tolist())
            elif 'Depot' in route_trips.columns:
                depots = sorted(route_trips['Depot'].dropna().unique().tolist())
            else:
                depots = []
            
            # Get available schedule types
            if 'Schedule Type Identifier' in route_trips.columns:
                available_schedule_types = sorted(route_trips['Schedule Type Identifier'].dropna().unique().tolist())
            else:
                available_schedule_types = []
            
            if progress_bar:
                progress_bar.progress(100)
            if status_text:
                status_text.text("Analysis complete!")
            
            return {
                'total_trips': total_trips,
                'dedicated_schedules': dedicated_schedules,
                'non_dedicated_schedules': non_dedicated_schedules,
                'depots': depots,
                'dedicated_df': dedicated_df,
                'non_dedicated_df': non_dedicated_df,
                'summary_df': summary_df,
                'route_trips': route_trips,
                'available_schedule_types': available_schedule_types
            }
            
        except Exception as e:
            logger.error(f"Error analyzing route {route_prefix}: {e}", exc_info=True)
            st.error(f"**Error Analyzing Route:**\n\n{str(e)}\n\nPlease try again or contact system administrator.")
            return None
    
    def get_available_depots(self, route: str, schedule_types: Optional[List[str]] = None) -> List[str]:
        """
        Get available depots for a route and schedule types.
        
        Args:
            route: Route identifier
            schedule_types: Optional list of schedule types
            
        Returns:
            List of depot names
        """
        try:
            analysis = self.analyze_route(route, schedule_types=schedule_types)
            if analysis and analysis.get('depots'):
                return analysis['depots']
            
            # Fallback: get from route trips directly
            route_trips = self.preprocessor.filter_by_route_number(
                self.schedule_trip_master,
                route_prefix=route
            )
            
            if schedule_types and not route_trips.empty:
                if 'Schedule Type Identifier' in route_trips.columns:
                    route_trips = route_trips[route_trips['Schedule Type Identifier'].isin(schedule_types)]
            
            if not route_trips.empty:
                if 'Depot Identifier' in route_trips.columns:
                    return sorted(route_trips['Depot Identifier'].dropna().unique().tolist())
                elif 'Depot' in route_trips.columns:
                    return sorted(route_trips['Depot'].dropna().unique().tolist())
            
            return []
        except Exception as e:
            logger.error(f"Error getting available depots: {e}", exc_info=True)
            return []

