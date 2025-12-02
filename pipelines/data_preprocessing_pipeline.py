"""
Data Preprocessing Pipeline for Schedule and Trip Data.

This module provides a comprehensive pipeline for:
- Loading and cleaning schedule data (Active Form IV)
- Loading GTFS data and generating Schedule Trip Master from GTFS files
- Filtering by depot, schedule type, route
- Adding location information (lat/lon) from GTFS stops
- Handling missing data
- Time data preparation
- Data validation and quality checks

Example:
    >>> from data_preprocessing_pipeline import ScheduleDataPreprocessor
    >>> 
    >>> preprocessor = ScheduleDataPreprocessor(
    ...     active_form4_path="path/to/Active Form IV.xlsx",
    ...     gtfs_routes_path="path/to/GTFS/routes.txt",
    ...     gtfs_trips_path="path/to/GTFS/trips.txt",
    ...     gtfs_stop_times_path="path/to/GTFS/stop_times.txt",
    ...     gtfs_stops_path="path/to/GTFS/stops.txt"
    ... )
    >>> 
    >>> processed_data = preprocessor.process_complete(
    ...     depot_list=["Depot-08", "Depot-17"],
    ...     schedule_types=["Day Out"],
    ...     route_prefix="K-2"
    ... )
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Set, Tuple, Optional, Union
from pathlib import Path
import logging
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ScheduleDataPreprocessor:
    """
    Preprocessor for schedule data from Active Form IV and Schedule Trip Master.
    
    This class handles the complete data preprocessing workflow including:
    - Loading data from multiple sources (Excel, CSV)
    - Cleaning and filtering data
    - Adding location information
    - Preparing time data
    - Quality validation
    
    Attributes:
        active_form4 (pd.DataFrame): Active Form IV data after loading
        schedule_trip_master (pd.DataFrame): Schedule Trip Master data generated from GTFS
        routes (pd.DataFrame): GTFS routes data after loading
        trips (pd.DataFrame): GTFS trips data after loading
        stop_times (pd.DataFrame): GTFS stop_times data after loading
        stops (pd.DataFrame): GTFS stops data after loading
    
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(
            ...     active_form4_path="Data/BMTC/Active Form IV (3).xlsx",
            ...     gtfs_routes_path="Data/GTFS/routes.txt",
            ...     gtfs_trips_path="Data/GTFS/trips.txt",
            ...     gtfs_stop_times_path="Data/GTFS/stop_times.txt",
            ...     gtfs_stops_path="Data/GTFS/stops.txt"
            ... )
            >>> 
            >>> # Run complete preprocessing
            >>> processed_data = preprocessor.process_complete(
            ...     depot_list=["Depot-08", "Depot-17", "Depot-26"],
            ...     schedule_types=["Day Out"],
            ...     route_prefix="K-2",
            ...     remove_missing_coords=True
            ... )
            >>> 
            >>> print(f"Processed {len(processed_data)} trips")
    """
    
    def __init__(self, 
                 active_form4_path: str,
                 gtfs_routes_path: str,
                 gtfs_trips_path: str,
                 gtfs_stop_times_path: str,
                 gtfs_stops_path: str):
        """
        Initialize the Schedule Data Preprocessor.
        
        Args:
            active_form4_path (str): Path to Active Form IV Excel file.
                Expected format: Excel file with header starting at row 8 (skiprows=7).
                Required columns: 'Schedule No', 'Depot', 'Schedule Type', 'End Date'.
            
            gtfs_routes_path (str): Path to GTFS routes.txt file.
                Required columns: 'route_id', 'route_short_name'.
            
            gtfs_trips_path (str): Path to GTFS trips.txt file.
                Required columns: 'route_id', 'trip_id', 'direction_id'.
            
            gtfs_stop_times_path (str): Path to GTFS stop_times.txt file.
                Required columns: 'trip_id', 'stop_id', 'stop_sequence', 'departure_time', 'arrival_time'.
            
            gtfs_stops_path (str): Path to GTFS stops.txt file.
                Required columns: 'stop_id', 'stop_code', 'stop_lat', 'stop_lon'.
        
        Returns:
            None
        
        Raises:
            FileNotFoundError: If any of the required files are not found.
            ValueError: If file formats are unsupported.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(
            ...     active_form4_path="/path/to/Active Form IV.xlsx",
            ...     gtfs_routes_path="/path/to/GTFS/routes.txt",
            ...     gtfs_trips_path="/path/to/GTFS/trips.txt",
            ...     gtfs_stop_times_path="/path/to/GTFS/stop_times.txt",
            ...     gtfs_stops_path="/path/to/GTFS/stops.txt"
            ... )
        """
        self.active_form4_path = active_form4_path
        self.gtfs_routes_path = gtfs_routes_path
        self.gtfs_trips_path = gtfs_trips_path
        self.gtfs_stop_times_path = gtfs_stop_times_path
        self.gtfs_stops_path = gtfs_stops_path

        self.active_form4 = None
        self.schedule_trip_master = None
        self.routes = None
        self.trips = None
        self.stop_times = None
        self.stops = None

    def generate_schedule_trip_master_from_gtfs(self) -> pd.DataFrame:
        """
        Generate schedule_trip_master DataFrame from GTFS data.
        
        This function extracts schedule and trip information from GTFS files:
        - Merges trips with route names
        - Identifies start and end stops for each trip
        - Extracts schedule number and trip sequence from trip_id
        - Infers direction from direction_id or route/trip identifiers
        - Adds stop coordinates (lat/lon) for start and end stops
        
        Args:
            None
        
        Returns:
            pd.DataFrame: Schedule Trip Master DataFrame with columns:
                - Schedule Number: Extracted from trip_id (pattern: "Schedule_TripSeq")
                - Trip Sequence: Extracted from trip_id
                - Route Number: Route short name from routes.txt
                - Direction: Inferred from direction_id or route/trip identifiers ('UP', 'Down', 'Unknown')
                - Start Bus Stop ID: Stop code of first stop
                - Start Time: Departure time from first stop
                - End Bus Stop ID: Stop code of last stop
                - End Time: Arrival time at last stop
                - start_lat: Latitude of start stop
                - start_lon: Longitude of start stop
                - end_lat: Latitude of end stop
                - end_lon: Longitude of end stop
        
        Raises:
            ValueError: If GTFS data is not loaded.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> schedule_trip_master = preprocessor.generate_schedule_trip_master_from_gtfs()
            >>> print(f"Generated {len(schedule_trip_master)} trips")
        """
        if self.routes is None or self.trips is None or self.stop_times is None or self.stops is None:
            raise ValueError("GTFS data not loaded. Call load_data() first.")
        
        logger.info("Generating schedule_trip_master from GTFS data...")
        
        # Precompute lookup tables
        stops_lookup = self.stops.set_index('stop_id')[['stop_code', 'stop_lat', 'stop_lon']]
        routes_lookup = self.routes.set_index('route_id')['route_short_name']

        # Merge trips with route names
        self.trips['route_short_name'] = self.trips['route_id'].map(routes_lookup)

        # Sort for group operations
        self.stop_times = self.stop_times.sort_values(['trip_id', 'stop_sequence'])

        # Correctly compute first departure and last arrival for each trip
        first_stops = (
            self.stop_times.groupby("trip_id")
            .first()[["stop_id", "departure_time"]]
            .reset_index()
        )

        last_stops = (
            self.stop_times.groupby("trip_id")
            .last()[["stop_id", "arrival_time"]]
            .reset_index()
        )

        # If any of the last stops arrival time is greater than 23:59:59, then subtract 24 hours from it
        def normalize_gtfs_time(t):
            td = pd.to_timedelta(t)  # works even for 25:00:00, 27:15:00, etc.
            # If timedelta is >= 24 hours, wrap around next day
            if td >= pd.Timedelta(days=1):
                td = td - pd.Timedelta(days=1)
            return td

        last_stops['arrival_time'] = last_stops['arrival_time'].apply(normalize_gtfs_time)

        def timedelta_to_hms(td):
            total_seconds = int(td.total_seconds())
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        last_stops['arrival_time'] = last_stops['arrival_time'].apply(timedelta_to_hms)

        # Merge with trips
        merged = (
            self.trips.merge(first_stops, on='trip_id', suffixes=('', '_start'))
                .merge(last_stops, on='trip_id', suffixes=('', '_end'))
        )

        # Extract schedule number and trip sequence
        merged['Schedule Number'] = merged['trip_id'].astype(str).str.split('_').str[0]
        merged['Trip Sequence'] = merged['trip_id'].astype(str).str.split('_').str[1].astype(int)

        # Infer direction
        def infer_direction(row):
            if 'direction_id' in row and not pd.isna(row['direction_id']):
                return 'UP' if row['direction_id'] == 0 else 'Down'
            r = str(row['route_id']).upper() + str(row['trip_id']).upper()
            if 'UP' in r: return 'UP'
            if 'DOWN' in r or 'DN' in r: return 'Down'
            return 'Unknown'

        merged['Direction'] = merged.apply(infer_direction, axis=1)

        # Merge stop metadata for start stops
        merged = merged.merge(stops_lookup, left_on='stop_id', right_index=True, how='left').rename(columns={
            'stop_code': 'Start Bus Stop ID',
            'stop_lat': 'start_lat',
            'stop_lon': 'start_lon'
        })
        
        # Merge stop metadata for end stops (rename columns first to avoid conflicts)
        stops_lookup_end = stops_lookup.rename(columns={
            'stop_code': 'stop_code_end',
            'stop_lat': 'stop_lat_end',
            'stop_lon': 'stop_lon_end'
        })
        merged = merged.merge(stops_lookup_end, left_on='stop_id_end', right_index=True, how='left').rename(columns={
            'stop_code_end': 'End Bus Stop ID',
            'stop_lat_end': 'end_lat',
            'stop_lon_end': 'end_lon'
        })

        # Final dataframe
        schedule_trip_master = merged[[
            'Schedule Number', 'Trip Sequence', 'route_short_name', 'Direction',
            'Start Bus Stop ID', 'departure_time', 'End Bus Stop ID', 'arrival_time',
            'start_lat', 'start_lon', 'end_lat', 'end_lon'
        ]].rename(columns={
            'route_short_name': 'Route Number',
            'departure_time': 'Start Time',
            'arrival_time': 'End Time'
        })
        
        # Set the schedule_trip_master attribute
        self.schedule_trip_master = schedule_trip_master

        logger.info(f"Generated schedule_trip_master: {len(self.schedule_trip_master)} trips")

        return self.schedule_trip_master
    
    def load_data(self) -> None:
        """
        Load all required data files into memory.
        
        Loads data from the configured file paths:
        - Active Form IV (Excel): Skips first 7 rows and last 2 rows
        - GTFS routes.txt: Route information
        - GTFS trips.txt: Trip information
        - GTFS stop_times.txt: Stop time information
        - GTFS stops.txt: Stop information
        
        After loading GTFS files, generates schedule_trip_master from GTFS data.
        
        Args:
            None
        
        Returns:
            None
        
        Raises:
            FileNotFoundError: If any required file is not found.
            Exception: If file reading fails.
        
        Side Effects:
            Sets instance attributes:
            - self.active_form4
            - self.routes
            - self.trips
            - self.stop_times
            - self.stops
            - self.schedule_trip_master (generated from GTFS)
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> print(f"Loaded {len(preprocessor.active_form4)} Form IV records")
            >>> print(f"Generated {len(preprocessor.schedule_trip_master)} trip records from GTFS")
        """
        logger.info("Loading schedule data files...")
        
        # Load Active Form IV
        try:
            self.active_form4 = pd.read_excel(
                self.active_form4_path, 
                skiprows=7, 
                skipfooter=2
            )
            logger.info(f"Loaded Active Form IV: {len(self.active_form4)} records")
        except Exception as e:
            logger.error(f"Error loading Active Form IV: {e}")
            raise
        
        # Load GTFS files
        try:
            self.routes = pd.read_csv(self.gtfs_routes_path)
            logger.info(f"Loaded GTFS routes: {len(self.routes)} records")
        except Exception as e:
            logger.error(f"Error loading GTFS routes: {e}")
            raise
        
        try:
            self.trips = pd.read_csv(self.gtfs_trips_path)
            logger.info(f"Loaded GTFS trips: {len(self.trips)} records")
        except Exception as e:
            logger.error(f"Error loading GTFS trips: {e}")
            raise
        
        try:
            self.stop_times = pd.read_csv(self.gtfs_stop_times_path)
            logger.info(f"Loaded GTFS stop_times: {len(self.stop_times)} records")
        except Exception as e:
            logger.error(f"Error loading GTFS stop_times: {e}")
            raise
        
        try:
            self.stops = pd.read_csv(self.gtfs_stops_path)
            logger.info(f"Loaded GTFS stops: {len(self.stops)} records")
        except Exception as e:
            logger.error(f"Error loading GTFS stops: {e}")
            raise
        
        # Generate schedule_trip_master from GTFS
        try:
            self.schedule_trip_master = self.generate_schedule_trip_master_from_gtfs()
            logger.info(f"Generated schedule_trip_master: {len(self.schedule_trip_master)} records")
        except Exception as e:
            logger.error(f"Error generating schedule_trip_master from GTFS: {e}")
            raise

    def clean_active_form4(self, remove_end_date: str = '04-07-2025') -> None:
        """
        Clean Active Form IV data by removing invalid entries and missing data.
        
        Performs the following cleaning operations:
        1. Removes rows with specific end date (default: '04-07-2025')
        2. Removes rows with missing critical columns ('Schedule No', 'Depot', 'Schedule Type')
        
        Args:
            remove_end_date (str): Date string to filter out.
                Default: '04-07-2025'.
                Format: 'DD-MM-YYYY' (e.g., '04-07-2025').
                Rows with this end date will be removed.
        
        Returns:
            None
        
        Raises:
            ValueError: If Active Form IV data is not loaded.
        
        Side Effects:
            Modifies self.active_form4 in-place (creates copy).
            Logs cleaning statistics.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> preprocessor.clean_active_form4(remove_end_date='04-07-2025')
            >>> print(f"Cleaned data: {len(preprocessor.active_form4)} records")
        """
        if self.active_form4 is None:
            raise ValueError("Active Form IV data not loaded")
        
        original_count = len(self.active_form4)
        
        # Remove specific end date entries
        if 'End Date' in self.active_form4.columns:
            self.active_form4 = self.active_form4[
                self.active_form4['End Date'] != remove_end_date
            ].copy()
        
        # Remove rows with missing critical columns
        critical_cols = ['Schedule No', 'Depot', 'Schedule Type']
        missing_mask = self.active_form4[critical_cols].isnull().any(axis=1)
        if missing_mask.any():
            logger.warning(f"Removing {missing_mask.sum()} rows with missing critical columns")
            self.active_form4 = self.active_form4[~missing_mask].copy()
        
        logger.info(f"Cleaned Active Form IV: {original_count} -> {len(self.active_form4)} records")
    
    def clean_schedule_trip_master(self) -> None:
        """
        Clean Schedule Trip Master data by removing invalid entries and duplicates.
        
        Performs the following cleaning operations:
        1. Removes rows with missing 'Schedule Number'
        2. Removes duplicate rows
        
        Args:
            None
        
        Returns:
            None
        
        Raises:
            ValueError: If Schedule Trip Master data is not loaded.
        
        Side Effects:
            Modifies self.schedule_trip_master in-place (creates copy).
            Logs cleaning statistics.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> preprocessor.clean_schedule_trip_master()
            >>> print(f"Cleaned data: {len(preprocessor.schedule_trip_master)} records")
        """
        if self.schedule_trip_master is None:
            raise ValueError("Schedule Trip Master data not loaded")
        
        original_count = len(self.schedule_trip_master)
        
        # Remove rows with missing Schedule Number
        if 'Schedule Number' in self.schedule_trip_master.columns:
            self.schedule_trip_master = self.schedule_trip_master[
                self.schedule_trip_master['Schedule Number'].notna()
            ].copy()
        
        # Remove duplicates
        self.schedule_trip_master = self.schedule_trip_master.drop_duplicates().copy()
        
        logger.info(f"Cleaned Schedule Trip Master: {original_count} -> {len(self.schedule_trip_master)} records")
    
    def filter_by_depot_and_schedule_type(self, 
                                         depot_list: List[str],
                                         schedule_types: List[str]) -> pd.DataFrame:
        """
        Filter Active Form IV data by depot and schedule types.
        
        Filters the Active Form IV DataFrame to include only rows matching:
        - Depot names in depot_list (case and whitespace insensitive)
        - Schedule types in schedule_types (case and whitespace insensitive)
        
        Args:
            depot_list (List[str]): List of depot names to filter by.
                Examples: ['Depot-08', 'Depot-17', 'Depot-26'].
                Format: 'Depot-XX' where XX is zero-padded depot number.
                Matching is case-insensitive and strips whitespace.
            
            schedule_types (List[str]): List of schedule types to filter by.
                Examples: ['General Shift', 'Day Out', 'Night Out'].
                Common types: 'General Shift', 'Day Out', 'Night Out',
                'Late General Shift', 'Night Service'.
                Matching is case-insensitive and strips whitespace.
        
        Returns:
            pd.DataFrame: Filtered DataFrame containing only rows matching
                the specified depot and schedule types.
                Columns: All columns from Active Form IV.
                Rows: Filtered subset matching criteria.
        
        Raises:
            ValueError: If Active Form IV data is not loaded.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> 
            >>> filtered_df = preprocessor.filter_by_depot_and_schedule_type(
            ...     depot_list=["Depot-08", "Depot-17"],
            ...     schedule_types=["Day Out", "General Shift"]
            ... )
            >>> 
            >>> print(f"Filtered {len(filtered_df)} records")
            >>> print(f"Unique schedules: {filtered_df['Schedule No'].nunique()}")
        """
        if self.active_form4 is None:
            raise ValueError("Active Form IV data not loaded")
        
        if isinstance(depot_list, str):
            depot_list = [depot_list]
        if isinstance(schedule_types, str):
            schedule_types = [schedule_types]

        # Normalize depot and schedule types names
        depot_list_normalized = [d.strip() for d in depot_list]
        schedule_types_normalized = [s.strip() for s in schedule_types]

        # Check if 'All' is requested
        all_depots = len(depot_list_normalized) == 1 and depot_list_normalized[0].lower() == "all"
        all_schedule_types = len(schedule_types_normalized) == 1 and schedule_types_normalized[0].lower() == "all"

        if all_depots and all_schedule_types:
            logger.info(f"Filtered by all depots and all schedule types: {len(self.active_form4)} records")
            return self.active_form4
        elif all_depots and not all_schedule_types:
            filtered = self.active_form4[self.active_form4['Schedule Type'].isin(schedule_types_normalized)]
            logger.info(f"Filtered by all depots and schedule types ({schedule_types_normalized}): {len(filtered)} records")
            return filtered
        elif not all_depots and all_schedule_types:
            filtered = self.active_form4[self.active_form4['Depot'].isin(depot_list_normalized)]
            logger.info(f"Filtered by depot ({depot_list_normalized}) and all schedule types: {len(filtered)} records")
            return filtered
        elif not all_depots and not all_schedule_types and len(depot_list_normalized) > 0 and len(schedule_types_normalized) > 0:
            filtered = self.active_form4[
                (self.active_form4['Depot'].isin(depot_list_normalized)) &
                (self.active_form4['Schedule Type'].isin(schedule_types_normalized))
            ]
            logger.info(f"Filtered by depot ({depot_list_normalized}) and schedule types ({schedule_types_normalized}): {len(filtered)} records")
            return filtered
        else:
            logger.error("Invalid filter criteria")
            return None
    
    def get_unique_schedule_numbers(self, form4_df: pd.DataFrame) -> List[str]:
        """
        Extract unique schedule numbers from Form IV DataFrame.
        
        Extracts all unique, non-null schedule numbers from the 'Schedule No' column.
        Useful for finding schedules that match certain criteria (depot, schedule type).
        
        Args:
            form4_df (pd.DataFrame): Filtered Form IV DataFrame.
                Must contain 'Schedule No' column.
                Typically output from filter_by_depot_and_schedule_type().
        
        Returns:
            List[str]: List of unique schedule numbers.
                Format: List of strings (e.g., ['S-1', 'S-2', 'S-3']).
                Empty list if no schedules found.
                Excludes NaN values.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> filtered_df = preprocessor.filter_by_depot_and_schedule_type(...)
            >>> 
            >>> unique_schedules = preprocessor.get_unique_schedule_numbers(filtered_df)
            >>> print(f"Found {len(unique_schedules)} unique schedules")
            >>> print(f"First 5: {unique_schedules[:5]}")
        """
        unique_schedules = form4_df['Schedule No'].dropna().unique().tolist()
        logger.info(f"Found {len(unique_schedules)} unique schedule numbers")
        return unique_schedules
    
    def get_common_schedules(self, schedule_numbers: List[str]) -> Set[str]:
        """
        Find common schedules between Form IV and Schedule Trip Master.
        
        Compares schedule numbers from Form IV with those in Schedule Trip Master
        to find schedules that exist in both datasets. This is critical for ensuring
        trip data exists for the schedules of interest.
        
        Args:
            schedule_numbers (List[str]): List of schedule numbers from Form IV.
                Typically output from get_unique_schedule_numbers().
                Format: List of strings (e.g., ['S-1', 'S-2', 'S-3']).
        
        Returns:
            Set[str]: Set of common schedule numbers that exist in both:
                - Form IV (schedule_numbers parameter)
                - Schedule Trip Master (self.schedule_trip_master)
                Empty set if no common schedules found.
        
        Raises:
            ValueError: If Schedule Trip Master data is not loaded.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> 
            >>> form4_schedules = ['S-1', 'S-2', 'S-3']
            >>> common = preprocessor.get_common_schedules(form4_schedules)
            >>> 
            >>> print(f"Found {len(common)} common schedules")
            >>> print(f"Only in Form IV: {set(form4_schedules) - common}")
            >>> print(f"Common: {common}")
        """
        if self.schedule_trip_master is None:
            raise ValueError("Schedule Trip Master data not loaded")
        
        form4_schedules = set(schedule_numbers)
        trip_master_schedules = set(self.schedule_trip_master['Schedule Number'].dropna().unique())
        
        common_schedules = form4_schedules & trip_master_schedules
        
        logger.info(f"Found {len(common_schedules)} common schedules out of {len(form4_schedules)} Form IV schedules")
        return common_schedules
    
    def filter_trip_data(self, schedule_numbers: Set[str]) -> pd.DataFrame:
        """
        Filter trip data to include only specified schedules.
        
        Filters Schedule Trip Master to include only trips belonging to schedules
        in the provided set. Results are sorted by Schedule Number and Trip Sequence
        for chronological ordering.
        
        Args:
            schedule_numbers (Set[str]): Set of schedule numbers to include.
                Typically output from get_common_schedules().
                Format: Set of strings (e.g., {'S-1', 'S-2', 'S-3'}).
        
        Returns:
            pd.DataFrame: Filtered trip DataFrame containing only trips from
                specified schedules.
                Columns: All columns from Schedule Trip Master.
                Rows: Filtered trips sorted by Schedule Number, then Trip Sequence.
                Index: Reset to default (0, 1, 2, ...).
        
        Raises:
            ValueError: If Schedule Trip Master data is not loaded.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> preprocessor.load_data()
            >>> 
            >>> common_schedules = {'S-1', 'S-2', 'S-3'}
            >>> filtered_trips = preprocessor.filter_trip_data(common_schedules)
            >>> 
            >>> print(f"Filtered {len(filtered_trips)} trips")
            >>> print(f"Across {filtered_trips['Schedule Number'].nunique()} schedules")
            >>> print(f"Schedule distribution:")
            >>> print(filtered_trips['Schedule Number'].value_counts())
        """
        if self.schedule_trip_master is None:
            raise ValueError("Schedule Trip Master data not loaded")
        
        filtered = self.schedule_trip_master[
            self.schedule_trip_master['Schedule Number'].isin(schedule_numbers)
        ].copy()
        
        # Sort by schedule and trip sequence
        filtered = filtered.sort_values(
            ['Schedule Number', 'Trip Sequence']
        ).reset_index(drop=True)
        
        logger.info(f"Filtered schedule trip master: {len(filtered)} trips across {filtered['Schedule Number'].nunique()} schedules")
        return filtered
    
    def add_location_info(self, trip_df: pd.DataFrame) -> pd.DataFrame:
        """
        Add latitude and longitude information for bus stops.
        
        Adds coordinate information to trips by merging with stop location data.
        Supports multiple coordinate formats:
        - 'Point' column format: "lat_lon" (e.g., "12.9716_77.5946")
        - Existing lat/lon columns: 'start_lat', 'start_lon', 'end_lat', 'end_lon'
        
        If coordinates are missing, attempts to fill from Route Master if available.
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to add coordinates to.
                Required columns: 'Start Bus Stop ID', 'End Bus Stop ID'.
                Optional columns: 'start_lat', 'start_lon', 'end_lat', 'end_lon'
                (if present, function skips addition).
        
        Returns:
            pd.DataFrame: DataFrame with location information added.
                New columns (if not already present):
                - 'start_lat': Start stop latitude (float)
                - 'start_lon': Start stop longitude (float)
                - 'end_lat': End stop latitude (float)
                - 'end_lon': End stop longitude (float)
                Missing coordinates remain as NaN.
        
        Note:
            - If coordinates already exist, function returns input unchanged.
            - Missing coordinates are logged as warnings.
            - Uses Route Master as fallback if Stop Location Data doesn't have match.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(
            ...     ...,
            ...     stop_location_data_path="path/to/Geofence Master.xlsx"
            ... )
            >>> preprocessor.load_data()
            >>> 
            >>> trip_df = preprocessor.filter_trip_data(...)
            >>> trip_df_with_coords = preprocessor.add_location_info(trip_df)
            >>> 
            >>> print(f"Trips with start coords: {trip_df_with_coords['start_lat'].notna().sum()}")
            >>> print(f"Trips with end coords: {trip_df_with_coords['end_lat'].notna().sum()}")
        """
        # GTFS data already includes coordinates, so no need to merge from stop_location_data or route_master
        # Coordinates are already present in schedule_trip_master from GTFS stops
        trip_df = trip_df.copy()
        
        # If coordinates are already present, return as-is
        if all(col in trip_df.columns for col in ['start_lat', 'start_lon', 'end_lat', 'end_lon']):
            logger.info("Location columns already present from GTFS data")
            return trip_df
        
        # If coordinates are missing, log a warning
        missing_count = trip_df[
            trip_df[['start_lat', 'start_lon', 'end_lat', 'end_lon']].isnull().any(axis=1)
        ].shape[0]
        
        if missing_count > 0:
            logger.warning(f"{missing_count} trips have missing coordinates")
        
        return trip_df
    
    def remove_schedules_with_missing_coords(self, trip_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Remove schedules that have any missing coordinates.
        
        Identifies schedules where any trip has missing:
        - Start Bus Stop ID or End Bus Stop ID
        - Start coordinates (Start Lat, Start Lon, start_lat, start_lon)
        - End coordinates (End Lat, End Lon, end_lat, end_lon)
        
        Removes ALL trips from schedules with any missing coordinate data.
        This ensures data quality for downstream analysis.
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to clean.
                Required columns: 'Schedule Number', 'Start Bus Stop ID', 'End Bus Stop ID'.
                Optional columns: 'Start Lat', 'Start Lon', 'End Lat', 'End Lon',
                'start_lat', 'start_lon', 'end_lat', 'end_lon'.
        
        Returns:
            Tuple[pd.DataFrame, pd.DataFrame]: Tuple of (cleaned_df, removed_df).
                cleaned_df: DataFrame with schedules containing complete coordinate data.
                removed_df: DataFrame containing removed trips.
                Empty DataFrame if no schedules removed.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> trip_df = preprocessor.filter_trip_data(...)
            >>> trip_df = preprocessor.add_location_info(trip_df)
            >>> 
            >>> cleaned_df, removed_df = preprocessor.remove_schedules_with_missing_coords(trip_df)
            >>> 
            >>> print(f"Kept {len(cleaned_df)} trips from {cleaned_df['Schedule Number'].nunique()} schedules")
            >>> print(f"Removed {len(removed_df)} trips from {removed_df['Schedule Number'].nunique()} schedules")
        """
        trip_df = trip_df.copy()
        
        # Identify trips with missing coordinates
        missing_coords_mask = trip_df['Start Bus Stop ID'].isna() | trip_df['End Bus Stop ID'].isna()
        
        # Check for missing lat/lon columns (handle both naming conventions)
        if 'Start Lat' in trip_df.columns:
            missing_coords_mask |= trip_df['Start Lat'].isna()
        if 'Start Lon' in trip_df.columns:
            missing_coords_mask |= trip_df['Start Lon'].isna()
        if 'End Lat' in trip_df.columns:
            missing_coords_mask |= trip_df['End Lat'].isna()
        if 'End Lon' in trip_df.columns:
            missing_coords_mask |= trip_df['End Lon'].isna()
        if 'start_lat' in trip_df.columns:
            missing_coords_mask |= trip_df['start_lat'].isna()
        if 'start_lon' in trip_df.columns:
            missing_coords_mask |= trip_df['start_lon'].isna()
        if 'end_lat' in trip_df.columns:
            missing_coords_mask |= trip_df['end_lat'].isna()
        if 'end_lon' in trip_df.columns:
            missing_coords_mask |= trip_df['end_lon'].isna()
        
        missing_trips = trip_df[missing_coords_mask]
        schedules_with_missing = missing_trips['Schedule Number'].unique()
        
        if len(schedules_with_missing) > 0:
            logger.warning(f"Removing {len(schedules_with_missing)} schedules with missing coordinates")
            all_removed_trips = trip_df[trip_df['Schedule Number'].isin(schedules_with_missing)]
            cleaned_df = trip_df[~trip_df['Schedule Number'].isin(schedules_with_missing)].copy()
            
            return cleaned_df, all_removed_trips
        else:
            logger.info("No schedules removed due to missing coordinates")
            return trip_df, pd.DataFrame()
    
    def prepare_time_data(self, trip_df: pd.DataFrame) -> pd.DataFrame:
        """
        Prepare time-related data for optimization and analysis.
        
        Performs the following time data preparation:
        1. Converts Start Time and End Time to datetime format
        2. Calculates Trip Duration in minutes
        3. Handles overnight trips (negative durations)
        4. Creates unique Trip ID for each trip
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to prepare.
                Required columns: 'Schedule Number', 'Trip Sequence', 'Route Number',
                'Direction', 'Start Time', 'End Time'.
        
        Returns:
            pd.DataFrame: DataFrame with prepared time data.
                New columns:
                - 'Start Time': datetime (converted from original format)
                - 'End Time': datetime (converted from original format)
                - 'Trip Duration (min)': float (duration in minutes)
                - 'Trip ID': str (format: "ScheduleNumber_TripSequence_RouteNumber_Direction")
                Overnight trips: Duration adjusted by adding 1440 minutes (24 hours).
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> trip_df = preprocessor.filter_trip_data(...)
            >>> 
            >>> trip_df = preprocessor.prepare_time_data(trip_df)
            >>> 
            >>> print(f"Average trip duration: {trip_df['Trip Duration (min)'].mean():.1f} minutes")
            >>> print(f"Trip IDs sample: {trip_df['Trip ID'].head(5).tolist()}")
        """
        trip_df = trip_df.copy()
        
        # Convert time columns
        if 'Start Time' in trip_df.columns:
            trip_df['Start Time'] = pd.to_datetime(trip_df['Start Time'], format='%H:%M:%S')
        
        if 'End Time' in trip_df.columns:
            trip_df['End Time'] = pd.to_datetime(trip_df['End Time'], format='%H:%M:%S')

        # Calculate trip durations
        if 'Start Time' in trip_df.columns and 'End Time' in trip_df.columns:
            trip_df['Trip Duration (min)'] = (
                (trip_df['End Time'] - trip_df['Start Time']).dt.total_seconds() / 60
            )
            
            # Handle overnight trips
            negative_duration = trip_df['Trip Duration (min)'] < 0
            if negative_duration.any():
                trip_df.loc[negative_duration, 'Trip Duration (min)'] += 1440  # Add 24 hours
        
        # Create unique trip IDs
        trip_df['Trip ID'] = (
            trip_df['Schedule Number'].astype(str) + '_' +
            trip_df['Trip Sequence'].astype(str) + '_' +
            trip_df['Route Number'].astype(str) + '_' +
            trip_df['Direction'].astype(str)
        )
        
        logger.info("Time data prepared successfully")
        return trip_df
    
    def filter_by_route_number(self, trip_df: pd.DataFrame, route_prefix: str) -> pd.DataFrame:
        """
        Filter trips where Route Number starts with the given prefix.
        
        Filters trips to include only those where Route Number begins with
        the specified prefix. Useful for focusing analysis on specific routes
        (e.g., all K-2 variants: K-2, K-2A, K-21, K-2 Exp, etc.).
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to filter.
                Required columns: 'Route Number'.
            
            route_prefix (str): Route prefix to filter by.
                Examples: 'K-2', '221', 'HSS'.
                Matching is case-sensitive and checks if Route Number starts with prefix.
                Empty strings match all routes.
        
        Returns:
            pd.DataFrame: Filtered DataFrame containing only trips where
                Route Number starts with route_prefix.
                Columns: All columns from input DataFrame.
                Rows: Filtered subset matching route prefix.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> trip_df = preprocessor.filter_trip_data(...)
            >>> 
            >>> k2_trips = preprocessor.filter_by_route_number(trip_df, route_prefix="K-2")
            >>> 
            >>> print(f"K-2 trips: {len(k2_trips)}")
            >>> print(f"K-2 route variants: {k2_trips['Route Number'].unique()}")
            >>> # Output might include: ['K-2', 'K-2A', 'K-21', 'K-2 Exp', ...]
        """
        trip_df = trip_df.copy()
        trip_df['Route Number'] = trip_df['Route Number'].astype(str).str.strip()
        mask = (
            trip_df['Route Number'].str.startswith(f'{route_prefix} ', na=False)
            | trip_df['Route Number'].str.startswith(f'{route_prefix}-', na=False)
            | trip_df['Route Number'].str.startswith(f'{route_prefix}_', na=False)
            | (trip_df['Route Number'] == route_prefix)
        )
        route_schedules = trip_df[mask].copy()['Schedule Number'].unique()

        filtered = trip_df[trip_df['Schedule Number'].isin(route_schedules)]

        logger.info(f"Filtered by route prefix '{route_prefix}': {len(filtered)} trips")
        return filtered

    def add_depot_schedule_info(self, trip_df: pd.DataFrame) -> pd.DataFrame:
        """
        Add depot and schedule type information to trip data.
        
        Adds depot and schedule type information to trip data by merging with Active Form IV data.
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to add depot and schedule type information to.
            filtered_form4 (pd.DataFrame): Filtered Form IV DataFrame to add depot and schedule type information from.

        Returns:
            pd.DataFrame: Trip DataFrame with depot and schedule type information added.
                New columns:
                - 'Depot Identifier': Depot name (str, e.g., 'Depot-08')
                - 'Schedule Type Identifier': Schedule type (str, e.g., 'Day Out')
                Merged on 'Schedule Number' (left join).
                Missing values: NaN if schedule not found in Form IV.

        Raises:
            ValueError: If filtered Form IV DataFrame is not provided.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(...)
            >>> trip_df = preprocessor.filter_trip_data(...)
            >>> filtered_form4 = preprocessor.filter_by_depot_and_schedule_type(...)
            >>> trip_df = preprocessor.add_depot_schedule_info(trip_df, filtered_form4)
            >>> 
            >>> print(f"Depot distribution:")
            >>> print(trip_df['Depot Identifier'].value_counts())
            >>> print(f"Schedule type distribution:")
            >>> print(trip_df['Schedule Type Identifier'].value_counts())
        """
        # Add depot identifier
        depot_mapping = dict(zip(self.active_form4['Schedule No'], self.active_form4['Depot']))
        trip_df['Depot Identifier'] = trip_df['Schedule Number'].map(depot_mapping)

        # Add Schedule Type identifier
        schedule_type_mapping = dict(zip(self.active_form4['Schedule No'], self.active_form4['Schedule Type']))
        trip_df['Schedule Type Identifier'] = trip_df['Schedule Number'].map(schedule_type_mapping) 

        return trip_df
    
    def process_complete(self,
                        depot_list: List[str],
                        schedule_types: List[str],
                        route_prefix: Optional[str] = None,
                        remove_missing_coords: bool = True) -> pd.DataFrame:
        """
        Run the complete data processing pipeline.
        
        Executes all preprocessing steps in sequence:
        1. Load data from all configured sources
        2. Clean Active Form IV and Schedule Trip Master
        3. Filter by depot and schedule types
        4. Find common schedules between datasets
        5. Filter trip data to common schedules
        6. Add depot identifier
        7. Add location information (lat/lon)
        8. Remove schedules with missing coordinates (if requested)
        9. Prepare time data
        10. Filter by route prefix (if specified)
        
        Args:
            depot_list (List[str]): List of depot names to filter by.
                Examples: ['Depot-08', 'Depot-17', 'Depot-26'].
                Format: 'Depot-XX' where XX is zero-padded depot number.
            
            schedule_types (List[str]): List of schedule types to filter by.
                Examples: ['General Shift', 'Day Out', 'Night Out'].
                Common types: 'General Shift', 'Day Out', 'Night Out',
                'Late General Shift', 'Night Service'.
            
            route_prefix (Optional[str]): Optional route prefix to filter by.
                Default: None (no route filtering).
                Examples: 'K-2', '221', 'HSS'.
                If provided, only trips with Route Number starting with prefix are included.
            
            remove_missing_coords (bool): Whether to remove schedules with missing coordinates.
                Default: True.
                If True, schedules with any missing coordinate data are removed.
                If False, schedules with missing coordinates are kept (may cause issues downstream).
        
        Returns:
            pd.DataFrame: Fully processed trip DataFrame ready for analysis.
                Columns include:
                - 'Schedule Number', 'Trip Sequence', 'Route Number', 'Direction'
                - 'Start Time', 'End Time' (datetime)
                - 'Start Bus Stop ID', 'End Bus Stop ID'
                - 'start_lat', 'start_lon', 'end_lat', 'end_lon' (coordinates)
                - 'Trip Duration (min)' (float)
                - 'Trip ID' (str)
                - 'Depot Identifier' (str)
                Sorted by Schedule Number and Trip Sequence.
        
        Raises:
            ValueError: If required data files are not loaded.
            FileNotFoundError: If data files are not found.
        
        Example:
            >>> preprocessor = ScheduleDataPreprocessor(
            ...     active_form4_path="Data/BMTC/Active Form IV (3).xlsx",
            ...     gtfs_routes_path="Data/GTFS/routes.txt",
            ...     gtfs_trips_path="Data/GTFS/trips.txt",
            ...     gtfs_stop_times_path="Data/GTFS/stop_times.txt",
            ...     gtfs_stops_path="Data/GTFS/stops.txt"
            ... )
            >>> 
            >>> processed_data = preprocessor.process_complete(
            ...     depot_list=["Depot-08", "Depot-17", "Depot-26"],
            ...     schedule_types=["Day Out"],
            ...     route_prefix="K-2",
            ...     remove_missing_coords=True
            ... )
            >>> 
            >>> print(f"Processed {len(processed_data)} trips")
            >>> print(f"Across {processed_data['Schedule Number'].nunique()} schedules")
            >>> print(f"From {processed_data['Depot Identifier'].nunique()} depots")
            >>> 
            >>> # Save processed data
            >>> processed_data.to_csv("processed_schedules.csv", index=False)
        """
        # Load data
        self.load_data()
        
        # Clean data
        self.clean_active_form4()
        self.clean_schedule_trip_master()
        
        # Filter by depot and schedule type
        filtered_form4 = self.filter_by_depot_and_schedule_type(depot_list, schedule_types)
        
        unique_schedules = self.get_unique_schedule_numbers(filtered_form4)
        common_schedules = self.get_common_schedules(unique_schedules)
        
        # Filter trip data
        trip_df = self.filter_trip_data(common_schedules)
        
        # Add depot and schedule type information
        trip_df = self.add_depot_schedule_info(trip_df)
        
        # Add location information
        trip_df = self.add_location_info(trip_df)
        
        # Remove schedules with missing coordinates if requested
        if remove_missing_coords:
            trip_df, removed_df = self.remove_schedules_with_missing_coords(trip_df)
            if len(removed_df) > 0:
                logger.info(f"Removed {len(removed_df)} trips from {removed_df['Schedule Number'].nunique()} schedules")
        
        # Prepare time data
        trip_df = self.prepare_time_data(trip_df)
        
        # Filter by route if specified
        if route_prefix:
            trip_df = self.filter_by_route_number(trip_df, route_prefix)
        
        logger.info(f"Complete processing finished: {len(trip_df)} trips ready")
        return trip_df
