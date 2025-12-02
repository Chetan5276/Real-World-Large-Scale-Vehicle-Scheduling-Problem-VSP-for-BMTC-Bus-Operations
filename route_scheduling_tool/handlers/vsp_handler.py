"""
VSP optimization handling logic.
"""

from typing import List, Dict, Optional, Tuple
from pathlib import Path
import pandas as pd
import streamlit as st
import logging
import re
import json
import os
from datetime import date

from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS, 
    SCHEDULE_TIMING, 
    TIME_PERIODS, 
    INTERVAL_ADJUSTMENTS
)
from pipelines.data_pipeline_utils import (
    generate_time_blocks_from_csv,
    generate_combined_trips,
    apply_mandatory_trips
)
from pathlib import Path
import sys

# Add project root to path for pipeline imports
current_file = Path(__file__)
project_root = current_file.parent.parent.parent
sys.path.insert(0, str(project_root))

# Import utils using relative import
import importlib.util
utils_path = current_file.parent.parent / 'utils' / 'data_loader.py'
spec = importlib.util.spec_from_file_location("data_loader", utils_path)
data_loader_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data_loader_module)
load_route_master = data_loader_module.load_route_master
load_actual_trips = data_loader_module.load_actual_trips

# Import config using relative import
config_path = current_file.parent.parent / 'config' / 'ui_config.py'
spec = importlib.util.spec_from_file_location("ui_config", config_path)
ui_config_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_config_module)
Constants = ui_config_module.Constants
UIConfig = ui_config_module.UIConfig

logger = logging.getLogger(__name__)

# Import VSPRouteOptimizer
try:
    import importlib.util
    from pathlib import Path as PathLib
    project_root = PathLib(__file__).parent.parent.parent
    vsp_route_path = project_root / 'vsp-route.py'
    if vsp_route_path.exists():
        spec = importlib.util.spec_from_file_location("vsp_route", vsp_route_path)
        vsp_route_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vsp_route_module)
        VSPRouteOptimizer = vsp_route_module.VSPRouteOptimizer
    else:
        VSPRouteOptimizer = None
except Exception as e:
    logger.warning(f"Could not import VSPRouteOptimizer: {e}")
    VSPRouteOptimizer = None


