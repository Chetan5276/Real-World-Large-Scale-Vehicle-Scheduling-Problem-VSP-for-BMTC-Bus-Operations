"""
Example usage of Vehicle Scheduling Problem (VSP) Pipeline.

This script demonstrates how to use the VSP pipeline integrated with existing pipelines.
"""

import sys
from pathlib import Path

# Add ts-vsp root directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    DEFAULT_FLEET_SIZES,
    VSP_CONFIG
)
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def example_vsp_complete_pipeline():
    """
    Example: Complete pipeline with VSP optimization.
    
    Demonstrates:
    1. Preprocessing schedule data
    2. Running VSP optimization
    3. Getting vehicle schedules
    """
    print("\n" + "="*60)
    print("EXAMPLE: Complete Pipeline with VSP Optimization")
    print("="*60)
    
    # Initialize main pipeline
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Step 1: Preprocess schedule data
    print("\n--- Step 1: Preprocessing Schedule Data ---")
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    print(f"Processed {len(processed_data)} trips")
    print(f"Unique schedules: {processed_data['Schedule Number'].nunique()}")
    
    # Step 2: Run VSP optimization
    print("\n--- Step 2: Running VSP Optimization ---")
    
    # Define depot numbers (coordinates will be extracted automatically from trip data)
    depot_numbers = ["08", "17", "26"]
    
    # Define fleet sizes
    fleet_sizes = DEFAULT_FLEET_SIZES
    
    # Run VSP (depot coordinates extracted automatically from trip data)
    vsp_results = pipeline.run_vehicle_scheduling(
        depot_numbers=depot_numbers,
        fleet_sizes=fleet_sizes,
        operating_cost_multiplier=VSP_CONFIG['operating_cost_multiplier'],
        fixed_cost_multiplier=VSP_CONFIG['fixed_cost_multiplier'],
        avg_speed=VSP_CONFIG['avg_speed'],
        max_dist_zero_time=VSP_CONFIG['max_dist_zero_time'],
        solver_output=VSP_CONFIG['solver_output'],
        generate_plots=VSP_CONFIG['generate_plots'],
        output_file="vehicle_schedules_gantt.html"
    )
    
    # Step 3: Analyze results
    print("\n--- Step 3: VSP Results Summary ---")
    summary = vsp_results['summary']
    
    print(f"Total trips: {summary['total_trips']}")
    print(f"Trips served: {summary['total_trips_served']}")
    print(f"Unassigned trips: {summary['total_unassigned_trips']}")
    print(f"Coverage rate: {summary['coverage_rate']:.2%}")
    print(f"Total vehicles used: {summary['total_vehicles_used']}")
    
    print("\nDepot-level summary:")
    for depot, depot_summary in summary['depot_summary'].items():
        print(f"  {depot}:")
        print(f"    Trips served: {depot_summary['trips_served']}")
        print(f"    Vehicles used: {depot_summary['vehicles_used']}/{depot_summary['fleet_size']}")
    
    # Step 4: Get vehicle schedules
    print("\n--- Step 4: Vehicle Schedules ---")
    vehicle_schedules = pipeline.get_vehicle_schedules()
    
    if not vehicle_schedules.empty:
        print(f"\nTotal vehicle assignments: {len(vehicle_schedules)}")
        print("\nFirst few vehicle schedules:")
        print(vehicle_schedules.head(10))
        
        # Save vehicle schedules
        vehicle_schedules.to_csv("vehicle_schedules.csv", index=False)
        print("\nVehicle schedules saved to vehicle_schedules.csv")
    else:
        print("No vehicle schedules generated")
    
    return vsp_results


def example_vsp_single_depot():
    """
    Example: VSP for a single depot.
    
    Demonstrates VSP optimization for a single depot with detailed analysis.
    """
    print("\n" + "="*60)
    print("EXAMPLE: VSP for Single Depot")
    print("="*60)
    
    # Initialize pipeline
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess for single depot
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    print(f"Processed {len(processed_data)} trips for Depot-08")
    
    # Run VSP for single depot
    vsp_results = pipeline.run_vehicle_scheduling(
        depot_numbers=["08"],
        fleet_sizes={"Depot-08": 5},
        solver_output=True,  # Show solver output for single depot
        output_file="depot08_vehicle_gantt.html"
    )
    
    # Analyze depot-specific results
    depot_results = vsp_results['results']['Depot-08']
    
    print(f"\nDepot-08 Results:")
    print(f"  Trips served: {len(depot_results['trips_served'])}")
    print(f"  Vehicles used: {len(depot_results['vehicle_paths'])}")
    
    print("\nVehicle assignments:")
    for vehicle_id, trips in depot_results['vehicle_paths'].items():
        print(f"  {vehicle_id}: {len(trips)} trips")
    
    return vsp_results


def example_vsp_with_analytics():
    """
    Example: Running analytics before VSP.
    
    Demonstrates extracting distance information from analytics pipeline
    for use in VSP optimization.
    """
    print("\n" + "="*60)
    print("EXAMPLE: VSP with Analytics Integration")
    print("="*60)
    
    # Initialize pipeline
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    # Run analytics to get distance information
    print("\n--- Running Analytics for Distance Information ---")
    analytics_results = pipeline.run_analytics(
        route_prefix="K-2",
        depot_numbers=["08", "17", "26"],
        generate_plots=False
    )
    
    distance_results = pipeline.get_distance_analysis()
    print(f"Distance analysis complete")
    print(f"Average trip distance: {distance_results.get('schedule_summary', pd.DataFrame()).get('Trip Distance (km)', pd.Series()).mean():.2f} km")
    
    # Run VSP (uses same distance calculations)
    print("\n--- Running VSP Optimization ---")
    vsp_results = pipeline.run_vehicle_scheduling(
        depot_numbers=["08", "17", "26"],
        fleet_sizes=DEFAULT_FLEET_SIZES,
        output_file="vsp_with_analytics_gantt.html"
    )
    
    return vsp_results, analytics_results


if __name__ == "__main__":
    import pandas as pd
    
    print("Vehicle Scheduling Problem (VSP) Pipeline Examples")
    print("="*60)
    
    # Example 1: Complete pipeline
    # example_vsp_complete_pipeline()
    
    # Example 2: Single depot
    # example_vsp_single_depot()
    
    # Example 3: With analytics
    # example_vsp_with_analytics()
    
    print("\nUncomment examples above to run them")

