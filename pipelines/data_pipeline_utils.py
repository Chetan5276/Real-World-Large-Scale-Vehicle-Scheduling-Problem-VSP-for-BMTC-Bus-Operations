"""
Utility functions for data preprocessing and integration.

Common functions for:
- Data validation
- Data cleaning
- Data quality checks
- Statistics and reporting
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Optional
import logging
import json
from datetime import datetime, timedelta
from datetime import time as dtime

logger = logging.getLogger(__name__)


def validate_data_quality(df: pd.DataFrame, 
                         required_columns: List[str] = None,
                         check_duplicates: bool = True,
                         check_missing: bool = True) -> Tuple[bool, List[str]]:
    """
    Validate data quality.
    
    Args:
        df: DataFrame to validate
        required_columns: List of required columns
        check_duplicates: Whether to check for duplicates
        check_missing: Whether to check for missing values
    
    Returns:
        Tuple of (is_valid, list_of_issues)
    """
    issues = []
    
    # Check required columns
    if required_columns:
        missing_cols = [c for c in required_columns if c not in df.columns]
        if missing_cols:
            issues.append(f"Missing required columns: {missing_cols}")
    
    # Check duplicates
    if check_duplicates:
        duplicates = df.duplicated().sum()
        if duplicates > 0:
            issues.append(f"{duplicates} duplicate rows found")
    
    # Check missing values
    if check_missing:
        missing_counts = df.isnull().sum()
        high_missing = missing_counts[missing_counts > len(df) * 0.5]
        if len(high_missing) > 0:
            issues.append(f"Columns with >50% missing values: {high_missing.index.tolist()}")
    
    is_valid = len(issues) == 0
    return is_valid, issues


def standardize_column_names(df: pd.DataFrame, 
                            column_mapping: Dict[str, str] = None) -> pd.DataFrame:
    """
    Standardize column names.
    
    Args:
        df: DataFrame to standardize
        column_mapping: Optional dictionary mapping old names to new names
    
    Returns:
        DataFrame with standardized column names
    """
    df = df.copy()
    
    if column_mapping:
        df = df.rename(columns=column_mapping)
    
    # Standardize common column names
    standard_mappings = {
        'Schedule No': 'Schedule Number',
        'schedule_no': 'Schedule Number',
        'schedule_number': 'Schedule Number',
        'Trip Seq': 'Trip Sequence',
        'trip_seq': 'Trip Sequence',
        'trip_sequence': 'Trip Sequence',
        'Route No': 'Route Number',
        'route_no': 'Route Number',
        'route_number': 'Route Number',
        'Start Stop': 'Start Bus Stop ID',
        'start_stop': 'Start Bus Stop ID',
        'End Stop': 'End Bus Stop ID',
        'end_stop': 'End Bus Stop ID',
    }
    
    df = df.rename(columns=standard_mappings)
    
    return df


def clean_text_columns(df: pd.DataFrame, 
                      columns: List[str] = None) -> pd.DataFrame:
    """
    Clean text columns by removing extra whitespace and converting to uppercase.
    
    Args:
        df: DataFrame to clean
        columns: List of columns to clean (default: common text columns)
    
    Returns:
        Cleaned DataFrame
    """
    df = df.copy()
    
    if columns is None:
        columns = ['Route Number', 'Direction', 'Depot', 'Schedule Type']
        columns = [c for c in columns if c in df.columns]
    
    for col in columns:
        if col in df.columns:
            df[col] = (
                df[col]
                .astype(str)
                .str.strip()
                .str.upper()
                .str.replace('\xa0', ' ', regex=False)
                .replace('NAN', np.nan)
                .replace('NONE', np.nan)
            )
    
    return df


def remove_depot_trips(df: pd.DataFrame,
                      depot_keywords: List[str],
                      kept_trips_file: Optional[str] = None) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Remove trips that start or end at the depot.
    
    Args:
        df: Trip DataFrame
        depot_keywords: List of depot keywords to identify depot trips
        kept_trips_file: Optional path to save kept trips
    
    Returns:
        Tuple of (kept_df, removed_df)
    """
    if not depot_keywords:
        return df.copy(), pd.DataFrame()
    
    import re
    pattern = "|".join(re.escape(k) for k in depot_keywords)
    target_cols = ["Route Number", "Start Bus Stop ID", "End Bus Stop ID"]
    target_cols = [c for c in target_cols if c in df.columns]
    
    df = df.copy()
    masks = []
    for col in target_cols:
        masks.append(df[col].astype(str).str.contains(pattern, case=False, na=False))
    
    if masks:
        depot_mask = masks[0]
        for m in masks[1:]:
            depot_mask = depot_mask | m
        
        removed_df = df[depot_mask]
        kept_df = df[~depot_mask]
        
        if kept_trips_file:
            kept_df.to_csv(kept_trips_file, index=False)
            logger.info(f"Saved kept trips to {kept_trips_file}")
        
        return kept_df, removed_df
    
    return df, pd.DataFrame()


