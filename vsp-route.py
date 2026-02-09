#!/usr/bin/env python3


"""
VSP Route Optimization Script

Runs Vehicle Scheduling Problem (VSP) optimization for specified Route.
Supports Version 3: Custom timetable with Variable frequency VSP.

Usage:
    python vsp-route.py --route-id K-2 --schedule-types "General Shift" --version ver3
    python vsp-route.py --route-id K-2 --schedule-types "Day Out" "Night Out" --version ver3 --solver-output

Note:
    - Route input: route id (e.g., K-2)
    - Schedule input: schedule types (e.g., "General Shift", "Day Out", "Night Out", "Late General Shift", "Night Service")
    - Version: ver3 (Custom timetable with Variable frequency VSP - maximizes trips served)
    - Versions 1 and 2 should use vsp-depot.py instead
    - All outputs are saved to 'vsp-output' folder automatically
"""

import json
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from datetime import time as dtime
import numpy as np
import pandas as pd
import plotly.express as px
import webbrowser
from pyscipopt import Model, quicksum
import sys
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional
import random
from difflib import SequenceMatcher
import re
import os
random.seed(0)
np.random.seed(0)


# Add ts-vsp root to path
sys.path.insert(0, str(Path(__file__).parent))

from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines import data_pipeline_config
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    DEFAULT_FLEET_SIZES,
    VSP_CONFIG,
    SCHEDULE_TIMING
)

# Import DEDICATION_THRESHOLD with fallback
try:
    from pipelines.data_pipeline_config import DEDICATION_THRESHOLD
except ImportError:
    # Fallback if import fails
    DEDICATION_THRESHOLD = 0.60

