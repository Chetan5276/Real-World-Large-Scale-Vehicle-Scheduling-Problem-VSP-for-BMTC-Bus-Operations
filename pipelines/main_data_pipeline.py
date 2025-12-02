"""
Main Data Pipeline for Schedule and Trip Data.

This module provides a unified interface for:
- Complete data preprocessing pipeline (GTFS and Active Form IV)
- Complete data integration pipeline (schedule + actual trips)
- Vehicle Scheduling Problem (VSP) optimization
- End-to-end data processing workflow

Key Class:
    ScheduleTripDataPipeline: Unified pipeline interface combining preprocessing,
        integration, and VSP optimization capabilities.
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Set, Tuple, Optional, Union
from pathlib import Path
import logging

from .data_preprocessing_pipeline import ScheduleDataPreprocessor
from .data_integration_pipeline import ScheduleTripIntegrator
from .data_analytics_pipeline import DataAnalyticsPipeline, UtilizationAnalyzer, DistanceAnalyzer, RouteAnalyzer
from .vehicle_scheduling_pipeline import VehicleSchedulingPipeline, VSPSolver, extract_depot_coordinates_from_data
from .data_pipeline_utils import extract_electric_and_non_electric_depots, remove_depot_trips

logger = logging.getLogger(__name__)


class ScheduleTripDataPipeline:
    """
    Complete pipeline for preprocessing, integrating, and optimizing schedule and trip data.
    
    Provides unified interface for:
    - Data preprocessing from GTFS and Active Form IV
    - Data integration with actual trip performance data
    - Vehicle Scheduling Problem (VSP) optimization
    - Multi-depot vehicle scheduling
    
    Integrates with Road Network Distance Engine for accurate distance calculations.
    """
    
    def __init__(self,
                 active_form4_path: str,
                 gtfs_routes_path: str,
                 gtfs_trips_path: str,
                 gtfs_stop_times_path: str,
                 gtfs_stops_path: str,
                 actual_trips_path: Optional[str] = None):
        """
        Initialize the complete data pipeline.
        
        Args:
            active_form4_path: Path to Active Form IV Excel file
            gtfs_routes_path: Path to GTFS routes.txt file
            gtfs_trips_path: Path to GTFS trips.txt file
            gtfs_stop_times_path: Path to GTFS stop_times.txt file
            gtfs_stops_path: Path to GTFS stops.txt file
            actual_trips_path: Path to actual trips CSV file (optional)
        """
        self.preprocessor = ScheduleDataPreprocessor(
            active_form4_path=active_form4_path,
            gtfs_routes_path=gtfs_routes_path,
            gtfs_trips_path=gtfs_trips_path,
            gtfs_stop_times_path=gtfs_stop_times_path,
            gtfs_stops_path=gtfs_stops_path
        )
        
        self.actual_trips_path = actual_trips_path
        
        self.processed_schedule_data = None
        self.integrated_data = None
        self.analytics_results = None
        self.analytics_pipeline = None
        self.vsp_pipeline = None
        self.vsp_results = None
    
    def preprocess_schedule_data(self,
                                 depot_list: List[str],
                                 schedule_types: List[str],
                                 route_prefix: Optional[str] = None,
                                 remove_missing_coords: bool = True) -> pd.DataFrame:
        """
        Preprocess schedule data.
        
        Args:
            depot_list: List of depot names
            schedule_types: List of schedule types
            route_prefix: Optional route prefix to filter by
            remove_missing_coords: Whether to remove schedules with missing coordinates
        
        Returns:
            Processed schedule DataFrame
        """
        logger.info("Starting schedule data preprocessing...")
        
        self.processed_schedule_data = self.preprocessor.process_complete(
            depot_list=depot_list,
            schedule_types=schedule_types,
            route_prefix=route_prefix,
            remove_missing_coords=remove_missing_coords
        )
        
        logger.info(f"Schedule data preprocessing complete: {len(self.processed_schedule_data)} trips")
        return self.processed_schedule_data
    
    def integrate_with_actual_trips(self,
                                   merge_on: List[str] = None,
                                   merge_strategy: str = 'left') -> pd.DataFrame:
        """
        Integrate processed schedule data with actual trip data.
        
        Args:
            merge_on: List of columns to merge on (default: ['Schedule Number', 'Trip Sequence'])
            merge_strategy: Merge strategy ('left', 'right', 'inner', 'outer')
        
        Returns:
            Integrated DataFrame
        """
        if self.processed_schedule_data is None:
            raise ValueError("Schedule data must be preprocessed first")
        
        if self.actual_trips_path is None:
            logger.warning("No actual trips path provided, skipping integration")
            return self.processed_schedule_data
        
        logger.info("Starting data integration...")
        
        integrator = ScheduleTripIntegrator(
            schedule_trip_master=self.processed_schedule_data,
            actual_trips_path=self.actual_trips_path
        )
        
        integrator.load_actual_trips()
        
        if merge_on is None:
            merge_on = ['Schedule Number', 'Trip Sequence']
        
        self.integrated_data = integrator.integrate_with_actual_trips(
            on_columns=merge_on,
            merge_strategy=merge_strategy
        )
        
        # Validate integration
        is_valid, issues = integrator.validate_integration()
        if not is_valid:
            logger.warning(f"Integration validation found issues: {issues}")
        
        logger.info(f"Data integration complete: {len(self.integrated_data)} records")
        return self.integrated_data
    
    def create_updated_schedule_master(self) -> pd.DataFrame:
        """
        Schedule trip master is already generated from GTFS, so this returns the processed data.
        
        Returns:
            Processed schedule trip master DataFrame (from GTFS)
        """
        if self.processed_schedule_data is None:
            raise ValueError("Schedule data must be preprocessed first")
        
        logger.info("Schedule trip master is already generated from GTFS data")
        return self.processed_schedule_data
    
    def classify_schedules(self,
                          route_prefix: str,
                          depot_keywords: Optional[List[str]] = None) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        Classify schedules by dedication to a route.
        
        Args:
            route_prefix: Route prefix to classify by
            depot_keywords: Optional list of depot keywords to exclude
        
        Returns:
            Tuple of (dedicated_df, non_dedicated_df, summary_df)
        """
        if self.processed_schedule_data is None:
            raise ValueError("Schedule data must be preprocessed first")
        
        integrator = ScheduleTripIntegrator(
            schedule_trip_master=self.processed_schedule_data
        )
        
        return integrator.classify_schedules_by_dedication(
            trip_df=self.processed_schedule_data,
            route_prefix=route_prefix,
            depot_keywords=depot_keywords
        )
    
    def run_complete_pipeline(self,
                              depot_list: List[str],
                              schedule_types: List[str],
                              route_prefix: Optional[str] = None,
                              remove_missing_coords: bool = True,
                              integrate_actual_trips: bool = False,
                              merge_on: List[str] = None,
                              merge_strategy: str = 'left') -> pd.DataFrame:
        """
        Run the complete preprocessing and integration pipeline.
        
        Args:
            depot_list: List of depot names
            schedule_types: List of schedule types
            route_prefix: Optional route prefix to filter by
            remove_missing_coords: Whether to remove schedules with missing coordinates
            integrate_actual_trips: Whether to integrate with actual trips data
            merge_on: List of columns to merge on for integration
            merge_strategy: Merge strategy for integration
        
        Returns:
            Final processed and integrated DataFrame
        """
        logger.info("Running complete data pipeline...")
        
        # Step 1: Preprocess schedule data
        processed_data = self.preprocess_schedule_data(
            depot_list=depot_list,
            schedule_types=schedule_types,
            route_prefix=route_prefix,
            remove_missing_coords=remove_missing_coords
        )
        
        # Step 2: Integrate with actual trips if requested
        if integrate_actual_trips and self.actual_trips_path:
            processed_data = self.integrate_with_actual_trips(
                merge_on=merge_on,
                merge_strategy=merge_strategy
            )
        
        logger.info(f"Complete pipeline finished successfully")
        return processed_data
    
    def run_analytics(self,
                     route_prefix: Optional[str] = None,
                     classification_threshold: float = 0.75,
                     depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None,
                     generate_plots: bool = True,
                     output_dir: Optional[str] = None) -> Dict:
        """
        Run analytics on processed data.
        
        Args:
            route_prefix: Optional route prefix for filtering
            classification_threshold: Threshold for schedule classification
            depot_coordinates: Optional dictionary mapping depot names to (lat, lon) tuples
            generate_plots: Whether to generate visualizations
            output_dir: Optional directory for saving outputs
        
        Returns:
            Dictionary with analytics results
        """
        data_to_analyze = self.integrated_data if self.integrated_data is not None else self.processed_schedule_data
        
        if data_to_analyze is None:
            raise ValueError("No data available for analytics. Run preprocessing first.")
        
        logger.info("Starting analytics pipeline...")
        
        self.analytics_pipeline = DataAnalyticsPipeline(
            trip_data=data_to_analyze,
            depot_coordinates=depot_coordinates
        )
        
        self.analytics_results = self.analytics_pipeline.run_complete_analysis(
            route_prefix=route_prefix,
            classification_threshold=classification_threshold,
            generate_plots=generate_plots,
            output_dir=output_dir
        )
        
        logger.info("Analytics pipeline finished successfully")
        return self.analytics_results
    
    def get_utilization_analysis(self) -> Dict:
        """
        Get utilization analysis results.
        
        Returns:
            Dictionary with utilization analysis
        """
        if self.analytics_results is None:
            raise ValueError("Analytics not run yet. Call run_analytics() first.")
        
        return self.analytics_results.get('utilization', {})
    
    def get_distance_analysis(self) -> Dict:
        """
        Get distance analysis results.
        
        Returns:
            Dictionary with distance analysis
        """
        if self.analytics_results is None:
            raise ValueError("Analytics not run yet. Call run_analytics() first.")
        
        return self.analytics_results.get('distance', {})
    
    def get_route_analysis(self) -> Dict:
        """
        Get route analysis results.
        
        Returns:
            Dictionary with route analysis
        """
        if self.analytics_results is None:
            raise ValueError("Analytics not run yet. Call run_analytics() first.")
        
        return self.analytics_results.get('route', {})
    
    def get_classification_results(self) -> Dict:
        """
        Get schedule classification results.
        
        Returns:
            Dictionary with classification results
        """
        if self.analytics_results is None:
            raise ValueError("Analytics not run yet. Call run_analytics() first.")
        
        return self.analytics_results.get('classification', {})
    
    def get_data_summary(self) -> Dict:
        """
        Get summary statistics of processed data.
        
        Returns:
            Dictionary with summary statistics
        """
        data_to_summarize = self.integrated_data if self.integrated_data is not None else self.processed_schedule_data
        
        if data_to_summarize is None:
            return {"error": "No data processed"}
        
        summary = {
            "total_trips": len(data_to_summarize),
            "total_schedules": data_to_summarize['Schedule Number'].nunique() if 'Schedule Number' in data_to_summarize.columns else 0,
            "total_routes": data_to_summarize['Route Number'].nunique() if 'Route Number' in data_to_summarize.columns else 0,
        }
        
        if 'Depot Identifier' in data_to_summarize.columns:
            summary["total_depots"] = data_to_summarize['Depot Identifier'].nunique()
            summary["depot_distribution"] = data_to_summarize['Depot Identifier'].value_counts().to_dict()
        
        if 'Start Time' in data_to_summarize.columns and 'End Time' in data_to_summarize.columns:
            summary["time_range"] = {
                "earliest_start": str(data_to_summarize['Start Time'].min()),
                "latest_end": str(data_to_summarize['End Time'].max())
            }
        
        if 'Trip Duration (min)' in data_to_summarize.columns:
            summary["duration_stats"] = {
                "mean": float(data_to_summarize['Trip Duration (min)'].mean()),
                "median": float(data_to_summarize['Trip Duration (min)'].median()),
                "min": float(data_to_summarize['Trip Duration (min)'].min()),
                "max": float(data_to_summarize['Trip Duration (min)'].max())
            }
        
        return summary
    
    def get_electric_and_non_electric_depots(self) -> Dict[str, List[str]]:
        """
        Extract electric and non-electric depots from Active Form IV data.
        
        Electric depots are identified as depots that have at least one schedule
        starting with 'EV-' prefix. Non-electric depots are all other depots.
        
        Returns:
            Dictionary with keys:
                - 'electric_depots': List of depot names that have electric schedules (EV- prefix)
                - 'non_electric_depots': List of depot names that do not have electric schedules
                Both lists are sorted alphabetically.
        
        Example:
            >>> pipeline = ScheduleTripDataPipeline(...)
            >>> depot_info = pipeline.get_electric_and_non_electric_depots()
            >>> print(f"Electric depots: {depot_info['electric_depots']}")
            >>> print(f"Non-electric depots: {depot_info['non_electric_depots']}")
            >>> 
            >>> # Use electric depots for filtering
            >>> electric_data = pipeline.preprocess_schedule_data(
            ...     depot_list=depot_info['electric_depots'],
            ...     schedule_types=["Day Out"]
            ... )
        """
        if self.preprocessor.active_form4 is None:
            self.preprocessor.load_active_form4()
        
        return extract_electric_and_non_electric_depots(self.preprocessor.active_form4)
    
    def save_processed_data(self, output_path: str, format: str = 'csv') -> None:
        """
        Save processed data to file.
        
        Args:
            output_path: Path to save the file
            format: File format ('csv' or 'excel')
        """
        data_to_save = self.integrated_data if self.integrated_data is not None else self.processed_schedule_data
        
        if data_to_save is None:
            raise ValueError("No data to save")
        
        if format.lower() == 'csv':
            data_to_save.to_csv(output_path, index=False)
            logger.info(f"Saved processed data to {output_path}")
        elif format.lower() in ['excel', 'xlsx']:
            data_to_save.to_excel(output_path, index=False)
            logger.info(f"Saved processed data to {output_path}")
        else:
            raise ValueError(f"Unsupported format: {format}")
    
    def run_vehicle_scheduling(self,
                              depot_numbers: List[str],
                              vsp_type: str,
                              fleet_sizes: Dict[str, int],
                              operating_cost_multiplier: float = 80.0,
                              fixed_cost_multiplier: float = 16000.0,
                              avg_speed: float = 25.0,
                              max_dist_zero_time: float = 1.5,
                              solver_output: bool = False,
                              generate_plots: bool = True,
                              output_file: str = "vehicle_gantt.html",
                              version: Optional[int] = None,
                              min_vehicles: Optional[float] = None,
                              max_vehicles: Optional[float] = None,
                              excluded_depots: Optional[List[str]] = None,
                              non_existent_depots: Optional[List[str]] = None,
                              additional_vehicles_multiplier: Optional[float] = None) -> Dict:
        """
        Run Vehicle Scheduling Problem optimization.
        
        This method extracts trip data from preprocessing pipeline and solves VSP
        to assign trips to vehicles optimally. Depot coordinates are automatically
        extracted from trip data based on depot numbers.
        
        Args:
            depot_numbers: List of depot numbers (e.g., ["08", "17", "26"]) or depot names (e.g., ["Depot-08"])
                Depot coordinates will be automatically extracted from trip data
            fleet_sizes: Dictionary mapping depot names to fleet sizes
                Example: {"Depot-08": 5, "Depot-17": 2}
            operating_cost_multiplier: Cost per km for operating trips (default: 80.0)
            fixed_cost_multiplier: Fixed cost per vehicle (default: 16000.0)
            avg_speed: Average speed for deadhead calculations in km/h (default: 25.0)
            max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead (default: 1.5)
            solver_output: Whether to show solver output (default: False)
            generate_plots: Whether to generate Gantt chart visualization (default: True)
            output_file: Path for output Gantt chart HTML file (default: "vehicle_gantt.html")
            version: VSP version (1 or 2). Version 1 minimizes cost (all trips served), Version 2 maximizes trip km - minimizes interlining (trips can be dropped).
                If None, uses VSP_CONFIG['version'] (default: None)
            min_vehicles: Minimum vehicles for Version 1 circulation constraint (default: None, uses config)
            max_vehicles: Maximum vehicles for Version 1 circulation constraint (default: None, uses config)
            excluded_depots: List of depots excluded from optimization (default: None, uses config)
            non_existent_depots: List of depots that don't exist in data (default: None, uses config)
            additional_vehicles_multiplier: Multiplier for fleet_size in Version 2 (e.g., 1.2 = 20% additional). Default: None, uses config
        
        Returns:
            Dictionary with VSP results:
                - 'results': Dictionary with results for each depot
                - 'vehicle_schedules': DataFrame with vehicle schedule information
                - 'summary': Summary statistics
        
        Raises:
            ValueError: If no processed data is available
        """
        data_to_use = self.integrated_data if self.integrated_data is not None else self.processed_schedule_data
        
        if data_to_use is None:
            raise ValueError("No processed data available. Run preprocessing first.")
        
        #logger.info("Starting Vehicle Scheduling Problem optimization...")
        
        # Ensure trip data has required columns for VSP
        required_cols = ['Schedule Number', 'Trip Sequence', 'Start Time', 'End Time',
                        'Start Bus Stop ID', 'End Bus Stop ID']
        missing_cols = [c for c in required_cols if c not in data_to_use.columns]
        
        if missing_cols:
            raise ValueError(f"Missing required columns for VSP: {missing_cols}. "
                           f"Ensure data has been preprocessed with location information.")
        
        # Ensure coordinates are present
        coord_cols = ['start_lat', 'start_lon', 'end_lat', 'end_lon']
        missing_coords = [c for c in coord_cols if c not in data_to_use.columns]
        
        if missing_coords:
            logger.warning(f"Missing coordinate columns: {missing_coords}. "
                          f"VSP will attempt to build distance matrix from available data.")
        
        # Convert depot numbers to depot names
        depot_names = []
        for depot_num in depot_numbers:
            if depot_num.startswith('Depot-'):
                depot_names.append(depot_num)
            else:
                # Convert number to depot name format (e.g., "08" -> "Depot-08")
                depot_num_clean = depot_num.lstrip('0') or '0'
                depot_names.append(f"Depot-{depot_num.zfill(2)}")

        depot_keywords = [
            pattern
            for num in depot_numbers
            for pattern in [
                f"D{num}",
                f"D-{num}",
                f"Depot-{num}",
                f"F{num}",
                f"F-{num}",
                f"D{num.zfill(2)}",
                f"D-{num.zfill(2)}",
                f"Depot-{num.zfill(2)}",
                f"F{num.zfill(2)}",
                f"F-{num.zfill(2)}",
            ]
        ]

        # Extract depot coordinates from trip data
        logger.info(f"Extracting depot coordinates from trip data for depots: {depot_names}")
        depot_coordinates = extract_depot_coordinates_from_data(data_to_use, depot_names)
        
        logger.info(f"Number of trips before removing depot trips: {len(data_to_use)}")
        # Keep a copy of original data (with depot trips) for distance matrix computation
        data_with_depot_trips = data_to_use.copy()
        
        # Remove Depot Trips from processed data
        data_to_use, removed_data = remove_depot_trips(data_to_use, depot_keywords=depot_keywords)

        logger.info(f"Number of trips after removing depot trips: {len(data_to_use)}")
        
        if not depot_coordinates:
            logger.warning("Could not extract depot coordinates from trip data. "
                          "VSP will attempt to extract them during distance matrix building.")
        
        # Ensure fleet_sizes uses depot names (convert if needed)
        fleet_sizes_normalized = {}
        for depot_key, fleet_size in fleet_sizes.items():
            if depot_key.startswith('Depot-'):
                fleet_sizes_normalized[depot_key] = fleet_size
            else:
                depot_name = f"Depot-{depot_key.zfill(2)}"
                fleet_sizes_normalized[depot_name] = fleet_size
        
        # Initialize VSP pipeline (depot_coordinates can be empty, will be extracted automatically)
        # Pass data_with_depot_trips for distance matrix computation to ensure depot stops are included
        self.vsp_pipeline = VehicleSchedulingPipeline(
            trip_data=data_to_use,
            vsp_type=vsp_type,
            depot_coordinates=depot_coordinates,  # May be empty, will be extracted from trip data
            fleet_sizes=fleet_sizes_normalized,
            distance_matrix_data=data_with_depot_trips,  # Use original data with depot trips for distance matrix
            operating_cost_multiplier=operating_cost_multiplier,
            fixed_cost_multiplier=fixed_cost_multiplier,
            avg_speed=avg_speed,
            max_dist_zero_time=max_dist_zero_time,
            version=version,
            min_vehicles=min_vehicles,
            max_vehicles=max_vehicles,
                excluded_depots=excluded_depots,
                non_existent_depots=non_existent_depots,
                additional_vehicles_multiplier=additional_vehicles_multiplier
            )
        
        # Solve VSP for all depots
        results = self.vsp_pipeline.solve_multi_depot(solver_output=solver_output)
        
        # Get vehicle schedules
        vehicle_schedules = self.vsp_pipeline.get_vehicle_schedules()
        
        # Generate summary
        # Collect all unique trips served (avoid duplicates across depots)
        all_trips_served = set()
        for r in results.values():
            trips = r.get('trips_served', [])
            all_trips_served.update(trips)
        
        total_trips_served = len(all_trips_served)  # Count unique trips
        total_vehicles = sum(len(r.get('vehicle_paths', {})) for r in results.values())
        total_trips = len(data_to_use)
        total_unused_vehicles = sum(r.get('unused_vehicles_count', 0) for r in results.values())
        
        # Calculate total trip kms and interlining kms
        total_trip_kms = 0.0
        total_interlining_kms = 0.0
        total_pullout_kms = 0.0
        total_pullin_kms = 0.0

        
        # Get trip distances from trip data
        # Sort results keys to ensure deterministic processing order
        for key in sorted(results.keys()):
            depot_trips = results[key]['depot_trips']
            served_depot_trips = depot_trips[depot_trips['Trip ID'].isin(all_trips_served)]
            trip_kms = served_depot_trips['Trip Distance (km)'].sum()
            total_trip_kms += trip_kms
        
        # Calculate interlining kms from arcs
        # Interlining = deadhead arcs (distance between consecutive trips)
        # Sort depot results to ensure deterministic processing order
        for depot_name, result in sorted(results.items(), key=lambda x: x[0]):
            arcs = result.get('arcs', [])
            x_vals = result.get('x_vals', {})
            
            vals = 0
            # Sum distances for all deadhead arcs and trip arcs that are used in the solution
            for arc in arcs:
                i_node, j_node, cost, arc_type, tripid, distance = arc
                if arc_type == "deadhead":  # Deadhead arcs are interlining arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            total_interlining_kms += distance * val
                
                if arc_type == "pull-out":  # Pull-out arcs are trip arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            total_pullout_kms += distance * val
                if arc_type == "pull-in":  # Pull-in arcs are trip arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            total_pullin_kms += distance * val
        
        summary = {
            'total_trips': total_trips,
            'total_trips_served': total_trips_served,
            'total_unassigned_trips': total_trips - total_trips_served,
            'coverage_rate': total_trips_served / total_trips if total_trips > 0 else 0.0,
            'total_vehicles_used': total_vehicles,
            'total_unused_vehicles': total_unused_vehicles,
            'total_trip_kms': total_trip_kms,
            'total_interlining_kms': total_interlining_kms,
            'total_pullout_kms': total_pullout_kms,
            'total_pullin_kms': total_pullin_kms,
            'depot_summary': {}
        }
        
        # Sort depot results to ensure deterministic summary generation order
        for depot_name, result in sorted(results.items(), key=lambda x: x[0]):
            trips_served = result.get('trips_served', [])
            vehicles_used = len(result.get('vehicle_paths', {}))
            unused_vehicles = result.get('unused_vehicles_count', 0)
            fleet_size = result.get('fleet_size', fleet_sizes_normalized.get(depot_name, 0))
            
            # Calculate depot-level trip and interlining kms
            depot_trip_kms = 0.0
            depot_interlining_kms = 0.0
            depot_pullout_kms = 0.0
            depot_pullin_kms = 0.0

            # Get trip distances from trip data
            depot_trips = results[depot_name]['depot_trips']
            served_depot_trips = depot_trips[depot_trips['Trip ID'].isin(trips_served)]
            depot_trip_kms = served_depot_trips['Trip Distance (km)'].sum()
            
            # Calculate depot interlining kms from arcs
            arcs = result.get('arcs', [])
            x_vals = result.get('x_vals', {})
            
            # Sum distances for all deadhead arcs that are used in the solution
            for arc in arcs:
                i_node, j_node, cost, arc_type, tripid, distance = arc
                if arc_type == "deadhead":  # Deadhead arcs are interlining arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            depot_interlining_kms += distance * val

                if arc_type == "pull-out":  # Pull-out arcs are trip arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            depot_pullout_kms += distance * val
                if arc_type == "pull-in":  # Pull-in arcs are trip arcs
                    if (i_node, j_node) in x_vals:
                        val = x_vals[(i_node, j_node)]
                        if val >= 1 and distance is not None and not pd.isna(distance):
                            depot_pullin_kms += distance * val
            
            summary['depot_summary'][depot_name] = {
                'trips_served': len(trips_served),
                'vehicles_used': vehicles_used,
                'unused_vehicles': unused_vehicles,
                'fleet_size': fleet_size,
                'trip_kms': depot_trip_kms,
                'interlining_kms': depot_interlining_kms,
                'pullout_kms': depot_pullout_kms,
                'pullin_kms': depot_pullin_kms
            }
        
        # Generate visualization if requested
        if generate_plots:
            self.vsp_pipeline.plot_all_vehicles(output_file=output_file)
        
        self.vsp_results = {
            'results': results,
            'vehicle_schedules': vehicle_schedules,
            'summary': summary
        }
        
        logger.info(f"VSP optimization complete: {total_trips_served}/{total_trips} trips served "
                   f"using {total_vehicles} vehicles")
        
        return self.vsp_results
    
    def get_vsp_results(self) -> Dict:
        """
        Get Vehicle Scheduling Problem results.
        
        Returns:
            Dictionary with VSP results
        """
        if self.vsp_results is None:
            raise ValueError("VSP not run yet. Call run_vehicle_scheduling() first.")
        
        return self.vsp_results
    
    def get_vehicle_schedules(self) -> pd.DataFrame:
        """
        Get vehicle schedules as DataFrame.
        
        Returns:
            DataFrame with vehicle schedule information
        """
        if self.vsp_results is None:
            raise ValueError("VSP not run yet. Call run_vehicle_scheduling() first.")
        
        return self.vsp_results.get('vehicle_schedules', pd.DataFrame())