def extract_electric_and_non_electric_depots(active_form4: pd.DataFrame,
                                             schedule_no_column: str = 'Schedule No',
                                             depot_column: str = 'Depot') -> Dict[str, List[str]]:
    """
    Extract electric and non-electric depots from Active Form IV data.
    
    Electric depots are identified as depots that have at least one schedule
    starting with 'EV-' prefix. Non-electric depots are all other depots.
    
    Args:
        active_form4: Active Form IV DataFrame containing schedule and depot information.
            Required columns: 'Schedule No' (or specified schedule_no_column), 
            'Depot' (or specified depot_column).
        schedule_no_column: Name of the column containing schedule numbers.
            Default: 'Schedule No'.
        depot_column: Name of the column containing depot names.
            Default: 'Depot'.
    
    Returns:
        Dictionary with keys:
            - 'electric_depots': List of depot names that have electric schedules (EV- prefix)
            - 'non_electric_depots': List of depot names that do not have electric schedules
            Both lists are sorted alphabetically.
    
    Example:
        >>> from pipelines.data_pipeline_utils import extract_electric_and_non_electric_depots
        >>> from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
        >>> 
        >>> preprocessor = ScheduleDataPreprocessor(...)
        >>> preprocessor.load_active_form4()
        >>> 
        >>> depot_info = extract_electric_and_non_electric_depots(preprocessor.active_form4)
        >>> print(f"Electric depots: {depot_info['electric_depots']}")
        >>> print(f"Non-electric depots: {depot_info['non_electric_depots']}")
        >>> 
        >>> # Use electric depots for filtering
        >>> electric_data = preprocessor.filter_by_depot_and_schedule_type(
        ...     depot_list=depot_info['electric_depots'],
        ...     schedule_types=["Day Out"]
        ... )
    """
    if active_form4 is None or active_form4.empty:
        logger.warning("Active Form IV DataFrame is empty or None")
        return {'electric_depots': [], 'non_electric_depots': []}
    
    # Check required columns
    if schedule_no_column not in active_form4.columns:
        logger.error(f"Column '{schedule_no_column}' not found in Active Form IV DataFrame")
        return {'electric_depots': [], 'non_electric_depots': []}
    
    if depot_column not in active_form4.columns:
        logger.error(f"Column '{depot_column}' not found in Active Form IV DataFrame")
        return {'electric_depots': [], 'non_electric_depots': []}
    
    # Extract electric depots (depots with schedules starting with 'EV-')
    electric_schedules = active_form4[
        active_form4[schedule_no_column].astype(str).str.startswith('EV-', na=False)
    ]
    
    electric_depots = electric_schedules[depot_column].dropna().unique().tolist()
    electric_depots = sorted([str(d) for d in electric_depots if pd.notna(d)])
    
    # Extract all unique depots
    all_depots = active_form4[depot_column].dropna().unique().tolist()
    all_depots = sorted([str(d) for d in all_depots if pd.notna(d)])
    
    # Non-electric depots are all depots that are not electric depots
    non_electric_depots = sorted(list(set(all_depots) - set(electric_depots)))
    
    logger.info(f"Found {len(electric_depots)} electric depots: {electric_depots}")
    logger.info(f"Found {len(non_electric_depots)} non-electric depots: {non_electric_depots}")
    
    return {
        'electric_depots': electric_depots,
        'non_electric_depots': non_electric_depots
    }


