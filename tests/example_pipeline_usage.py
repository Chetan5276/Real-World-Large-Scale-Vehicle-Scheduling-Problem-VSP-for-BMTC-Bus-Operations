"""
Example usage of the Data Preprocessing and Integration Pipeline.

This script demonstrates how to use the pipeline for:
- Preprocessing schedule data
- Integrating with actual trip data
- Running complete pipeline
"""

import sys
from pathlib import Path

# Add ts-vsp root directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS
from pipelines.data_pipeline_utils import print_data_statistics, get_schedule_trip_stats
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def example_preprocessing_only():
    """Example: Preprocessing schedule data only."""
    print("\n" + "="*60)
    print("EXAMPLE 1: Schedule Data Preprocessing Only")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess schedule data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    # Print statistics
    print_data_statistics(processed_data, group_by="Depot Identifier")
    stats = get_schedule_trip_stats(processed_data)
    print("\nSchedule and Trip Statistics:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    
    # Save processed data
    pipeline.save_processed_data("processed_schedules_example.csv", format='csv')
    
    return processed_data


def example_with_integration():
    """Example: Preprocessing and integration with actual trips."""
    print("\n" + "="*60)
    print("EXAMPLE 2: Preprocessing with Actual Trip Integration")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops'],
        actual_trips_path=DEFAULT_DATA_PATHS['actual_trips']
    )
    
    # Run complete pipeline
    integrated_data = pipeline.run_complete_pipeline(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True,
        integrate_actual_trips=True,
        merge_on=['Schedule Number', 'Trip Sequence'],
        merge_strategy='left'
    )
    
    # Print statistics
    print_data_statistics(integrated_data)
    summary = pipeline.get_data_summary()
    print("\nData Summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    
    return integrated_data


def example_schedule_classification():
    """Example: Classifying schedules by dedication."""
    print("\n" + "="*60)
    print("EXAMPLE 3: Schedule Classification by Dedication")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    # Classify schedules
    dedicated_df, non_dedicated_df, summary_df = pipeline.classify_schedules(
        route_prefix="K-2",
        depot_keywords=None
    )
    
    print(f"\nDedicated schedules: {len(dedicated_df)}")
    print(f"Non-dedicated schedules: {len(non_dedicated_df)}")
    print("\nClassification Summary:")
    print(summary_df.head(10))
    
    return dedicated_df, non_dedicated_df, summary_df


def example_updated_schedule_master():
    """Example: Creating updated schedule trip master."""
    print("\n" + "="*60)
    print("EXAMPLE 4: Creating Updated Schedule Trip Master")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"]
    )
    
    # Create updated schedule master
    updated_master = pipeline.create_updated_schedule_master()
    
    print(f"\nUpdated schedule master: {len(updated_master)} records")
    print_data_statistics(updated_master)
    
    return updated_master


def example_with_analytics():
    """Example: Complete pipeline with analytics."""
    print("\n" + "="*60)
    print("EXAMPLE 5: Complete Pipeline with Analytics")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08", "Depot-17", "Depot-26"],
        schedule_types=["Day Out"],
        route_prefix="K-2",
        remove_missing_coords=True
    )
    
    # Define depot coordinates (example - should be replaced with actual coordinates)
    depot_coordinates = {
        "Depot-08": (12.9716, 77.5946),
        "Depot-17": (12.9716, 77.5946),
        "Depot-26": (12.9716, 77.5946)
    }
    
    # Run analytics
    analytics_results = pipeline.run_analytics(
        route_prefix="K-2",
        classification_threshold=0.75,
        depot_coordinates=depot_coordinates,
        generate_plots=True,
        output_dir="analytics_output"
    )
    
    # Get specific analysis results
    utilization = pipeline.get_utilization_analysis()
    distance = pipeline.get_distance_analysis()
    route = pipeline.get_route_analysis()
    classification = pipeline.get_classification_results()
    
    print("\nUtilization Summary:")
    print(utilization['summary'])
    
    print("\nDistance Summary:")
    print(distance['schedule_summary'].head(10))
    
    print("\nClassification Summary:")
    print(classification['summary'].head(10))
    
    return analytics_results


def example_utilization_analysis():
    """Example: Utilization analysis only."""
    print("\n" + "="*60)
    print("EXAMPLE 6: Utilization Analysis")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08"],
        schedule_types=["General Shift"]
    )
    
    # Run only utilization analysis
    analytics_results = pipeline.run_analytics(
        generate_plots=True,
        output_dir="utilization_output"
    )
    
    utilization = pipeline.get_utilization_analysis()
    
    print("\nUtilization Statistics:")
    print(f"Mean Utilization: {utilization['summary']['util_mean']:.2%}")
    print(f"Max Utilization: {utilization['summary']['util_max']['rate']:.2%} (Schedule: {utilization['summary']['util_max']['schedule']})")
    print(f"Min Utilization: {utilization['summary']['util_min']['rate']:.2%} (Schedule: {utilization['summary']['util_min']['schedule']})")
    
    print("\nHourly Utilization:")
    print(utilization['hourly'].head(10))
    
    return utilization


def example_distance_analysis():
    """Example: Distance analysis only."""
    print("\n" + "="*60)
    print("EXAMPLE 7: Distance Analysis")
    print("="*60)
    
    # Initialize pipeline with default paths
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess data
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=["Depot-08"],
        schedule_types=["Day Out"]
    )
    
    # Define depot coordinates
    depot_coordinates = {
        "Depot-08": (12.9716, 77.5946)
    }
    
    # Run analytics
    analytics_results = pipeline.run_analytics(
        depot_coordinates=depot_coordinates,
        generate_plots=False
    )
    
    distance = pipeline.get_distance_analysis()
    
    print("\nDistance Summary by Schedule:")
    print(distance['schedule_summary'])
    
    print("\nInterlining Distances:")
    for schedule, dist in list(distance['interlining_distances'].items())[:10]:
        print(f"  {schedule}: {dist:.2f} km")
    
    return distance


if __name__ == "__main__":

