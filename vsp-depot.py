#!/usr/bin/env python3
"""
VSP Depot Optimization Script

Runs Vehicle Scheduling Problem (VSP) optimization for specified depot(s) and schedule type(s).
Supports minimizing deadheading, interlining, or both.

Usage:
    python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize deadheading --version ver1
    python vsp-depot.py --depots 08 17 --schedule-types "General Shift" --minimize both --version ver2
    python vsp-depot.py --depots all --schedule-types "Day Out" "Night Out" --minimize interlining --version ver1

Note:
    - Depot input: depot numbers (e.g., 08, 17, 26) or "all" for all depots
    - Schedule input: schedule types (e.g., "General Shift", "Day Out", "Night Out", "Late General Shift", "Night Service")
    - Fleet size is automatically calculated as number of unique schedules per depot (no additional vehicles)
    - Version: ver1 (minimize cost) or ver2 (maximize trips minus costs)
    - All outputs are saved to 'vsp-output' folder automatically
"""

import sys
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional
import pandas as pd
from datetime import datetime

# Add ts-vsp root to path
sys.path.insert(0, str(Path(__file__).parent))

from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    DEFAULT_FLEET_SIZES,
    VSP_CONFIG
)
from pipelines.vehicle_scheduling_pipeline import VehicleSchedulingPipeline, VSPSolver
from pipelines.data_pipeline_utils import remove_depot_trips

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class VSPDepotOptimizer:
    """
    VSP Optimization for specific depots and schedules.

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
        Initialize VSP Depot Optimizer.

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

        logger.info(f"Preprocessing data for depots: {depot_list}")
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

        fleet_sizes = {}

        # Group by depot and count unique schedules
        # Sort depots to ensure deterministic processing order
        if 'Depot' in self.processed_data.columns:
            for depot, group in sorted(self.processed_data.groupby('Depot'), key=lambda x: str(x[0])):
                unique_schedules = group['Schedule Number'].nunique()
                # Fleet size equals number of unique schedules (no additional vehicles)
                fleet_size = unique_schedules
                fleet_sizes[str(depot)] = fleet_size
                logger.info(f"{depot}: {unique_schedules} unique schedules -> Fleet size: {fleet_size}")
        elif 'Depot Identifier' in self.processed_data.columns:
            for depot, group in sorted(self.processed_data.groupby('Depot Identifier'), key=lambda x: str(x[0])):
                unique_schedules = group['Schedule Number'].nunique()
                # Fleet size equals number of unique schedules (no additional vehicles)
                fleet_size = unique_schedules
                fleet_sizes[str(depot)] = fleet_size
                logger.info(f"{depot}: {unique_schedules} unique schedules -> Fleet size: {fleet_size}")
        else:
            # If no depot column, use all data
            unique_schedules = self.processed_data['Schedule Number'].nunique()
            # Fleet size equals number of unique schedules (no additional vehicles)
            fleet_size = unique_schedules
            fleet_sizes['all'] = fleet_size
            logger.info(f"Total unique schedules: {unique_schedules} -> Fleet size: {fleet_size}")

        return fleet_sizes

    def get_depot_coordinates_from_data(self) -> Dict[str, Tuple[float, float]]:
        """
        Extract depot coordinates from processed trip data.
        
        Automatically extracts depot coordinates by analyzing trip data for depot-related
        stops. Looks for stops starting with depot prefixes (D{number} or F{number}) and
        extracts their coordinates from the first trip associated with each depot.
        
        Returns:
            Dictionary mapping depot names to (lat, lon) coordinate tuples.
            Example: {"Depot-08": (12.9716, 77.5946), "Depot-17": (12.9352, 77.6245)}
            
        Note:
            Requires processed_data to be available (from load_and_preprocess()).
            If no depot coordinates are found, returns an empty dictionary.
            
        Example:
            >>> optimizer = VSPDepotOptimizer()
            >>> optimizer.load_and_preprocess(
            ...     depot_numbers=["08", "17"],
            ...     schedule_types=["Day Out"]
            ... )
            >>> depot_coords = optimizer.get_depot_coordinates_from_data()
            >>> print(depot_coords)
            {"Depot-08": (12.9716, 77.5946), "Depot-17": (12.9352, 77.6245)}
        """
        from pipelines.vehicle_scheduling_pipeline import extract_depot_coordinates_from_data
        
        if self.processed_data is None or self.processed_data.empty:
            return {}
        
        # Get depot names from processed data or fleet_sizes
        # Sort depot names to ensure deterministic order
        if 'Depot' in self.processed_data.columns:
            depot_names = sorted(self.processed_data['Depot'].dropna().unique().tolist())
        else:
            depot_names = sorted(list(self.fleet_sizes.keys()))
        
        # Extract coordinates from trip data
        depot_coords = extract_depot_coordinates_from_data(self.processed_data, depot_names)
        return depot_coords

    def _generate_file_identifier(self, depot_numbers: List[str], schedule_types: List[str], 
                                  route_prefix: Optional[str], version: int) -> str:
        """
        Generate deterministic file identifier from depot, schedule type, route, and version.
        
        Creates a standardized file identifier string used for naming output files.
        The identifier is deterministic (sorted inputs) to ensure consistent naming
        across runs with the same parameters.
        
        Args:
            depot_numbers: List of depot numbers or names (e.g., ["08", "17"] or ["Depot-08"])
            schedule_types: List of schedule types (e.g., ["Day Out", "Night Out"])
            route_prefix: Optional route prefix (e.g., "K-2"). If None, omitted from identifier
            version: VSP version integer (1 or 2)
        
        Returns:
            File identifier string with format:
            "{depots}_{schedules}_{route}_{version}"
            Example: "D08_D17_DayOut_NightOut_K2_ver2"
            
        Note:
            - Depots are sorted and formatted as "D{number}"
            - Schedule types are sorted and cleaned (spaces/special chars removed)
            - Route prefix is cleaned and included only if provided
            - Version is formatted as "ver{number}"
            
        Example:
            >>> optimizer = VSPDepotOptimizer()
            >>> file_id = optimizer._generate_file_identifier(
            ...     depot_numbers=["08", "17"],
            ...     schedule_types=["Day Out", "Night Out"],
            ...     route_prefix="K-2",
            ...     version=2
            ... )
            >>> print(file_id)
            "D08_D17_DayOut_NightOut_K2_ver2"
        """
        parts = []
        
        # Depot identifier
        # Sort depot numbers to ensure deterministic file identifier
        depot_parts = []
        for depot in sorted(depot_numbers):
            if depot == 'all':
                depot_parts.append('all')
            elif depot.startswith('Depot-'):
                depot_num = depot.replace('Depot-', '').lstrip('0') or '0'
                depot_parts.append(f'D{depot_num.zfill(2)}')
            else:
                depot_num = depot.lstrip('0') or '0'
                depot_parts.append(f'D{depot_num.zfill(2)}')
        
        if len(depot_parts) == 1:
            parts.append(depot_parts[0])
        elif len(depot_parts) <= 3:
            parts.append('_'.join(depot_parts))
        else:
            parts.append(f'{len(depot_parts)}depots')
        
        # Schedule type identifier
        # Sort schedule types to ensure deterministic file identifier
        schedule_parts = []
        for sched_type in sorted(schedule_types):
            # Clean schedule type name (remove spaces, special chars)
            clean_name = sched_type.replace(' ', '').replace('-', '').replace('_', '')
            schedule_parts.append(clean_name)
        
        if len(schedule_parts) == 1:
            parts.append(schedule_parts[0])
        elif len(schedule_parts) <= 2:
            parts.append('_'.join(schedule_parts))
        else:
            parts.append(f'{len(schedule_parts)}schedules')
        
        # Route prefix identifier
        if route_prefix:
            route_clean = route_prefix.replace('-', '').replace('_', '').replace(' ', '')
            parts.append(route_clean)
        
        # Version identifier
        parts.append(f'ver{version}')
        
        return '_'.join(parts)

    def adjust_vsp_weights(self, minimize_option: str) -> Tuple[float, float]:
        """
        Adjust VSP cost multipliers based on optimization objective.
        
        Modifies cost multipliers to emphasize different optimization objectives:
        - Deadheading: Increases operating costs (deadhead penalties) relative to fixed costs
        - Interlining: Further increases operating costs to penalize interlining more
        - Both: Balances both objectives with moderate increases
        
        Args:
            minimize_option: Optimization objective string.
                Options: 'deadheading', 'interlining', or 'both'
                
        Returns:
            Tuple of (operating_cost_multiplier, fixed_cost_multiplier).
            Multipliers are applied to base values from self.operating_cost_multiplier
            and self.fixed_cost_multiplier.
            
        Example:
            >>> optimizer = VSPDepotOptimizer(
            ...     operating_cost_multiplier=80.0,
            ...     fixed_cost_multiplier=16000.0
            ... )
            >>> op_cost, fixed_cost = optimizer.adjust_vsp_weights('deadheading')
            >>> print(f"Operating: {op_cost}, Fixed: {fixed_cost}")
            Operating: 160.0, Fixed: 8000.0
        """
        base_operating = self.operating_cost_multiplier
        base_fixed = self.fixed_cost_multiplier

        if minimize_option == 'deadheading':
            # Increase deadhead costs (operating costs) relative to fixed costs
            return base_operating * 2.0, base_fixed * 0.5
        elif minimize_option == 'interlining':
            # Interlining is handled through deadhead arcs, so similar to deadheading
            # But we can emphasize it more
            return base_operating * 3.0, base_fixed * 0.5
        elif minimize_option == 'both':
            # Balance both objectives
            return base_operating * 2.0, base_fixed * 1.0
        else:
            return base_operating, base_fixed

    def run_optimization(self,
                        minimize_option: str = 'both',
                        vsp_type: str = 'depot',
                        version: int = 2,
                        solver_output: bool = False,
                        generate_plots: bool = True) -> Dict:
        """
        Run VSP optimization with specified objective and version.

        Args:
            minimize_option: 'deadheading', 'interlining', or 'both'
            vsp_type: 'depot' (default) or 'route'
            version: VSP version (1 or 2). 
                Version 1: Minimize total cost, all trips must be served
                Version 2: Maximize trip kilometers and minimize interlining distance, trips can be dropped
            solver_output: Whether to show solver output
            generate_plots: Whether to generate visualizations

        Returns:
            Dictionary with VSP results
            
        Note:
            All outputs are automatically saved to 'vsp-output' folder
        """
        if self.processed_data is None or self.processed_data.empty:
            raise ValueError("No processed data available. Run load_and_preprocess() first.")

        logger.info(f"Running VSP optimization with objective: {minimize_option}")

        # Calculate fleet sizes from unique schedules per depot (no additional vehicles)
        fleet_sizes = self.calculate_fleet_size()
        logger.info(f"Calculated fleet sizes (equal to number of unique schedules): {fleet_sizes}")

        # Get depot numbers from fleet_sizes keys
        # Sort depot numbers to ensure deterministic processing order
        depot_numbers = sorted(list(fleet_sizes.keys()))
        
        # Convert depot names to numbers if needed (e.g., "Depot-08" -> "08")
        depot_numbers = [d.replace("Depot-", "").lstrip("0") or "0" if d.startswith("Depot-") else d 
                        for d in depot_numbers]
                        
        # Generate file identifier
        file_id = self._generate_file_identifier(
            depot_numbers=self.depot_numbers or depot_numbers,
            schedule_types=self.schedule_types or [],
            route_prefix=self.route_prefix,
            version=version
        )
        logger.info(f"File identifier: {file_id}")

        # Adjust weights based on optimization objective
        op_cost, fixed_cost = self.adjust_vsp_weights(minimize_option)
        logger.info(f"Using cost multipliers: operating={op_cost:.1f}, fixed={fixed_cost:.1f}")

        # Create vsp-output directory if it doesn't exist
        output_path = Path('vsp-output')
        output_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Output directory: {output_path.absolute()}")

        # Run VSP - save Gantt chart to vsp-output folder with identifier
        # Depot coordinates will be extracted automatically from trip data
        gantt_filename = f'vehicle_gantt_{file_id}.html'
        vsp_results = self.pipeline.run_vehicle_scheduling(
            depot_numbers=depot_numbers,
            vsp_type=vsp_type,
            fleet_sizes=fleet_sizes,
            operating_cost_multiplier=op_cost,
            fixed_cost_multiplier=fixed_cost,
            avg_speed=self.avg_speed,
            max_dist_zero_time=self.max_dist_zero_time,
            solver_output=solver_output,
            generate_plots=generate_plots,
            output_file=str(output_path / gantt_filename),
            version=version
        )

        self.vsp_results = vsp_results

        # Save all optimization results and stats to vsp-output folder with identifiers
        # Save vehicle schedules
        vehicle_schedules = self.pipeline.get_vehicle_schedules()
        if not vehicle_schedules.empty:
            schedules_filename = f'vehicle_schedules_{file_id}.csv'
            vehicle_schedules.to_csv(
                output_path / schedules_filename,
                index=False
            )
            logger.info(f"Saved vehicle schedules to {output_path / schedules_filename}")

        # Save summary
        summary = vsp_results['summary']
        summary_df = pd.DataFrame([summary])
        summary_filename = f'vsp_summary_{file_id}.csv'
        summary_df.to_csv(output_path / summary_filename, index=False)
        logger.info(f"Saved summary to {output_path / summary_filename}")

        # Save detailed results per depot
        # Sort depot results to ensure deterministic CSV row order
        depot_results = []
        for depot_name, result in sorted(vsp_results['results'].items(), key=lambda x: x[0]):
            trips_served = result.get('trips_served', [])
            # Sort trips_served to ensure deterministic CSV content
            trips_served_sorted = sorted(trips_served) if trips_served else []
            depot_results.append({
                'depot': depot_name,
                'trips_served': len(trips_served_sorted),
                'vehicles_used': len(result.get('vehicle_paths', {})),
                'unused_vehicles': result.get('unused_vehicles_count', 0),
                'fleet_size': result.get('fleet_size', fleet_sizes.get(depot_name, 0)),
                'trips_served_list': ', '.join(trips_served_sorted)
            })
        
        if depot_results:
            depot_results_df = pd.DataFrame(depot_results)
            depot_results_filename = f'depot_results_{file_id}.csv'
            depot_results_df.to_csv(output_path / depot_results_filename, index=False)
            logger.info(f"Saved depot results to {output_path / depot_results_filename}")

        # Save vehicle paths details
        # Sort depot and vehicle results to ensure deterministic CSV row order
        vehicle_paths_details = []
        for depot_name, result in sorted(vsp_results['results'].items(), key=lambda x: x[0]):
            vehicle_paths = result.get('vehicle_paths', {})
            # Sort vehicle IDs to ensure deterministic order
            for vehicle_id, trip_list in sorted(vehicle_paths.items(), key=lambda x: x[0]):
                # Sort trip_list to ensure deterministic CSV content
                trip_list_sorted = sorted(trip_list) if trip_list else []
                vehicle_paths_details.append({
                    'depot': depot_name,
                    'vehicle_id': vehicle_id,
                    'num_trips': len(trip_list_sorted),
                    'trips': ', '.join(trip_list_sorted)
                })
        
        if vehicle_paths_details:
            vehicle_paths_df = pd.DataFrame(vehicle_paths_details)
            vehicle_paths_filename = f'vehicle_paths_details_{file_id}.csv'
            vehicle_paths_df.to_csv(output_path / vehicle_paths_filename, index=False)
            logger.info(f"Saved vehicle paths details to {output_path / vehicle_paths_filename}")

        # Save unused vehicles list
        # Sort depot results to ensure deterministic CSV row order
        unused_vehicles_list = []
        for depot_name, result in sorted(vsp_results['results'].items(), key=lambda x: x[0]):
            unused_count = result.get('unused_vehicles_count', 0)
            fleet_size = result.get('fleet_size', fleet_sizes.get(depot_name, 0))
            active_vehicles = len(result.get('vehicle_paths', {}))
            
            if unused_count > 0:
                # Generate unused vehicle IDs
                for i in range(active_vehicles + 1, fleet_size + 1):
                    unused_vehicles_list.append({
                        'depot': depot_name,
                        'vehicle_id': f"{depot_name}/Vehicle-{i}",
                        'status': 'Unused (No trips assigned)'
                    })
        
        if unused_vehicles_list:
            unused_vehicles_df = pd.DataFrame(unused_vehicles_list)
            unused_vehicles_filename = f'unused_vehicles_{file_id}.csv'
            unused_vehicles_df.to_csv(output_path / unused_vehicles_filename, index=False)
            logger.info(f"Saved unused vehicles list to {output_path / unused_vehicles_filename}")
            logger.info(f"Total unused vehicles: {len(unused_vehicles_list)}")

        # Save schedule_trip_master format
        try:
            schedule_trip_master = self.convert_to_schedule_trip_master()
            if not schedule_trip_master.empty:
                schedule_trip_master_filename = f'schedule_trip_master_{file_id}.csv'
                schedule_trip_master.to_csv(output_path / schedule_trip_master_filename, index=False)
                logger.info(f"Saved schedule trip master to {output_path / schedule_trip_master_filename}")
            else:
                logger.warning("Schedule trip master is empty. Not saving.")
        except Exception as e:
            logger.error(f"Error saving schedule trip master: {e}", exc_info=True)

        logger.info(f"\nAll VSP outputs saved to: {output_path.absolute()}")
        logger.info(f"File identifier: {file_id}")

        return vsp_results

    def convert_to_schedule_trip_master(self) -> pd.DataFrame:
        """
        Convert VSP optimization results to schedule_trip_master format.
        
        This function takes vehicle assignments from the VSP solution and converts them
        to the schedule_trip_master DataFrame format used for optimization.
        
        Returns:
            DataFrame in schedule_trip_master format with Vehicle_ID column added.
            Columns include: Schedule Number, Trip Sequence, Route Number, Direction,
            Start Bus Stop ID, Start Time, End Bus Stop ID, End Time, start_lat, start_lon,
            end_lat, end_lon, Vehicle_ID, and other columns from original trip data.
        """
        if self.vsp_results is None:
            raise ValueError("No results available. Run optimization first.")
        
        if self.processed_data is None or self.processed_data.empty:
            raise ValueError("No processed data available. Run load_and_preprocess() first.")
        
        # Get vehicle schedules from pipeline
        vehicle_schedules = self.pipeline.get_vehicle_schedules()
        
        if vehicle_schedules.empty:
            logger.warning("No vehicle schedules found. Returning empty DataFrame.")
            return pd.DataFrame()
        
        # Build schedule_trip_master from vehicle schedules and processed_data
        # vehicle_schedules has: Depot, Vehicle_ID, Sequence, Schedule Number, Trip Sequence, Trip ID, Start Bus Stop ID, End Bus Stop ID, Start Time, End Time
        # We need to merge with processed_data to get all other columns (Route Number, Direction, coordinates, etc.)
        
        if 'Trip ID' not in vehicle_schedules.columns:
            logger.warning("Trip ID column not found in vehicle schedules. Cannot merge with trip data.")
            return pd.DataFrame()
        
        # Merge with processed_data to get all original columns
        # Use Trip ID as the key
        schedule_trip_master = vehicle_schedules.merge(
            self.processed_data,
            on='Trip ID',
            how='left',
            suffixes=('', '_original')
        )
        
        # Remove duplicate columns (keep original ones from processed_data)
        # Drop columns that end with '_original' and also drop columns from vehicle_schedules that duplicate processed_data
        columns_to_drop = [col for col in schedule_trip_master.columns if col.endswith('_original')]
        
        # Also drop duplicate columns from vehicle_schedules that exist in processed_data
        # Keep Vehicle_ID, Sequence from vehicle_schedules, but use data from processed_data for others
        vehicle_schedule_cols_to_keep = ['Vehicle_ID', 'Sequence', 'Depot']
        for col in vehicle_schedules.columns:
            if col not in vehicle_schedule_cols_to_keep and col in self.processed_data.columns:
                if col in schedule_trip_master.columns and f"{col}_original" not in columns_to_drop:
                    # Keep the original from processed_data, drop the one from vehicle_schedules
                    if col in schedule_trip_master.columns:
                        # Both exist, drop the non-original one (keep the one from processed_data)
                        if col in schedule_trip_master.columns:
                            # The merge already handled this with suffixes, so we just need to drop _original
                            pass
        
        schedule_trip_master = schedule_trip_master.drop(columns=columns_to_drop)
        
        # Ensure Vehicle_ID column is present
        if 'Vehicle_ID' not in schedule_trip_master.columns:
            logger.warning("Vehicle_ID column not found after merge. This should not happen.")
        
        # Sort by Vehicle_ID, then by Start Time for consistent output
        if 'Vehicle_ID' in schedule_trip_master.columns and 'Start Time' in schedule_trip_master.columns:
            schedule_trip_master = schedule_trip_master.sort_values(
                by=['Vehicle_ID', 'Start Time']
            ).reset_index(drop=True)
        
        logger.info(f"Converted {len(schedule_trip_master)} trips to schedule_trip_master format")
        logger.info(f"Vehicles: {schedule_trip_master['Vehicle_ID'].nunique() if 'Vehicle_ID' in schedule_trip_master.columns else 'N/A'}")
        
        return schedule_trip_master

    def print_results(self):
        """Print optimization results summary."""
        if self.vsp_results is None:
            print("No results available. Run optimization first.")
            return

        summary = self.vsp_results['summary']

        print("\n" + "="*60)
        print("VSP Optimization Results")
        print("="*60)
        print(f"Total Trips: {summary['total_trips']}")
        print(f"Trips Served: {summary['total_trips_served']}")
        print(f"Unassigned Trips: {summary['total_unassigned_trips']}")
        print(f"Coverage Rate: {summary['coverage_rate']:.2%}")
        print(f"Total Vehicles Used: {summary['total_vehicles_used']}")
        print(f"Total Unused Vehicles: {summary.get('total_unused_vehicles', 0)}")
        print(f"Total Trip Kms: {summary.get('total_trip_kms', 0):.2f} km")
        print(f"Total Interlining Kms: {summary.get('total_interlining_kms', 0):.2f} km")
        print(f"Total Pullout Kms: {summary.get('total_pullout_kms', 0):.2f} km")
        print(f"Total Pullin Kms: {summary.get('total_pullin_kms', 0):.2f} km")

        print("\n" + "-"*60)
        print("Depot-Level Summary:")
        print("-"*60)
        # Sort depot summary to ensure deterministic print order
        for depot, depot_summary in sorted(summary['depot_summary'].items(), key=lambda x: x[0]):
            print(f"\n  {depot}:")
            print(f"    Trips Served: {depot_summary['trips_served']}")
            print(f"    Vehicles Used: {depot_summary['vehicles_used']}/{depot_summary['fleet_size']}")
            print(f"    Unused Vehicles: {depot_summary.get('unused_vehicles', 0)}")
            utilization = depot_summary['vehicles_used'] / depot_summary['fleet_size'] if depot_summary['fleet_size'] > 0 else 0
            print(f"    Fleet Utilization: {utilization:.2%}")
            print(f"    Trip Kms: {depot_summary.get('trip_kms', 0):.2f} km")
            print(f"    Interlining Kms: {depot_summary.get('interlining_kms', 0):.2f} km")
            print(f"    Pullout Kms: {depot_summary.get('pullout_kms', 0):.2f} km")
            print(f"    Pullin Kms: {depot_summary.get('pullin_kms', 0):.2f} km")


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
        '--depots',
        nargs='+',
        required=True,
        help='Depot numbers (e.g., 08 17 26) or "all" for all depots'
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
        choices=['ver1', 'ver2'],
        default='ver2',
        help='VSP version: ver1 (minimize cost) or ver2 (maximize trips minus costs) (default: ver2)'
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
    print("VSP Depot Optimization")
    print("="*60)
    print(f"Depots: {args.depots}")
    print(f"Schedule Types: {args.schedule_types}")
    print(f"Objective: Minimize {args.minimize}")
    print(f"VSP Version: {args.version}")
    print(f"Output: vsp-output/ (all results will be saved here)")
    print("="*60 + "\n")

    # Initialize optimizer (fleet sizes will be calculated automatically)
    # Depot coordinates will be extracted automatically from trip data
    optimizer = VSPDepotOptimizer(
        fleet_sizes={}  # Will be calculated from unique schedules
    )

    try:
        # Load and preprocess data
        processed_data = optimizer.load_and_preprocess(
            depot_numbers=args.depots,
            schedule_types=args.schedule_types,
            route_prefix=args.route_prefix
        )

        if processed_data.empty:
            print("\nNo data found for specified criteria. Please check your inputs.")
            print(f"Requested depots: {args.depots}")
            print(f"Requested schedule types: {args.schedule_types}")
            return 1

        print(f"\nLoaded {len(processed_data)} trips")
        print(f"Unique schedules: {processed_data['Schedule Number'].nunique()}")

        # Show depot information and fleet sizes (no additional vehicles)
        # Sort depot info to ensure deterministic print order
        if 'Depot' in processed_data.columns:
            depot_info = processed_data.groupby('Depot')['Schedule Number'].nunique()
            print(f"Unique schedules and fleet sizes per depot:")
            for depot, count in sorted(depot_info.items(), key=lambda x: str(x[0])):
                fleet_size = count  # Fleet size equals number of schedules
                print(f"{depot}: {count} schedules -> {fleet_size} fleet size")
        elif 'Depot Identifier' in processed_data.columns:
            depot_info = processed_data.groupby('Depot Identifier')['Schedule Number'].nunique()
            print(f"Unique schedules and fleet sizes per depot:")
            for depot, count in sorted(depot_info.items(), key=lambda x: str(x[0])):
                fleet_size = count  # Fleet size equals number of schedules
                print(f"{depot}: {count} schedules -> {fleet_size} fleet size")

        # Convert version string to integer
        version_map = {'ver1': 1, 'ver2': 2}
        vsp_version = version_map.get(args.version, 2)
        
        logger.info(f"Using VSP Version {vsp_version} ({args.version})")
        if vsp_version == 1:
            logger.info("Version 1: Minimize total cost with circulation constraints")
        else:
            logger.info("Version 2: Maximize trips served minus non-trip costs with fixed circulation")

        # Run optimization (fleet sizes will be calculated automatically)
        # All outputs are saved to vsp-output folder automatically
        results = optimizer.run_optimization(
            minimize_option=args.minimize,
            vsp_type='depot',
            version=vsp_version,
            solver_output=args.solver_output,
            generate_plots=not args.no_plots
        )

        # Print results
        optimizer.print_results()

        # Generate file identifier for display
        file_id = optimizer._generate_file_identifier(
            depot_numbers=args.depots,
            schedule_types=args.schedule_types,
            route_prefix=args.route_prefix,
            version=vsp_version
        )
        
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