def print_data_statistics(df: pd.DataFrame, 
                         group_by: str = None) -> None:
    """
    Print data statistics.
    
    Args:
        df: DataFrame to analyze
        group_by: Optional column to group by
    """
    print("\n" + "="*50)
    print("DATA STATISTICS")
    print("="*50)
    print(f"Total records: {len(df)}")
    print(f"Total columns: {len(df.columns)}")
    
    if group_by and group_by in df.columns:
        print(f"\nGrouped by '{group_by}':")
        group_counts = df[group_by].value_counts()
        print(group_counts)
    
    print("\nColumn information:")
    print(df.info())
    
    print("\nMissing values:")
    missing = df.isnull().sum()
    print(missing[missing > 0])
    
    print("="*50 + "\n")


def get_schedule_trip_stats(df: pd.DataFrame) -> Dict:
    """
    Get statistics for schedules and trips.
    
    Args:
        df: Trip DataFrame
    
    Returns:
        Dictionary with statistics
    """
    stats = {
        "total_schedules": df['Schedule Number'].nunique() if 'Schedule Number' in df.columns else 0,
        "total_trips": len(df),
        "avg_trips_per_schedule": 0,
    }
    
    if stats["total_schedules"] > 0:
        stats["avg_trips_per_schedule"] = stats["total_trips"] / stats["total_schedules"]
    
    if 'Route Number' in df.columns:
        stats["total_routes"] = df['Route Number'].nunique()
        stats["route_distribution"] = df['Route Number'].value_counts().head(10).to_dict()
    
    if 'Depot Identifier' in df.columns:
        stats["total_depots"] = df['Depot Identifier'].nunique()
        stats["depot_distribution"] = df['Depot Identifier'].value_counts().to_dict()
    
    return stats


def handle_missing_stops(df: pd.DataFrame,
                        route_master: pd.DataFrame = None) -> pd.DataFrame:
    """
    Handle missing stop information.
    
    Args:
        df: Trip DataFrame
        route_master: Optional Route Master DataFrame for reference
    
    Returns:
        DataFrame with missing stops handled
    """
    df = df.copy()
    
    # Identify trips with missing stops
    missing_start = df['Start Bus Stop ID'].isna()
    missing_end = df['End Bus Stop ID'].isna()
    
    if route_master is not None:
        # Try to fill from route master
        # This is a simplified version - can be enhanced based on specific requirements
        logger.info(f"Attempting to fill {missing_start.sum()} missing start stops and {missing_end.sum()} missing end stops")
    
    # For now, mark as needing attention
    if missing_start.any() or missing_end.any():
        logger.warning(f"Found {missing_start.sum()} trips with missing start stops and {missing_end.sum()} trips with missing end stops")
    
    return df


def convert_time_columns(df: pd.DataFrame,
                        time_columns: List[str] = None) -> pd.DataFrame:
    """
    Convert time columns to datetime format.
    
    Args:
        df: DataFrame with time columns
        time_columns: List of time column names (default: ['Start Time', 'End Time'])
    
    Returns:
        DataFrame with converted time columns
    """
    df = df.copy()
    
    if time_columns is None:
        time_columns = ['Start Time', 'End Time']
    
    for col in time_columns:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors='coerce')
    
    return df