from pipelines.data_analytics_pipeline import (
    UtilizationAnalyzer,
    DistanceAnalyzer,
    RouteAnalyzer,
    ScheduleClassifier,
    VisualizationEngine,
    MultiDepotAnalyzer,
    DataAnalyticsPipeline
)
from pipelines.vehicle_scheduling_pipeline import VehicleSchedulingPipeline, VSPSolver
from pipelines.data_pipeline_utils import (
    remove_depot_trips, 
    generate_time_blocks_from_csv, 
    generate_combined_trips, 
    apply_mandatory_trips,
    parse_datetime
)
from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine
from pipelines.data_pipeline_config import TS_VSP_ROOT

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class VSPRouteOptimizer:
    """
    VSP Optimization for specific route.

    Supports multiple optimization objectives:
    - Deadheading minimization
    - Interlining minimization
    - Both
    """

    def __init__(self,
                 fleet_sizes: Optional[Dict[str, int]] = None,
                 operating_cost_multiplier: float = 80.0,
                 fixed_cost_multiplier: float = 16000.0,
                 avg_speed: float = 25.0,
                 max_dist_zero_time: float = 1.5):
        """
        Initialize VSP Route Optimizer.

        Args:
            fleet_sizes: Dictionary mapping depot names to fleet sizes
            operating_cost_multiplier: Cost per km for operating trips
            fixed_cost_multiplier: Fixed cost per vehicle
            avg_speed: Average speed for deadhead calculations (km/h)
            max_dist_zero_time: Maximum distance for zero-time deadhead (km)
        """
        self.fleet_sizes = fleet_sizes or DEFAULT_FLEET_SIZES
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_dist_zero_time = max_dist_zero_time

        self.pipeline = None
        self.processed_data = None
        self.vsp_results = None
        self.depot_numbers = None
        self.schedule_types = None
        self.route_prefix = None

    def load_and_preprocess(self,
                           depot_numbers: List[str],
                           schedule_types: List[str],
                           route_prefix: Optional[str] = None) -> pd.DataFrame:
        """
        Load and preprocess data for specified depots and schedule types.

        Args:
            depot_numbers: List of depot numbers (e.g., ['08', '17', '26']) or ['all'] for all depots
            schedule_types: List of schedule types (e.g., ['Day Out', 'Night Out'])
            route_prefix: Optional route prefix to filter

        Returns:
            Processed DataFrame
        """
        logger.info("Initializing data pipeline...")

        self.pipeline = ScheduleTripDataPipeline(
            active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
            gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
            gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
            gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
            gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
        )

        # Convert depot numbers to depot names
        if 'all' in depot_numbers:
            depot_list = ['all']
        else:
            depot_list = [f"Depot-{num.zfill(2)}" if not num.startswith('Depot-') else num 
                         for num in depot_numbers]

        # Convert depot numbers to depot names
        if 'all' in schedule_types:
            schedule_types = ['all']

        logger.info(f"Preprocessing data for route: {route_prefix}")
        logger.info(f"Schedule types: {schedule_types}")

        # Store metadata for file naming
        self.depot_numbers = depot_numbers
        self.schedule_types = schedule_types
        self.route_prefix = route_prefix

        processed_data = self.pipeline.preprocess_schedule_data(
            depot_list=depot_list,
            schedule_types=schedule_types,
            route_prefix=route_prefix,
            remove_missing_coords=True
        )
        
        self.processed_data = processed_data
        logger.info(f"Preprocessed {len(processed_data)} trips")

        return processed_data

    def calculate_fleet_size(self) -> Dict[str, int]:
        """
        Calculate fleet size as number of unique schedules per depot (no additional vehicles).

        Returns:
            Dictionary mapping depot names to fleet sizes (equal to number of unique schedules)
        """
        if self.processed_data is None or self.processed_data.empty:
            raise ValueError("No processed data available. Run load_and_preprocess() first.")

        schedule_classifier = ScheduleClassifier(self.processed_data)
        dedicated_df, non_dedicated_df, summary_df = schedule_classifier.classify_by_dedication(
            self.route_prefix, threshold=DEDICATION_THRESHOLD
        )

        fleet_sizes = {}

        # Group by depot and count unique schedules
        if 'Depot' in summary_df.columns:
            for depot, group in summary_df.groupby('Depot'):
                unique_schedules = group[group['Classification'] == 'Dedicated']['Schedule Number'].nunique()
                # Fleet size equals number of unique schedules (no additional vehicles)
                fleet_size = unique_schedules
                fleet_sizes[str(depot)] = fleet_size
                logger.info(f"{depot}: {unique_schedules} unique schedules -> Fleet size: {fleet_size}")
        elif 'Depot Identifier' in summary_df.columns:
            for depot, group in summary_df.groupby('Depot Identifier'):
                unique_schedules = group[group['Classification'] == 'Dedicated']['Schedule Number'].nunique()
                # Fleet size equals number of unique schedules (no additional vehicles)
                fleet_size = unique_schedules
                fleet_sizes[str(depot)] = fleet_size
                logger.info(f"{depot}: {unique_schedules} unique schedules -> Fleet size: {fleet_size}")
        else:
            # If no depot column, use all data
            unique_schedules = summary_df[summary_df['Classification'] == 'Dedicated']['Schedule Number'].nunique()
            # Fleet size equals number of unique schedules (no additional vehicles)
            fleet_size = unique_schedules
            fleet_sizes['all'] = fleet_size
            logger.info(f"Total unique schedules: {unique_schedules} -> Fleet size: {fleet_size}")

        return fleet_sizes

    def get_route_key(self, route_prefix: str) -> str:
        """
        Get route key from actual trips data.
        
        Extracts route information from actual trips CSV and generates a standardized
        route key identifier. The route key follows the format: "{route_prefix}_MRSBS_HBL2_UP".
        
        Args:
            route_prefix: Route prefix identifier (e.g., "K-2")
            
        Returns:
            Route key string in format "{route_prefix}_MRSBS_HBL2_UP"
            
        Raises:
            ValueError: If the route prefix is not found in the actual trips data
            
        Example:
            >>> optimizer = VSPRouteOptimizer()
            >>> route_key = optimizer.get_route_key("K-2")
            >>> print(route_key)
            "K-2_MRSBS_HBL2_UP"
        """
        actual_trips = pd.read_csv(DEFAULT_DATA_PATHS['actual_trips'])
        route_master = pd.read_excel(DEFAULT_DATA_PATHS['route_master'])

        # Select matching row
        row = actual_trips.loc[actual_trips["route_id"].str.startswith(route_prefix)]
        if row.empty:
            raise ValueError(f"Route '{route_prefix}' not found in CSV")

        stats = json.loads(row.iloc[0]["hourly_stats"])
        return f"{route_prefix}_MRSBS_HBL2_UP"

    def load_distance_matrix(self, df: pd.DataFrame) -> Dict[str, Dict[str, float]]:
        """
        Load a square distance matrix from a DataFrame.
        
        Converts a DataFrame distance matrix into a nested dictionary format suitable
        for VSP optimization. The DataFrame should have stop IDs in the first column
        (row labels) and stop IDs as column headers (starting from the second column).
        
        Args:
            df: DataFrame containing the distance matrix with:
                - First column: Stop IDs (row labels)
                - Remaining columns: Stop IDs as headers with distance values in cells
                - Values should be numeric distances in kilometers
                
        Returns:
            Nested dictionary mapping stop IDs to dictionaries of distances to other stops.
            Format: {stop_id: {stop_id: distance_km}}
            
        Example:
            >>> import pandas as pd
            >>> df = pd.DataFrame({
            ...     'End Bus Stop ID': ['STOP001', 'STOP002'],
            ...     'STOP001': [0.0, 5.2],
            ...     'STOP002': [5.2, 0.0]
            ... })
            >>> optimizer = VSPRouteOptimizer()
            >>> dist_matrix = optimizer.load_distance_matrix(df)
            >>> print(dist_matrix['STOP001']['STOP002'])
            5.2
        """
        dist_dict = defaultdict(dict)

        row_labels = df.iloc[:, 0].astype(str).tolist()
        col_labels = df.columns[1:].astype(str).tolist()

        for i, row_stop in enumerate(row_labels):
            for j, col_stop in enumerate(col_labels):
                dist_dict[row_stop][col_stop] = float(df.iloc[i, j + 1])
        return dist_dict
            
    def run_optimization(self, df: pd.DataFrame, 
                            vsp_type: str, 
                            fleet_sizes: Dict[str, int], 
                            all_distances: Dict[str, Dict[str, float]], 
                            minimize_option: str = 'both', 
                            version: int = 3, 
                            solver_output: bool = False, 
                            generate_plots: bool = True, 
                            extra_vehicles: int = 0) -> Dict:
        """
        Run VSP optimization with specified objective and version.

        Args:
            df: DataFrame with trip data
            vsp_type: 'depot' or 'route'
            fleet_sizes: Dictionary mapping depot names to fleet sizes (will be modified if extra_vehicles > 0)
            all_distances: Nested dictionary mapping stop IDs to distances
            minimize_option: 'deadheading', 'interlining', or 'both' (for versions 1-2)
            version: VSP version (1, 2, or 3)
                Version 1: Minimize total cost, all trips must be served
                Version 2: Maximize trip kilometers and minimize interlining distance, trips can be dropped
                Version 3: Custom timetable with Variable frequency VSP (maximize trips served)
            solver_output: Whether to show solver output
            generate_plots: Whether to generate visualizations
            extra_vehicles: Number of extra vehicles to allocate greedily (default: 0)

        Returns:
            Dictionary with VSP results containing:
                - remaining: DataFrame with unassigned trips
                - assigned_trip_ids: List of assigned trip IDs
                - depot_vehicle_assignments: Dictionary mapping vehicle -> list of trip IDs
                - infeasible_flag: Boolean indicating if optimization was infeasible
                - fleet_sizes: Final fleet sizes after allocation
                - original_fleet_sizes: Original fleet sizes before allocation (if extra_vehicles > 0)
        """
        if version == 3:
            original_fleet_sizes = fleet_sizes.copy()
            
            # Use greedy allocation if extra vehicles are requested
            if extra_vehicles > 0:
                logger.info(f"Using greedy allocation with {extra_vehicles} extra vehicles")
                
                # Initial run with base fleet sizes
                logger.info("\n=== Initial Run with Base Fleet Sizes ===")
                result = self._run_optimization_v3(df, vsp_type, fleet_sizes, all_distances, solver_output, generate_plots)
                
                remaining = result['remaining']
                logger.info(f"Initial unassigned trips: {len(remaining)}")
                
                if result['infeasible_flag']:
                    logger.warning("Initial assignment infeasible.")
                else:
                    logger.info("Initial assignment successful.")
                
                # Greedy allocation of extra vehicles
                depots = sorted(fleet_sizes.keys(), key=lambda d: fleet_sizes[d], reverse=True)
                
                for ev in range(1, extra_vehicles + 1):
                    logger.info(f"\n=== Extra Vehicle Iteration {ev} ===")
                    
                    best_depot = None
                    best_remaining_count = float("inf")
                    best_result = None
                    
                    for depot in depots:
                        trial_fleet = fleet_sizes.copy()
                        trial_fleet[depot] += 1
                        
                        logger.info(f"Trying +1 vehicle at {depot} (fleet = {trial_fleet[depot]})...")
                        
                        trial_result = self._run_optimization_v3(df, vsp_type, trial_fleet, all_distances, solver_output, generate_plots)
                        rem_count = len(trial_result['remaining'])
                        
                        if trial_result['infeasible_flag']:
                            logger.info(f"  → Infeasible for {depot} with +1 vehicle.")
                            continue
                        
                        logger.info(f"  → Unassigned trips = {rem_count}")
                        
                        # Find best improvement
                        if rem_count < best_remaining_count:
                            best_remaining_count = rem_count
                            best_depot = depot
                            best_result = trial_result
                    
                    if best_result is None:
                        logger.warning("No feasible depot found for extra vehicle. Stopping.")
                        break
                    
                    # Apply best result
                    fleet_sizes[best_depot] += 1
                    result = best_result
                    
                    logger.info(f"--> Assigned extra vehicle {ev} to {best_depot}")
                    logger.info(f"Current fleet sizes: {fleet_sizes}")
                    logger.info(f"Unassigned trips after allocation: {len(result['remaining'])}")
                    
                    # Stop early if all trips assigned
                    if best_remaining_count == 0:
                        logger.info("\nAll trips assigned. Stopping extra vehicle allocation early.")
                        break
                
                # Update results with original fleet sizes
                result['original_fleet_sizes'] = original_fleet_sizes
                result['fleet_sizes'] = fleet_sizes
                self.vsp_results = result
                return result
            else:
                # Standard optimization without extra vehicles
                return self._run_optimization_v3(df, vsp_type, fleet_sizes, all_distances, solver_output, generate_plots)
        else:
            # Versions 1 and 2 use the existing VehicleSchedulingPipeline
            logger.warning(f"Version {version} not implemented in VSPRouteOptimizer. Use VehicleSchedulingPipeline instead.")
            raise ValueError(f"Version {version} should use VehicleSchedulingPipeline, not VSPRouteOptimizer")

    def _run_optimization_v3(self, df: pd.DataFrame,
                            vsp_type: str,
                            fleet_sizes: Dict[str, int], 
                            all_distances: Dict[str, Dict[str, float]], 
                            solver_output: bool = False, generate_plots: bool = True) -> Dict:
        """
        Run VSP Version 3 optimization: Custom timetable with Variable frequency VSP.

        This version processes depots sequentially and assigns trips using the Version 3 solver
        that maximizes trips served while penalizing non-trip arcs.

        Args:
            df: DataFrame with trip data
            vsp_type: 'depot' or 'route'
            fleet_sizes: Dictionary mapping depot names to fleet sizes
            all_distances: Nested dictionary mapping stop IDs to distances
            solver_output: Whether to show solver output
            generate_plots: Whether to generate visualizations

        Returns:
            Dictionary with VSP results
        """
        depots = sorted(fleet_sizes.keys(), key=lambda d: fleet_sizes[d], reverse=True)
        
        remaining = df.copy()
        assigned_overall = []
        depot_vehicle_assignments = {}
        infeasible_flag = False

        # Ensure DataFrame has required columns for VSPSolver
        if 'Trip Distance (km)' not in remaining.columns and 'Distance_km' in remaining.columns:
            remaining['Trip Distance (km)'] = remaining['Distance_km']
        if 'Schedule Number' not in remaining.columns:
            remaining['Schedule Number'] = 'SCHEDULE'
        if 'Trip Sequence' not in remaining.columns:
            remaining['Trip Sequence'] = range(1, len(remaining) + 1)
        if 'Route Number' not in remaining.columns:
            remaining['Route Number'] = self.route_prefix or 'ROUTE'
        if 'Direction' not in remaining.columns:
            remaining['Direction'] = remaining.get('Direction', 'UP')

        for depot in depots:
            logger.info(f"\n=== Processing {depot} ===")
            logger.info(f"Total trips before {depot}: {len(remaining)}")

            # Only allow this depot to see:
            #  - regular trips (Depot == "NA")
            #  - mandatory/regular trips assigned to this depot (Depot == depot)
            # This prevents other depots from "stealing" mandatory trips.
            remaining_local = remaining[
                (remaining["Depot"] == "NA") | (remaining["Depot"] == depot)
            ].copy()

            # quick infeasibility check on available trips for this depot
            if len(remaining_local) < fleet_sizes[depot]:
                logger.warning(f"Skipping {depot}: not enough trips.")
                infeasible_flag = True
                break

            # Create VSPSolver instance with distance matrix for this depot
            solver = VSPSolver(
                trip_data=remaining_local,
                vsp_type=vsp_type,
                distance_matrix=all_distances,
                operating_cost_multiplier=self.operating_cost_multiplier,
                fixed_cost_multiplier=self.fixed_cost_multiplier,
                avg_speed=self.avg_speed,
                max_dist_zero_time=self.max_dist_zero_time
            )

            # Convert DataFrame to trip dictionaries using VSPSolver's method
            trips = solver._trips_from_dataframe(remaining_local)
            
            # Generate arcs using VSPSolver's method
            arcs = solver.generate_arcs(trips, depot)

            # Mandatory trips visible to this depot (if any) are forced
            mandatory_trip_ids = set(
                remaining_local.loc[remaining_local["Trip Type"] == "Mandatory", "Trip ID"]
            )

            # Solve VSP Version 3 using VSPSolver's method
            x_vals, chosen_trip_ids = solver.solve_vsp(
                arcs, fleet_sizes[depot], solver_output, 
                version=3, mandatory_trip_ids=mandatory_trip_ids
            )

            # Build vehicle paths from solution using VSPSolver's method
            vehicle_paths = solver.build_vehicle_paths(arcs, x_vals, depot, fleet_sizes[depot])
            depot_vehicle_assignments.update(vehicle_paths)

            # record assigned trips globally
            assigned_overall.extend(chosen_trip_ids)

            # Remove only the trips assigned by this depot from the global remaining set
            remaining = remaining[~remaining["Trip ID"].isin(chosen_trip_ids)]

            logger.info(f"Remaining after {depot}: {len(remaining)}")

        # Store results for later use
        self.vsp_results = {
            'remaining': remaining,
            'assigned_trip_ids': assigned_overall,
            'depot_vehicle_assignments': depot_vehicle_assignments,
            'infeasible_flag': infeasible_flag,
            'fleet_sizes': fleet_sizes,
            'original_df': df,
            'generate_plots': generate_plots,
            'all_distances': all_distances  # Store for deadhead computation
        }

        return self.vsp_results

    def _generate_file_identifier(self, depot_numbers: List[str], schedule_types: List[str], 
                                   route_prefix: Optional[str], version: int) -> str:
        """
        Generate file identifier for output files.

        Args:
            depot_numbers: List of depot numbers
            schedule_types: List of schedule types
            route_prefix: Route prefix
            version: VSP version

        Returns:
            File identifier string
        """
        depot_str = "_".join([d.replace("Depot-", "D") for d in depot_numbers[:3]])
        if len(depot_numbers) > 3:
            depot_str += f"_and{len(depot_numbers)-3}more"
        
        schedule_str = "_".join([st.replace(" ", "")[:4] for st in schedule_types[:2]])
        if len(schedule_types) > 2:
            schedule_str += f"_and{len(schedule_types)-2}more"
        
        route_str = route_prefix.replace("-", "") if route_prefix else "All"
        version_str = f"ver{version}"
        
        return f"{route_str}_{schedule_str}_{depot_str}_{version_str}"

    def convert_to_schedule_trip_master(self, vehicle_assignments: Optional[Dict[str, List[str]]] = None) -> pd.DataFrame:
        """
        Convert VSP optimization results to schedule_trip_master format.
        
        This function takes vehicle assignments from the VSP solution and converts them
        to the schedule_trip_master DataFrame format used for optimization.
        
        Args:
            vehicle_assignments: Dictionary mapping vehicle IDs to lists of trip IDs.
                If None, uses self.vsp_results['depot_vehicle_assignments']
        
        Returns:
            DataFrame in schedule_trip_master format with Vehicle_ID column added.
            Columns include: Schedule Number, Trip Sequence, Route Number, Direction,
            Start Bus Stop ID, Start Time, End Bus Stop ID, End Time, start_lat, start_lon,
            end_lat, end_lon, Vehicle_ID, and other columns from original trip data.
        """
        if vehicle_assignments is None:
            if self.vsp_results is None:
                raise ValueError("No results available. Run optimization first.")
            vehicle_assignments = self.vsp_results.get('depot_vehicle_assignments', {})
        
        if not vehicle_assignments:
            logger.warning("No vehicle assignments found. Returning empty DataFrame.")
            return pd.DataFrame()
        
        df = self.vsp_results.get('original_df')
        if df is None or df.empty:
            raise ValueError("No original trip data available. Run optimization first.")
        
        # Build vehicle timetables
        vehicle_timetables = []
        
        for vehicle_id, trip_ids in vehicle_assignments.items():
            for trip_id in trip_ids:
                trip_row = df[df["Trip ID"] == trip_id]
                if not trip_row.empty:
                    row = trip_row.iloc[0].copy()
                    row['Vehicle_ID'] = vehicle_id
                    vehicle_timetables.append(row.to_dict())
        
        # Convert to DataFrame
        schedule_trip_master = pd.DataFrame(vehicle_timetables)
        
        # Ensure Vehicle_ID column is present
        if 'Vehicle_ID' not in schedule_trip_master.columns:
            logger.warning("Vehicle_ID column not found in output. This should not happen.")
        
        # Sort by Vehicle_ID, then by Start Time for consistent output
        if 'Vehicle_ID' in schedule_trip_master.columns and 'Start Time' in schedule_trip_master.columns:
            schedule_trip_master = schedule_trip_master.sort_values(
                by=['Vehicle_ID', 'Start Time']
            ).reset_index(drop=True)
        
        logger.info(f"Converted {len(schedule_trip_master)} trips to schedule_trip_master format")
        logger.info(f"Vehicles: {len(vehicle_assignments)}")
        
        return schedule_trip_master

    def save_results(self, output_dir: str = "vsp-output", file_identifier: str = None, route_number: str = None):
        """
        Save VSP optimization results to CSV files and generate visualizations.

        Args:
            output_dir: Output directory path
            file_identifier: File identifier for naming output files
            route_number: Route number
        """
        if self.vsp_results is None:
            logger.error("No optimization results available. Run run_optimization() first.")
            return

        import os
        from pathlib import Path

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        if file_identifier is None:
            file_identifier = self._generate_file_identifier(
                self.depot_numbers or ['all'],
                self.schedule_types or ['General Shift'],
                self.route_prefix or 'Unknown',
                3
            )

        df = self.vsp_results['original_df']
        remaining = self.vsp_results['remaining']
        assigned_trip_ids = self.vsp_results['assigned_trip_ids']
        depot_vehicle_assignments = self.vsp_results['depot_vehicle_assignments']
        fleet_sizes = self.vsp_results['fleet_sizes']
        generate_plots = self.vsp_results.get('generate_plots', True)
        all_distances = self.vsp_results.get('all_distances', {})

        # Save vehicle schedules
        vehicle_schedules = []
        for vehicle, trip_ids in depot_vehicle_assignments.items():
            for trip_id in trip_ids:
                trip_row = df[df["Trip ID"] == trip_id]
                if not trip_row.empty:
                    row = trip_row.iloc[0].copy()
                    row['Vehicle'] = vehicle
                    vehicle_schedules.append(row)

        if vehicle_schedules:
            vehicle_schedules_df = pd.DataFrame(vehicle_schedules)
            vehicle_schedules_df.to_csv(
                output_path / f"vehicle_schedules_{file_identifier}.csv",
                index=False
            )
            logger.info(f"Saved vehicle schedules to {output_path / f'vehicle_schedules_{file_identifier}.csv'}")

        # Save summary
        summary_data = {
            'Total Trips': [len(df)],
            'Trips Served': [len(assigned_trip_ids)],
            'Unassigned Trips': [len(remaining)],
            'Coverage Rate': [f"{len(assigned_trip_ids) / len(df) * 100:.2f}%"],
            'Total Vehicles Used': [sum(fleet_sizes.values())],
            'Infeasible': [self.vsp_results['infeasible_flag']]
        }
        summary_df = pd.DataFrame(summary_data)
        summary_df.to_csv(
            output_path / f"vsp_summary_{file_identifier}.csv",
            index=False
        )
        logger.info(f"Saved summary to {output_path / f'vsp_summary_{file_identifier}.csv'}")

        # Save depot results
        depot_results = []
        for depot, fleet_size in fleet_sizes.items():
            depot_vehicles = [v for v in depot_vehicle_assignments.keys() if v.startswith(depot)]
            depot_trips = []
            for vehicle in depot_vehicles:
                depot_trips.extend(depot_vehicle_assignments[vehicle])
            
            depot_results.append({
                'Depot': depot,
                'Fleet Size': fleet_size,
                'Vehicles Used': len(depot_vehicles),
                'Trips Served': len(set(depot_trips))
            })

        if depot_results:
            depot_results_df = pd.DataFrame(depot_results)
            depot_results_df.to_csv(
                output_path / f"depot_results_{file_identifier}.csv",
                index=False
            )
            logger.info(f"Saved depot results to {output_path / f'depot_results_{file_identifier}.csv'}")

        # Save vehicle paths details
        vehicle_paths_details = []
        for vehicle, trip_ids in depot_vehicle_assignments.items():
            for idx, trip_id in enumerate(trip_ids):
                trip_row = df[df["Trip ID"] == trip_id]
                if not trip_row.empty:
                    row = trip_row.iloc[0].copy()
                    vehicle_paths_details.append({
                        'Vehicle': vehicle,
                        'Sequence': idx + 1,
                        'Trip ID': trip_id,
                        'Direction': row.get('Direction', ''),
                        'Start Time': row.get('Start Time', ''),
                        'End Time': row.get('End Time', ''),
                        'Start Stop': row.get('Start Bus Stop ID', ''),
                        'End Stop': row.get('End Bus Stop ID', ''),
                        'Distance_km': row.get('Distance_km', 0)
                    })

        if vehicle_paths_details:
            vehicle_paths_df = pd.DataFrame(vehicle_paths_details)
            vehicle_paths_df.to_csv(
                output_path / f"vehicle_paths_details_{file_identifier}.csv",
                index=False
            )
            logger.info(f"Saved vehicle paths to {output_path / f'vehicle_paths_details_{file_identifier}.csv'}")

        # Compute deadheads (pull-out and pull-in)
        deadheads_df = None
        if all_distances and depot_vehicle_assignments:
            try:
                deadheads_df = self.compute_first_last_deadheads(
                    df, depot_vehicle_assignments, all_distances, self.avg_speed
                )
                if not deadheads_df.empty:
                    deadheads_df.to_csv(
                        output_path / f"deadheads_{file_identifier}.csv",
                        index=False
                    )
                    logger.info(f"Saved deadheads to {output_path / f'deadheads_{file_identifier}.csv'}")
            except Exception as e:
                logger.warning(f"Error computing deadheads: {e}")

        # Generate Gantt chart if requested
        if generate_plots:
            self.plot_vehicle_gantt2(
                df, depot_vehicle_assignments, deadheads_df,
                output_path / f"vehicle_gantt_{file_identifier}.html"
            )
        
        # Save schedule_trip_master format
        try:
            schedule_trip_master = self.convert_to_schedule_trip_master()
            if not schedule_trip_master.empty:
                schedule_trip_master_filename = f'schedule_trip_master_{file_identifier}.csv'
                schedule_trip_master.to_csv(output_path / schedule_trip_master_filename, index=False)
                logger.info(f"Saved schedule trip master to {output_path / schedule_trip_master_filename}")
            else:
                logger.warning("Schedule trip master is empty. Not saving.")
        except Exception as e:
            logger.error(f"Error saving schedule trip master: {e}", exc_info=True)

    def _plot_vehicle_gantt(self, df: pd.DataFrame, depot_vehicle_assignments: Dict[str, List[str]], 
                           output_file: Path):
        """
        Plot vehicle-level Gantt chart for VSP Version 3 results.

        Args:
            df: DataFrame with trip data
            depot_vehicle_assignments: Dictionary mapping vehicle -> list of trip IDs
            output_file: Path to output HTML file
        """
        try:
            import plotly.express as px

            # Build Gantt table
            records = []
            for dv, trips in depot_vehicle_assignments.items():
                for tid in trips:
                    trip_row = df[df["Trip ID"] == tid]
                    if not trip_row.empty:
                        row = trip_row.iloc[0]
                        records.append({
                            "Depot_Vehicle": dv,
                            "TripID": tid,
                            "Start": parse_datetime(row["Start Time"]),
                            "End": parse_datetime(row["End Time"]),
                            "Start_Stop": row.get("Start Bus Stop ID", ""),
                            "End_Stop": row.get("End Bus Stop ID", ""),
                            "Direction": row.get("Direction", ""),
                            "Trip Type": row.get("Trip Type", "Regular"),
                        })

            if not records:
                logger.warning("No vehicle assignments to plot.")
                return

            gantt_df = pd.DataFrame(records)

            # Create combined color group (mandatory/regular + direction)
            gantt_df["ColorGroup"] = gantt_df.apply(
                lambda r: ("Mandatory-" + r["Direction"]) if r["Trip Type"] == "Mandatory"
                          else ("Regular-" + r["Direction"]),
                axis=1
            )

            # Matching colors
            color_map = {
                "Regular-UP": "steelblue",
                "Regular-DOWN": "indianred",
                "Mandatory-UP": "limegreen",
                "Mandatory-DOWN": "gold"
            }

            # Plot
            fig = px.timeline(
                gantt_df,
                x_start="Start",
                x_end="End",
                y="Depot_Vehicle",
                color="ColorGroup",
                hover_data=["TripID", "Start_Stop", "End_Stop", "Direction", "Trip Type"],
                title="Depot/Vehicle Trip Assignments (VSP Version 3)",
                color_discrete_map=color_map
            )

            # Force showing ALL vehicles in order
            vehicle_list = gantt_df["Depot_Vehicle"].unique().tolist()

            fig.update_yaxes(
                categoryorder="array",
                categoryarray=vehicle_list,
                autorange="reversed",
                tickfont=dict(size=10)
            )

            # Dynamic figure height
            fig.update_layout(
                height=max(500, len(vehicle_list) * 35),
                xaxis_title="Time",
                yaxis_title="Depot / Vehicle",
                title_x=0.5
            )

            fig.write_html(str(output_file))
            logger.info(f"Vehicle Gantt chart saved to {output_file}")

        except ImportError:
            logger.warning("plotly not available. Skipping Gantt chart generation.")
        except Exception as e:
            logger.error(f"Error generating Gantt chart: {e}")

    def calculate_average_idleness_ratio(self, df: pd.DataFrame, depot_vehicle_assignments: Dict[str, List[str]]) -> Tuple[float, List[float]]:
        """
        Compute the average idleness ratio across all vehicles.

        For each vehicle:
          idle_time = sum of positive gaps (minutes) between consecutive trips
          trip_time = sum of Duration_min for trips
          idleness_ratio = idle_time / (idle_time + trip_time)

        Args:
            df: DataFrame with trip data containing "Trip ID", "Start Time", "End Time", "Duration_min"
            depot_vehicle_assignments: Dictionary mapping vehicle -> list of trip IDs

        Returns:
            Tuple of (avg_idle_ratio, vehicle_idle_ratios)
        """
        vehicle_idle_ratios = []

        for vehicle, trips in depot_vehicle_assignments.items():
            if not trips:
                continue  # skip empty vehicles

            vehicle_trips = df[df["Trip ID"].isin(trips)].copy()
            vehicle_trips.sort_values(by="Start Time", inplace=True)

            # total trip time (minutes)
            # Use Duration_min if available, otherwise calculate from Start/End Time
            if 'Duration_min' in vehicle_trips.columns:
                total_trip_time = vehicle_trips["Duration_min"].sum()
            else:
                # Calculate duration from Start Time and End Time
                vehicle_trips['Start Time'] = pd.to_datetime(vehicle_trips['Start Time'])
                vehicle_trips['End Time'] = pd.to_datetime(vehicle_trips['End Time'])
                total_trip_time = (vehicle_trips['End Time'] - vehicle_trips['Start Time']).dt.total_seconds().sum() / 60.0

            # accumulate idle time between trips
            idle_time = 0.0
            prev_end = None
            for _, row in vehicle_trips.iterrows():
                start_time = pd.to_datetime(row["Start Time"])
                end_time = pd.to_datetime(row["End Time"])
                if prev_end is not None:
                    gap = (start_time - prev_end).total_seconds() / 60.0
                    if gap > 0:
                        idle_time += gap
                prev_end = end_time

            total_time = total_trip_time + idle_time
            if total_time > 0:
                idle_ratio = idle_time / total_time
                vehicle_idle_ratios.append(idle_ratio)

        avg_idle_ratio = np.mean(vehicle_idle_ratios) if vehicle_idle_ratios else 0.0
        return avg_idle_ratio, vehicle_idle_ratios

    def compute_first_last_deadheads(self, df: pd.DataFrame, depot_vehicle_assignments: Dict[str, List[str]], 
                                     all_distances: Dict[str, Dict[str, float]], avg_speed: float) -> pd.DataFrame:
        """
        Compute pull-out and pull-in deadhead movements for each vehicle.

        For each vehicle in the assignment, this method calculates:
        - Pull-out: Deadhead movement from depot to the start location of the first trip
        - Pull-in: Deadhead movement from the end location of the last trip back to depot

        The method uses the distance matrix to compute distances and calculates travel times
        based on the average speed. Deadhead start and end times are computed relative to
        the first and last trip times.

        Args:
            df: DataFrame with trip data containing columns:
                - "Trip ID": Unique trip identifier
                - "Start Time": Trip start time
                - "End Time": Trip end time
                - "Start Bus Stop ID": Starting stop ID for the trip
                - "End Bus Stop ID": Ending stop ID for the trip
            depot_vehicle_assignments: Dictionary mapping vehicle identifiers (format: "Depot-X/Vehicle-Y")
                to lists of trip IDs assigned to that vehicle
            all_distances: Nested dictionary mapping stop/depot IDs to dictionaries of distances.
                Format: {stop_id: {other_stop_id: distance_km}}
                Depot nodes should be formatted as "D{number}" (e.g., "D08", "D52")
            avg_speed: Average speed for deadhead travel calculations in km/h

        Returns:
            DataFrame with deadhead information containing columns:
                - Vehicle: Vehicle identifier
                - Depot: Depot name
                - DeadheadType: "Pull-out" or "Pull-in"
                - RelatedTripID: Trip ID that the deadhead is related to
                - FromNode: Origin node (depot for pull-out, last stop for pull-in)
                - ToNode: Destination node (first stop for pull-out, depot for pull-in)
                - StartTime: Deadhead start time (datetime object)
                - EndTime: Deadhead end time (datetime object)
                - Duration_min: Deadhead duration in minutes (rounded to 2 decimals)
                - Distance_km: Deadhead distance in kilometers (rounded to 2 decimals)

        Example:
            >>> deadheads = optimizer.compute_first_last_deadheads(
            ...     df=trip_data,
            ...     depot_vehicle_assignments={"Depot-08/Vehicle-1": ["T001", "T002"]},
            ...     all_distances={"D08": {"STOP001": 5.2}, "STOP002": {"D08": 4.8}},
            ...     avg_speed=25.0
            ... )
            >>> print(deadheads[['Vehicle', 'DeadheadType', 'Distance_km']])
        """
        rows = []

        for dv, trips in depot_vehicle_assignments.items():
            if not trips:
                continue

            depot = dv.split("/")[0]
            depot_number = depot.split("-")[-1].lstrip("0")
            if depot_number == "":
                depot_number = "0"
            depot_node = f"D{depot_number}"

            # Compute pull-out deadhead (depot to first trip start)
            first_trip = trips[0]
            row_f = df.loc[df["Trip ID"] == first_trip].iloc[0]
            start_stop = str(row_f["Start Bus Stop ID"])
            trip_start_dt = parse_datetime(row_f["Start Time"]).replace(microsecond=0)
            dist_km = float(all_distances.get(depot_node, {}).get(start_stop, np.nan))
            travel_min = (dist_km / avg_speed) * 60.0 if not np.isnan(dist_km) else np.nan
            pull_start = (trip_start_dt - timedelta(minutes=travel_min)).replace(microsecond=0) if not np.isnan(travel_min) else None
            pull_end = trip_start_dt  # already microsecond-stripped

            rows.append({
                "Vehicle": dv,
                "Depot": depot,
                "DeadheadType": "Pull-out",
                "RelatedTripID": first_trip,
                "FromNode": depot_node,
                "ToNode": start_stop,
                "StartTime": pull_start,
                "EndTime": pull_end,
                "Duration_min": round(float(travel_min), 2) if not np.isnan(travel_min) else np.nan,
                "Distance_km": round(float(dist_km), 2) if not np.isnan(dist_km) else np.nan
            })

            # Compute pull-in deadhead (last trip end to depot)
            last_trip = trips[-1]
            row_l = df.loc[df["Trip ID"] == last_trip].iloc[0]
            end_stop = str(row_l["End Bus Stop ID"])
            trip_end_dt = parse_datetime(row_l["End Time"]).replace(microsecond=0)
            dist_km2 = float(all_distances.get(end_stop, {}).get(depot_node, np.nan))
            travel_min2 = (dist_km2 / avg_speed) * 60.0 if not np.isnan(dist_km2) else np.nan
            pull_start2 = trip_end_dt
            pull_end2 = (trip_end_dt + timedelta(minutes=travel_min2)).replace(microsecond=0) if not np.isnan(travel_min2) else None

            rows.append({
                "Vehicle": dv,
                "Depot": depot,
                "DeadheadType": "Pull-in",
                "RelatedTripID": last_trip,
                "FromNode": end_stop,
                "ToNode": depot_node,
                "StartTime": pull_start2,
                "EndTime": pull_end2,
                "Duration_min": round(float(travel_min2), 2) if not np.isnan(travel_min2) else np.nan,
                "Distance_km": round(float(dist_km2), 2) if not np.isnan(dist_km2) else np.nan
            })

        return pd.DataFrame(rows)

    def plot_vehicle_gantt2(self, df: pd.DataFrame, depot_vehicle_assignments: Dict[str, List[str]], 
                            deadheads_df: Optional[pd.DataFrame], output_file: Path):
        """
        Generate vehicle-level Gantt chart visualization with trips and deadhead movements.

        This method creates an interactive Gantt chart showing:
        - Regular trips (UP and DOWN directions)
        - Mandatory trips (UP and DOWN directions)
        - Pull-out deadhead movements (from depot to first trip)
        - Pull-in deadhead movements (from last trip to depot)

        The chart uses color coding to distinguish between trip types and directions.
        Regular trips are shown in blue (UP) and red (DOWN), mandatory trips in green (UP)
        and gold (DOWN), pull-out deadheads in dark green, and pull-in deadheads in dark orange.

        Args:
            df: DataFrame with trip data containing columns:
                - "Trip ID": Unique trip identifier
                - "Start Time": Trip start time
                - "End Time": Trip end time
                - "Direction": Trip direction ("UP" or "DOWN")
                - "Trip Type": Trip type ("Regular" or "Mandatory")
            depot_vehicle_assignments: Dictionary mapping vehicle identifiers to lists of
                trip IDs assigned to each vehicle
            deadheads_df: Optional DataFrame containing deadhead information from
                compute_first_last_deadheads(). If None or empty, only trips will be plotted.
                Expected columns: "Vehicle", "StartTime", "EndTime", "DeadheadType", "RelatedTripID"
            output_file: Path object or string path to the output HTML file.
                The file will be created and automatically opened in the default web browser.

        Returns:
            None. The chart is saved to the specified HTML file and opened in the browser.

        Raises:
            ImportError: If plotly is not installed
            Exception: Any error during chart generation is logged and re-raised

        Example:
            >>> deadheads = optimizer.compute_first_last_deadheads(...)
            >>> optimizer.plot_vehicle_gantt2(
            ...     df=trip_data,
            ...     depot_vehicle_assignments=assignments,
            ...     deadheads_df=deadheads,
            ...     output_file=Path("output/gantt_chart.html")
            ... )
        """
        try:
            import plotly.express as px

            # Build Gantt chart records for regular and mandatory trips
            records = []
            for dv, trips in depot_vehicle_assignments.items():
                for tid in trips:
                    row = df[df["Trip ID"] == tid].iloc[0]
                    records.append({
                        "Depot_Vehicle": dv,
                        "TripID": tid,
                        "Start": row["Start Time"],
                        "End": row["End Time"],
                        "Direction": row["Direction"],
                        "Trip Type": row["Trip Type"],
                        "ColorGroup": ("Mandatory-" + row["Direction"])
                                      if row["Trip Type"] == "Mandatory"
                                      else ("Regular-" + row["Direction"])
                    })

            gantt_df = pd.DataFrame(records)

            # Append deadhead movements (pull-out and pull-in) to Gantt chart
            if deadheads_df is not None and not deadheads_df.empty:
                dh_records = []
                for _, r in deadheads_df.iterrows():
                    dh_records.append({
                        "Depot_Vehicle": r["Vehicle"],
                        "TripID": f"{r['DeadheadType'].upper()}-{r['RelatedTripID']}",
                        "Start": r["StartTime"],
                        "End": r["EndTime"],
                        "Direction": "DEADHEAD",
                        "Trip Type": r["DeadheadType"],
                        "ColorGroup": r["DeadheadType"]   # pull-out / pull-in
                    })
                gantt_df = pd.concat([gantt_df, pd.DataFrame(dh_records)], ignore_index=True)

            # Define color palette for trip types and deadhead movements
            color_map = {
                "Regular-UP": "steelblue",
                "Regular-DOWN": "indianred",
                "Mandatory-UP": "limegreen",
                "Mandatory-DOWN": "gold",
                "Pull-out": "darkgreen",
                "Pull-in": "darkorange"
            }

            # Create interactive timeline plot using Plotly
            fig = px.timeline(
                gantt_df,
                x_start="Start",
                x_end="End",
                y="Depot_Vehicle",
                color="ColorGroup",
                hover_data=["TripID", "Trip Type", "Direction"],
                title="Depot/Vehicle Trip Assignments",
                color_discrete_map=color_map
            )

            # Configure y-axis to show all vehicles in deterministic order
            vehicle_list = gantt_df["Depot_Vehicle"].unique().tolist()
            fig.update_yaxes(
                categoryorder="array",
                categoryarray=vehicle_list,
                autorange="reversed",
                tickfont=dict(size=10)
            )

            # Set dynamic figure height based on number of vehicles
            fig.update_layout(
                height=max(500, len(vehicle_list) * 35),
                title_x=0.5
            )

            fig.write_html(str(output_file))
            webbrowser.open(str(output_file))
            logger.info(f"Vehicle Gantt chart saved as {output_file}")

        except ImportError:
            logger.warning("plotly not available. Skipping Gantt chart generation.")
        except Exception as e:
            logger.error(f"Error generating Gantt chart: {e}")

    def print_results(self):
        """Print VSP optimization results summary."""
        if self.vsp_results is None:
            logger.error("No optimization results available.")
            return

        remaining = self.vsp_results['remaining']
        assigned_trip_ids = self.vsp_results['assigned_trip_ids']
        depot_vehicle_assignments = self.vsp_results['depot_vehicle_assignments']
        fleet_sizes = self.vsp_results['fleet_sizes']
        original_fleet_sizes = self.vsp_results.get('original_fleet_sizes', fleet_sizes)
        df = self.vsp_results['original_df']

        print("\n" + "="*80)
        print("VSP Version 3 Optimization Results")
        print("="*80)
        print(f"Total Trips: {len(df)}")
        print(f"Trips Served: {len(assigned_trip_ids)}")
        print(f"Unassigned Trips: {len(remaining)}")
        print(f"Coverage Rate: {len(assigned_trip_ids) / len(df) * 100:.2f}%")
        print(f"Total Vehicles Used: {sum(fleet_sizes.values())}")
        print(f"Infeasible: {self.vsp_results['infeasible_flag']}")
        print("-" * 80)
        print("Depot-Level Summary:")
        print("-" * 80)
        
        for depot, fleet_size in fleet_sizes.items():
            depot_vehicles = [v for v in depot_vehicle_assignments.keys() if v.startswith(depot)]
            depot_trips = []
            for vehicle in depot_vehicles:
                depot_trips.extend(depot_vehicle_assignments[vehicle])
            
            original_size = original_fleet_sizes.get(depot, fleet_size)
            fleet_change = fleet_size - original_size
            change_str = f" ({fleet_change:+d})" if fleet_change != 0 else ""
            
            print(f"{depot}:")
            print(f"  Trips Served: {len(set(depot_trips))}")
            print(f"  Vehicles Used: {len(depot_vehicles)}/{fleet_size}{change_str}")
            print(f"  Unused Vehicles: {fleet_size - len(depot_vehicles)}")
            if fleet_size > 0:
                print(f"  Fleet Utilization: {len(depot_vehicles) / fleet_size * 100:.2f}%")
            else:
                print(f"  Fleet Utilization: N/A (no fleet assigned)")
        
        # Show fleet size changes if any
        if original_fleet_sizes != fleet_sizes:
            print("-" * 80)
            print("Fleet Size Changes:")
            print("-" * 80)
            for depot in sorted(fleet_sizes.keys()):
                diff = fleet_sizes[depot] - original_fleet_sizes.get(depot, fleet_sizes[depot])
                if diff != 0:
                    sign = f"+{diff}" if diff > 0 else str(diff)
                    print(f"  {depot}: {original_fleet_sizes.get(depot, fleet_sizes[depot])} → {fleet_sizes[depot]}  ({sign})")
        
        # Calculate and print average idleness ratio
        if not self.vsp_results['infeasible_flag'] and depot_vehicle_assignments:
            avg_idle_ratio, vehicle_idle_ratios = self.calculate_average_idleness_ratio(df, depot_vehicle_assignments)
            print("-" * 80)
            print(f"Average Idleness Ratio: {avg_idle_ratio * 100:.2f}%")
            print(f"Total Assigned: {len(assigned_trip_ids)} / {len(df)}")
        
        print("="*80)

    def build_route_distance_matrix(self, route_number: str, trip_data: pd.DataFrame) -> Dict[str, Dict[str, float]]:
        """
        Build route distance matrix for a given route number.
        
        Constructs a distance matrix for a specific route by either loading an existing
        pre-computed matrix from disk or computing it using the road network engine.
        The distance matrix includes distances between all stops and depot nodes for
        the specified route.
        
        Args:
            route_number: Route identifier (e.g., "K-2" or "2")
            trip_data: DataFrame containing trip data with columns:
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon
                - Depot (optional)
                
        Returns:
            Nested dictionary mapping stop IDs to dictionaries of distances.
            Format: {stop_id: {stop_id: distance_km}}
            Includes both bus stops and depot nodes (e.g., "D08", "D17").
            
        Note:
            - If a pre-computed distance matrix exists, it will be loaded from disk
            - If not, the matrix will be computed using the road network engine
            - Depot nodes are automatically included in the distance matrix
            - The computed matrix is saved to disk for future use
            
        Example:
            >>> optimizer = VSPRouteOptimizer()
            >>> optimizer.fleet_sizes = {"Depot-08": 5}
            >>> trip_data = pd.DataFrame({
            ...     'Start Bus Stop ID': ['STOP001', 'STOP002'],
            ...     'End Bus Stop ID': ['STOP002', 'STOP001'],
            ...     'start_lat': [12.9716, 12.9352],
            ...     'start_lon': [77.5946, 77.6245],
            ...     'end_lat': [12.9352, 12.9716],
            ...     'end_lon': [77.6245, 77.5946],
            ...     'Depot': ['Depot-08', 'Depot-08']
            ... })
            >>> dist_matrix = optimizer.build_route_distance_matrix("K-2", trip_data)
            >>> print(dist_matrix['D08']['STOP001'])
            2.5
        """
        self.route_distance_matrix_file_path = str(Path(DEFAULT_DATA_PATHS['route_distance']) / f"Route-{route_number}-Distance-Matrix.csv")

        self.road_network_engine = None
        route_distance_matrix_file_exists = RoadNetworkDistanceEngine.check_route_distance_files_exist(route_number)

        if route_distance_matrix_file_exists:
            # Files exist - initialize engine without loading graph (will load if needed for other operations)
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=False)

            # Load distance files
            route_distance_matrix = self.load_distance_matrix(self.route_distance_matrix_file_path)

            if route_distance_matrix is not None:
                logger.info(f"Using existing route distance matrix for route {route_number}")
                # Convert DataFrame to nested dict format for _get_distance method
                self.route_distance_matrix = route_distance_matrix#.to_dict(orient='index')
            else:
                logger.warning(f"Route distance matrix check passed but loading failed. Computing route distance matrix...")
                # Initialize engine with graph loading
                if self.road_network_engine is None:
                    self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
                self._build_route_distance_matrix_from_computation(route_number=route_number, trip_data=trip_data)
        else:
            # Files don't exist - need to compute, so load graph
            logger.info(f"Route distance matrix not found for route {route_number}, computing route distance matrix...")
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
            self._build_route_distance_matrix_from_computation(route_number=route_number, trip_data=trip_data)

        return self.route_distance_matrix

    def _build_route_distance_matrix_from_computation(self, route_number: Optional[str], trip_data: pd.DataFrame) -> None:
        """
        Build route distance matrix by computing distances using in-memory cache.
        
        Computes a complete distance matrix for a route by:
        1. Mapping bus stops to road network nodes using KD-tree
        2. Extracting depot coordinates and adding depot nodes to the mapping
        3. Building an in-memory distance cache using Dijkstra's algorithm
        4. Creating a square distance matrix DataFrame with all stops and depots
        5. Saving the matrix to CSV with proper row and column labels
        
        This method uses a deterministic implementation that ensures:
        - Consistent ordering of stops and depots (sorted)
        - Proper handling of missing distances (filled with np.inf)
        - Diagonal elements set to 0.0 (distance from stop to itself)
        - Depot-to-stop and stop-to-depot distances included
        - Row labels preserved in saved CSV (first column: 'End Bus Stop ID')
        
        Args:
            route_number: Optional route identifier (e.g., "K-2")
            trip_data: DataFrame containing trip data with:
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon
                - Depot (optional, used to extract depot coordinates)
                
        Returns:
            None. The computed distance matrix is stored in self.route_distance_matrix
            and saved to disk via self.road_network_engine.save_distance_matrix().
            
        Side Effects:
            - Sets self.route_distance_matrix to the computed DataFrame
            - Saves distance matrix to CSV file
            - Logs progress and debug information
            
        Note:
            This is an internal method called by build_route_distance_matrix().
            Requires self.road_network_engine to be initialized with load_graph=True.
        """
        from pipelines.vehicle_scheduling_pipeline import extract_depot_coordinates_from_data

        import numpy as np
        import networkx as nx

        # Work on a copy
        data_for_distance_matrix = trip_data.copy()

        # Map stops to graph nodes (ensure deterministic ordering inside mapping function if possible)
        stop_to_node = self.road_network_engine.map_stops_to_nodes(data_for_distance_matrix)

        # Determine depot names (sorted)
        depot_names = []
        if 'Depot' in trip_data.columns:
            depot_names = sorted(trip_data['Depot'].dropna().unique().tolist())
        elif 'Depot Identifier' in trip_data.columns:
            depot_names = sorted(trip_data['Depot Identifier'].dropna().unique().tolist())
        elif self.fleet_sizes:
            depot_names = sorted(list(self.fleet_sizes.keys()))

        # Extract depot coordinates and add depot nodes to stop_to_node mapping (deterministic loop)
        depot_coordinates = {}
        if depot_names:
            depot_coordinates = extract_depot_coordinates_from_data(trip_data, depot_names) or {}
            if depot_coordinates:
                for depot_name in sorted(depot_coordinates.keys()):
                    lat, lon = depot_coordinates[depot_name]
                    depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                    depot_node = f"D{depot_num}"
                    # Query KD-tree to find nearest graph node
                    depot_coords = np.array([[lat, lon]])
                    try:
                        dists, idxs = self.road_network_engine.kdtree.query(depot_coords, k=1)
                        idx = int(idxs) if np.isscalar(idxs) else int(idxs[0])
                        depot_graph_node = self.road_network_engine.node_ids[idx]
                        stop_to_node[depot_node] = depot_graph_node
                        logger.debug(f"Added depot node {depot_node} -> graph node {depot_graph_node}")
                    except Exception as e:
                        logger.warning(f"KD-tree query failed for depot {depot_name}: {e}")

        # Build distance cache in memory (this function should be deterministic; if not, consider fixing it similarly)
        logger.info("Building distance cache for route distance matrix computation...")
        distance_cache = self.road_network_engine.build_distance_cache_in_memory(data_for_distance_matrix, stop_to_node)

        # Ensure depot distances are included in the cache (compute explicitly in deterministic order)
        if depot_coordinates:
            for depot_name in sorted(depot_coordinates.keys()):
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                depot_graph_node = stop_to_node.get(depot_node)
                if depot_graph_node and depot_graph_node in getattr(self.road_network_engine, 'G', {}):
                    if depot_node not in distance_cache:
                        try:
                            dist_dict = nx.single_source_dijkstra_path_length(
                                self.road_network_engine.G, depot_graph_node, weight=self.road_network_engine.weight
                            )
                            distance_cache[depot_node] = dist_dict
                            logger.debug(f"Computed/added distances for depot {depot_node} to cache")
                        except Exception as e:
                            logger.warning(f"Error computing distances for depot {depot_node}: {e}")

        # Compute route distance matrix DataFrame using engine
        logger.info("Computing route distance matrix DataFrame from engine...")
        route_distance_matrix_df = self.road_network_engine.compute_distance_matrix(
            data_for_distance_matrix, stop_to_node, distance_cache
        )

        # At this point route_distance_matrix_df should be a DataFrame where rows and columns
        # correspond to a (possibly different) set of stops. We'll enforce a deterministic
        # square indexing using the union of stops present and any depot nodes we added.
        if not isinstance(route_distance_matrix_df, pd.DataFrame):
            # Try to coerce to DataFrame if engine returned nested dict
            try:
                route_distance_matrix_df = pd.DataFrame(route_distance_matrix_df)
            except Exception:
                raise RuntimeError("compute_distance_matrix did not return a DataFrame or coercible object")

        # Build deterministic list of all stops (rows + columns + depots added)
        existing_rows = [str(x) for x in route_distance_matrix_df.index.astype(str).tolist()]
        existing_cols = [str(x) for x in route_distance_matrix_df.columns.astype(str).tolist()]
        all_stops = list(dict.fromkeys(existing_rows + existing_cols))  # preserve order: rows then cols

        # Ensure depot nodes are included
        if depot_coordinates:
            for depot_name in sorted(depot_coordinates.keys()):
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                if depot_node not in all_stops:
                    all_stops.append(depot_node)

        # Finally sort deterministically (use stable sorted to get reproducible ordering)
        all_stops_sorted = sorted(all_stops)

        # Reindex DataFrame to the deterministic stop order, fill missing with np.inf
        route_distance_matrix_df = route_distance_matrix_df.reindex(index=all_stops_sorted, columns=all_stops_sorted, fill_value=np.inf)

        # Fill diagonal with zeros
        try:
            np.fill_diagonal(route_distance_matrix_df.values, 0.0)
        except Exception:
            # In case of ragged data, set diag by label
            for s in all_stops_sorted:
                route_distance_matrix_df.loc[s, s] = 0.0

        # If depot distances need explicit filling from cache (safe lookups, deterministic loops)
        if depot_coordinates:
            for depot_name in sorted(depot_coordinates.keys()):
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                cache_dict = distance_cache.get(depot_node, {})
                # cache_dict keys may be graph node ids; we map other stops to graph nodes via stop_to_node
                for other_stop in all_stops_sorted:
                    if other_stop == depot_node:
                        continue
                    other_graph_node = stop_to_node.get(other_stop)
                    # If other_graph_node is present, look up cache by graph node; otherwise try direct stop key
                    dist_m = None
                    if other_graph_node is not None:
                        dist_m = cache_dict.get(other_graph_node)
                    if dist_m is None:
                        # fallback: maybe cache stored distances keyed by stop id strings
                        dist_m = cache_dict.get(other_stop)
                    if dist_m is None:
                        dist_km = np.inf
                    else:
                        try:
                            dist_km = float(dist_m) / 1000.0
                        except Exception:
                            dist_km = np.inf

                    # Write both directions deterministically
                    route_distance_matrix_df.loc[depot_node, other_stop] = dist_km
                    route_distance_matrix_df.loc[other_stop, depot_node] = dist_km

        # Build a DataFrame for saving with StopID as first column (deterministic order)
        df = route_distance_matrix_df.loc[all_stops_sorted, all_stops_sorted].copy()
        
        # Reset index to make it a column named 'End Bus Stop ID'
        df.reset_index(inplace=True)
        df.rename(columns={'index': 'End Bus Stop ID'}, inplace=True)
        
        # Ensure columns are in correct order (End Bus Stop ID first, then all stops)
        df = df[['End Bus Stop ID'] + all_stops_sorted]

        self.route_distance_matrix = df

        # Save with index=False since we've moved index to first column
        self.road_network_engine.save_distance_matrix(df, route_number=route_number)
        """
        # For internal use, convert to dict format with StopID as index
        df_for_dict = df.set_index('End Bus Stop ID')
        #self.route_distance_matrix = df_for_dict.to_dict(orient='index')

        # Load the saved file back into nested dict format used by solver
        try:
            self.route_distance_matrix = self.load_distance_matrix(self.route_distance_matrix_file_path)
        except Exception as e:
            logger.warning(f"Could not load saved route distance matrix, converting from DataFrame in-memory: {e}")
            # Convert DataFrame to nested dict directly
            nested = defaultdict(dict)
            for r in all_stops_sorted:
                for c in all_stops_sorted:
                    val = route_distance_matrix_df.loc[r, c]
                    try:
                        nested[r][c] = float(val) if not pd.isna(val) else np.inf
                    except Exception:
                        nested[r][c] = np.inf
            self.route_distance_matrix = nested"""

        logger.info(f"Route distance matrix computed and loaded: {len(all_stops_sorted)} stops")

    
    #def _build_route_distance_matrix_from_computation(self, route_number: Optional[str], trip_data: pd.DataFrame):
        """Build route distance matrix by computing distances using in-memory cache."""
        """
        from pipelines.vehicle_scheduling_pipeline import extract_depot_coordinates_from_data
        
        # Use distance_matrix_data if provided (includes depot trips), otherwise use trip_data
        # This ensures depot stops are included in the distance matrix even if depot trips were removed from trip_data
        data_for_distance_matrix = trip_data.copy()
        
        # Map stops to nodes
        stop_to_node = self.road_network_engine.map_stops_to_nodes(data_for_distance_matrix)
        
        # Extract depot coordinates from trip data and add depot nodes to stop_to_node mapping
        # This ensures depot-to-stop distances are computed correctly
        depot_names = []
        if 'Depot' in trip_data.columns:
            depot_names = sorted(trip_data['Depot'].dropna().unique().tolist())
        elif 'Depot Identifier' in trip_data.columns:
            depot_names = sorted(trip_data['Depot Identifier'].dropna().unique().tolist())
        elif self.fleet_sizes:
            depot_names = sorted(list(self.fleet_sizes.keys()))
        
        depot_coordinates = {}
        if depot_names:
            depot_coordinates = extract_depot_coordinates_from_data(trip_data, depot_names)
            
            # Add depot nodes to stop_to_node mapping
            if depot_coordinates:
                import numpy as np
                for depot_name, (lat, lon) in depot_coordinates.items():
                    depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                    depot_node = f"D{depot_num}"
                    depot_coords = np.array([[lat, lon]])
                    dists, idxs = self.road_network_engine.kdtree.query(depot_coords, k=1)
                    if np.isscalar(idxs):
                        idx = idxs
                    else:
                        idx = idxs[0] if len(idxs) > 0 else 0
                    depot_graph_node = self.road_network_engine.node_ids[idx]
                    stop_to_node[depot_node] = depot_graph_node
                    logger.debug(f"Added depot node {depot_node} to stop_to_node mapping")
        
        # Build distance cache in memory (not saved) - needed for distance matrix computation
        logger.info("Building distance cache for route distance matrix computation...")
        distance_cache = self.road_network_engine.build_distance_cache_in_memory(data_for_distance_matrix, stop_to_node)
        
        # Add depot nodes to distance cache if depot coordinates were found
        if depot_coordinates:
            import networkx as nx
            import numpy as np
            # Add depot nodes to distance cache explicitly
            for depot_name, (lat, lon) in depot_coordinates.items():
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                depot_graph_node = stop_to_node.get(depot_node)
                if depot_graph_node and depot_graph_node in self.road_network_engine.G.nodes:
                    try:
                        dist_dict = nx.single_source_dijkstra_path_length(
                            self.road_network_engine.G, depot_graph_node, weight=self.road_network_engine.weight
                        )
                        distance_cache[depot_node] = dist_dict
                        logger.debug(f"Added depot node {depot_node} to distance cache")
                    except Exception as e:
                        logger.warning(f"Error computing distances for depot {depot_node}: {e}")
            logger.info(f"Added {len(depot_coordinates)} depot nodes to distance cache")
        
        # Compute route distance matrix
        logger.info("Computing route distance matrix...")
        route_distance_matrix_df = self.road_network_engine.compute_distance_matrix(
            data_for_distance_matrix, stop_to_node, distance_cache
        )
        
        # Add depot nodes to the distance matrix DataFrame if depot coordinates were found
        # This ensures the distance matrix includes depot-to-stop and stop-to-depot distances
        if depot_coordinates:
            all_stops = set(route_distance_matrix_df.index) | set(route_distance_matrix_df.columns)
            for depot_name in depot_coordinates.keys():
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                all_stops.add(depot_node)
            
            # Reindex DataFrame to include all stops (depots + trip stops)
            all_stops_sorted = sorted(all_stops)
            #route_distance_matrix_df = route_distance_matrix_df.reindex(index=all_stops_sorted, columns=all_stops_sorted, fill_value=np.inf)
            
            # Fill diagonal with zeros
            np.fill_diagonal(route_distance_matrix_df.values, 0.0)
            
            # Fill depot distances from cache
            for depot_name, (lat, lon) in depot_coordinates.items():
                depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_node = f"D{depot_num}"
                depot_graph_node = stop_to_node.get(depot_node)
                if depot_graph_node and depot_node in distance_cache:
                    cache_dict = distance_cache[depot_node]  # This is node_id -> distance_m
                    for other_stop in all_stops_sorted:
                        if other_stop == depot_node:
                            continue
                        other_graph_node = stop_to_node.get(other_stop)
                        if other_graph_node:
                            dist_m = cache_dict.get(other_graph_node, np.inf)
                            dist_km = dist_m / 1000.0 if not np.isinf(dist_m) else np.inf
                            route_distance_matrix_df.loc[depot_node, other_stop] = dist_km
                            route_distance_matrix_df.loc[other_stop, depot_node] = dist_km
                    logger.debug(f"Added depot node {depot_node} distances to distance matrix")

        all_stops_sorted = sorted(all_stops)
        df = pd.DataFrame(route_distance_matrix_df.loc[all_stops_sorted, all_stops_sorted].values,
                  columns=all_stops_sorted)
        df.insert(0, "StopID", all_stops_sorted)
        df.reset_index(drop=True, inplace=True)  # Reset index to 0..n-1

        #df = pd.DataFrame(route_distance_matrix_df.values, columns=all_stops)
        #df.insert(0, "StopID", all_stops)   # Add as first column
        #df.reset_index(drop=True, inplace=True)  # Reset index to 0..n-1

        # Save route distance matrix
        self.road_network_engine.save_distance_matrix(df, route_number=route_number)
        
        # Convert DataFrame to nested dict format for _get_distance method
        self.route_distance_matrix = self.load_distance_matrix(str(TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route' / f'Route-{route_number}-Distance-Matrix.parquet'))#route_distance_matrix_df.to_dict(orient='index')

        print(type(self.route_distance_matrix))
        
        logger.info(f"Route distance matrix computed: {len(route_distance_matrix_df)} x {len(route_distance_matrix_df)} stops")"""