class VSPHandler:
    """Handles VSP optimization operations."""
    
    def __init__(self):
        """Initialize VSPHandler."""
        if VSPRouteOptimizer is None:
            raise ImportError("VSPRouteOptimizer not available")
    
    def load_route_data(self, route: str) -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame]]:
        """
        Load route master and actual trips data with caching.
        
        Args:
            route: Route identifier
            
        Returns:
            Tuple of (route_master_df, actual_trips_df)
        """
        route_master = load_route_master()
        actual_trips = load_actual_trips()
        
        if route_master is None or actual_trips is None:
            return None, None
        
        # Verify route exists
        if route not in route_master['Route Number'].values:
            logger.warning(f"Route {route} not found in Route Master")
            return None, None
        
        return route_master, actual_trips
    
    def run_optimization(
        self,
        selected_route: str,
        matched_route_id_up: str,
        matched_route_id_down: str,
        base_inter_departure_time: int,
        extra_vehicles: int,
        mandatory_trips_list: List[Dict],
        schedule_types: Optional[List[str]] = None,
        interval_adjustments: Optional[Dict[str, int]] = None
    ) -> Optional[Dict]:
        """
        Run Route-Level Multi-Depot Schedule optimization.
        
        Args:
            selected_route: Route number to optimize
            matched_route_id_up: UP direction route ID
            matched_route_id_down: DOWN direction route ID
            base_inter_departure_time: Base inter-departure time in minutes
            extra_vehicles: Number of extra vehicles to add
            mandatory_trips_list: List of mandatory trips
            schedule_types: List of schedule types to filter by
            interval_adjustments: Dictionary of interval adjustments per period
            
        Returns:
            Dictionary with optimization results or None if error
        """
        if VSPRouteOptimizer is None:
            st.error("**VSP Optimization Not Available**\n\nVSPRouteOptimizer could not be loaded. Please check the installation.")
            return None
        
        try:
            with st.spinner("Running Route-Level Multi-Depot Schedule optimization... This may take a few minutes."):
                # Initialize optimizer
                optimizer = VSPRouteOptimizer(fleet_sizes={})
                
                # Load route data
                route_master, actual_trips = self.load_route_data(selected_route)
                if route_master is None or actual_trips is None:
                    st.error("**Data Loading Error**\n\nCould not load route master or actual trips data. Please check that the data files exist and are accessible.")
                    return None
                
                # Get route info
                route_info = route_master[route_master['Route Number'] == selected_route]
                if route_info.empty:
                    st.error(f"**Route Not Found**\n\nRoute '{selected_route}' was not found in Route Master data.\n\n**What to do:**\n- Verify the route number is correct\n- Check that Route Master file is up to date")
                    return None
                
                # Handle schedule types
                if schedule_types is None or len(schedule_types) == 0:
                    schedule_types = ["General Shift"]
                
                # Get schedule timing
                primary_schedule_type = schedule_types[0] if schedule_types else "General Shift"
                if primary_schedule_type in SCHEDULE_TIMING:
                    start_time_str = SCHEDULE_TIMING[primary_schedule_type]["start_time"]
                    end_time_str = SCHEDULE_TIMING[primary_schedule_type]["end_time"]
                else:
                    start_time_str = UIConfig.DEFAULT_START_TIME
                    end_time_str = UIConfig.DEFAULT_END_TIME
                
                # Load and preprocess data
                processed_data = optimizer.load_and_preprocess(
                    depot_numbers='all',
                    schedule_types=schedule_types,
                    route_prefix=selected_route
                )
                
                # Calculate fleet sizes
                fleet_sizes = optimizer.calculate_fleet_size()
                
                # Get trip data for matched routes
                try:
                    up_row = actual_trips[actual_trips['route_id'] == matched_route_id_up]
                    down_row = actual_trips[actual_trips['route_id'] == matched_route_id_down]
                    
                    if up_row.empty or down_row.empty:
                        st.error(f"**Route Matching Error**\n\nCould not find route IDs in actual trips data.\n\n**Details:**\n- UP route ID: {matched_route_id_up}\n- DOWN route ID: {matched_route_id_down}\n\n**What to do:**\n- Verify route IDs are correct\n- Check that actual trips file contains these routes")
                        return None
                    
                    up_dict = json.loads(up_row['hourly_stats'].iloc[0])['0']
                    down_dict = json.loads(down_row['hourly_stats'].iloc[0])['0']
                except (KeyError, IndexError, json.JSONDecodeError) as e:
                    st.error(f"**Data Processing Error**\n\nError processing route trip data: {str(e)}\n\n**What to do:**\n- Check that actual trips file format is correct\n- Verify route IDs match the data structure")
                    logger.error(f"Error processing route trip data: {e}", exc_info=True)
                    return None
                
                up_distance = up_dict['distance_m'] / 1000  # in km
                down_distance = down_dict['distance_m'] / 1000  # in km
                
                # Process UP trips
                processed_data['Direction'] = processed_data['Direction'].str.upper()
                processed_up_trips = processed_data[
                    (processed_data['Route Number'] == selected_route) & 
                    (processed_data['Direction'] == 'UP')
                ].copy()
                processed_up_trips['Route_Start_End_Direction'] = (
                    processed_up_trips['Route Number'] + '_' + 
                    processed_up_trips['Start Bus Stop ID'] + '_' + 
                    processed_up_trips['End Bus Stop ID'] + '_' + 
                    processed_up_trips['Direction']
                )
                processed_up_trip = processed_up_trips[
                    processed_up_trips['Route_Start_End_Direction'] == matched_route_id_up
                ].drop_duplicates()
                
                if processed_up_trip.empty:
                    st.error(f"**Trip Matching Error**\n\nCould not find matching UP trip in processed data.\n\n**Details:**\n- Route ID: {matched_route_id_up}\n- Route: {selected_route}\n\n**What to do:**\n- Verify route ID matches the data\n- Check that route has UP direction trips")
                    return None
                
                # Extract stop IDs
                start_bus_stop = processed_up_trip['Start Bus Stop ID'].values[0]
                end_bus_stop = processed_up_trip['End Bus Stop ID'].values[0]
                start_bus_stop_id = re.sub(r'\d+', '', str(start_bus_stop))
                end_bus_stop_id = re.sub(r'\d+', '', str(end_bus_stop))
                
                # Generate time blocks
                time_blocks_raw = generate_time_blocks_from_csv(
                    DEFAULT_DATA_PATHS['actual_trips'], 
                    matched_route_id_up
                )
                
                base_date = date.today()
                
                # Use provided interval_adjustments or fall back to default
                if interval_adjustments is None:
                    interval_adjustments = INTERVAL_ADJUSTMENTS
                
                # Generate combined trips
                combined_df = generate_combined_trips(
                    time_blocks_raw,
                    start_bus_stop_id,
                    end_bus_stop_id,
                    start_time_str,
                    end_time_str,
                    base_inter_departure_time,
                    up_distance,
                    down_distance,
                    base_date,
                    TIME_PERIODS=TIME_PERIODS,
                    interval_adjustments=interval_adjustments,
                )
                
                # Set default depot
                combined_df["Depot"] = "NA"
                
                # Convert mandatory trips list to tuple format
                mandatory_trips_tuples = [
                    (trip['direction'], trip['departure_time'], trip['duration'], trip['depot'])
                    for trip in mandatory_trips_list
                ]
                
                # Apply mandatory trips
                combined_df = apply_mandatory_trips(
                    combined_df,
                    mandatory_trips_tuples,
                    up_distance,
                    down_distance,
                    base_date
                )
                
                # Load route distance matrix
                route_distance_matrix = self._load_route_distance_matrix(
                    selected_route,
                    optimizer,
                    start_bus_stop,
                    end_bus_stop,
                    start_bus_stop_id,
                    end_bus_stop_id,
                    processed_data
                )
                
                if route_distance_matrix is None:
                    return None
                
                # Run optimization
                results = optimizer.run_optimization(
                    df=combined_df,
                    vsp_type='route',
                    fleet_sizes=fleet_sizes,
                    all_distances=route_distance_matrix,
                    minimize_option='both',
                    version=3,
                    solver_output=False,
                    generate_plots=False,
                    extra_vehicles=extra_vehicles
                )
                
                return {
                    'results': results,
                    'optimizer': optimizer,
                    'combined_df': combined_df,
                    'route_distance_matrix': route_distance_matrix
                }
                
        except Exception as e:
            logger.error(f"Error running Route-Level Multi-Depot Schedule optimization: {e}", exc_info=True)
            st.error(f"**Optimization Error**\n\nAn unexpected error occurred during optimization.\n\n**Error:** {str(e)}\n\n**What to do:**\n- Check the logs for detailed error information\n- Verify all input parameters are correct\n- Try again with different parameters\n- Contact support if problem persists")
            return None
    
    def _load_route_distance_matrix(
        self,
        selected_route: str,
        optimizer,
        start_bus_stop: str,
        end_bus_stop: str,
        start_bus_stop_id: str,
        end_bus_stop_id: str,
        processed_data: pd.DataFrame
    ) -> Optional[Dict]:
        """
        Load or build route distance matrix.
        
        Handles loading from CSV file or building from scratch.
        Ensures stop IDs are consistent (without numbers) for matching with trip data.
        
        Note: There's a bug in vsp-route.py where build_route_distance_matrix() calls
        load_distance_matrix() with a file path string instead of a DataFrame when
        loading from file. This method works around that by handling file loading
        directly when the file exists.
        
        Returns:
            Distance matrix dictionary or None if error
        """
        route_matrix_file_path = str(
            Path(DEFAULT_DATA_PATHS['route_distance']) / 
            f'Route-{selected_route}-Distance-Matrix.csv'
        )
        
        try:
            # Check if file exists first - handle loading ourselves to avoid bug in vsp-route.py
            if os.path.exists(route_matrix_file_path):
                # Load from existing CSV file ourselves
                try:
                    route_distance_matrix_df = pd.read_csv(route_matrix_file_path)
                    
                    # Fix column names and first column to remove numbers from stop IDs
                    # This ensures consistency with trip data which uses stop IDs without numbers
                    route_distance_matrix_df.columns = (
                        route_distance_matrix_df.columns
                        .astype(str)
                        .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                        .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                    )
                    
                    if len(route_distance_matrix_df.columns) > 0:
                        first_col_name = route_distance_matrix_df.columns[0]
                        route_distance_matrix_df[first_col_name] = (
                            route_distance_matrix_df[first_col_name]
                            .astype(str)
                            .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                            .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                        )
                    
                    # Convert DataFrame to dict format using optimizer's method
                    route_distance_matrix = optimizer.load_distance_matrix(route_distance_matrix_df)
                    logger.info(f"Loaded route distance matrix from file: {route_matrix_file_path}")
                    return route_distance_matrix
                    
                except Exception as e:
                    logger.warning(f"Error loading distance matrix from file: {e}. Will attempt to rebuild.")
                    # Fall through to build it
            
            # Build distance matrix if file doesn't exist or loading failed
            # Note: build_route_distance_matrix will compute and save the matrix
            logger.info(f"Building route distance matrix for route {selected_route}...")
            
            # Set fleet_sizes on optimizer if not already set (needed for depot extraction)
            if not hasattr(optimizer, 'fleet_sizes') or not optimizer.fleet_sizes:
                # Calculate fleet sizes from processed data
                try:
                    fleet_sizes = optimizer.calculate_fleet_size()
                    optimizer.fleet_sizes = fleet_sizes
                except Exception as e:
                    logger.warning(f"Could not calculate fleet sizes: {e}")
            
            route_distance_matrix = optimizer.build_route_distance_matrix(
                selected_route, 
                processed_data
            )
            
            if route_distance_matrix is None:
                st.error("**Distance Matrix Error**\n\nCould not build route distance matrix.\n\n**What to do:**\n- Check that road network data is available\n- Verify route has valid stop data\n- Check file permissions\n- Contact support if problem persists")
                return None
            
            # After building, the matrix should be in dict format
            # But we need to ensure stop IDs are consistent (without numbers)
            # If the built matrix has stop IDs with numbers, we need to normalize them
            if isinstance(route_distance_matrix, dict):
                # Check if we need to normalize stop IDs (remove numbers)
                normalized_matrix = {}
                for from_stop, to_stops in route_distance_matrix.items():
                    # Remove numbers from from_stop
                    normalized_from = re.sub(r'\d+', '', str(from_stop))
                    normalized_matrix[normalized_from] = {}
                    for to_stop, distance in to_stops.items():
                        # Remove numbers from to_stop
                        normalized_to = re.sub(r'\d+', '', str(to_stop))
                        normalized_matrix[normalized_from][normalized_to] = distance
                return normalized_matrix
            else:
                logger.error(f"Unexpected distance matrix type: {type(route_distance_matrix)}")
                st.error("**Distance Matrix Error**\n\nDistance matrix format is incorrect.\n\n**What to do:**\n- Try clearing the cache and rebuilding\n- Contact support if problem persists")
                return None
            
        except Exception as e:
            logger.error(f"Error building/loading distance matrix: {e}", exc_info=True)
            import traceback
            logger.error(traceback.format_exc())
            st.error(f"**Distance Matrix Error**\n\nCould not build or load route distance matrix.\n\n**Error:** {str(e)}\n\n**What to do:**\n- Check that road network data is available\n- Verify route has valid stop data\n- Check file permissions\n- Contact support if problem persists")
            return None