def ensure_unique_trip_ids(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ensure unique trip IDs exist in the DataFrame.
    
    Args:
        df: Trip DataFrame
    
    Returns:
        DataFrame with Trip ID column added/updated
    """
    df = df.copy()
    
    required_cols = ['Schedule Number', 'Trip Sequence']
    if not all(c in df.columns for c in required_cols):
        logger.warning("Cannot create trip IDs: missing required columns")
        return df
    
    df['Trip ID'] = (
        df['Schedule Number'].astype(str) + '_' +
        df['Trip Sequence'].astype(str) +
        ('_' + df['Route Number'].astype(str) if 'Route Number' in df.columns else '') +
        ('_' + df['Direction'].astype(str) if 'Direction' in df.columns else '')
    )
    
    return df

def generate_time_blocks_from_csv(actual_trips_path, route_id):
    """
    Read per-hour statistics from `csv_path` and return per-hour time blocks.

    The CSV is expected to contain at least these columns:
      - "route_id": identifier for a route
      - "hourly_stats": JSON string mapping hour (0..23) to metrics,
                        where each metrics dict contains "duration_sec"

    Args:
        csv_path: Path to CSV file.
        route_id: Route identifier to extract hourly stats for.

    Returns:
        List of tuples (start_time_str, end_time_str, duration_min) ordered by hour,
        where start_time_str and end_time_str are "HH:MM:SS".
    """
    df = pd.read_csv(actual_trips_path)

    # select matching row
    row = df.loc[df["route_id"] == route_id]
    if row.empty:
        raise ValueError(f"Route '{route_id}' not found in CSV")

    stats = json.loads(row.iloc[0]["hourly_stats"])
    time_blocks = []

    # iterate hours in sorted order and convert seconds -> whole minutes
    for hour in sorted(map(int, stats.keys())):
        values = stats[str(hour)]
        start = f"{hour:02d}:00:00"
        end = f"{hour:02d}:59:59"
        duration_min = int(values["duration_sec"] / 60)  # whole minutes only
        time_blocks.append((start, end, duration_min))

    return time_blocks

def define_time_blocks(time_blocks):
    """
    Convert raw tuples (start_str, end_str, dur) to enriched tuples containing
    time objects and a human-readable label.

    Args:
        time_blocks: List of tuples
        Each tuple: (start_str, end_str, duration_min)

    Returns:
    list of tuples
        Each tuple: (start_time_obj, end_time_obj, duration_min, label)
    """
    return [
        (
            datetime.strptime(s, "%H:%M:%S").time(),
            datetime.strptime(e, "%H:%M:%S").time(),
            dur,
            f"{s}–{e}"
        )
        for s, e, dur in time_blocks
    ]

def assign_durations_and_labels(departures, blocks):
    """
    For each departure time (time object) find the corresponding block and
    return a list of (duration_min, label) pairs.

    Args:
        departures: Sequence of datetime.time
        blocks: Output from define_time_blocks (list of tuples)

    Returns:
    list of tuples
        Each tuple: (duration_min, label)

    Raises
    ValueError
        If a departure time does not fall into any provided block.
    """
    results = []
    for dep in departures:
        matched = False
        for start, end, dur, lbl in blocks:
            if start <= dep <= end:
                results.append((dur, lbl))
                matched = True
                break
        if not matched:
            raise ValueError(f"Departure time {dep} does not fall into any defined time block.")
    return results

def generate_combined_trips(
    time_blocks_raw, start_bus_stop_id, end_bus_stop_id, start_time_str, end_time_str,
    interval_minutes, up_distance, down_distance,
    base_date, TIME_PERIODS, interval_adjustments=None
):
    """
    Generate paired UP and DOWN trips between user start & end times.

    Behavior and parameters closely mirror the user's original script.
    The function:
      - converts raw hourly time blocks to searchable blocks
      - iterates pre-defined TIME_PERIODS (global) and computes departures
        overlapping the user's window
      - applies per-period percentage adjustments to the base interval
      - constructs DataFrame rows for UP and DOWN trips (one row per direction
        per departure)

    Args:
        time_blocks_raw: list of tuples
        start_bus_stop_id: Start bus stop ID
        end_bus_stop_id: End bus stop ID
        start_time_str: Time window as "HH:MM:SS"
        end_time_str: Time window as "HH:MM:SS"
        interval_minutes: Base frequency in minutes
        up_distance: Distances (km) used as Distance_km in resulting DataFrame rows.
        down_distance: Distances (km) used as Distance_km in resulting DataFrame rows.
        base_date: Date used to construct datetime values for Start/End times.
        interval_adjustments: Mapping period_name -> percent change (e.g., 20 means +20% interval)
        If None, a zero-adjustment mapping is used.

    Returns:
        DataFrame with columns like Trip ID, Direction, Start Time, End Time, ...
        Empty DataFrame is returned when no trips are generated.
    """
    # Prepare time blocks for duration lookup
    blocks = define_time_blocks(time_blocks_raw)

    # Convert user window to time objects and minutes-from-midnight
    user_start = datetime.strptime(start_time_str, "%H:%M:%S").time()
    user_end = datetime.strptime(end_time_str, "%H:%M:%S").time()

    def tmin(t):
        """Return minutes since midnight for a time object (can be fractional)."""
        return t.hour * 60 + t.minute + t.second / 60.0

    user_start_m = tmin(user_start)
    user_end_m = tmin(user_end)

    # Default interval adjustments mapping if not supplied
    if interval_adjustments is None:
        interval_adjustments = {k: 0 for k in TIME_PERIODS}

    up_counter = 1
    down_counter = 1
    all_dfs = []
    last_departure = None  # used to avoid duplicates between adjacent periods

    # Iterate through defined TIME_PERIODS (module-level constant expected)
    for period, (p_start, p_end) in TIME_PERIODS.items():
        ps = tmin(datetime.strptime(p_start, "%H:%M:%S").time())
        pe = tmin(datetime.strptime(p_end, "%H:%M:%S").time())

        # determine overlap with user window (in minutes)
        overlap_start = max(ps, user_start_m)
        overlap_end = min(pe, user_end_m)
        if overlap_start > overlap_end:
            # no overlap for this period
            continue

        # helper to convert minutes-from-midnight to datetime on base_date
        def min_to_dt(m):
            total_sec = int(m * 60)
            hh = (total_sec // 3600) % 24
            mm = (total_sec % 3600) // 60
            ss = total_sec % 60
            return datetime.combine(base_date, dtime(hh, mm, ss))

        dt_start = min_to_dt(overlap_start)
        dt_end = min_to_dt(overlap_end)

        # apply percentage adjustment (e.g., 20 -> +20% interval)
        pct = interval_adjustments.get(period, 0)
        adj_interval = max(1, int(round(interval_minutes * (1 + pct / 100))))

        # ensure departures do not overlap backwards with previous period's last departure
        if last_departure and dt_start <= last_departure:
            dt_start = last_departure + timedelta(minutes=adj_interval)

        # generate departure datetimes for this period
        deps = []
        tcur = dt_start
        while tcur <= dt_end:
            deps.append(tcur)
            tcur += timedelta(minutes=adj_interval)

        if not deps:
            continue

        # keep track for next period
        last_departure = deps[-1]

        # find durations/labels for each departure (based on time of day blocks)
        durations_labels = assign_durations_and_labels([d.time() for d in deps], blocks)

        # assemble rows (UP and DOWN) for each departure
        rows = []
        for dep_dt, (dur, label) in zip(deps, durations_labels):
            end_dt = dep_dt + timedelta(minutes=dur)

            # UP trip row
            rows.append({
                "Trip ID": f"T{up_counter}U",
                "Direction": "UP",
                "Schedule Type": "General Shift",
                "Start Bus Stop ID": start_bus_stop_id,
                "End Bus Stop ID": end_bus_stop_id,
                "Start Time": dep_dt,
                "End Time": end_dt,
                "Duration_min": dur,
                "Distance_km": up_distance,
                "Trip Type": "Regular",
                "Time Block": label,
                "Period": period,
                "Frequency": adj_interval
            })
            up_counter += 1

            # DOWN trip row
            rows.append({
                "Trip ID": f"T{down_counter}D",
                "Direction": "DOWN",
                "Schedule Type": "General Shift",
                "Start Bus Stop ID": end_bus_stop_id,
                "End Bus Stop ID": start_bus_stop_id,
                "Start Time": dep_dt,
                "End Time": end_dt,
                "Duration_min": dur,
                "Distance_km": down_distance,
                "Trip Type": "Regular",
                "Time Block": label,
                "Period": period,
                "Frequency": adj_interval
            })
            down_counter += 1

        all_dfs.append(pd.DataFrame(rows))

    if not all_dfs:
        return pd.DataFrame()

    # combine generated per-period DataFrames and sort so UP -> DOWN ordering is consistent
    df = pd.concat(all_dfs, ignore_index=True)
    df["Direction_order"] = df["Direction"].map({"UP": 0, "DOWN": 1})
    df.sort_values(["Direction_order", "Start Time"], inplace=True)
    df.drop(columns=["Direction_order"], inplace=True)
    df.reset_index(drop=True, inplace=True)

    return df

def apply_mandatory_trips(combined_df, mandatory_list, up_distance, down_distance, base_date):
    """
    Insert mandatory trips into the combined trips DataFrame.

    Args:
    combined_df : pandas.DataFrame
        Existing trips DataFrame. This function appends mandatory trips and
        returns a new DataFrame; it does not remove existing 'Regular' trips.
    mandatory_list : list of tuples
        Items: (direction, start_time_str, duration_min, depot)
        e.g. ("UP", "09:15:00", 40, "Depot-08")
        up_distance: Distances in km to assign to mandatory UP/DOWN trips.
        down_distance: Distances in km to assign to mandatory UP/DOWN trips.
        base_date: Date to combine with the start_time_str to form a datetime.
        Date to combine with the start_time_str to form a datetime.

    Returns:
    pandas.DataFrame
        New combined DataFrame containing both original and mandatory trips,
        sorted by Direction then Start Time.
    """
    new_rows = []

    # Use separate counters for mandatory UP and DOWN IDs to avoid collisions
    up_m = 1
    down_m = 1

    for direction, start_t, dur, depot in mandatory_list:
        start_dt = datetime.combine(base_date, datetime.strptime(start_t, "%H:%M:%S").time())
        end_dt = start_dt + timedelta(minutes=dur)

        # assign ID based on direction-specific counter
        if direction == "UP":
            trip_id = f"T{up_m}MU"
            up_m += 1
        else:
            trip_id = f"T{down_m}MD"
            down_m += 1

        new_rows.append({
            "Trip ID": trip_id,
            "Direction": direction,
            "Schedule Type": "General Shift",
            "Start Bus Stop ID": "MRSBS" if direction == "UP" else "HBL",
            "End Bus Stop ID": "HBL" if direction == "UP" else "MRSBS",
            "Start Time": start_dt,
            "End Time": end_dt,
            "Duration_min": dur,
            "Distance_km": up_distance if direction == "UP" else down_distance,
            "Trip Type": "Mandatory",
            "Time Block": "Manual",
            "Period": "Manual",
            "Frequency": 0,
            "Depot": depot
        })

    # append mandatory trips and sort
    combined_df = pd.concat([combined_df, pd.DataFrame(new_rows)], ignore_index=True)
    combined_df["Direction_order"] = combined_df["Direction"].apply(lambda x: 0 if x == "UP" else 1)
    combined_df.sort_values(by=["Direction_order", "Start Time"], inplace=True)
    combined_df.drop(columns=["Direction_order"], inplace=True)
    combined_df.reset_index(drop=True, inplace=True)

    return combined_df


# -----------------------------------------------------------------------------
# Version 3 VSP Utilities: Custom timetable with Variable frequency VSP
# -----------------------------------------------------------------------------

def parse_datetime(dt):
    """
    Convert a pandas.Timestamp or datetime-like input into a datetime.datetime.

    If input already is a datetime, it is returned unchanged. If input exposes
    `to_pydatetime`, that method is used. Otherwise the function attempts to
    parse strings of the form "%Y-%m-%d %H:%M:%S".

    Args:
        dt: Datetime-like object to parse

    Returns:
        datetime.datetime object
    """
    if isinstance(dt, datetime):
        return dt
    if hasattr(dt, "to_pydatetime"):
        return dt.to_pydatetime()
    return datetime.strptime(str(dt).strip(), "%Y-%m-%d %H:%M:%S")


def minutes_between(t1, t2):
    """
    Return minutes difference between two datetimes (t2 - t1) as a float.

    Args:
        t1: Start datetime
        t2: End datetime

    Returns:
        Minutes difference as float
    """
    return (t2 - t1).total_seconds() / 60.0


def trips_from_dataframe(df):
    """
    Convert the trip DataFrame to a list of trip dicts used by the VSP Version 3 solver.

    Each produced dict contains:
      - TripID (str)
      - start_stop (str)
      - end_stop (str)
      - start_time (datetime)
      - end_time (datetime)
      - trip_dist (float)

    Args:
        df: DataFrame with trip data containing columns:
            "Trip ID", "Start Bus Stop ID", "End Bus Stop ID",
            "Start Time", "End Time", "Distance_km"

    Returns:
        List of trip dictionaries
    """
    trips = []
    for _, r in df.iterrows():
        trips.append({
            "TripID": str(r["Trip ID"]).strip(),
            "start_stop": str(r["Start Bus Stop ID"]),
            "end_stop": str(r["End Bus Stop ID"]),
            "start_time": parse_datetime(r["Start Time"]),
            "end_time": parse_datetime(r["End Time"]),
            "trip_dist": float(r["Distance_km"])
        })
    return trips


def generate_arcs_v3(trips, depot_name, all_distances,
                     operating_cost_multiplier, fixed_cost_multiplier,
                     avg_speed, max_dist_zero_time):
    """
    Generate arc tuples used by the VSP Version 3 vehicle scheduling solver.

    Each returned arc is a tuple:
      (start_node, end_node, cost, arc_type, trip_id_or_label, distance)

    arc_type can be:
      - "trip": representing performing a trip between its A->B nodes
      - "pull-out": depot pull-out arc
      - "pull-in": depot pull-in arc
      - "deadhead": connecting one trip's B node to another trip's A node
      - "circulation": depot circulation arc (fixed)

    Args:
        trips: List of trip dictionaries from trips_from_dataframe()
        depot_name: Depot name (e.g., "Depot-08")
        all_distances: Nested dictionary mapping stop IDs to distances
        operating_cost_multiplier: Cost per km for operating trips
        fixed_cost_multiplier: Fixed cost per vehicle
        avg_speed: Average speed for deadhead calculations (km/h)
        max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead

    Returns:
        List of arc tuples: (start_node, end_node, cost, arc_type, trip_id_or_label, distance)
        where distance is in km (0 for circulation arcs)
    """
    arcs = []
    depot_A, depot_B = "DA", "DB"
    depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
    depot_node = f"D{depot_number}"

    # trip arcs and depot pull-in/out arcs
    for t in trips:
        tid = t["TripID"]
        node_A, node_B = f"T[{tid}]A", f"T[{tid}]B"

        # Trip arc: cost proportional to operating cost multiplier & trip distance
        trip_dist = t["trip_dist"]
        trip_cost = trip_dist * operating_cost_multiplier
        arcs.append((node_A, node_B, trip_cost, "trip", tid, trip_dist))

        # Pull-out: depot -> first trip start
        po_dist = all_distances.get(depot_node, {}).get(t["start_stop"], 0.0)
        arcs.append((depot_A, node_A, po_dist * operating_cost_multiplier, "pull-out", "pullouts", po_dist))

        # Pull-in: trip end -> depot
        pi_dist = all_distances.get(t["end_stop"], {}).get(depot_node, 0.0)
        arcs.append((node_B, depot_B, pi_dist * operating_cost_multiplier, "pull-in", "pullins", pi_dist))

    # deadhead arcs between trips when timing allows
    for t1 in trips:
        for t2 in trips:
            if t1["TripID"] == t2["TripID"]:
                continue

            trip_gap = minutes_between(t1["end_time"], t2["start_time"])
            if trip_gap < 0.0:
                # cannot connect backwards in time
                continue

            dd_dist = all_distances.get(t1["end_stop"], {}).get(t2["start_stop"], float('inf'))
            if dd_dist == float('inf'):
                continue

            dd_time = (dd_dist / avg_speed) * 60.0
            time_gap = trip_gap - dd_time

            # allow deadhead if feasible by time or special zero-distance allowance
            if time_gap >= 0.0 or (trip_gap == 0.0 and dd_dist <= max_dist_zero_time):
                arcs.append((f"T[{t1['TripID']}]B", f"T[{t2['TripID']}]A",
                             dd_dist * operating_cost_multiplier, "deadhead", "deadheads", dd_dist))

    # circulation arc (fixed) - distance is 0
    arcs.append((depot_B, depot_A, fixed_cost_multiplier, "circulation", "Depot", 0.0))
    return arcs


def solve_vsp_real(arcs, fleet_size, solver_output, mandatory_trip_ids=None):
    """
    Build and solve the VSP Version 3 model using pyscipopt.

    This is the Version 3 solver that maximizes trips served while penalizing
    non-trip arcs (deadhead, pull-in/out).

    Args:
        arcs: List of arc tuples returned by generate_arcs_v3()
        fleet_size: Number of vehicles to enforce on the circulation arc
        solver_output: If False, SCIP output is hidden
        mandatory_trip_ids: Set of trip IDs that must be served (optional)

    Returns:
        Tuple of (x_vals, trips_served):
            - x_vals: Dictionary mapping (i,j) -> solution value for that arc variable
            - trips_served: List of trip identifiers included as trip arcs in the solution
    """
    from pyscipopt import Model, quicksum

    if mandatory_trip_ids is None:
        mandatory_trip_ids = set()

    model = Model("VSP_Version3")
    if not solver_output:
        model.hideOutput()

    nodes = {i for arc in arcs for i in arc[:2]}
    x = {}

    # create variables
    for i, j, cost, arc_type, tripid, _ in arcs:
        if arc_type == "circulation":
            # circulation can be integer (fleet size)
            x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="INTEGER", lb=0)
        elif arc_type == "trip" and tripid in mandatory_trip_ids:
            # force mandatory trip arcs to be selected
            x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY", lb=1, ub=1)
        else:
            x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY")

    # objective: maximize trips served while penalizing non-trip arcs
    obj_terms = []
    for i, j, cost, arc_type, _, _ in arcs:
        if arc_type == "trip":
            # positive contribution encourages selecting trip arcs
            obj_terms.append(cost * x[i, j])
        elif arc_type != "circulation":
            # penalty for non-trip arcs (deadhead, pull-in/out)
            obj_terms.append(-cost * x[i, j])

    model.setObjective(quicksum(obj_terms), sense="maximize")

    # flow conservation for every node
    for node in nodes:
        inflow = quicksum(x[i, j] for (i, j, _, _, _, _) in arcs if j == node)
        outflow = quicksum(x[i, j] for (i, j, _, _, _, _) in arcs if i == node)
        model.addCons(inflow - outflow == 0)

    # enforce fleet circulation equals fleet_size
    for i, j, _, arc_type, _, _ in arcs:
        if arc_type == "circulation":
            model.addCons(x[i, j] == fleet_size)

    import time
    start_time = time.time()
    model.optimize()
    solve_time = time.time() - start_time
    logger.info(f"VSP Version 3 solve time: {solve_time:.2f}s, Status: {model.getStatus()}")

    x_vals = {}
    trips_served = []
    for i, j, _, arc_type, tripid, _ in arcs:
        val = model.getVal(x[i, j])
        x_vals[(i, j)] = val
        if arc_type == "trip" and val >= 1:
            trips_served.append(tripid)
    return x_vals, trips_served


def build_vehicle_paths(arcs, x_vals, depot_name, fleet_size):
    """
    Reconstruct vehicle paths from integer x-values produced by VSP Version 3 solver.

    The function builds a 'next' map where each arc (i->j) with positive flow
    is queued and then walks from depot_A to depot_B to build each vehicle's
    sequence of trip identifiers.

    Args:
        arcs: List of arc tuples from generate_arcs_v3()
        x_vals: Dictionary mapping (i,j) -> solution value from solver
        depot_name: Depot name (e.g., "Depot-08")
        fleet_size: Number of vehicles

    Returns:
        Dictionary mapping "Depot-XX/Vehicle-Y" -> list of trip identifiers in sequence
    """
    from collections import defaultdict

    next_map = defaultdict(list)
    for i, j, _, arc_type, tripid, _ in arcs:
        val = int(round(x_vals.get((i, j), 0)))
        for _ in range(val):
            next_map[i].append((j, arc_type, tripid))

    depot_A, depot_B = "DA", "DB"
    vehicles = {}
    used_trips = set()
    vehicle_index = 0

    # iterate vehicles until we exhaust either fleet or available pull-out arcs
    while vehicle_index < fleet_size and next_map[depot_A]:
        vehicle_index += 1
        vkey = f"{depot_name}/Vehicle-{vehicle_index}"
        vehicles[vkey] = []

        current = depot_A
        while current != depot_B:
            if current not in next_map or not next_map[current]:
                break
            j, arc_type, tripid = next_map[current].pop(0)
            current = j
            if arc_type == "trip" and tripid not in used_trips:
                vehicles[vkey].append(tripid)
                used_trips.add(tripid)

    return vehicles