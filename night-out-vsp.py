
import sys
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Set
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from collections import defaultdict, Counter
import math
from IPython.display import display

try:
    import plotly.express as px
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False
    logging.warning("plotly not available. Gantt charts will be skipped.")

try:
    from pyscipopt import Model, quicksum
    SCIP_AVAILABLE = True
except ImportError:
    SCIP_AVAILABLE = False
    logging.error("pyscipopt is required. Install with: pip install pyscipopt")


from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    DEFAULT_FLEET_SIZES,
    VSP_CONFIG
)
from pipelines.vehicle_scheduling_pipeline import extract_depot_coordinates_from_data
from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine
from pipelines.data_pipeline_config import TS_VSP_ROOT

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Add ts-vsp root to path
ts_vsp_root = Path().cwd().parent if Path().cwd().name != 'ts-vsp' else Path().cwd()
sys.path.insert(0, str(ts_vsp_root))

def load_and_preprocess(depot_number: str) -> pd.DataFrame:
    """
    Load and preprocess data for specified depot and Night Out schedule.
    
    Args:
        depot_number: Depot number (e.g., "08", "52")
    
    Returns:
        Processed trip DataFrame
    """
    logger.info(f"Loading and preprocessing data for Depot-{depot_number}...")
    
    depot_name = f"Depot-{depot_number.zfill(2)}"
    
    # Initialize pipeline
    pipeline = ScheduleTripDataPipeline(
        active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
        gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
        gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
        gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
        gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Preprocess for Night Out schedule
    processed_data = pipeline.preprocess_schedule_data(
        depot_list=[depot_name],
        schedule_types=['Night Out'],
        route_prefix=None,
        remove_missing_coords=True
    )
    
    logger.info(f"Preprocessed {len(processed_data)} trips")
    return processed_data

def extract_required_schedules(depot_data: pd.DataFrame, number_of_schedules: int) -> pd.DataFrame:
    """
    Extracts the required number of schedules from the depot data.
    
    Args:
        depot_data: DataFrame containing depot data
        number_of_schedules: Number of schedules to extract
        
    Returns:
        DataFrame containing the required number of schedules
    """
    # Get unique schedules from depot data
    unique_schedules = depot_data['Schedule Number'].unique()
    
    # Select the first number_of_schedules number of schedules
    selected_schedules = unique_schedules[:number_of_schedules]
    
    # Filter the depot data to include only the selected schedules
    required_data = depot_data[depot_data['Schedule Number'].isin(selected_schedules)]
    
    return required_data


def plot_gantt_chart(processed_data: pd.DataFrame, title: str = "Gantt Chart", 
                     output_file: Optional[str] = None, show_plot: bool = True):
    """
    Plot Gantt chart showing schedule assignments.
    Uses Plotly to create interactive HTML chart.
    
    Args:
        processed_data: DataFrame with trip data
        title: Title for the chart
        output_file: Optional path to save HTML file
        show_plot: Whether to display the plot (default: True)
    """
    if 'Schedule Number' not in processed_data.columns:
        logger.warning("Cannot plot chart: Schedule Number column missing")
        return None
    
    records = []
    
    # Group trips by schedule and create records
    schedules = processed_data.groupby('Schedule Number')
    
    for schedule_num, schedule_trips in schedules:
        schedule_trips = schedule_trips.sort_values('Trip Sequence')
        
        for _, trip in schedule_trips.iterrows():
            start_time = pd.to_datetime(trip['Start Time'])
            end_time = pd.to_datetime(trip['End Time'])
            
            # Fix crossover trips (before plotting)
            end_time = fix_crossover(start_time, end_time)
            
            records.append({
                'Schedule': f"Schedule {schedule_num}",
                'Trip ID': trip.get('Trip ID', ''),
                'Schedule Number': str(schedule_num),
                'Trip Sequence': trip.get('Trip Sequence', 0),
                'Start': start_time,
                'End': end_time,
                'Start_Stop': str(trip.get('Start Bus Stop ID', '')),
                'End_Stop': str(trip.get('End Bus Stop ID', ''))
            })
    
    if not records:
        logger.warning("No trips to plot in Gantt chart")
        return None
    
    gantt_df = pd.DataFrame(records)
    
    # Ensure datetime columns are properly formatted
    gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
    gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
    
    # Remove any rows with invalid dates
    gantt_df = gantt_df.dropna(subset=['Start', 'End'])
    
    if gantt_df.empty:
        logger.warning("No valid trips to plot")
        return None
    
    # Create timeline plot
    fig = px.timeline(
        gantt_df,
        x_start='Start',
        x_end='End',
        y='Schedule',
        color='Schedule Number',
        hover_data=['Trip ID', 'Trip Sequence', 'Start_Stop', 'End_Stop'],
        title=title
    )
    
    # Configure y-axis
    schedule_list = sorted(gantt_df['Schedule'].unique())
    fig.update_yaxes(
        categoryorder='array',
        categoryarray=schedule_list,
        autorange='reversed',
        tickfont=dict(size=10)
    )
    
    # Configure layout
    fig.update_layout(
        height=max(300, len(schedule_list) * 30),
        xaxis_title='Time',
        yaxis_title='Schedule',
        title_x=0.5
    )

    # Save to file if specified
    if output_file:
        fig.write_html(output_file)
        print(f"   Gantt chart saved to: {output_file}")
    
    # Show the plot if requested
    if show_plot:
        fig.show()
    
    return fig

def plot_solution_gantt_chart(solution_df: pd.DataFrame, title: str = "After Optimization: Vehicle Assignments",
                              output_file: Optional[str] = None, show_plot: bool = True):
    """
    Plot Gantt chart for optimized solution showing vehicle routes.
    
    Args:
        solution_df: DataFrame with solution data (must have Route, Start Time, End Time columns)
        title: Title for the chart
        output_file: Optional path to save HTML file
        show_plot: Whether to display the plot (default: True)
    """
    if solution_df.empty:
        logger.warning("No solution data to plot")
        return None
    
    # Prepare data for Gantt chart
    gantt_df = solution_df.copy()
    gantt_df['Start'] = pd.to_datetime(gantt_df['Start Time'])
    gantt_df['End'] = pd.to_datetime(gantt_df['End Time'])
    
    # Fix crossover trips before plotting
    gantt_df['End'] = gantt_df.apply(
        lambda row: fix_crossover(row['Start'], row['End']), axis=1
    )
    
    # Remove any rows with invalid dates
    gantt_df = gantt_df.dropna(subset=['Start', 'End'])
    
    if gantt_df.empty:
        logger.warning("No valid trips to plot in solution chart")
        return None
    
    # Create timeline plot
    fig = px.timeline(
        gantt_df,
        x_start='Start',
        x_end='End',
        y='Route',
        color='Schedule',
        hover_data=['Trip ID', 'Trip Index', 'Is Copy', 'Start Stop', 'End Stop', 'Distance (km)'],
        title=title
    )
    
    # Configure y-axis
    route_list = sorted(gantt_df['Route'].unique())
    fig.update_yaxes(
        categoryorder='array',
        categoryarray=route_list,
        autorange='reversed',
        tickfont=dict(size=10)
    )
    
    # Configure layout
    fig.update_layout(
        height=max(300, len(route_list) * 30),
        xaxis_title='Time',
        yaxis_title='Vehicle Route',
        title_x=0.5
    )

    # Save to file if specified
    if output_file:
        fig.write_html(output_file)
        print(f"   Gantt chart saved to: {output_file}")
    
    # Show the plot if requested
    if show_plot:
        fig.show()
    
    return fig

def apply_time_shift(processed_data: pd.DataFrame) -> pd.DataFrame:
    """
    Apply time shifting to Night Out schedules.
    
    Night Out schedules start at noon/afternoon and end at noon/afternoon next day.
    This method finds trips that start at depot (D{number}, D-{number}, F{number}, F-{number})
    AND start after 11 AM, identifies the first such trip for each schedule (by time),
    and adds one day to all trips that start before this first depot-start trip's start time.
    
    Args:
        depot_number: Depot number (e.g., "08", "52")
    
    Returns:
        Time-shifted DataFrame with updated Start Time and End Time columns
    """
    
    # Copy data to avoid modifying original
    time_shifted_data = processed_data.copy()
    
    # Ensure time columns are datetime
    time_shifted_data['Start Time'] = pd.to_datetime(time_shifted_data['Start Time'])
    time_shifted_data['End Time'] = pd.to_datetime(time_shifted_data['End Time'])
    
    # Group by schedule
    if 'Schedule Number' not in time_shifted_data.columns:
        logger.warning("Schedule Number column not found. Cannot apply time shift.")
        return time_shifted_data
    
    schedules_shifted = 0
    trips_shifted = 0
    
    for schedule_num, schedule_group in time_shifted_data.groupby('Schedule Number'):
        # Sort by Trip Sequence
        schedule_sorted = schedule_group.sort_values(by=['Trip Sequence'])
        
        # Find the first trip that starts after 12 AM (midnight)
        first_after_midnight_idx = None
        first_after_midnight_seq = None
        
        for idx, trip in schedule_sorted.iterrows():
            start_time = trip['Start Time']
            trip_seq = trip.get('Trip Sequence', 0)
            # Check if trip starts after 12 AM (midnight) - hour 0 or later
            # 12 AM = 00:00:00, so we check if hour is 0 or if it's a new day
            # Since all trips might be on same date initially, check hour >= 0
            # But we want trips that are actually after midnight, so check hour < 12 (early morning)
            # Actually, let's check hour == 0 or (hour > 0 and hour < 12) for early morning trips
            if start_time.hour >= 0 and start_time.hour < 12:
                first_after_midnight_idx = idx
                first_after_midnight_seq = trip_seq
                #logger.debug(f"Schedule {schedule_num}: Found first trip after 12 AM: seq {trip_seq} at {start_time}")
                break
        
        if first_after_midnight_idx is not None:
            # Shift all trips starting from this trip onwards (in sequence order)
            trips_to_shift = []
            reference_seq = first_after_midnight_seq
            #logger.info(f"Schedule {schedule_num}: First trip after 12 AM is seq {reference_seq}. Shifting all trips from seq {reference_seq} onwards.")
            
            # Get all trip indices for this schedule from the original dataframe
            schedule_indices = schedule_group.index.tolist()
            
            for idx in schedule_indices:
                trip = time_shifted_data.loc[idx]
                trip_seq = trip.get('Trip Sequence', 0)
                
                # Shift all trips with sequence >= reference sequence
                if trip_seq >= reference_seq:
                    old_start = trip['Start Time']
                    old_end = trip['End Time']
                    time_shifted_data.loc[idx, 'Start Time'] += pd.Timedelta(days=1)
                    time_shifted_data.loc[idx, 'End Time'] += pd.Timedelta(days=1)
                    trips_to_shift.append((idx, trip_seq, old_start))
                    trips_shifted += 1
                    logger.debug(f"  Shifting trip seq {trip_seq} at {old_start} -> {time_shifted_data.loc[idx, 'Start Time']}")
            
            if trips_to_shift:
                schedules_shifted += 1
                logger.info(f"Schedule {schedule_num}: Shifted {len(trips_to_shift)} trips starting from seq {reference_seq}")
            else:
                logger.debug(f"Schedule {schedule_num}: No trips needed shifting")
        else:
            logger.warning(f"Schedule {schedule_num}: No trip found that starts after 12 AM. Cannot apply time shift.")
    
    logger.info(f"Time shift applied: {schedules_shifted} schedules, {trips_shifted} trips shifted")
    time_shifted_data = time_shifted_data
    
    # Print time-shifted trips data
    print("")
    print("=" * 80)
    print("TIME-SHIFTED TRIPS DATA")
    print("=" * 80)
    
    # Sort by Schedule Number and Trip Sequence for better readability
    time_shifted_sorted = time_shifted_data.sort_values(by=['Schedule Number', 'Trip Sequence'])
    
    # Print summary statistics
    print(f"Total trips: {len(time_shifted_sorted)}")
    print(f"Total schedules: {time_shifted_sorted['Schedule Number'].nunique()}")
    #print("")
    
    # Print the entire dataframe
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', None)
    pd.set_option('display.max_colwidth', None)
    pd.set_option('display.max_rows', None)
    
    #print("")
    print("=" * 80)
    print("")
    
    return time_shifted_data


def fix_crossover(start: pd.Timestamp, end: pd.Timestamp) -> pd.Timestamp:
    """
    Fix crossover trips where end_time < start_time (day wrap-around).
    
    Args:
        start: Start time
        end: End time
        
    Returns:
        End time, adjusted by +1 day if end < start
    """
    if end < start:
        return end + pd.Timedelta(days=1)
    return end


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='Night-Out Vehicle Scheduling Problem Solver')
    parser.add_argument('--depot', type=str, required=True,
                       help='Depot number (e.g., "08", "52")')
    parser.add_argument('--schedules', type=int, default=None,
                       help='Number of schedules to process (default: all unique schedules)')
    parser.add_argument('--avg-speed', type=float, default=30.0,
                       help='Average speed for deadhead calculations in km/h (default: 30.0)')
    
    args = parser.parse_args()
    
    # Get depot number from command line
    depot = args.depot
    
    # Format the Depot number
    depot_number = str(depot).zfill(2)
    depot_name = f"Depot-{depot_number}"  # For file naming
    
    # Load the data for the specified depot
    depot_data = load_and_preprocess(str(depot_number))
    
    # Import distance matrix of the given depot
    # Use relative path from script location
    script_dir = Path(__file__).parent
    path = script_dir / "data" / "distance_matrices" / "depot" / f"Depot-{depot_number}-Distance-Matrix.parquet"
    distance_matrix = pd.read_parquet(path)
    
    # Define the number of schedules to extract
    if args.schedules is None:
        number_of_schedules = len(depot_data['Schedule Number'].unique())
    else:
        number_of_schedules = args.schedules
    
    # Extract the required number of schedules
    required_data = extract_required_schedules(depot_data, number_of_schedules)
    # Group by schedule number and count the number of trips
    trip_counts = required_data.groupby('Schedule Number')['Trip Sequence'].count()
    
    # Time shifted Trips
    time_shifted_data = apply_time_shift(required_data)
    
    # Add distance to the zero duration trips
    time_shifted_data = time_shifted_data.copy()
    
    # Add distance to the zero duration trips
    time_shifted_data['distance'] = [
        distance_matrix.loc[s, e]
        for s, e in zip(
            time_shifted_data['Start Bus Stop ID'],
            time_shifted_data['End Bus Stop ID']
        )
    ]
    
    # Find the trips with zero duration and non-zero distance
    zero_duration_trips = time_shifted_data[(time_shifted_data['End Time'] == time_shifted_data['Start Time']) & (time_shifted_data['distance'] != 0)]
    print(f"Number of trips with zero duration and non-zero distance: {len(zero_duration_trips)}")
    
    
    # Remove all the zero duration trips
    cleaned_data = time_shifted_data[~((time_shifted_data['End Time'] == time_shifted_data['Start Time']) & (time_shifted_data['distance'] != 0))]
    
    # Print the number of trips after removing zero duration trips
    print(f"Number of trips after removing zero duration and non-zero distance trips: {len(cleaned_data)}")
    
    # Create output directory for Gantt charts
    output_dir = Path("vsp-output/night-out")
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Plot and save BEFORE Gantt chart (cleaned_data)
    #print("\n" + "=" * 80)
    #print("Generating BEFORE Gantt Chart...")
    #print("=" * 80)
    before_gantt_file = output_dir / f"gantt_before_{depot_name}_{timestamp}.html"
    plot_gantt_chart(
        cleaned_data,
        title=f'Before Optimization: Original Schedule Assignments (Depot {depot_number})',
        output_file=str(before_gantt_file),
        show_plot=False
    )
    
    # Group by schedule number and count the number of trips
    schedule_trips = cleaned_data.groupby('Schedule Number')

    total_before_trip_distance = 0
    total_before_pullout_distance = 0
    total_before_pullin_pullout_distance = 0
    total_before_deadhead_distance = 0

    # Identify trips with Start or End Stop ID starting with "D{depot_number}", "D-{depot_number}", "F{depot_number}", "F-{depot_number}"
    depot_related_trips = cleaned_data[cleaned_data['Start Bus Stop ID'].str.startswith(f"D{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"D-{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"F{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"F-{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"D{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"D-{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"F{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"F-{depot_number}")]

    for _, trip in depot_related_trips.iterrows():
        start_stop = trip['Start Bus Stop ID']
        end_stop = trip['End Bus Stop ID']
        total_before_pullin_pullout_distance += distance_matrix.loc[start_stop, end_stop]

    non_depot_related_trips = cleaned_data[~cleaned_data['Start Bus Stop ID'].str.startswith(f"D{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"D-{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"F{depot_number}") | cleaned_data['Start Bus Stop ID'].str.startswith(f"F-{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"D{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"D-{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"F{depot_number}") | cleaned_data['End Bus Stop ID'].str.startswith(f"F-{depot_number}")]
    
    for _, trip in non_depot_related_trips.iterrows():
        start_stop = trip['Start Bus Stop ID']
        end_stop = trip['End Bus Stop ID']
        total_before_trip_distance += distance_matrix.loc[start_stop, end_stop]

    start_ids = cleaned_data['Start Bus Stop ID'].reset_index(drop=True).iloc[:-1].reset_index(drop=True)
    end_ids = cleaned_data['End Bus Stop ID'].reset_index(drop=True).iloc[1:].reset_index(drop=True)
    print(f"Start IDs: {start_ids}")
    print(f"End IDs: {end_ids}")
    for i in range(len(start_ids)):
        total_before_deadhead_distance += distance_matrix.loc[start_ids[i], end_ids[i]]

    total_before_distance = total_before_trip_distance + total_before_pullin_pullout_distance + total_before_deadhead_distance

    print("=" * 80)
    print(f"Total Before Trip Distance: {total_before_trip_distance}")
    print(f"Total Before Pullin Pullout Distance: {total_before_pullin_pullout_distance}")
    print(f"Total Before Deadhead Distance: {total_before_deadhead_distance}")
    print(f"Total Before Distance: {total_before_distance}")
    print("=" * 80)

    for schedule, trips in schedule_trips:
        #print(f"\n================ Schedule: {schedule} ================")
    
        # Ensure trips are ordered by start time
        trips = trips.sort_values("Start Time").reset_index(drop=True)
    
        # Iterate pairwise
        for i in range(len(trips) - 1):
            curr_trip = trips.iloc[i]
            next_trip = trips.iloc[i + 1]
    
            # Time difference
            time_diff = next_trip["Start Time"] - curr_trip["End Time"]
    
            # Distance lookup
            end_stop = curr_trip["End Bus Stop ID"]
            start_stop = next_trip["Start Bus Stop ID"]
    
            distance = distance_matrix.loc[end_stop, start_stop]
    
            #print(f"Time Difference: {time_diff}, Distance: {distance} km")
    
            #if (time_diff.total_seconds() == 0) and (distance != 0):
                #print("-" * 80)
                #print(f"Time Difference: {time_diff}, Distance: {distance} km")
    
    # Generate Arcs for Alternate MIP Formulation WITH TRIP COPIES
    # The alternate MIP formulation uses:
    # - Original trips: T_1, T_2, ..., T_n (indices 1..n)
    # - Copy trips: T_{n+1}, T_{n+2}, ..., T_{2n} (indices n+1..2n, where T_{n+i} is copy of T_i)
    
    print("=" * 80)
    print("Generating Arcs for Alternate MIP Formulation (WITH TRIP COPIES)")
    print("=" * 80)
    
    # Parameters
    DEPOT_NUMBER = str(depot).zfill(2)
    DEPOT_NODE = f"D{DEPOT_NUMBER}"
    DEPOT_START_NODE = 0  # Index for depot start
    AVG_SPEED_KMH = args.avg_speed  # Use command-line argument
    MAX_DIST_ZERO_TIME = 5.0
    MAX_ROTATION_HOURS = 30.0  # Changed from 30.0 to 12.0 to match MIP model and reduce arcs
    
    print(f"\nParameters:")
    print(f"  Depot: {DEPOT_NODE}")
    print(f"  Depot Start Node Index: {DEPOT_START_NODE}")
    print(f"  Average Speed: {AVG_SPEED_KMH} km/h")
    print(f"  Max Distance for Zero-Time: {MAX_DIST_ZERO_TIME} km")
    print(f"  Max Rotation Hours: {MAX_ROTATION_HOURS}")
    
    # Prepare distance matrix
    print(f"\nPreparing distance matrix...")
    distance_matrix.index = distance_matrix.index.astype(str)
    distance_matrix.columns = distance_matrix.columns.astype(str)
    print(f"  Distance matrix: {len(distance_matrix)} stops")
    
    def get_distance(start_stop: str, end_stop: str) -> float:
        """Get distance between two stops from distance matrix."""
        start_stop = str(start_stop)
        end_stop = str(end_stop)
        
        if start_stop == end_stop:
            return 0.0
        
        try:
            if start_stop in distance_matrix.index and end_stop in distance_matrix.columns:
                dist = distance_matrix.loc[start_stop, end_stop]
                if pd.isna(dist) or dist == float('inf'):
                    return float('inf')
                return float(dist)
        except:
            pass
        
        return float('inf')
    
    # Prepare trips from cleaned_data
    print(f"\nPreparing trips from cleaned_data...")
    print(f"  Total trips: {len(cleaned_data)}")

    cleaned_data = cleaned_data.copy()
    
    cleaned_data['Start Time'] = pd.to_datetime(cleaned_data['Start Time'])
    cleaned_data['End Time'] = pd.to_datetime(cleaned_data['End Time'])
    
    # Create trip list (original trips only - copies will be handled by indexing)
    trips = []
    for idx, row in cleaned_data.iterrows():
        start_time = pd.to_datetime(row['Start Time'])
        end_time = pd.to_datetime(row['End Time'])
        
        # Fix crossover trips (end_time < start_time indicates day wrap-around)
        end_time = fix_crossover(start_time, end_time)
        
        trip = {
            'index': idx,  # Original DataFrame index (for reference)
            'trip_id': str(row.get('Trip ID', f'Trip_{idx}')),
            'schedule': str(row.get('Schedule Number', '')),
            'sequence': int(row.get('Trip Sequence', idx)),
            'start_time': start_time,
            'end_time': end_time,
            'arrival_time': end_time,  # Arrival time = end time (for sequencing constraints)
            'start_stop': str(row['Start Bus Stop ID']),
            'end_stop': str(row['End Bus Stop ID']),
            'trip_distance': float(row.get('distance', 0.0))
        }
        trips.append(trip)
    
    # Sort trips by start time
    trips = sorted(trips, key=lambda x: (x['start_time'], x['trip_id']))
    n = len(trips)  # Number of original trips
    
    # Reassign sequential indices after sorting (0-based for array access)
    for seq_idx, trip in enumerate(trips):
        trip['seq_index'] = seq_idx  # Sequential index: 0, 1, 2, ..., n-1
    
    depot_end_node = 2 * n + 1  # Index for depot end
    OVERNIGHT_NODE = 2 * n + 2  # Index for overnight reset node
    
    print(f"  Processed {n} original trips")
    print(f"  Trip indices: 1..{n} (original), {n+1}..{2*n} (copies)")
    print(f"  Depot start node: {DEPOT_START_NODE}")
    print(f"  Depot end node: {depot_end_node}")
    print(f"  Overnight reset node: {OVERNIGHT_NODE}")
    
    # Helper function to get original trip from trip index
    def get_original_trip(trip_idx: int) -> Dict:
        """Get original trip data from trip index (handles both original and copy indices)."""
        # Trip indices: 1..n (original), n+1..2n (copies)
        # Sequential indices: 0..n-1 (after sorting)
        if trip_idx <= n:
            seq_idx = trip_idx - 1  # Convert 1-based to 0-based sequential
        else:
            seq_idx = (trip_idx - n) - 1  # Copy trip maps to original sequential index
        return trips[seq_idx]
    
    # Initialize arc storage
    arcs = {
        'pullout_arcs': [],        # Depot start -> trip (original or copy)
        'pullin_arcs': [],         # Trip (original or copy) -> depot end
        'deadhead_arcs': [],       # Trip i -> trip j (original or copy, feasible sequences)
        'overnight_arcs': [],      # Trip -> overnight node, overnight node -> trip
        'compatibility_matrix': np.zeros((2*n, 2*n), dtype=int)  # Compatibility matrix for all trips
    }
    
    #print("\n" + "=" * 80)
    #print("Generating Arcs (with trip copies)...")
    #print("=" * 80)
    
    # 1. Generate pull-out arcs: depot -> trip start (for both original and copies)
    #print(f"\n1. Generating pull-out arcs (depot -> trips, including copies)...")
    pullout_count = 0
    for trip_idx in range(1, 2 * n + 1):  # Indices 1..2n
        trip = get_original_trip(trip_idx)
        dist = get_distance(DEPOT_NODE, trip['start_stop'])
        if dist < float('inf'):
            is_copy = trip_idx > n
            copy_num = trip_idx - n if is_copy else None
            arcs['pullout_arcs'].append({
                'from_node': DEPOT_START_NODE,
                'to_trip_idx': trip_idx,
                'to_trip_id': trip['trip_id'],
                'is_copy': is_copy,
                'copy_of': copy_num if is_copy else None,
                'distance': dist,
                'arc_type': 'pullout'
            })
            pullout_count += 1
    #print(f"   Generated {pullout_count} pull-out arcs")
    
    # 2. Generate pull-in arcs: trip end -> depot (for both original and copies)
    #print(f"\n2. Generating pull-in arcs (trips -> depot, including copies)...")
    pullin_count = 0
    for trip_idx in range(1, 2 * n + 1):  # Indices 1..2n
        trip = get_original_trip(trip_idx)
        dist = get_distance(trip['end_stop'], DEPOT_NODE)
        if dist < float('inf'):
            is_copy = trip_idx > n
            copy_num = trip_idx - n if is_copy else None
            arcs['pullin_arcs'].append({
                'from_trip_idx': trip_idx,
                'from_trip_id': trip['trip_id'],
                'is_copy': is_copy,
                'copy_of': copy_num if is_copy else None,
                'to_node': depot_end_node,
                'distance': dist,
                'arc_type': 'pullin'
            })
            pullin_count += 1
    #print(f"   Generated {pullin_count} pull-in arcs")
    
    # 3. Generate deadhead arcs: trip i -> trip j (for both original and copies)
    #print(f"\n3. Generating deadhead arcs (including copies)...")
    #print(f"   This checks {2*n} * {2*n-1} = {(2*n) * (2*n-1)} trip pairs...")
    deadhead_count = 0
    checked_pairs = 0
    
    for i in range(1, 2 * n + 1):  # Indices 1..2n
        #if i % 50 == 0 and 2*n > 50:
            #print(f"   Processing trip {i}/{2*n}... ({deadhead_count} arcs found so far)")
        
        trip_i = get_original_trip(i)
        is_copy_i = i > n
        
        for j in range(1, 2 * n + 1):  # Indices 1..2n
            if i == j:
                continue  # Skip self-loops
            
            checked_pairs += 1
            trip_j = get_original_trip(j)
            is_copy_j = j > n
            
            # Fix crossover before calculating time differences
            end_time_i = fix_crossover(trip_i['start_time'], trip_i['end_time'])
            start_time_j = trip_j['start_time']
            end_time_j = fix_crossover(trip_j['start_time'], trip_j['end_time'])
            start_time_i = trip_i['start_time']
            
            # Calculate time gap between trips
            trip_gap = (start_time_j - end_time_i).total_seconds() / 60.0  # minutes
            
            if trip_gap < 0.0:
                continue  # Cannot go backwards in time
            
            # Get deadhead distance
            deadhead_dist = get_distance(trip_i['end_stop'], trip_j['start_stop'])
            
            if deadhead_dist == float('inf'):
                continue  # No path exists
            
            # Calculate deadhead time in minutes
            deadhead_time = (deadhead_dist / AVG_SPEED_KMH) * 60.0
            
            # Time gap after accounting for deadhead travel
            time_gap = trip_gap - deadhead_time
            
            # Check rotation duration constraint
            rotation_start = start_time_i
            rotation_end = end_time_j
            rotation_duration = (rotation_end - rotation_start).total_seconds() / 3600.0  # hours
            
            if rotation_duration > MAX_ROTATION_HOURS:
                continue  # Rotation too long
            
            # Arc is feasible if:
            # 1. time_gap >= 0: Vehicle can complete deadhead and wait at destination
            # 2. trip_gap == 0.0 and deadhead_dist <= max_dist_zero_time: Zero-time deadhead allowed
            if time_gap >= 0.0 or (trip_gap == 0.0 and deadhead_dist <= MAX_DIST_ZERO_TIME):
                arcs['deadhead_arcs'].append({
                    'from_trip_idx': i,
                    'to_trip_idx': j,
                    'from_trip_id': trip_i['trip_id'],
                    'to_trip_id': trip_j['trip_id'],
                    'from_is_copy': is_copy_i,
                    'to_is_copy': is_copy_j,
                    'from_copy_of': (i - n) if is_copy_i else None,
                    'to_copy_of': (j - n) if is_copy_j else None,
                    'distance': deadhead_dist,
                    'time_gap': trip_gap,
                    'deadhead_time': deadhead_time,
                    'waiting_time': max(0.0, time_gap),
                    'arc_type': 'deadhead'
                })
                
                # Mark as compatible in compatibility matrix (0-based indexing)
                arcs['compatibility_matrix'][i-1, j-1] = 1
                
                deadhead_count += 1
    
    #print(f"   Generated {deadhead_count} deadhead arcs")
    #print(f"   Checked {checked_pairs} trip pairs")
    
    # 4. Generate overnight arcs: trip -> overnight node, overnight node -> trip
    #print(f"\n4. Generating overnight arcs (for cross-day duty reset)...")
    EVENING_CUTOFF_HOUR = 20  # Trips ending at or after 8 PM can go to overnight node
    MORNING_CUTOFF_HOUR = 10  # Trips starting at or before 10 AM can come from overnight node
    
    overnight_to_count = 0
    overnight_from_count = 0
    
    # Arcs from trips to overnight node (late trips ending in evening/night)
    for trip_idx in range(1, 2 * n + 1):  # Indices 1..2n
        trip = get_original_trip(trip_idx)
        # Fix crossover before checking hour
        end_time = fix_crossover(trip['start_time'], trip['end_time'])
        end_hour = end_time.hour
        
        # If trip ends late (8 PM or later), it can go to overnight node
        if end_hour >= EVENING_CUTOFF_HOUR:
            is_copy = trip_idx > n
            copy_num = trip_idx - n if is_copy else None
            arcs['overnight_arcs'].append({
                'from_trip_idx': trip_idx,
                'from_trip_id': trip['trip_id'],
                'is_copy': is_copy,
                'copy_of': copy_num if is_copy else None,
                'to_node': OVERNIGHT_NODE,
                'distance': 0.0,  # No distance for overnight reset
                'arc_type': 'overnight_to'
            })
            overnight_to_count += 1
    
    # Arcs from overnight node to trips (early trips starting in morning)
    for trip_idx in range(1, 2 * n + 1):  # Indices 1..2n
        trip = get_original_trip(trip_idx)
        # Start time doesn't need fixing, but ensure we use consistent time
        start_time = trip['start_time']
        start_hour = start_time.hour
        
        # If trip starts early (10 AM or earlier), it can come from overnight node
        if start_hour <= MORNING_CUTOFF_HOUR:
            is_copy = trip_idx > n
            copy_num = trip_idx - n if is_copy else None
            arcs['overnight_arcs'].append({
                'from_node': OVERNIGHT_NODE,
                'to_trip_idx': trip_idx,
                'to_trip_id': trip['trip_id'],
                'is_copy': is_copy,
                'copy_of': copy_num if is_copy else None,
                'distance': 0.0,  # No distance for overnight reset
                'arc_type': 'overnight_from'
            })
            overnight_from_count += 1
    
    #print(f"   Generated {overnight_to_count} arcs to overnight node")
    #print(f"   Generated {overnight_from_count} arcs from overnight node")
    #print(f"   Total overnight arcs: {len(arcs['overnight_arcs'])}")
    
    # Summary
    print("\n" + "=" * 80)
    print("ARC GENERATION SUMMARY (WITH TRIP COPIES)")
    print("=" * 80)
    print(f"Original trips: {n}")
    print(f"Copy trips: {n}")
    print(f"Total trip nodes: {2*n}")
    print(f"Depot start node: {DEPOT_START_NODE}")
    print(f"Depot end node: {depot_end_node}")
    print(f"\nTotal pull-out arcs: {len(arcs['pullout_arcs'])}")
    print(f"Total pull-in arcs: {len(arcs['pullin_arcs'])}")
    print(f"Total deadhead arcs: {len(arcs['deadhead_arcs'])}")
    print(f"Total overnight arcs: {len(arcs['overnight_arcs'])}")
    print(f"Total arcs: {len(arcs['pullout_arcs']) + len(arcs['pullin_arcs']) + len(arcs['deadhead_arcs']) + len(arcs['overnight_arcs'])}")
    
    # Compatibility matrix statistics
    compatible_pairs = int(arcs['compatibility_matrix'].sum())
    total_possible = 2 * n * (2 * n - 1)
    compatibility_ratio = (compatible_pairs / total_possible * 100) if total_possible > 0 else 0
    
    print(f"\nCompatibility Matrix (including copies):")
    print(f"  Compatible pairs: {compatible_pairs} out of {total_possible} possible ({compatibility_ratio:.2f}%)")
    
    # Breakdown by arc type
    original_to_original = sum(1 for a in arcs['deadhead_arcs'] if not a['from_is_copy'] and not a['to_is_copy'])
    original_to_copy = sum(1 for a in arcs['deadhead_arcs'] if not a['from_is_copy'] and a['to_is_copy'])
    copy_to_original = sum(1 for a in arcs['deadhead_arcs'] if a['from_is_copy'] and not a['to_is_copy'])
    copy_to_copy = sum(1 for a in arcs['deadhead_arcs'] if a['from_is_copy'] and a['to_is_copy'])
    
    print(f"\nDeadhead Arc Breakdown:")
    print(f"  Original -> Original: {original_to_original}")
    print(f"  Original -> Copy: {original_to_copy}")
    print(f"  Copy -> Original: {copy_to_original}")
    print(f"  Copy -> Copy: {copy_to_copy}")
    
    
    # Create DataFrames
    #print("\n" + "=" * 80)
    #print("Creating Arc DataFrames...")
    #print("=" * 80)
    
    pullout_arcs_df = pd.DataFrame(arcs['pullout_arcs'])
    #print(f"\nPull-out Arcs (first 10):")
    #display(pullout_arcs_df.head(10))
    
    pullin_arcs_df = pd.DataFrame(arcs['pullin_arcs'])
    #print(f"\nPull-in Arcs (first 10):")
    #display(pullin_arcs_df.head(10))
    
    deadhead_arcs_df = pd.DataFrame(arcs['deadhead_arcs'])
    #print(f"\nDeadhead Arcs (first 20):")
    #display(deadhead_arcs_df.head(20))
    
    # Statistics
    if len(deadhead_arcs_df) > 0:
        print(f"\nDeadhead Arc Statistics:")
        print(f"  Average distance: {deadhead_arcs_df['distance'].mean():.4f} km")
        print(f"  Min distance: {deadhead_arcs_df['distance'].min():.4f} km")
        print(f"  Max distance: {deadhead_arcs_df['distance'].max():.4f} km")
        print(f"  Average time gap: {deadhead_arcs_df['time_gap'].mean():.2f} minutes")
        print(f"  Average waiting time: {deadhead_arcs_df['waiting_time'].mean():.2f} minutes")
        print(f"  Zero time gap arcs: {(deadhead_arcs_df['time_gap'] < 0.01).sum()}")
    
    print("\n" + "=" * 80)
    print("Arc Generation Complete (WITH TRIP COPIES + OVERNIGHT RESET)!")
    print("=" * 80)
    print("\nNote: Trip indices follow the alternate MIP formulation:")
    print(f"  - Original trips: indices 1..{n}")
    print(f"  - Copy trips: indices {n+1}..{2*n} (where trip {n+i} is copy of trip i)")
    print(f"  - Depot start: index {DEPOT_START_NODE}")
    print(f"  - Depot end: index {depot_end_node}")
    print(f"  - Overnight reset node: index {OVERNIGHT_NODE}")
    print(f"\nOvernight Reset Feature:")
    print(f"  - Trips ending >= {EVENING_CUTOFF_HOUR}:00 can go to overnight node")
    print(f"  - Trips starting <= {MORNING_CUTOFF_HOUR}:00 can come from overnight node")
    print(f"  - Overnight node resets duty time (z[{OVERNIGHT_NODE}] = 0)")
    print(f"  - Allows legal cross-day vehicle chaining without violating rotation limits")
    
    
    # Implement Alternate MIP Formulation from Scratch
    # Using the generated arcs
    #
    # OVERNIGHT RESET FIX:
    # This implementation includes an overnight reset node to fix the issue where
    # overnight idle time was incorrectly counted as continuous duty time.
    # - Overnight node (index 2*n+2) resets duty time (z[OVERNIGHT_NODE] = 0)
    # - Trips ending late (>= 20:00) can go to overnight node
    # - Trips starting early (<= 10:00) can come from overnight node
    # - Sequencing constraints skip overnight arcs (handled by reset)
    # - This allows legal cross-day vehicle chaining without violating rotation limits
    
    try:
        from pyscipopt import Model, quicksum
        SCIP_AVAILABLE = True
    except ImportError:
        SCIP_AVAILABLE = False
        print("ERROR: pyscipopt is required. Install with: pip install pyscipopt")
        raise
    
    print("=" * 80)
    print("ALTERNATE MIP FORMULATION - FROM SCRATCH (WITH OVERNIGHT RESET)")
    print("=" * 80)
    
    # Parameters
    # CRITICAL: MAX_ROTATION_HOURS must match the value used in arc generation!
    MAX_ROTATION_HOURS = 30.0  # Maximum rotation duration in hours (must match arc generation)
    OPERATING_COST_PER_KM = 80.0  # Cost per km for operating trips
    DEADHEAD_COST_PER_KM = 80.0  # Cost per km for deadhead movements
    AVG_SPEED_KMH_MIP = AVG_SPEED_KMH  # Use same speed as arc generation for consistency
    TIME_LIMIT = 36000  # Solver time limit in seconds (10 hours)
    
    print(f"\nParameters:")
    print(f"  Max Rotation Hours: {MAX_ROTATION_HOURS}")
    print(f"  Operating Cost: {OPERATING_COST_PER_KM} per km")
    print(f"  Deadhead Cost: {DEADHEAD_COST_PER_KM} per km")
    print(f"  Average Speed: {AVG_SPEED_KMH_MIP} km/h")
    print(f"  Time Limit: {TIME_LIMIT} seconds")
    
    # Prepare arc data structures
    print("\n" + "=" * 80)
    print("Preparing Arc Data Structures...")
    print("=" * 80)
    
    # Create list of all arcs from the generated arc dictionaries
    all_arcs = []
    
    # Add pull-out arcs: (0, trip_idx)
    for arc in arcs['pullout_arcs']:
        all_arcs.append((arc['from_node'], arc['to_trip_idx']))
    
    # Add pull-in arcs: (trip_idx, depot_end_node)
    depot_end_node = 2 * n + 1
    for arc in arcs['pullin_arcs']:
        all_arcs.append((arc['from_trip_idx'], arc['to_node']))
    
    # Add deadhead arcs: (trip_i_idx, trip_j_idx)
    for arc in arcs['deadhead_arcs']:
        all_arcs.append((arc['from_trip_idx'], arc['to_trip_idx']))
    
    # Add overnight arcs
    for arc in arcs['overnight_arcs']:
        if arc['arc_type'] == 'overnight_to':
            # Trip -> overnight node
            all_arcs.append((arc['from_trip_idx'], arc['to_node']))
        elif arc['arc_type'] == 'overnight_from':
            # Overnight node -> trip
            all_arcs.append((arc['from_node'], arc['to_trip_idx']))
    
    print(f"  Total arcs: {len(all_arcs)}")
    print(f"  Pull-out arcs: {len(arcs['pullout_arcs'])}")
    print(f"  Pull-in arcs: {len(arcs['pullin_arcs'])}")
    print(f"  Deadhead arcs: {len(arcs['deadhead_arcs'])}")
    print(f"  Overnight arcs: {len(arcs['overnight_arcs'])}")
    
    # Create arc cost dictionary
    print("\nCreating arc cost dictionary...")
    arc_costs = {}
    
    # Pull-out arc costs
    for arc in arcs['pullout_arcs']:
        i, j = arc['from_node'], arc['to_trip_idx']
        cost = arc['distance'] * DEADHEAD_COST_PER_KM
        arc_costs[(i, j)] = cost
    
    # Pull-in arc costs
    for arc in arcs['pullin_arcs']:
        i, j = arc['from_trip_idx'], arc['to_node']
        cost = arc['distance'] * DEADHEAD_COST_PER_KM
        arc_costs[(i, j)] = cost
    
    # Deadhead arc costs
    for arc in arcs['deadhead_arcs']:
        i, j = arc['from_trip_idx'], arc['to_trip_idx']
        cost = arc['distance'] * DEADHEAD_COST_PER_KM
        arc_costs[(i, j)] = cost
    
    # Overnight arc costs (zero cost - these are reset arcs)
    for arc in arcs['overnight_arcs']:
        if arc['arc_type'] == 'overnight_to':
            i, j = arc['from_trip_idx'], arc['to_node']
            arc_costs[(i, j)] = 0.0  # Zero cost for overnight reset
        elif arc['arc_type'] == 'overnight_from':
            i, j = arc['from_node'], arc['to_trip_idx']
            arc_costs[(i, j)] = 0.0  # Zero cost for overnight reset
    
    # Trip arc costs (for trips themselves - these are implicit in the model)
    # We'll add operating costs when trips are served
    trip_operating_costs = {}
    for seq_idx, trip in enumerate(trips):
        trip_idx_orig = seq_idx + 1  # Convert to 1-based (1, 2, ..., n)
        # Both original and copy have same operating cost
        trip_operating_costs[trip_idx_orig] = trip['trip_distance'] * OPERATING_COST_PER_KM
        trip_operating_costs[trip_idx_orig + n] = trip['trip_distance'] * OPERATING_COST_PER_KM
    
    print(f"  Arc costs computed for {len(arc_costs)} arcs")
    
    # Build MIP Model
    print("\n" + "=" * 80)
    print("Building MIP Model...")
    print("=" * 80)
    
    model = Model("AlternateMIP_NightOut")
    model.hideOutput()  # Hide solver output (set to False to see progress)
    
    # Decision Variables
    print("\n1. Creating decision variables...")
    
    # x[i,j]: binary variable = 1 if arc (i,j) is used
    x = {}
    for i, j in all_arcs:
        x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY")
    print(f"   Created {len(x)} arc variables (x[i,j])")
    
    # z[i]: continuous variable for cumulative time of trip i (in minutes)
    z = {}
    for trip_idx in range(1, 2 * n + 1):
        z[trip_idx] = model.addVar(name=f"z_{trip_idx}", vtype="C", lb=0.0)
    
    # z[OVERNIGHT_NODE]: always zero (duty reset node)
    z[OVERNIGHT_NODE] = model.addVar(name=f"z_{OVERNIGHT_NODE}", vtype="C", lb=0.0)
    print(f"   Created {len(z)} time variables (z[i]): {2*n} trip nodes + 1 overnight node")
    
    # Objective Function: Minimize total cost
    print("\n2. Setting objective function...")
    # Cost = operating costs (for trips served) + deadhead costs (for arcs used)
    obj_terms = []
    
    # Operating costs: add cost when trip is served (inflow = 1)
    for trip_idx in range(1, n + 1):
        # Cost for original trip T_i
        arcs_into_original = quicksum(x[i, j] for i, j in all_arcs if j == trip_idx)
        obj_terms.append(arcs_into_original * trip_operating_costs[trip_idx])
        
        # Cost for copy trip T_{n+i}
        arcs_into_copy = quicksum(x[i, j] for i, j in all_arcs if j == trip_idx + n)
        obj_terms.append(arcs_into_copy * trip_operating_costs[trip_idx + n])
    
    # Deadhead costs: cost for arcs used
    for i, j in all_arcs:
        if (i, j) in arc_costs:
            obj_terms.append(x[i, j] * arc_costs[(i, j)])
    
    model.setObjective(quicksum(obj_terms), sense="minimize")
    print("   Objective: Minimize total cost (operating + deadhead)")
    
    # Constraints
    print("\n3. Adding constraints...")
    
    # Constraint (9): Each trip T_i or T_{n+i} must be served exactly once
    print("   Constraint (1): Trip coverage (each trip served exactly once)...")
    for trip_idx in range(1, n + 1):
        # Arcs entering original trip T_i
        arcs_into_original = quicksum(x[i, j] for i, j in all_arcs if j == trip_idx)
        # Arcs entering copy trip T_{n+i}
        arcs_into_copy = quicksum(x[i, j] for i, j in all_arcs if j == trip_idx + n)
        # Exactly one must be served
        model.addCons(arcs_into_original + arcs_into_copy == 1, 
                     name=f"trip_coverage_{trip_idx}")
    print(f"   Added {n} trip coverage constraints")
    
    # Constraint (10): Flow balance for all trip nodes
    print("   Constraint (2): Flow balance for trips...")
    for trip_idx in range(1, 2 * n + 1):
        inflow = quicksum(x[i, j] for i, j in all_arcs if j == trip_idx)
        outflow = quicksum(x[i, j] for i, j in all_arcs if i == trip_idx)
        model.addCons(inflow == outflow, name=f"flow_balance_{trip_idx}")
    print(f"   Added {2*n} flow balance constraints for trips")
    
    # Depot flow balance: Vehicles leaving = Vehicles returning
    depot_start_outflow = quicksum(x[i, j] for i, j in all_arcs if i == 0)
    depot_end_inflow = quicksum(x[i, j] for i, j in all_arcs if j == depot_end_node)
    model.addCons(depot_start_outflow == depot_end_inflow, name="depot_flow_balance")
    print("   Added 1 depot flow balance constraint")
    
    # Overnight node flow balance: Vehicles entering = Vehicles leaving
    overnight_inflow = quicksum(x[i, j] for i, j in all_arcs if j == OVERNIGHT_NODE)
    overnight_outflow = quicksum(x[i, j] for i, j in all_arcs if i == OVERNIGHT_NODE)
    model.addCons(overnight_inflow == overnight_outflow, name="overnight_flow_balance")
    print("   Added 1 overnight node flow balance constraint")
    
    # Overnight node z-reset: z[OVERNIGHT_NODE] = 0 (duty reset)
    model.addCons(z[OVERNIGHT_NODE] == 0, name="overnight_z_reset")
    print("   Added 1 overnight z-reset constraint")
    
    # Constraint (11): Initialize z_i based on trip duration and deadhead from depot
    print("   Constraint (3): z_i initialization...")
    M = MAX_ROTATION_HOURS * 60.0  # Big-M in minutes (matches vsp_night_out.py)
    
    for trip_idx in range(1, 2 * n + 1):
        orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
        trip = trips[orig_trip_idx - 1]
        
        # Fix crossover before calculating trip duration
        start_time = trip['start_time']
        end_time = fix_crossover(trip['start_time'], trip['end_time'])
        
        # Trip duration in minutes
        trip_duration = (end_time - start_time).total_seconds() / 60.0
        
        # Deadhead time from depot to trip start
        depot_to_start_dist = get_distance(DEPOT_NODE, trip['start_stop'])
        if depot_to_start_dist < float('inf'):
            d_ik = (depot_to_start_dist / AVG_SPEED_KMH_MIP) * 60.0  # minutes
        else:
            d_ik = 0.0
        
        # Sum of arcs leaving trip i (indicator that trip is served)
        arcs_from_i = quicksum(x[arc_i, arc_j] for arc_i, arc_j in all_arcs if arc_i == trip_idx)
        
        # z_i >= (trip_duration + d_ik) * x_{0i} - M * (1 - arcs_from_i)
        # If trip is served and reached from depot, z_i >= trip_duration + d_ik
        pullout_exists = any(i == 0 and j == trip_idx for i, j in all_arcs)
        if pullout_exists:
            for i, j in all_arcs:
                if i == 0 and j == trip_idx:
                    model.addCons(
                        z[trip_idx] >= (trip_duration + d_ik) * x[i, j] - M * (1 - arcs_from_i),
                        name=f"z_init_{trip_idx}"
                    )
                    break
        else:
            # No pullout arc - relaxed constraint
            model.addCons(
                z[trip_idx] >= -M * (1 - arcs_from_i),
                name=f"z_init_{trip_idx}_relaxed"
            )
        
        # If trip is reached from overnight node, z resets (duty restarts)
        overnight_arc_exists = any(i == OVERNIGHT_NODE and j == trip_idx for i, j in all_arcs)
        if overnight_arc_exists:
            for i, j in all_arcs:
                if i == OVERNIGHT_NODE and j == trip_idx:
                    # z_j >= trip_duration * x[OVERNIGHT_NODE, j] - M * (1 - arcs_from_j)
                    # When coming from overnight, duty resets, so z_j >= trip_duration
                    model.addCons(
                        z[trip_idx] >= trip_duration * x[i, j] - M * (1 - arcs_from_i),
                        name=f"z_init_{trip_idx}_from_overnight"
                    )
                    break
    
    print(f"   Added {2*n} z initialization constraints (including overnight resets)")
    
    # Constraint (12): Sequencing constraint (MTZ-like) - Simplified using arrival times
    # CRITICAL: Do NOT apply sequencing across overnight arcs (overnight resets duty)
    print("   Constraint (4): Sequencing constraints...")
    seq_count = 0
    M = MAX_ROTATION_HOURS * 60.0  # Big-M in minutes (same as vsp_night_out.py)
    
    for i, j in all_arcs:
        # Skip sequencing for overnight arcs (handled by reset constraints)
        if i == OVERNIGHT_NODE or j == OVERNIGHT_NODE:
            continue  # Overnight arcs handled separately
        
        if 1 <= i <= 2 * n and 1 <= j <= 2 * n:  # Both are trip nodes
            orig_i = i if i <= n else i - n
            orig_j = j if j <= n else j - n
            
            trip_i = trips[orig_i - 1]
            trip_j = trips[orig_j - 1]
            
            # Fix crossover before sequencing constraints
            a_i = fix_crossover(trip_i['start_time'], trip_i['arrival_time'])
            a_j = fix_crossover(trip_j['start_time'], trip_j['arrival_time'])
            
            # Calculate time difference in minutes
            time_diff = (a_j - a_i).total_seconds() / 60.0
            
            # z_j >= z_i + (a_j - a_i) - M * (1 - x_{ij})
            # This naturally handles waiting time - if trip j starts much later, the constraint is automatically satisfied
            model.addCons(
                z[j] >= z[i] + time_diff - M * (1 - x[i, j]),
                name=f"sequencing_{i}_{j}"
            )
            seq_count += 1
    print(f"   Added {seq_count} sequencing constraints (overnight arcs excluded)")
    
    # Constraint (14): Rotation length upper bound
    print("   Constraint (5): Rotation length bounds...")
    H = MAX_ROTATION_HOURS * 60.0  # H in minutes
    # Simplified: z_i <= H for all trips (matches vsp_night_out.py)
    # Note: z[OVERNIGHT_NODE] = 0 by constraint, so no bound needed
    for trip_idx in range(1, 2 * n + 1):
        model.addCons(z[trip_idx] <= H, name=f"rotation_bound_{trip_idx}")
    print(f"   Added {2*n} rotation bound constraints (overnight node excluded - always 0)")
    
    # Constraint (15): Nonnegativity (already enforced by lb=0.0 in variable definition)
    print("   Constraint (6): Nonnegativity (enforced by variable bounds)")
    
    # Model summary
    total_vars = len(x) + len(z)
    total_cons = model.getNConss()
    print(f"\nModel Summary:")
    print(f"  Variables: {total_vars} ({len(x)} binary, {len(z)} continuous)")
    print(f"  Constraints: {total_cons}")
    print(f"  Arcs: {len(all_arcs)}")
    
    # Solve
    print("\n" + "=" * 80)
    print("Solving MIP Model...")
    print("=" * 80)
    
    # Set solver parameters (optimized for faster solving)
    model.setParam('limits/time', TIME_LIMIT)
    model.setParam('limits/gap', 0.10)  # 10% optimality gap (more relaxed for faster solving)
    model.setParam('presolving/maxrounds', 3)  # Limit presolving rounds
    model.setParam('separating/maxrounds', 5)  # Limit separation rounds
    
    # Try to set emphasis on feasibility (if available)
    try:
        model.setParam('emphasis/feasibility', True)
    except:
        pass
    
    print(f"Time limit: {TIME_LIMIT} seconds")
    print(f"Optimality gap: 10%")
    print("Solving...")
    
    start_time = datetime.now()
    model.optimize()
    solve_time = (datetime.now() - start_time).total_seconds()
    
    status = model.getStatus()
    print(f"\nSolve completed!")
    print(f"  Status: {status}")
    print(f"  Solve time: {solve_time:.2f} seconds")
    
    # Get objective value if available
    objective = None
    if status in ['optimal', 'feasible', 'gaplimit']:
        try:
            objective = model.getObjVal()
            print(f"  Objective value: {objective:.2f}")
            
            # Get gap information if available
            try:
                gap = model.getGap()
                print(f"  Optimality gap: {gap*100:.2f}%")
            except:
                pass
        except:
            pass
    
    if status == 'gaplimit':
        print(f"\n✓ Solution found (within optimality gap tolerance)")
        print("   This is a feasible solution, though not proven optimal.")
    elif status == 'infeasible':
        print(f"\n❌ Model is INFEASIBLE")
        print("   Diagnosing potential causes...")
        
        # Check if all trips can be reached from depot
        trips_reachable_from_depot = set()
        for arc in arcs['pullout_arcs']:
            trips_reachable_from_depot.add(arc['to_trip_idx'])
        print(f"   Trips reachable from depot: {len(trips_reachable_from_depot)} / {2*n}")
        
        # Check if all trips can reach depot
        trips_can_reach_depot = set()
        for arc in arcs['pullin_arcs']:
            trips_can_reach_depot.add(arc['from_trip_idx'])
        print(f"   Trips that can reach depot: {len(trips_can_reach_depot)} / {2*n}")
        
        # Check if there are any isolated trips (no incoming or outgoing arcs)
        all_trip_indices = set(range(1, 2*n + 1))
        trips_with_incoming = set()
        trips_with_outgoing = set()
        
        for arc in arcs['pullout_arcs']:
            trips_with_incoming.add(arc['to_trip_idx'])
        for arc in arcs['deadhead_arcs']:
            trips_with_incoming.add(arc['to_trip_idx'])
            trips_with_outgoing.add(arc['from_trip_idx'])
        for arc in arcs['overnight_arcs']:
            if arc['arc_type'] == 'overnight_from':
                trips_with_incoming.add(arc['to_trip_idx'])
            elif arc['arc_type'] == 'overnight_to':
                trips_with_outgoing.add(arc['from_trip_idx'])
        
        isolated_trips = all_trip_indices - trips_with_incoming - trips_with_outgoing
        if isolated_trips:
            print(f"   ⚠️  Found {len(isolated_trips)} isolated trips (no incoming or outgoing arcs)")
            for trip_idx in list(isolated_trips)[:10]:
                orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                trip = trips[orig_trip_idx - 1]
                print(f"      Trip {trip_idx} ({trip['trip_id']}, Schedule {trip['schedule']})")
        
        # Check rotation duration constraints
        print(f"   Max rotation hours: {MAX_ROTATION_HOURS}")
        print(f"   Average speed used: {AVG_SPEED_KMH} km/h (arc generation), {AVG_SPEED_KMH_MIP} km/h (MIP model)")
        if AVG_SPEED_KMH != AVG_SPEED_KMH_MIP:
            print(f"   ⚠️  WARNING: Speed mismatch between arc generation and MIP model!")
        
        # Check if there are enough arcs to cover all trips
        total_arcs_to_trips = len(arcs['pullout_arcs']) + len(arcs['deadhead_arcs']) + len([a for a in arcs['overnight_arcs'] if a['arc_type'] == 'overnight_from'])
        print(f"   Total arcs entering trips: {total_arcs_to_trips}")
        print(f"   Required: at least {n} (one per original trip)")
        
        if total_arcs_to_trips < n:
            print(f"   ⚠️  WARNING: Not enough arcs to cover all trips!")
        
        print("\n   Possible causes of infeasibility:")
        print("   1. Rotation duration too restrictive (MAX_ROTATION_HOURS)")
        print("   2. Not enough feasible arcs between trips")
        print("   3. Speed mismatch between arc generation and MIP model")
        print("   4. Flow balance inconsistencies")
        print("   5. Sequencing constraints too tight")
        
    elif status not in ['optimal', 'feasible']:
        print(f"\n⚠️  Warning: Solution status is '{status}'")
        print("   The model may be infeasible or the time limit was reached.")
    
    # Extract Solution
    print("\n" + "=" * 80)
    print("Extracting Solution...")
    print("=" * 80)
    
    if status in ['optimal', 'feasible', 'gaplimit']:
        # Get arcs used in solution
        arcs_used = []
        for i, j in all_arcs:
            if model.getVal(x[i, j]) > 0.5:  # Binary variable > 0.5 means used
                arcs_used.append((i, j))
        
        print(f"  Arcs used in solution: {len(arcs_used)}")
        
        # Determine which trips are served (original or copy)
        trips_served = {}
        for trip_idx in range(1, n + 1):
            # Check if original trip is served
            arcs_into_original = sum(1 for i, j in arcs_used if j == trip_idx)
            # Check if copy trip is served
            arcs_into_copy = sum(1 for i, j in arcs_used if j == trip_idx + n)
            
            if arcs_into_original > 0:
                trips_served[trip_idx] = 'original'
            elif arcs_into_copy > 0:
                trips_served[trip_idx] = 'copy'
        
        # Identify unserved trips (originals only, copies are just duplicates)
        unserved_trips = []
        for trip_idx in range(1, n + 1):
            if trip_idx not in trips_served:
                trip = trips[trip_idx - 1]
                unserved_trips.append({
                    'Trip Index': trip_idx,
                    'Trip ID': trip['trip_id'],
                    'Schedule': trip['schedule'],
                    'Sequence': trip['sequence'],
                    'Start Time': trip['start_time'],
                    'End Time': trip['end_time'],
                    'Start Stop': trip['start_stop'],
                    'End Stop': trip['end_stop']
                })
        
        print(f"  Trips served: {len(trips_served)}")
        
        # Build vehicle routes
        print("\nBuilding vehicle routes...")
        routes = []
        route_id = 1
        
        # Create a copy of arcs_used that we can consume as we build routes
        # This ensures each arc is only used once across all routes
        arcs_remaining = arcs_used.copy()
        
        # Find all pull-out arcs (starting points)
        pullout_arcs_used = [(i, j) for i, j in arcs_remaining if i == 0]
        
        for start_node, first_trip in pullout_arcs_used:
            route = [first_trip]
            current = first_trip
            
            # Remove the pullout arc from remaining arcs
            if (start_node, first_trip) in arcs_remaining:
                arcs_remaining.remove((start_node, first_trip))
            
            # Follow the route
            while True:
                # Find next arc (and remove it from remaining arcs)
                next_arc = None
                arc_to_remove = None
                for i, j in arcs_remaining:
                    if i == current:
                        next_arc = j
                        arc_to_remove = (i, j)
                        break
                
                if next_arc is None or next_arc == depot_end_node:
                    break
                
                # Remove the arc we're about to use
                if arc_to_remove:
                    arcs_remaining.remove(arc_to_remove)
                
                # If we hit overnight node, skip it and find the next trip after overnight
                if next_arc == OVERNIGHT_NODE:
                    # Find trip after overnight (and remove that arc too)
                    overnight_arc_to_remove = None
                    for k, l in arcs_remaining:
                        if k == OVERNIGHT_NODE:
                            next_arc = l
                            overnight_arc_to_remove = (k, l)
                            break
                    if next_arc is None:
                        break
                    # Remove the overnight->trip arc
                    if overnight_arc_to_remove:
                        arcs_remaining.remove(overnight_arc_to_remove)
                    # Continue with the trip after overnight (duty reset)
                
                # Only add trip nodes to route (skip overnight node)
                if next_arc != OVERNIGHT_NODE:
                    route.append(next_arc)
                current = next_arc
            
            if len(route) > 0:
                routes.append({
                    'route_id': route_id,
                    'trips': route,
                    'num_trips': len(route)
                })
                route_id += 1
        
        print(f"  Number of vehicles/routes: {len(routes)}")
        
        # Validate: Check for duplicate trips across routes
        all_trip_indices_in_routes = []
        for route in routes:
            all_trip_indices_in_routes.extend(route['trips'])
        
        # Count occurrences of each trip index
        trip_counts = Counter(all_trip_indices_in_routes)
        duplicates = {trip_idx: count for trip_idx, count in trip_counts.items() if count > 1}
        
        if duplicates:
            print(f"  ⚠️  WARNING: Found {len(duplicates)} trip indices appearing in multiple routes!")
            for trip_idx, count in list(duplicates.items())[:10]:  # Show first 10
                orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                trip = trips[orig_trip_idx - 1]
                print(f"     Trip index {trip_idx} (original: {orig_trip_idx}, copy: {trip_idx > n}) "
                      f"appears {count} times - Trip ID: {trip['trip_id']}, Schedule: {trip['schedule']}")
        else:
            print(f"  ✓ Validation: No duplicate trips found across routes")
        
        # Create solution DataFrame
        solution_records = []
        for route in routes:
            for trip_idx in route['trips']:
                orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                trip = trips[orig_trip_idx - 1]
                is_copy = trip_idx > n
                
                # Fix crossover trips (after optimization, before plotting)
                start_time = trip['start_time']
                end_time = fix_crossover(trip['start_time'], trip['end_time'])
                
                solution_records.append({
                    'Route': f"Route-{route['route_id']}",
                    'Trip Index': trip_idx,
                    'Trip ID': trip['trip_id'],
                    'Is Copy': is_copy,
                    'Original Trip': orig_trip_idx,
                    'Schedule': trip['schedule'],
                    'Sequence': trip['sequence'],
                    'Start Time': start_time,
                    'End Time': end_time,
                    'Start Stop': trip['start_stop'],
                    'End Stop': trip['end_stop'],
                    'Distance (km)': trip['trip_distance'],
                    'z_value': model.getVal(z[trip_idx]) if trip_idx in z else None
                })
        
        solution_df = pd.DataFrame(solution_records)
        
        # Check for trips and deadheadings requiring more than average speed
        print("\n" + "=" * 80)
        print("SPEED FEASIBILITY CHECK")
        print("=" * 80)
        
        speed_violations = []
        
        # Check trip speeds
        for route in routes:
            for trip_idx in route['trips']:
                orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                trip = trips[orig_trip_idx - 1]
                
                # Fix crossover before calculating duration
                start_time = trip['start_time']
                end_time = fix_crossover(trip['start_time'], trip['end_time'])
                
                # Calculate trip duration in hours
                trip_duration_hours = (end_time - start_time).total_seconds() / 3600.0
                
                if trip_duration_hours > 0:
                    # Required speed for this trip
                    required_speed = trip['trip_distance'] / trip_duration_hours
                    
                    if required_speed > AVG_SPEED_KMH:
                        speed_violations.append({
                            'type': 'trip',
                            'route': route['route_id'],
                            'trip_id': trip['trip_id'],
                            'trip_index': trip_idx,
                            'schedule': trip['schedule'],
                            'sequence': trip['sequence'],
                            'distance_km': trip['trip_distance'],
                            'duration_hours': trip_duration_hours,
                            'required_speed_kmh': required_speed,
                            'avg_speed_kmh': AVG_SPEED_KMH,
                            'excess_kmh': required_speed - AVG_SPEED_KMH,
                            'start_time': start_time,
                            'end_time': end_time,
                            'start_stop': trip['start_stop'],
                            'end_stop': trip['end_stop']
                        })
        
        # Check deadhead speeds (between consecutive trips in routes)
        for route in routes:
            for idx in range(len(route['trips']) - 1):
                trip_i_idx = route['trips'][idx]
                trip_j_idx = route['trips'][idx + 1]
                orig_i = trip_i_idx if trip_i_idx <= n else trip_i_idx - n
                orig_j = trip_j_idx if trip_j_idx <= n else trip_j_idx - n
                trip_i = trips[orig_i - 1]
                trip_j = trips[orig_j - 1]
                
                # Fix crossover for both trips before calculating time differences
                end_time_i = fix_crossover(trip_i['start_time'], trip_i['end_time'])
                start_time_j = trip_j['start_time']
                
                # Deadhead distance
                deadhead_dist = get_distance(trip_i['end_stop'], trip_j['start_stop'])
                
                if deadhead_dist < float('inf') and deadhead_dist > 0:
                    # Available time for deadhead (time between trip end and next trip start)
                    available_time_hours = (start_time_j - end_time_i).total_seconds() / 3600.0
                    
                    if available_time_hours > 0:
                        # Required speed for this deadhead
                        required_speed = deadhead_dist / available_time_hours
                        
                        if required_speed > AVG_SPEED_KMH:
                            speed_violations.append({
                                'type': 'deadhead',
                                'route': route['route_id'],
                                'from_trip_id': trip_i['trip_id'],
                                'from_trip_index': trip_i_idx,
                                'to_trip_id': trip_j['trip_id'],
                                'to_trip_index': trip_j_idx,
                                'distance_km': deadhead_dist,
                                'available_time_hours': available_time_hours,
                                'required_speed_kmh': required_speed,
                                'avg_speed_kmh': AVG_SPEED_KMH,
                                'excess_kmh': required_speed - AVG_SPEED_KMH,
                                'from_stop': trip_i['end_stop'],
                                'to_stop': trip_j['start_stop'],
                                'from_time': end_time_i,
                                'to_time': start_time_j
                            })
        
        # Check pull-out speeds (depot to first trip)
        for route in routes:
            if len(route['trips']) > 0:
                first_trip_idx = route['trips'][0]
                orig_first = first_trip_idx if first_trip_idx <= n else first_trip_idx - n
                first_trip = trips[orig_first - 1]
                
                # Pull-out distance
                po_dist = get_distance(DEPOT_NODE, first_trip['start_stop'])
                
                if po_dist < float('inf') and po_dist > 0:
                    # Assume pull-out starts at depot at some time before trip start
                    # We don't have exact pull-out start time, so we'll check if distance is reasonable
                    # For now, skip pull-out speed check as we don't have start time
                    pass
        
        # Check pull-in speeds (last trip to depot)
        for route in routes:
            if len(route['trips']) > 0:
                last_trip_idx = route['trips'][-1]
                orig_last = last_trip_idx if last_trip_idx <= n else last_trip_idx - n
                last_trip = trips[orig_last - 1]
                
                # Pull-in distance
                pi_dist = get_distance(last_trip['end_stop'], DEPOT_NODE)
                
                if pi_dist < float('inf') and pi_dist > 0:
                    # Similar to pull-out, we don't have exact timing for pull-in
                    # Skip for now
                    pass
        
        # Print speed violations
        if speed_violations:
            print(f"\n WARNING: Found {len(speed_violations)} speed violations (exceeding {AVG_SPEED_KMH} km/h):")
            print(f"\nBreakdown:")
            trip_violations = [v for v in speed_violations if v['type'] == 'trip']
            deadhead_violations = [v for v in speed_violations if v['type'] == 'deadhead']
            print(f"  Trip violations: {len(trip_violations)}")
            print(f"  Deadhead violations: {len(deadhead_violations)}")
            
            print(f"\nTrip Speed Violations:")
            for i, violation in enumerate(trip_violations[:20], 1):  # Show first 20
                print(f"  {i}. Route {violation['route']}, Trip {violation['trip_id']} "
                      f"(Schedule {violation['schedule']}, Seq {violation['sequence']}):")
                print(f"     Distance: {violation['distance_km']:.2f} km, "
                      f"Duration: {violation['duration_hours']:.3f} hours")
                print(f"     Required Speed: {violation['required_speed_kmh']:.2f} km/h "
                      f"(exceeds avg by {violation['excess_kmh']:.2f} km/h)")
                print(f"     Time: {violation['start_time']} to {violation['end_time']}")
                print(f"     Route: {violation['start_stop']} -> {violation['end_stop']}")
            
            if len(trip_violations) > 20:
                print(f"     ... and {len(trip_violations) - 20} more trip violations")
            
            print(f"\nDeadhead Speed Violations:")
            for i, violation in enumerate(deadhead_violations[:20], 1):  # Show first 20
                print(f"  {i}. Route {violation['route']}, "
                      f"Trip {violation['from_trip_id']} -> Trip {violation['to_trip_id']}:")
                print(f"     Distance: {violation['distance_km']:.2f} km, "
                      f"Available Time: {violation['available_time_hours']:.3f} hours")
                print(f"     Required Speed: {violation['required_speed_kmh']:.2f} km/h "
                      f"(exceeds avg by {violation['excess_kmh']:.2f} km/h)")
                print(f"     Time: {violation['from_time']} to {violation['to_time']}")
                print(f"     Route: {violation['from_stop']} -> {violation['to_stop']}")
            
            if len(deadhead_violations) > 20:
                print(f"     ... and {len(deadhead_violations) - 20} more deadhead violations")
        else:
            print(f"\n✓ All trips and deadheadings are feasible with average speed of {AVG_SPEED_KMH} km/h")
        
        print("=" * 80)
        
        # Calculate detailed statistics
        print("\nCalculating solution statistics...")
        
        # Cost breakdown
        operating_cost_total = 0.0
        deadhead_cost_total = 0.0
        
        # Calculate operating costs
        for trip_idx in range(1, n + 1):
            arcs_into_original = sum(1 for i, j in arcs_used if j == trip_idx)
            arcs_into_copy = sum(1 for i, j in arcs_used if j == trip_idx + n)
            if arcs_into_original > 0:
                operating_cost_total += trip_operating_costs[trip_idx]
            elif arcs_into_copy > 0:
                operating_cost_total += trip_operating_costs[trip_idx + n]
        
        # Calculate deadhead costs
        for i, j in arcs_used:
            if (i, j) in arc_costs:
                deadhead_cost_total += arc_costs[(i, j)]
        
        # Distance statistics
        total_trip_distance = solution_df['Distance (km)'].sum() if len(solution_df) > 0 else 0.0
        
        # Calculate deadhead distances
        deadhead_distances = []
        for route in routes:
            for idx in range(len(route['trips']) - 1):
                trip_i_idx = route['trips'][idx]
                trip_j_idx = route['trips'][idx + 1]
                orig_i = trip_i_idx if trip_i_idx <= n else trip_i_idx - n
                orig_j = trip_j_idx if trip_j_idx <= n else trip_j_idx - n
                trip_i = trips[orig_i - 1]
                trip_j = trips[orig_j - 1]
                deadhead_dist = get_distance(trip_i['end_stop'], trip_j['start_stop'])
                if deadhead_dist < float('inf'):
                    deadhead_distances.append(deadhead_dist)
        
        # Pull-out and pull-in distances
        pullout_distances = []
        pullin_distances = []
        for route in routes:
            if len(route['trips']) > 0:
                first_trip_idx = route['trips'][0]
                last_trip_idx = route['trips'][-1]
                orig_first = first_trip_idx if first_trip_idx <= n else first_trip_idx - n
                orig_last = last_trip_idx if last_trip_idx <= n else last_trip_idx - n
                first_trip = trips[orig_first - 1]
                last_trip = trips[orig_last - 1]
                
                # Pull-out distance
                po_dist = get_distance(DEPOT_NODE, first_trip['start_stop'])
                if po_dist < float('inf'):
                    pullout_distances.append(po_dist)
                
                # Pull-in distance
                pi_dist = get_distance(last_trip['end_stop'], DEPOT_NODE)
                if pi_dist < float('inf'):
                    pullin_distances.append(pi_dist)
        
        total_deadhead_distance = sum(deadhead_distances) if deadhead_distances else 0.0
        total_pullout_distance = sum(pullout_distances) if pullout_distances else 0.0
        total_pullin_distance = sum(pullin_distances) if pullin_distances else 0.0
        total_deadhead_all = total_deadhead_distance + total_pullout_distance + total_pullin_distance
        
        # Vehicle utilization
        trips_per_vehicle = [route['num_trips'] for route in routes]
        avg_trips_per_vehicle = np.mean(trips_per_vehicle) if trips_per_vehicle else 0.0
        min_trips_per_vehicle = min(trips_per_vehicle) if trips_per_vehicle else 0
        max_trips_per_vehicle = max(trips_per_vehicle) if trips_per_vehicle else 0
        
        # Time statistics
        if len(solution_df) > 0:
            solution_df['Start Time'] = pd.to_datetime(solution_df['Start Time'])
            solution_df['End Time'] = pd.to_datetime(solution_df['End Time'])
            # Fix crossover before calculating duration
            solution_df['End Time'] = solution_df.apply(
                lambda row: fix_crossover(row['Start Time'], row['End Time']), axis=1
            )
            solution_df['Duration'] = (solution_df['End Time'] - solution_df['Start Time']).dt.total_seconds() / 60.0
            
            total_trip_time = solution_df['Duration'].sum()
            avg_trip_duration = solution_df['Duration'].mean()
            
            # Calculate route durations
            route_durations = []
            for route in routes:
                if len(route['trips']) > 0:
                    first_trip_idx = route['trips'][0]
                    last_trip_idx = route['trips'][-1]
                    orig_first = first_trip_idx if first_trip_idx <= n else first_trip_idx - n
                    orig_last = last_trip_idx if last_trip_idx <= n else last_trip_idx - n
                    first_trip = trips[orig_first - 1]
                    last_trip = trips[orig_last - 1]
                    
                    # Fix crossover before calculating route duration
                    route_start = first_trip['start_time']
                    route_end = fix_crossover(last_trip['start_time'], last_trip['end_time'])
                    route_duration = (route_end - route_start).total_seconds() / 3600.0  # hours
                    route_durations.append(route_duration)
            
            avg_route_duration = np.mean(route_durations) if route_durations else 0.0
            max_route_duration = max(route_durations) if route_durations else 0.0
            min_route_duration = min(route_durations) if route_durations else 0.0
        else:
            total_trip_time = 0.0
            avg_trip_duration = 0.0
            avg_route_duration = 0.0
            max_route_duration = 0.0
            min_route_duration = 0.0
        
        # Print comprehensive statistics
        print("\n" + "=" * 80)
        print("SOLUTION STATISTICS")
        print("=" * 80)
        
        print(f"\n1. SOLUTION STATUS:")
        print(f"   Status: {status}")
        if objective is not None:
            print(f"   Objective Value: {objective:,.2f}")
            try:
                gap = model.getGap()
                print(f"   Optimality Gap: {gap*100:.2f}%")
            except:
                pass
        print(f"   Solve Time: {solve_time:.2f} seconds")
        
        print(f"\n2. FLEET UTILIZATION:")
        print(f"   Number of Vehicles Used: {len(routes)}")
        print(f"   Total Trips Served: {len(solution_df)}")
        print(f"   Original Trips Used: {len([t for t in trips_served.values() if t == 'original'])}")
        print(f"   Copy Trips Used: {len([t for t in trips_served.values() if t == 'copy'])}")
        print(f"   Average Trips per Vehicle: {avg_trips_per_vehicle:.2f}")
        print(f"   Min Trips per Vehicle: {min_trips_per_vehicle}")
        print(f"   Max Trips per Vehicle: {max_trips_per_vehicle}")
        
        print(f"\n3. DISTANCE STATISTICS:")
        print(f"   Total Trip Distance: {total_trip_distance:.2f} km")
        print(f"   Total Deadhead Distance: {total_deadhead_distance:.2f} km")
        print(f"   Total Pull-out Distance: {total_pullout_distance:.2f} km")
        print(f"   Total Pull-in Distance: {total_pullin_distance:.2f} km")
        print(f"   Total Distance (All): {total_trip_distance + total_deadhead_all:.2f} km")

        print("=" * 80)
        print(f"Total After Distance vs. Before Distance: {total_trip_distance + total_deadhead_all} vs. {total_before_distance}")
        print(f"Total After Distance vs. Before Distance Percentage: {((total_trip_distance + total_deadhead_all) / total_before_distance) * 100:.2f}%")
        print("=" * 80)

        if deadhead_distances:
            print(f"   Average Deadhead Distance: {np.mean(deadhead_distances):.2f} km")
            print(f"   Max Deadhead Distance: {max(deadhead_distances):.2f} km")
        
        print(f"\n4. COST BREAKDOWN:")
        print(f"   Operating Cost: {operating_cost_total:,.2f}")
        print(f"   Deadhead Cost: {deadhead_cost_total:,.2f}")
        print(f"   Total Cost: {operating_cost_total + deadhead_cost_total:,.2f}")
        if objective is not None:
            print(f"   Objective Value: {objective:,.2f}")
        
        print(f"\n5. TIME STATISTICS:")
        if len(solution_df) > 0:
            print(f"   Total Trip Time: {total_trip_time:.2f} minutes ({total_trip_time/60:.2f} hours)")
            print(f"   Average Trip Duration: {avg_trip_duration:.2f} minutes")
            print(f"   Average Route Duration: {avg_route_duration:.2f} hours")
            print(f"   Min Route Duration: {min_route_duration:.2f} hours")
            print(f"   Max Route Duration: {max_route_duration:.2f} hours")
        
        print(f"\n6. UNSERVED TRIPS:")
        print(f"   Total unserved original trips: {len(unserved_trips)}")
        if unserved_trips:
            print(f"   Showing first {min(10, len(unserved_trips))} unserved trips:")
            for trip in unserved_trips[:10]:
                print(f"     - Trip {trip['Trip ID']} (Schedule {trip['Schedule']}, Seq {trip['Sequence']}), "
                      f"{trip['Start Stop']} -> {trip['End Stop']}, "
                      f"{trip['Start Time']} to {trip['End Time']}")
        
        #print(f"\n6. ROUTE DETAILS:")
        for route in routes:
            #print(f"\n   Route {route['route_id']}: {route['num_trips']} trips")
            if len(route['trips']) > 0:
                first_trip_idx = route['trips'][0]
                last_trip_idx = route['trips'][-1]
                orig_first = first_trip_idx if first_trip_idx <= n else first_trip_idx - n
                orig_last = last_trip_idx if last_trip_idx <= n else last_trip_idx - n
                first_trip = trips[orig_first - 1]
                last_trip = trips[orig_last - 1]
                
                # Fix crossover before calculating route duration
                route_start = first_trip['start_time']
                route_end = fix_crossover(last_trip['start_time'], last_trip['end_time'])
                route_duration = (route_end - route_start).total_seconds() / 3600.0
                
                route_trip_dist = sum(trips[trip_idx - 1 if trip_idx <= n else (trip_idx - n) - 1]['trip_distance'] 
                                     for trip_idx in route['trips'])
                
                #print(f"      Start: {route_start.strftime('%H:%M:%S')}, End: {route_end.strftime('%H:%M:%S')}")
                #print(f"      Duration: {route_duration:.2f} hours")
                #print(f"      Trip Distance: {route_trip_dist:.2f} km")
                
                # Show first 3 and last 3 trips
                if route['num_trips'] <= 6:
                    for trip_idx in route['trips']:
                        orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                        trip = trips[orig_trip_idx - 1]
                        is_copy = " (COPY)" if trip_idx > n else ""
                        #print(f"        - {trip['trip_id']}{is_copy}")
                else:
                    for trip_idx in route['trips'][:3]:
                        orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                        trip = trips[orig_trip_idx - 1]
                        is_copy = " (COPY)" if trip_idx > n else ""
                        #print(f"        - {trip['trip_id']}{is_copy}")
                    #print(f"        ... ({route['num_trips'] - 6} more trips) ...")
                    for trip_idx in route['trips'][-3:]:
                        orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
                        trip = trips[orig_trip_idx - 1]
                        is_copy = " (COPY)" if trip_idx > n else ""
                        #print(f"        - {trip['trip_id']}{is_copy}")
        
        print("\n" + "=" * 80)
        print("SOLUTION SUMMARY")
        print("=" * 80)
        print(f"Status: {status}")
        if objective is not None:
            print(f"Objective Value: {objective:,.2f}")
        print(f"Number of Vehicles: {len(routes)}")
        print(f"Total Trips Served: {len(solution_df)}")
        print(f"Total Cost: {operating_cost_total + deadhead_cost_total:,.2f}")
        print(f"Total Distance: {total_trip_distance + total_deadhead_all:.2f} km")
        print(f"Unserved Trips: {len(unserved_trips)}")
        
        #print("\nSolution DataFrame (first 20 rows):")
        #display(solution_df.head(20))
        
        # Plot and save AFTER Gantt chart (solution)
        #print("\n" + "=" * 80)
        #print("Generating AFTER Gantt Chart...")
        #print("=" * 80)
        after_gantt_file = output_dir / f"gantt_after_{depot_name}_{timestamp}.html"
        plot_solution_gantt_chart(
            solution_df,
            title=f'After Optimization: Vehicle Assignments (Depot {depot_number})',
            output_file=str(after_gantt_file),
            show_plot=False
        )
        #print(f"✓ After Gantt chart saved to: {after_gantt_file}")
        
        print("\n" + "=" * 80)
        print("ALTERNATE MIP FORMULATION COMPLETE!")
        print("=" * 80)
        print(f"\nGantt Charts:")
        print(f"  Before: {before_gantt_file}")
        print(f"  After: {after_gantt_file}")
        #print("\nAvailable variables:")
        #print("  - model: MIP model object")
        #print("  - solution_df: DataFrame with vehicle assignments")
        #print("  - routes: List of vehicle routes")
        #print("  - arcs_used: List of arcs used in solution")
    else:
        print("\n No solution available. Model status: " + status)
        print("   Check model feasibility or increase time limit.")


if __name__ == "__main__":
    main()