class RouteIdMatcher:
    """
    Route ID Matcher to find matching route IDs based on stop name similarity.
    
    This class provides functionality to match route IDs by analyzing stop name
    similarity. It uses tokenization, normalization, and similarity scoring to
    find routes that match given start and end stop names.
    
    The matching algorithm:
    1. Normalizes stop names (removes parentheses, special characters)
    2. Extracts tokens from available route IDs
    3. Generates acronym variations for stop names
    4. Scores similarity between tokens and stop name words
    5. Matches routes containing both start and end tokens
    
    Attributes:
        route_ids (list): List of available route IDs to search
        tokens (set): Set of unique tokens extracted from route IDs
        
    Example:
        >>> route_ids = ["K-2_MRSBS_HBL2_UP", "K-2_HBL2_MRSBS_DOWN"]
        >>> matcher = RouteIdMatcher(route_ids)
        >>> matches = matcher.find_route("MRSBS", "HBL2")
        >>> print(matches)
        ["K-2_MRSBS_HBL2_UP"]
    """
    def __init__(self, route_ids: list):
        """
        Initialize Route ID Matcher with a list of available route IDs.
        
        Args:
            route_ids: List of route ID strings to search through.
                Route IDs typically follow format: "{route}_{start}_{end}_{direction}"
                
        Returns:
            None
            
        Example:
            >>> route_ids = ["K-2_MRSBS_HBL2_UP", "K-2_HBL2_MRSBS_DOWN"]
            >>> matcher = RouteIdMatcher(route_ids)
        """
        self.route_ids = route_ids
        self.tokens = self._extract_tokens(route_ids)

    @staticmethod
    def _normalize(text: str) -> str:
        """
        Normalize text by removing extra content and special characters.
        
        Removes parentheses content (e.g., "(Towards ...)"), converts to lowercase,
        and strips non-alphanumeric characters except spaces.
        
        Args:
            text: Input text string to normalize
            
        Returns:
            Normalized lowercase string with only alphanumeric characters and spaces
            
        Example:
            >>> RouteIdMatcher._normalize("MRSBS (Towards City)")
            "mrsbs"
        """
        text = re.sub(r"\(.*?\)", "", text)  # Remove "(Towards ...)"
        text = text.lower()
        return re.sub(r"[^a-z0-9 ]", "", text).strip()

    @staticmethod
    def _acronym(text: str) -> list:
        """
        Generate acronym variations from text.
        
        Creates two variations:
        1. Initials: First letter of each word
        2. Collapsed: All words concatenated
        
        Args:
            text: Input text string
            
        Returns:
            List of two acronym variations (both lowercase)
            
        Example:
            >>> RouteIdMatcher._acronym("MRSBS HBL2")
            ["mh", "mrsbshbl2"]
        """
        parts = text.split()
        initials = "".join(p[0] for p in parts)
        collapsed = "".join(parts)
        return [initials.lower(), collapsed.lower()]

    @staticmethod
    def _score_similarity(token: str, words: list) -> float:
        """
        Calculate maximum similarity score between token and words.
        
        Uses SequenceMatcher to compute similarity ratios and returns the maximum.
        
        Args:
            token: Token string to match
            words: List of word strings to compare against
            
        Returns:
            Maximum similarity ratio (0.0 to 1.0) between token and any word
            
        Example:
            >>> RouteIdMatcher._score_similarity("mrsbs", ["mrsbs", "hbl2"])
            1.0
        """
        return max(SequenceMatcher(None, token, w).ratio() for w in words)

    @staticmethod
    def _extract_tokens(route_ids: list) -> set:
        """
        Extract all unique tokens from route IDs.
        
        Splits route IDs by underscore and collects all unique tokens.
        
        Args:
            route_ids: List of route ID strings
            
        Returns:
            Set of unique lowercase tokens extracted from route IDs
            
        Example:
            >>> RouteIdMatcher._extract_tokens(["K-2_MRSBS_HBL2_UP"])
            {"k-2", "mrsbs", "hbl2", "up"}
        """
        tokens = set()
        for rid in route_ids:
            tokens.update(rid.lower().split("_"))
        return tokens

    def _find_best_token(self, stop_name: str) -> str:
        """
        Find the best matching token for a stop name.
        
        Normalizes the stop name, generates acronyms, and scores similarity
        against all available tokens to find the best match.
        
        Args:
            stop_name: Stop name string to match
            
        Returns:
            Best matching token string from self.tokens
            
        Example:
            >>> matcher = RouteIdMatcher(["K-2_MRSBS_HBL2_UP"])
            >>> matcher._find_best_token("MRSBS")
            "mrsbs"
        """
        clean = self._normalize(stop_name)
        acronyms = self._acronym(clean)

        words = clean.split() + acronyms

        scored = [
            (token, self._score_similarity(token, words))
            for token in self.tokens
        ]

        best_token = max(scored, key=lambda x: x[1])[0]
        return best_token

    def find_route(self, start_name: str, end_name: str) -> Optional[List[str]]:
        """
        Find matching route IDs based on stop name similarity.
        
        Matches routes that contain both start and end stop tokens. Uses
        similarity scoring to handle variations in stop name formatting.
        
        Args:
            start_name: Start stop name (e.g., "MRSBS")
            end_name: End stop name (e.g., "HBL2")
            
        Returns:
            List of matching route ID strings, or None if no matches found
            
        Example:
            >>> route_ids = ["K-2_MRSBS_HBL2_UP", "K-2_HBL2_MRSBS_DOWN"]
            >>> matcher = RouteIdMatcher(route_ids)
            >>> matches = matcher.find_route("MRSBS", "HBL2")
            >>> print(matches)
            ["K-2_MRSBS_HBL2_UP"]
        """
        start_token = self._find_best_token(start_name)
        end_token = self._find_best_token(end_name)

        matches = [
            rid for rid in self.route_ids
            if f"_{start_token}_" in rid.lower() and f"_{end_token}_" in rid.lower()
        ]

        return matches if matches else None




