"""
Data Integration Pipeline for Schedule and Trip Data.

This module provides functionality for:
- Integrating schedule data with actual trip data
- Combining actual trip durations with schedule data
- Creating unified datasets for analysis
- Schedule classification by route dedication
- Route tagging (full vs cut routes)

Note: Schedule trip master is generated from GTFS files.

Example:
    >>> from data_integration_pipeline import ScheduleTripIntegrator
    >>> 
    >>> integrator = ScheduleTripIntegrator(
    ...     schedule_trip_master=processed_schedule_data,
    ...     actual_trips_path="path/to/actual_trips.csv"
    ... )
    >>> 
    >>> integrator.load_actual_trips()
    >>> integrated_data = integrator.integrate_with_actual_trips(
    ...     on_columns=['Schedule Number', 'Trip Sequence'],
    ...     merge_strategy='left'
    ... )
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Set, Tuple, Optional, Union
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class ScheduleTripIntegrator:
    """
    Integrates schedule data with actual trip data and performs schedule classification.
    
    This class handles integration of schedule trip master data with:
    - Actual trip data (with real durations, speeds, etc.)
    - Provides classification and tagging capabilities
    - Schedule trip master is generated from GTFS files
    
    Attributes:
        schedule_trip_master (pd.DataFrame): Schedule trip master data (generated from GTFS)
        actual_trips (pd.DataFrame): Actual trips data after loading
        integrated_data (pd.DataFrame): Result of integration operations
    
    Example:
        >>> integrator = ScheduleTripIntegrator(
        ...     schedule_trip_master=processed_data,
        ...     actual_trips_path="Data/Latest_speeds/Trip_Master_Schedule_With_GraphDurations.csv"
        ... )
        >>> 
        >>> integrator.load_actual_trips()
        >>> integrated = integrator.integrate_with_actual_trips()
        >>> 
        >>> # Validate integration
        >>> is_valid, issues = integrator.validate_integration()
        >>> print(f"Integration valid: {is_valid}")
    """
    
    def __init__(self,
                 schedule_trip_master: pd.DataFrame,
                 actual_trips_path: Optional[str] = None):
        """
        Initialize the Schedule Trip Integrator.
        
        Args:
            schedule_trip_master (pd.DataFrame): DataFrame containing schedule trip master data.
                Required columns: 'Schedule Number', 'Trip Sequence', 'Route Number',
                'Start Time', 'End Time', 'Start Bus Stop ID', 'End Bus Stop ID'.
                Typically output from ScheduleDataPreprocessor.process_complete().
                This data is generated from GTFS files.
            
            actual_trips_path (Optional[str]): Path to actual trips CSV file.
                Default: None.
                Format: CSV file with actual trip data including durations, speeds, etc.
                Required columns: 'Schedule Number', 'Trip Sequence' (for merging).
                Used to enrich schedule data with actual performance metrics.
        
        Returns:
            None
        
        Example:
            >>> integrator = ScheduleTripIntegrator(
            ...     schedule_trip_master=processed_data,
            ...     actual_trips_path="Data/actual_trips.csv"
            ... )
        """
        self.schedule_trip_master = schedule_trip_master.copy()
        self.actual_trips_path = actual_trips_path

        self.actual_trips = None
        self.integrated_data = None
    
    def load_actual_trips(self) -> None:
        """
        Load actual trips data from CSV file.
        
        Loads actual trip data from the configured path. This data typically contains
        real trip durations, speeds, distances, and other performance metrics that
        can be merged with schedule data.
        
        Args:
            None
        
        Returns:
            None
        
        Raises:
            FileNotFoundError: If actual_trips_path is provided but file not found.
            Exception: If CSV reading fails.
        
        Side Effects:
            Sets self.actual_trips to loaded DataFrame.
            Logs warning if no path provided.
        
        Example:
            >>> integrator = ScheduleTripIntegrator(
            ...     schedule_trip_master=processed_data,
            ...     actual_trips_path="Data/actual_trips.csv"
            ... )
            >>> integrator.load_actual_trips()
            >>> print(f"Loaded {len(integrator.actual_trips)} actual trips")
        """
        if self.actual_trips_path:
            try:
                self.actual_trips = pd.read_csv(self.actual_trips_path)
                logger.info(f"Loaded actual trips: {len(self.actual_trips)} records")
            except Exception as e:
                logger.error(f"Error loading actual trips: {e}")
                raise
        else:
            logger.warning("No actual trips path provided")
    
    def integrate_with_actual_trips(self, 
                                   on_columns: List[str] = None,
                                   merge_strategy: str = 'left') -> pd.DataFrame:
        """
        Integrate schedule data with actual trip data.
        
        Merges schedule trip master with actual trips data using specified columns.
        Supports different merge strategies (left, right, inner, outer).
        Automatically handles missing columns and uses available common columns.
        
        Args:
            on_columns (Optional[List[str]]): List of columns to merge on.
                Default: ['Schedule Number', 'Trip Sequence'].
                Both DataFrames must contain these columns for successful merge.
                If columns missing, function attempts to use available common columns.
            
            merge_strategy (str): Merge strategy to use.
                Default: 'left'.
                Options:
                - 'left': Keep all rows from schedule_trip_master
                - 'right': Keep all rows from actual_trips
                - 'inner': Keep only matching rows
                - 'outer': Keep all rows from both DataFrames
        
        Returns:
            pd.DataFrame: Integrated DataFrame containing merged data.
                Columns: All columns from both DataFrames.
                Column suffixes: '_schedule' for schedule columns, '_actual' for actual columns
                (when duplicate column names exist).
                Rows: Determined by merge_strategy.
        
        Raises:
            ValueError: If actual trips data not loaded.
            ValueError: If no common columns found for merging.
        
        Note:
            - Missing columns are logged as warnings
            - If on_columns not available, function uses available common columns
            - Duplicate column names get suffixes '_schedule' and '_actual'
        
        Example:
            >>> integrator = ScheduleTripIntegrator(
            ...     schedule_trip_master=processed_data,
            ...     actual_trips_path="Data/actual_trips.csv"
            ... )
            >>> integrator.load_actual_trips()
            >>> 
            >>> integrated = integrator.integrate_with_actual_trips(
            ...     on_columns=['Schedule Number', 'Trip Sequence'],
            ...     merge_strategy='left'
            ... )
            >>> 
            >>> print(f"Integrated {len(integrated)} records")
            >>> print(f"Columns: {integrated.columns.tolist()}")
            >>> 
            >>> # Access merged columns
            >>> if 'duration_schedule' in integrated.columns:
            ...     print("Schedule duration available")
            >>> if 'duration_actual' in integrated.columns:
            ...     print("Actual duration available")
        """
        if self.actual_trips is None:
            raise ValueError("Actual trips data not loaded")
        
        if on_columns is None:
            on_columns = ['Schedule Number', 'Trip Sequence']
        
        # Ensure on_columns exist in both DataFrames
        missing_cols_schedule = [c for c in on_columns if c not in self.schedule_trip_master.columns]
        missing_cols_actual = [c for c in on_columns if c not in self.actual_trips.columns]
        
        if missing_cols_schedule:
            logger.warning(f"Missing columns in schedule data: {missing_cols_schedule}")
        if missing_cols_actual:
            logger.warning(f"Missing columns in actual trips: {missing_cols_actual}")
        
        # Create unique IDs for merging if needed
        if len(missing_cols_schedule) > 0 or len(missing_cols_actual) > 0:
            # Try alternative merge keys
            available_cols = [
                c for c in on_columns 
                if c in self.schedule_trip_master.columns and c in self.actual_trips.columns
            ]
            
            if len(available_cols) == 0:
                logger.error("No common columns found for merging")
                raise ValueError("Cannot merge: no common columns")
            
            on_columns = available_cols
            logger.info(f"Using columns for merging: {on_columns}")
        
        # Merge data
        integrated = self.schedule_trip_master.merge(
            self.actual_trips,
            on=on_columns,
            how=merge_strategy,
            suffixes=('_schedule', '_actual')
        )
        
        logger.info(f"Integrated data: {len(integrated)} records")
        self.integrated_data = integrated
        
        return integrated
    
    def add_depot_schedule_info(self, form4_df: pd.DataFrame) -> pd.DataFrame:
        """
        Add depot and schedule type information from Form IV data.
        
        Merges depot and schedule type information from Active Form IV with
        schedule trip master data. This enriches trip data with depot assignment
        and schedule type classification.
        
        Args:
            form4_df (pd.DataFrame): Form IV DataFrame.
                Required columns: 'Schedule No', 'Depot', 'Schedule Type'.
                Typically output from Active Form IV filtering.
        
        Returns:
            pd.DataFrame: DataFrame with depot and schedule type added.
                New columns:
                - 'Depot': Depot name (str, e.g., 'Depot-08')
                - 'Schedule Type': Schedule type (str, e.g., 'Day Out')
                Merged on 'Schedule Number' (left join).
                Missing values: NaN if schedule not found in Form IV.
        
        Raises:
            ValueError: If schedule trip master not available.
        
        Example:
            >>> integrator = ScheduleTripIntegrator(schedule_trip_master=trip_data)
            >>> form4_df = preprocessor.filter_by_depot_and_schedule_type(...)
            >>> 
            >>> enriched = integrator.add_depot_schedule_info(form4_df)
            >>> print(f"Added depot info to {enriched['Depot'].notna().sum()} trips")
            >>> print(f"Depot distribution:")
            >>> print(enriched['Depot'].value_counts())
        """
        if self.schedule_trip_master is None:
            raise ValueError("Schedule trip master not available")
        
        integrated = self.schedule_trip_master.merge(
            form4_df[['Schedule No', 'Depot', 'Schedule Type']].rename(
                columns={'Schedule No': 'Schedule Number'}
            ),
            on='Schedule Number',
            how='left'
        )
        
        logger.info("Added depot and schedule type information")
        return integrated
    
    def classify_schedules_by_dedication(self,
                                       trip_df: pd.DataFrame,
                                       route_prefix: str,
                                       depot_keywords: Optional[List[str]] = None) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        Classify schedules into dedicated and non-dedicated based on route prefix.
        
        A schedule is classified as:
        - Dedicated: All routes served by the schedule start with route_prefix
        - Non-Dedicated: Schedule serves routes starting with route_prefix AND other routes
        - Unexpected: Schedule doesn't serve any routes starting with route_prefix
        
        Depot pullout/pullin trips can be excluded from classification using depot_keywords.
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to classify.
                Required columns: 'Schedule Number', 'Route Number'.
                Optional columns: 'Depot Identifier', 'Start Bus Stop ID', 'End Bus Stop ID'.
            
            route_prefix (str): Route prefix to classify by.
                Examples: 'K-2', '221', 'HSS'.
                Classification checks if routes served start with this prefix.
            
            depot_keywords (Optional[List[str]]): List of depot keywords to exclude from classification.
                Default: None.
                Examples: ['D8', 'F8'] for Depot-08.
                If depot_keywords provided AND 'Depot Identifier' in trip_df:
                - Depot trips matching keywords are excluded from route analysis
                - Helps focus on revenue trips vs depot operations
                Pattern matching: Checks Route Number, Start Bus Stop ID, End Bus Stop ID
        
        Returns:
            Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]: Tuple of:
                dedicated_df: DataFrame with trips from dedicated schedules.
                    Contains only schedules where ALL routes served start with route_prefix.
                
                non_dedicated_df: DataFrame with trips from non-dedicated schedules.
                    Contains schedules serving route_prefix routes AND other routes.
                
                summary_df: DataFrame with classification summary.
                    Columns:
                    - 'Schedule Number': Schedule identifier
                    - 'Depot': Depot name (or 'Unknown')
                    - 'Routes Served': Comma-separated list of routes served
                    - 'Classification': 'Dedicated', 'Non-Dedicated', or 'Unexpected'
        
        Example:
            >>> integrator = ScheduleTripIntegrator(schedule_trip_master=trip_data)
            >>> 
            >>> dedicated, non_dedicated, summary = integrator.classify_schedules_by_dedication(
            ...     trip_df=processed_data,
            ...     route_prefix="K-2",
            ...     depot_keywords=None
            ... )
            >>> 
            >>> print(f"Dedicated schedules: {len(dedicated)}")
            >>> print(f"Non-dedicated schedules: {len(non_dedicated)}")
            >>> print("\nClassification Summary:")
            >>> print(summary.head(10))
            >>> 
            >>> # Filter by depot
            >>> depot_keywords = ['D8']  # For Depot-08
            >>> dedicated_depot, non_dedicated_depot, summary_depot = integrator.classify_schedules_by_dedication(
            ...     trip_df=processed_data,
            ...     route_prefix="K-2",
            ...     depot_keywords=depot_keywords
            ... )
        """
        trip_df = trip_df.copy()
        
        # Get all route variants starting with the prefix
        target_routes = set(
            trip_df["Route Number"]
            .dropna()
            .astype(str)
            .str.strip()
            .unique()
        )
        target_routes = {r for r in target_routes if r.startswith(route_prefix)}
        
        dedicated_list = []
        non_dedicated_list = []
        summary = []
        
        for sched in trip_df["Schedule Number"].unique():
            # Get depot for this schedule
            depot_name = trip_df.loc[
                trip_df["Schedule Number"] == sched, "Depot Identifier"
            ].iloc[0] if "Depot Identifier" in trip_df.columns else None
            
            # Get all trips for this schedule
            sched_trips = trip_df[trip_df["Schedule Number"] == sched]
            
            # Remove depot pullout/pullin trips if depot_keywords provided
            if depot_keywords and depot_name:
                depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
                depot_keyword = f"D{depot_number}"
                
                import re
                pattern = "|".join(re.escape(k) for k in [depot_keyword] + depot_keywords)
                target_cols = ["Route Number", "Start Bus Stop ID", "End Bus Stop ID"]
                
                masks = []
                for col in target_cols:
                    if col in sched_trips.columns:
                        masks.append(sched_trips[col].astype(str).str.contains(pattern, case=False, na=False))
                
                if masks:
                    depot_mask = masks[0]
                    for m in masks[1:]:
                        depot_mask = depot_mask | m
                    sched_trips = sched_trips[~depot_mask]
            
            # Unique routes after removing depot trips
            unique_routes = set(sched_trips["Route Number"].dropna().astype(str).str.strip())
            
            # Classification
            if unique_routes and unique_routes.issubset(target_routes):
                dedicated_list.append(sched)
                status = "Dedicated"
            elif unique_routes & target_routes:  # overlap exists but also has others
                non_dedicated_list.append(sched)
                status = "Non-Dedicated"
            else:
                status = "Unexpected"
            
            summary.append({
                "Schedule Number": sched,
                "Depot": depot_name if depot_name else "Unknown",
                "Routes Served": ", ".join(sorted(unique_routes)) if unique_routes else "None",
                "Classification": status
            })
        
        dedicated_df = trip_df[trip_df["Schedule Number"].isin(dedicated_list)].copy()
        non_dedicated_df = trip_df[trip_df["Schedule Number"].isin(non_dedicated_list)].copy()
        summary_df = pd.DataFrame(summary)
        
        logger.info(f"Dedicated schedules: {len(dedicated_list)}, Non-dedicated: {len(non_dedicated_list)}")
        
        return dedicated_df, non_dedicated_df, summary_df
    
    def tag_full_or_cut_routes(self, trip_df: pd.DataFrame, route_prefix: str) -> pd.DataFrame:
        """
        Tag routes as Full-Route or Cut-Route based on route prefix.
        
        Classifies routes into:
        - Full-Route: Route exactly matches route_prefix (e.g., 'K-2')
        - Cut-Route: Route starts with route_prefix but has additional characters (e.g., 'K-2A', 'K-2 Exp')
        - Other: Route doesn't start with route_prefix
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to tag.
                Required columns: 'Route Number'.
            
            route_prefix (str): Route prefix to classify by.
                Examples: 'K-2', '221', 'HSS'.
                Matching is case-sensitive.
        
        Returns:
            pd.DataFrame: DataFrame with 'Route Type' column added.
                New column:
                - 'Route Type': str, values: 'Full-Route', 'Cut-Route', or 'Other'
                Classification logic:
                - 'Full-Route': Route Number == route_prefix
                - 'Cut-Route': Route Number starts with route_prefix but != route_prefix
                - 'Other': Route Number doesn't start with route_prefix
        
        Example:
            >>> integrator = ScheduleTripIntegrator(schedule_trip_master=trip_data)
            >>> 
            >>> tagged = integrator.tag_full_or_cut_routes(trip_data, route_prefix="K-2")
            >>> 
            >>> print("Route Type Distribution:")
            >>> print(tagged['Route Type'].value_counts())
            >>> 
            >>> full_routes = tagged[tagged['Route Type'] == 'Full-Route']
            >>> cut_routes = tagged[tagged['Route Type'] == 'Cut-Route']
            >>> 
            >>> print(f"Full routes: {len(full_routes)}")
            >>> print(f"Cut routes: {len(cut_routes)}")
        """
        trip_df = trip_df.copy()
        trip_df["Route Number"] = trip_df["Route Number"].astype(str).str.strip()
        
        def classify(route):
            if route == route_prefix:
                return "Full-Route"
            elif route.startswith(route_prefix):
                return "Cut-Route"
            return "Other"
        
        trip_df["Route Type"] = trip_df["Route Number"].apply(classify)
        return trip_df
    
    def get_route_schedules(self, trip_df: pd.DataFrame, route_id: str) -> pd.DataFrame:
        """
        Get all schedules serving a specific route.
        
        Filters trip data to include all schedules that serve trips on routes
        starting with the given route_id. Includes ALL trips from those schedules,
        not just trips on the specified route.
        
        Args:
            trip_df (pd.DataFrame): Trip DataFrame to filter.
                Required columns: 'Schedule Number', 'Route Number'.
            
            route_id (str): Route ID to filter by.
                Examples: 'K-2', '221', 'HSS'.
                Matching checks if Route Number starts with route_id (with variations:
                route_id, route_id_, route_id ).
        
        Returns:
            pd.DataFrame: Filtered DataFrame containing all trips from schedules
                that serve the specified route.
                Columns: All columns from input DataFrame.
                Rows: All trips from schedules serving route_id (including trips on other routes).
                Logic: If a schedule has ANY trip on route_id, ALL trips from that schedule are included.
        
        Example:
            >>> integrator = ScheduleTripIntegrator(schedule_trip_master=trip_data)
            >>> 
            >>> k2_schedules = integrator.get_route_schedules(trip_data, route_id='K-2')
            >>> 
            >>> print(f"Found {k2_schedules['Schedule Number'].nunique()} schedules serving K-2")
            >>> print(f"Total trips: {len(k2_schedules)}")
            >>> print(f"Routes served: {k2_schedules['Route Number'].unique()}")
            >>> # May include K-2, K-2A, and other routes if schedules serve multiple routes
        """
        prefixes = [f'{route_id}_', f'{route_id} ', f'{route_id}']
        
        # Get all trips from schedule_trip_master that start with route_id
        route_trips = trip_df[trip_df['Route Number'].str.startswith(tuple(prefixes), na=False)]
        route_schedules = trip_df[trip_df['Schedule Number'].isin(route_trips['Schedule Number'].unique())]
        
        logger.info(f"Found {route_schedules['Schedule Number'].nunique()} schedules for route {route_id}")
        return route_schedules
    
    def validate_integration(self) -> Tuple[bool, List[str]]:
        """
        Validate integrated data for common data quality issues.
        
        Performs comprehensive validation checks:
        1. Duplicate schedule-trip combinations
        2. Missing critical columns
        3. Data consistency (end time before start time)
        
        Args:
            None
        
        Returns:
            Tuple[bool, List[str]]: Tuple of (is_valid, list_of_issues).
                is_valid (bool): True if no issues found, False otherwise.
                list_of_issues (List[str]): List of issue descriptions.
                    Empty list if validation passes.
                    Examples:
                    - "5 duplicate schedule-trip combinations found"
                    - "Missing critical columns: ['Schedule Number']"
                    - "10 trips have end time before start time"
        
        Note:
            - Validation logs warnings for each issue found
            - Returns True only if all checks pass
            - Checks are performed on self.integrated_data
        
        Example:
            >>> integrator = ScheduleTripIntegrator(...)
            >>> integrator.integrate_with_actual_trips()
            >>> 
            >>> is_valid, issues = integrator.validate_integration()
            >>> 
            >>> if is_valid:
            ...     print("Integration validation passed!")
            ... else:
            ...     print(f"Found {len(issues)} issues:")
            ...     for issue in issues:
            ...         print(f"  - {issue}")
        """
        if self.integrated_data is None:
            return False, ["No integrated data available"]
        
        issues = []
        
        # Check for duplicate schedule-trip combinations
        if 'Schedule Number' in self.integrated_data.columns and 'Trip Sequence' in self.integrated_data.columns:
            duplicates = self.integrated_data.duplicated(subset=['Schedule Number', 'Trip Sequence']).sum()
            if duplicates > 0:
                issues.append(f"{duplicates} duplicate schedule-trip combinations found")
        
        # Check for missing critical columns
        critical_cols = ['Schedule Number', 'Trip Sequence']
        missing_cols = [c for c in critical_cols if c not in self.integrated_data.columns]
        if missing_cols:
            issues.append(f"Missing critical columns: {missing_cols}")
        
        # Check for data consistency
        if 'Start Time' in self.integrated_data.columns and 'End Time' in self.integrated_data.columns:
            invalid_times = (
                pd.to_datetime(self.integrated_data['End Time'], errors='coerce') <
                pd.to_datetime(self.integrated_data['Start Time'], errors='coerce')
            ).sum()
            if invalid_times > 0:
                issues.append(f"{invalid_times} trips have end time before start time")
        
        is_valid = len(issues) == 0
        
        if is_valid:
            logger.info("Integration validation passed")
        else:
            logger.warning(f"Integration validation found {len(issues)} issues")
            for issue in issues:
                logger.warning(f"  - {issue}")
        
        return is_valid, issues