def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description='Run VSP optimization for specified depot(s) and schedule type(s)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
    Examples:
    # Version 1: Minimize deadheading for specific depot and schedule types
    python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize deadheading --version ver1

    # Version 2: Minimize interlining for all schedule types in depot
    python vsp-depot.py --depots 08 --schedule-types "General Shift" "Day Out" "Night Out" --minimize interlining --version ver2

    # Version 1: Minimize both for multiple depots
    python vsp-depot.py --depots 08 17 26 --schedule-types "Day Out" --minimize both --version ver1

    # Version 2: Minimize deadheading (default version)
    python vsp-depot.py --depots 08 --schedule-types "Day Out" --minimize deadheading

    Note:
    - Depot input: depot numbers (e.g., 08, 17, 26) or "all" for all depots
    - Schedule input: schedule types (e.g., "General Shift", "Day Out", "Night Out", "Late General Shift", "Night Service")
    - Version: ver1 (minimize cost) or ver2 (maximize trips minus costs, default)
    - Fleet size is automatically calculated as number of unique schedules + 20% safety margin per depot
    - All outputs are automatically saved to 'vsp-output' folder (created if not exists)
    - Depot coordinates are automatically extracted from trip data (no need to provide coordinates)
        """
    )

    parser.add_argument(
        '--route-id',
        type=str,
        required=True,
        help='Route id (e.g., K-2)'
    )

    parser.add_argument(
        '--schedule-types',
        nargs='+',
        required=True,
        help='Schedule types: "General Shift", "Day Out", "Night Out", "Late General Shift", "Night Service"'
    )

    parser.add_argument(
        '--minimize',
        choices=['deadheading', 'interlining', 'both'],
        default='both',
        help='Optimization objective: minimize deadheading, interlining, or both (default: both)'
    )

    parser.add_argument(
        '--version',
        choices=['ver1', 'ver2', 'ver3'],
        default='ver3',
        help='VSP version: ver1 (minimize cost) or ver2 (maximize trips minus costs) or ver3 (minimize interlining) (default: ver3)'
    )

    parser.add_argument(
        '--route-prefix',
        type=str,
        default=None,
        help='Route prefix to filter (e.g., K-2)'
    )

    parser.add_argument(
        '--solver-output',
        action='store_true',
        help='Show solver output during optimization'
    )

    parser.add_argument(
        '--no-plots',
        action='store_true',
        help='Skip generating visualization plots'
    )

    return parser.parse_args()


def main():
    """Main function to run VSP optimization."""
    args = parse_arguments()

    print("\n" + "="*60)
    print("VSP Route Optimization")
    print("="*60)
    print(f"Route: {args.route_id}")
    print(f"Schedule Types: {args.schedule_types}")
    print(f"Objective: Minimize {args.minimize}")
    print(f"VSP Version: {args.version}")
    print(f"Output: vsp-output/ (all results will be saved here)")
    print("="*60 + "\n")

    # Initialize optimizer (fleet sizes will be calculated automatically)
    # Depot coordinates will be extracted automatically from trip data
    optimizer = VSPRouteOptimizer(
        fleet_sizes={}  # Will be calculated from unique schedules
    )

    args.depots = 'all'

    # run parameters
    interval_minutes = data_pipeline_config.BASE_INTER_DEPARTURE_TIME
    extra_vehicles = data_pipeline_config.EXTRA_VEHICLES

    try:
        # Load and preprocess data
        # Load all schedule types initially, then filter by args.schedule_types later
        route_distance_matrix = None
        route_matrix_file_path = str(Path(DEFAULT_DATA_PATHS['route_distance']) / f'Route-{args.route_id}-Distance-Matrix.csv')
        if not os.path.exists(route_matrix_file_path):
            logger.error(f"Route distance matrix file not found: {route_matrix_file_path}")
            processed_data_all = optimizer.load_and_preprocess(
                depot_numbers=args.depots,
                schedule_types='all',
                route_prefix=args.route_id
            )
            logger.info(f"Building route distance matrix for route {args.route_id}")
            route_distance_matrix = optimizer.build_route_distance_matrix(args.route_id, processed_data_all)

        # Load all schedule types initially, then filter by args.schedule_types later
        processed_data = optimizer.load_and_preprocess(
            depot_numbers=args.depots,
            schedule_types=args.schedule_types,
            route_prefix=args.route_id
        )
        if route_distance_matrix is None:   
            route_distance_matrix = pd.read_csv(route_matrix_file_path)#optimizer.load_distance_matrix(route_matrix_file_path)
            logger.info(f"Loaded route distance matrix for route {args.route_id}")

        if processed_data.empty:
            print("\nNo data found for specified criteria. Please check your inputs.")
            print(f"Requested depots: {args.depots}")
            print(f"Requested schedule types: {args.schedule_types}")
            return 1

        print(f"\nLoaded {len(processed_data)} trips")
        print(f"Unique schedules: {processed_data['Schedule Number'].nunique()}")

        fleet_sizes = optimizer.calculate_fleet_size()

        # Load route master
        route_master = pd.read_excel(DEFAULT_DATA_PATHS['route_master'], skiprows=7, skipfooter=2)

        # load actual trips
        actual_trips = pd.read_csv(DEFAULT_DATA_PATHS['actual_trips'])

        # Change the second column name to 'Route Number' in Route Master
        cols = route_master.columns.tolist()
        cols[1] = "Route Number"      # index 1 = second column
        route_master.columns = cols

        # Filter route master for given route id
        all_route_ids = route_master[route_master['Route Number'].str.startswith(args.route_id)].values.tolist()

        route_info = route_master[route_master['Route Number'] == args.route_id]

        # filter up and down route trips
        up_route_trips = actual_trips[
            (actual_trips['route_id'].str.startswith(args.route_id)) &
            (actual_trips['route_id'].str.split('_').str[0] == args.route_id) &
            (actual_trips['route_id'].str.split('_').str[-1] == 'UP')
        ]

        down_route_trips = actual_trips[
            (actual_trips['route_id'].str.startswith(args.route_id)) &
            (actual_trips['route_id'].str.split('_').str[0] == args.route_id) &
            (actual_trips['route_id'].str.split('_').str[-1] == 'DOWN')
        ]

        # Make column Direction uppercase
        processed_data['Direction'] = processed_data['Direction'].str.upper()
        # Filter UP trips from route trips
        processed_up_trips = processed_data[(processed_data['Route Number'] == args.route_id) & (processed_data['Direction'] == 'UP')].copy()
        # Create new column by combining Route Number Start and End Stops and Direction
        processed_up_trips['Route_Start_End_Direction'] = processed_up_trips['Route Number'] + '_' + processed_up_trips['Start Bus Stop ID'] + '_' + processed_up_trips['End Bus Stop ID'] + '_' + processed_up_trips['Direction']
        up_trip_ids = processed_up_trips['Route_Start_End_Direction'].unique()

        # Filter DOWN trips from route trips
        processed_down_trips = processed_data[(processed_data['Route Number'] == args.route_id) & (processed_data['Direction'] == 'DOWN')].copy()
        # Create new column by combining Route Number Start and End Stops and Direction
        processed_down_trips['Route_Start_End_Direction'] = processed_down_trips['Route Number'] + '_' + processed_down_trips['Start Bus Stop ID'] + '_' + processed_down_trips['End Bus Stop ID'] + '_' + processed_down_trips['Direction']
        down_trip_ids = processed_down_trips['Route_Start_End_Direction'].unique()

        # Filtered route trips up and down
        filtered_route_trips_up = actual_trips[actual_trips['route_id'].isin(up_trip_ids)]
        filtered_route_trips_down = actual_trips[actual_trips['route_id'].isin(down_trip_ids)]

        # Create route ID matcher for filtered route trips up   
        route_id_matcher_up = RouteIdMatcher(filtered_route_trips_up['route_id'].unique())

        # Find matching route IDs for filtered route trips up
        matched_route_ids_up = route_id_matcher_up.find_route(route_info['Source'].values[0], route_info['Destination'].values[0])

        # Create route ID matcher for filtered route trips down
        route_id_matcher_down = RouteIdMatcher(filtered_route_trips_down['route_id'].unique())

        # Find matching route IDs for filtered route trips down
        matched_route_ids_down = route_id_matcher_down.find_route(route_info['Source'].values[0], route_info['Destination'].values[0])

        # Get all unique route IDs from matched route IDs up and down
        all_matched_route_ids = list(set(matched_route_ids_up + matched_route_ids_down))

        time_blocks_raw = generate_time_blocks_from_csv(DEFAULT_DATA_PATHS['actual_trips'],
                                                     matched_route_ids_up[0])
        
        if args.schedule_types[0] == "General Shift":
            start_time_str = SCHEDULE_TIMING["General Shift"]["start_time"]
            end_time_str = SCHEDULE_TIMING["General Shift"]["end_time"]
        elif args.schedule_types[0] == "Day Out":
            start_time_str = SCHEDULE_TIMING["Day Out"]["start_time"]
            end_time_str = SCHEDULE_TIMING["Day Out"]["end_time"]
        elif args.schedule_types[0] == "Night Out":
            start_time_str = SCHEDULE_TIMING["Night Out"]["start_time"]
            end_time_str = SCHEDULE_TIMING["Night Out"]["end_time"]
        elif args.schedule_types[0] == "Late General Shift":
            start_time_str = SCHEDULE_TIMING["Late General Shift"]["start_time"]
            end_time_str = SCHEDULE_TIMING["Late General Shift"]["end_time"]
        elif args.schedule_types[0] == "Night Service":
            start_time_str = SCHEDULE_TIMING["Night Service"]["start_time"]
            end_time_str = SCHEDULE_TIMING["Night Service"]["end_time"]
        else:
            raise ValueError(f"Invalid schedule type: {args.schedule_types}")

        up_dict = json.loads(actual_trips.loc[actual_trips['route_id'] == matched_route_ids_up[0], 'hourly_stats'].iloc[0])['0']

        down_dict = json.loads(actual_trips.loc[actual_trips['route_id'] == matched_route_ids_down[0], 'hourly_stats'].iloc[0])['0']

        processed_up_trip = processed_up_trips[processed_up_trips['Route_Start_End_Direction'] == matched_route_ids_up[0]].drop_duplicates()
        processed_down_trip = processed_down_trips[processed_down_trips['Route_Start_End_Direction'] == matched_route_ids_down[0]].drop_duplicates()

        # Extract Start and End Bus Stop IDs from processed_up_trip
        start_bus_stop = processed_up_trip['Start Bus Stop ID'].values[0]
        end_bus_stop = processed_up_trip['End Bus Stop ID'].values[0]

        # Remove any numbers from start_bus_stop_id and end_bus_stop_id
        start_bus_stop_id = re.sub(r'\d+', '', start_bus_stop)
        end_bus_stop_id = re.sub(r'\d+', '', end_bus_stop)

        up_distance = up_dict['distance_m'] / 1000 # in km
        down_distance = down_dict['distance_m'] / 1000 # in km

        base_date = date.today()
        
        # generate trips
        combined_df = generate_combined_trips(
            time_blocks_raw,
            start_bus_stop_id,
            end_bus_stop_id,
            start_time_str,
            end_time_str,
            interval_minutes,
            up_distance,
            down_distance,
            base_date,
            TIME_PERIODS=data_pipeline_config.TIME_PERIODS,
            interval_adjustments=data_pipeline_config.INTERVAL_ADJUSTMENTS,
        )
        logger.info(f"Generated {len(combined_df)} trips")

        # default depot column for regular trips is "NA"
        combined_df["Depot"] = "NA"

        combined_df = apply_mandatory_trips(
            combined_df,
            data_pipeline_config.MANDATORY_TRIPS,
            up_distance,
            down_distance,
            base_date
        )
        logger.info(f"Applied {len(data_pipeline_config.MANDATORY_TRIPS)} mandatory trips")
        
        # Convert version string to integer
        version_map = {'ver1': 1, 'ver2': 2, 'ver3': 3}
        vsp_version = version_map.get(args.version, 2)
        
        logger.info(f"Using VSP Version {vsp_version} ({args.version})")
        if vsp_version == 1:
            logger.info("Version 1: Minimize total cost with circulation constraints")
        elif vsp_version == 2:
            logger.info("Version 2: Maximize trips served minus non-trip costs with fixed circulation")
        elif vsp_version == 3:
            logger.info("Version 3: Custom timetable with Variable frequency VSP")
        else:
            raise ValueError(f"Invalid VSP version: {vsp_version}")

        # --- Fix column names ---
        route_distance_matrix.columns = (
            route_distance_matrix.columns
            .str.replace(start_bus_stop, start_bus_stop_id)
            .str.replace(end_bus_stop, end_bus_stop_id)
        )

        # --- Fix the StopID column (first column) ---
        route_distance_matrix.iloc[:, 0] = (
            route_distance_matrix.iloc[:, 0]
            .astype(str)
            .str.replace(start_bus_stop, start_bus_stop_id)
            .str.replace(end_bus_stop, end_bus_stop_id)
        )

        route_distance_matrix = optimizer.load_distance_matrix(route_distance_matrix)

        # Run optimization (fleet sizes will be calculated automatically)
        # All outputs are saved to vsp-output folder automatically
        if vsp_version == 3:
            # Version 3 uses VSPRouteOptimizer
            results = optimizer.run_optimization(
                df=combined_df,
                vsp_type='route',
                fleet_sizes=fleet_sizes,
                all_distances=route_distance_matrix,
                minimize_option=args.minimize,
                version=vsp_version,
                solver_output=args.solver_output,
                generate_plots=not args.no_plots,
                extra_vehicles=extra_vehicles
            )

            # Print results
            optimizer.print_results()

            # Generate file identifier for display
            file_id = optimizer._generate_file_identifier(
                depot_numbers=args.depots if isinstance(args.depots, list) else [args.depots],
                schedule_types=args.schedule_types,
                route_prefix=args.route_id,
                version=vsp_version
            )
            # Save results
            optimizer.save_results(output_dir="vsp-output", file_identifier=file_id, route_number=args.route_id)
        else:
            # Versions 1 and 2 use VehicleSchedulingPipeline
            logger.error(f"Version {vsp_version} should use vsp-depot.py with VehicleSchedulingPipeline")
            return 1
        
        print("\nOptimization complete!")
        print(f"   All results saved to: vsp-output/")
        print(f"   File identifier: {file_id}")
        print(f"   - Vehicle schedules: vsp-output/vehicle_schedules_{file_id}.csv")
        print(f"   - Summary: vsp-output/vsp_summary_{file_id}.csv")
        print(f"   - Depot results: vsp-output/depot_results_{file_id}.csv")
        print(f"   - Vehicle paths: vsp-output/vehicle_paths_details_{file_id}.csv")
        print(f"   - Unused vehicles: vsp-output/unused_vehicles_{file_id}.csv")
        print(f"   - Gantt chart: vsp-output/vehicle_gantt_{file_id}.html")

        return 0

    except Exception as e:
        logger.error(f"Error during optimization: {e}", exc_info=True)
        print(f"\nError: {e}")
        return 1


if __name__ == '__main__':
    sys.exit(main())