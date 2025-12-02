"""
Data Analytics Pipeline for Schedule and Trip Data.

This module provides comprehensive analytics capabilities:
- Utilization and Idleness Analysis
- Distance Analysis (Trip, Deadhead, Depot, Interlining)
- Route Analysis and Frequency
- Schedule Classification with thresholds
- Multi-depot Analysis
- Visualization (Gantt charts, plots)
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Set, Tuple, Optional, Union
from datetime import datetime, timedelta
import logging
from math import radians, sin, cos, sqrt, atan2
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.colors as mcolors
import seaborn as sns
import plotly.express as px
import webbrowser

logger = logging.getLogger(__name__)


class UtilizationAnalyzer:
    """
    Analyzer for vehicle utilization and idleness across schedules.
    """
    
    def __init__(self, trip_data: pd.DataFrame):
        """
        Initialize Utilization Analyzer.
        
        Args:
            trip_data: DataFrame with trip data including Schedule Number, Start Time, End Time
        """
        self.trip_data = trip_data.copy()
        
        # Ensure time columns are datetime
        if 'Start Time' in self.trip_data.columns:
            self.trip_data['Start Time'] = pd.to_datetime(self.trip_data['Start Time'], format='%H:%M:%S', errors='coerce')
        if 'End Time' in self.trip_data.columns:
            self.trip_data['End Time'] = pd.to_datetime(self.trip_data['End Time'], format='%H:%M:%S', errors='coerce')
        
        self.utilization_df = None
        self.idleness_df = None
    
    def compute_utilization_per_schedule(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Compute vehicle utilization and idleness rate for each schedule.
        
        Returns:
            Tuple of (utilization_df, idleness_df)
        """
        if self.trip_data.empty:
            logger.warning("No trip data to compute utilization")
            return pd.DataFrame(), pd.DataFrame()
        
        utilization_list = []
        idleness_list = []
        depot_schedules = self.trip_data['Schedule Number'].unique()
        
        for schedule in depot_schedules:
            schedule_data = self.trip_data[self.trip_data['Schedule Number'] == schedule].copy()
            schedule_data = schedule_data.sort_values('Trip Sequence')
            
            starts = schedule_data['Start Time'].copy()
            ends = schedule_data['End Time'].copy()
            
            # Trip durations
            ends_adjusted = ends.where(ends >= starts, ends + timedelta(days=1))
            trip_durations = (ends_adjusted - starts).dt.total_seconds() / 60  # minutes
            
            # Idle durations
            prev_ends = ends.shift(1)
            prev_starts = starts.shift(1)
            prev_ends = prev_ends.where(prev_ends >= prev_starts, prev_ends + timedelta(days=1))
            
            idle_starts = starts.copy()
            idle_starts = idle_starts.where(idle_starts >= prev_ends, idle_starts + timedelta(days=1))
            idle_durations = (idle_starts - prev_ends).dt.total_seconds() / 60
            
            # First trip has no idle
            idle_durations.iloc[0] = 0
            
            # Calculate utilization
            actual_run_time = np.sum(trip_durations)
            total_schedule_duration = np.sum(trip_durations) + np.sum(idle_durations)
            
            utilization_rate = actual_run_time / total_schedule_duration if total_schedule_duration else 0
            
            utilization_list.append({
                'Schedule Number': schedule,
                'Utilization Rate': utilization_rate,
                'Trip Duration (min)': actual_run_time,
                'Idle Duration (min)': np.sum(idle_durations),
                'Total Duration (min)': total_schedule_duration
            })
            
            idleness_list.append({
                'Schedule Number': schedule,
                'Idleness Rate': 1 - utilization_rate
            })
        
        self.utilization_df = pd.DataFrame(utilization_list)
        self.idleness_df = pd.DataFrame(idleness_list)
        
        logger.info(f"Computed utilization for {len(self.utilization_df)} schedules")
        return self.utilization_df, self.idleness_df
    
    def get_summary_statistics(self) -> Dict:
        """
        Get summary statistics for utilization and idleness.
        
        Returns:
            Dictionary with summary statistics
        """
        if self.utilization_df is None:
            self.compute_utilization_per_schedule()
        
        if self.utilization_df.empty:
            return {}
        
        return {
            'util_mean': float(self.utilization_df['Utilization Rate'].mean()),
            'util_median': float(self.utilization_df['Utilization Rate'].median()),
            'util_std': float(self.utilization_df['Utilization Rate'].std()),
            'util_min': {
                'schedule': self.utilization_df.loc[self.utilization_df['Utilization Rate'].idxmin(), 'Schedule Number'],
                'rate': float(self.utilization_df['Utilization Rate'].min())
            },
            'util_max': {
                'schedule': self.utilization_df.loc[self.utilization_df['Utilization Rate'].idxmax(), 'Schedule Number'],
                'rate': float(self.utilization_df['Utilization Rate'].max())
            },
            'idle_mean': float(self.idleness_df['Idleness Rate'].mean()),
            'idle_median': float(self.idleness_df['Idleness Rate'].median()),
        }
    
    def compute_hourly_utilization(self) -> pd.DataFrame:
        """
        Compute hourly vehicle utilization.
        
        Returns:
            DataFrame with hourly utilization counts
        """
        if self.trip_data.empty:
            return pd.DataFrame()
        
        vehicle_count = self.trip_data['Schedule Number'].nunique()
        hours = list(range(24))
        hourly_utilization = {hour: set() for hour in hours}
        
        for _, row in self.trip_data.iterrows():
            vehicle_id = row['Schedule Number']
            start_hour = row['Start Time'].hour
            end_hour = row['End Time'].hour
            
            for hour in range(start_hour, end_hour + 1):
                hourly_utilization[hour].add(vehicle_id)
        
        hourly_data = []
        for hour in hours:
            active_count = len(hourly_utilization[hour])
            idle_count = vehicle_count - active_count
            hourly_data.append({
                'Hour': hour,
                'Active Vehicles': active_count,
                'Idle Vehicles': idle_count,
                'Total Vehicles': vehicle_count
            })
        
        return pd.DataFrame(hourly_data)


class DistanceAnalyzer:
    """
    Analyzer for distance calculations including trip, deadhead, depot, and interlining distances.
    """
    
    def __init__(self, trip_data: pd.DataFrame, depot_coordinates: Optional[Tuple[float, float]] = None):
        """
        Initialize Distance Analyzer.
        
        Args:
            trip_data: DataFrame with trip data including coordinates
            depot_coordinates: Optional tuple of (depot_lat, depot_lon)
        """
        self.trip_data = trip_data.copy()
        self.depot_coordinates = depot_coordinates
        
        # Validate required columns
        required_cols = ['start_lat', 'start_lon', 'end_lat', 'end_lon']
        missing_cols = [c for c in required_cols if c not in self.trip_data.columns]
        if missing_cols:
            logger.warning(f"Missing coordinate columns: {missing_cols}")
    
    @staticmethod
    def haversine(lat1: float, lon1: float, lat2: float, lon2: float, R: float = 6371.0) -> float:
        """
        Calculate great-circle distance using Haversine formula.
        
        Args:
            lat1, lon1, lat2, lon2: Coordinates in decimal degrees
            R: Earth's radius in km
        
        Returns:
            Distance in kilometers
        """
        lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = sin(dlat / 2)**2 + cos(lat1) * cos(lat2) * sin(dlon / 2)**2
        c = 2 * atan2(sqrt(a), sqrt(1 - a))
        return R * c
    
    @staticmethod
    def haversine_vectorized(lat1: np.ndarray, lon1: np.ndarray, 
                             lat2: np.ndarray, lon2: np.ndarray, R: float = 6371.0) -> np.ndarray:
        """
        Vectorized Haversine distance calculation.
        
        Args:
            lat1, lon1, lat2, lon2: Coordinate arrays
            R: Earth's radius in km
        
        Returns:
            Distance array in kilometers
        """
        lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = np.sin(dlat / 2)**2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2)**2
        c = 2 * np.arcsin(np.sqrt(a))
        return R * c
    
    def compute_trip_distances(self) -> pd.DataFrame:
        """
        Compute trip distances for all trips.
        
        Returns:
            DataFrame with trip distances added
        """
        trip_data = self.trip_data.copy()
        
        trip_data['Trip Distance (km)'] = trip_data.apply(
            lambda row: self.haversine(
                row['start_lat'], row['start_lon'],
                row['end_lat'], row['end_lon']
            ),
            axis=1
        )
        
        return trip_data
    
    def compute_depot_distances(self) -> pd.DataFrame:
        """
        Compute depot pull-out and pull-in distances.
        
        Returns:
            DataFrame with depot distances added
        """
        if self.depot_coordinates is None:
            logger.warning("No depot coordinates provided, skipping depot distance calculation")
            return self.trip_data.copy()
        
        trip_data = self.trip_data.copy()
        depot_lat, depot_lon = self.depot_coordinates
        
        trip_data['Pull Out Distance (km)'] = trip_data.apply(
            lambda row: self.haversine(
                depot_lat, depot_lon,
                row['start_lat'], row['start_lon']
            ),
            axis=1
        )
        
        trip_data['Pull In Distance (km)'] = trip_data.apply(
            lambda row: self.haversine(
                row['end_lat'], row['end_lon'],
                depot_lat, depot_lon
            ),
            axis=1
        )
        
        return trip_data
    
    def compute_interlining_distances(self) -> Dict[str, float]:
        """
        Compute interlining distances between consecutive trips in schedules.
        
        Returns:
            Dictionary mapping schedule numbers to interlining distances
        """
        trip_data = self.trip_data.copy()
        trip_data = trip_data.sort_values(['Schedule Number', 'Trip Sequence'])
        
        schedule_interlining = {}
        
        for schedule in trip_data['Schedule Number'].unique():
            schedule_trips = trip_data[trip_data['Schedule Number'] == schedule].copy()
            
            if len(schedule_trips) <= 1:
                schedule_interlining[schedule] = 0.0
                continue
            
            interlining_distance = 0.0
            for i in range(len(schedule_trips) - 1):
                current_trip = schedule_trips.iloc[i]
                next_trip = schedule_trips.iloc[i + 1]
                
                distance = self.haversine(
                    current_trip['end_lat'], current_trip['end_lon'],
                    next_trip['start_lat'], next_trip['start_lon']
                )
                interlining_distance += distance
            
            schedule_interlining[schedule] = interlining_distance
        
        logger.info(f"Computed interlining distances for {len(schedule_interlining)} schedules")
        return schedule_interlining
    
    def compute_schedule_distance_summary(self) -> pd.DataFrame:
        """
        Compute comprehensive distance summary for each schedule.
        
        Returns:
            DataFrame with distance metrics per schedule
        """
        trip_data = self.compute_trip_distances()
        
        if self.depot_coordinates:
            trip_data = self.compute_depot_distances()
        
        interlining_distances = self.compute_interlining_distances()
        
        schedule_summary = []
        
        for schedule in trip_data['Schedule Number'].unique():
            schedule_trips = trip_data[trip_data['Schedule Number'] == schedule]
            
            # Identify depot trips
            depot_pattern = r'^D\d+|^F\d+'
            depot_trips = schedule_trips[
                schedule_trips['Start Bus Stop ID'].astype(str).str.match(depot_pattern, na=False) |
                schedule_trips['End Bus Stop ID'].astype(str).str.match(depot_pattern, na=False)
            ]
            non_depot_trips = schedule_trips[
                ~schedule_trips['Start Bus Stop ID'].astype(str).str.match(depot_pattern, na=False) &
                ~schedule_trips['End Bus Stop ID'].astype(str).str.match(depot_pattern, na=False)
            ]
            
            summary = {
                'Schedule Number': schedule,
                'Total Trips': len(schedule_trips),
                'Depot Trips': len(depot_trips),
                'Non-Depot Trips': len(non_depot_trips),
                'Trip Distance (km)': non_depot_trips['Trip Distance (km)'].sum() if 'Trip Distance (km)' in non_depot_trips.columns else 0,
                'Interlining Distance (km)': interlining_distances.get(schedule, 0.0),
            }
            
            if 'Pull Out Distance (km)' in trip_data.columns:
                summary['Pull Out Distance (km)'] = depot_trips['Pull Out Distance (km)'].sum()
                summary['Pull In Distance (km)'] = depot_trips['Pull In Distance (km)'].sum()
            
            schedule_summary.append(summary)
        
        return pd.DataFrame(schedule_summary)
    
    def build_distance_matrix(self) -> Dict[str, Dict[str, float]]:
        """
        Build distance matrix between all unique stops.
        
        Returns:
            Dictionary mapping stop IDs to dictionaries of distances to other stops.
            Format: {stop_id: {stop_id: distance_km}}
        """
        # Get unique stops with coordinates
        stops = set()
        stop_coords = {}
        
        # Collect all stops from trip data
        for _, row in self.trip_data.iterrows():
            start_id = str(row.get('Start Bus Stop ID', ''))
            end_id = str(row.get('End Bus Stop ID', ''))
            
            if start_id and not pd.isna(row.get('start_lat')):
                stops.add(start_id)
                if start_id not in stop_coords:
                    stop_coords[start_id] = (row['start_lat'], row['start_lon'])
            
            if end_id and not pd.isna(row.get('end_lat')):
                stops.add(end_id)
                if end_id not in stop_coords:
                    stop_coords[end_id] = (row['end_lat'], row['end_lon'])
        
        # Build distance matrix
        distance_matrix = {}
        for stop1 in stops:
            if stop1 not in distance_matrix:
                distance_matrix[stop1] = {}
            for stop2 in stops:
                if stop1 in stop_coords and stop2 in stop_coords:
                    dist = self.haversine(
                        stop_coords[stop1][0], stop_coords[stop1][1],
                        stop_coords[stop2][0], stop_coords[stop2][1]
                    )
                    distance_matrix[stop1][stop2] = dist
        
        logger.info(f"Distance matrix built with {len(stops)} stops")
        return distance_matrix


class RouteAnalyzer:
    """
    Analyzer for route-level analysis including frequency and timetable generation.
    """
    
    def __init__(self, trip_data: pd.DataFrame):
        """
        Initialize Route Analyzer.
        
        Args:
            trip_data: DataFrame with trip data
        """
        self.trip_data = trip_data.copy()
    
    def compute_route_frequency(self, route_prefix: str = None) -> pd.DataFrame:
        """
        Compute frequency analysis for routes.
        
        Args:
            route_prefix: Optional route prefix to filter by
        
        Returns:
            DataFrame with frequency statistics
        """
        trip_data = self.trip_data.copy()
        
        if route_prefix:
            trip_data = trip_data[trip_data['Route Number'].astype(str).str.startswith(route_prefix, na=False)]
        
        # Create timetable structure
        timetable = trip_data.melt(
            id_vars=['Schedule Number', 'Trip Sequence', 'Direction', 'Route Number'],
            value_vars=['Start Time', 'End Time'],
            var_name='StopType',
            value_name='Time'
        )
        
        # Map stop types to actual stop IDs
        timetable.loc[timetable['StopType'] == 'Start Time', 'Stop'] = trip_data['Start Bus Stop ID'].values
        timetable.loc[timetable['StopType'] == 'End Time', 'Stop'] = trip_data['End Bus Stop ID'].values
        
        # Convert to datetime
        timetable['Time'] = pd.to_datetime(timetable['Time'])
        
        # Compute frequency for each stop-direction combination
        frequency_list = []
        
        for stop in timetable['Stop'].dropna().unique():
            for direction in timetable['Direction'].dropna().unique():
                stop_timetable = timetable[
                    (timetable['Stop'] == stop) & 
                    (timetable['Direction'] == direction)
                ].copy()
                
                if len(stop_timetable) < 2:
                    continue
                
                stop_timetable = stop_timetable.sort_values('Time')
                time_diffs = stop_timetable['Time'].diff().dt.total_seconds() / 60  # minutes
                time_diffs = time_diffs[time_diffs > 0]  # Remove first NaN
                
                if len(time_diffs) == 0:
                    continue
                
                avg_frequency = time_diffs.mean()
                min_frequency = time_diffs.min()
                max_frequency = time_diffs.max()
                
                frequency_list.append({
                    'Stop': stop,
                    'Direction': direction,
                    'Average Frequency (min)': avg_frequency,
                    'Min Frequency (min)': min_frequency,
                    'Max Frequency (min)': max_frequency,
                    'Trip Count': len(stop_timetable)
                })
        
        return pd.DataFrame(frequency_list)
    
    def generate_timetable(self, route_prefix: str = None) -> pd.DataFrame:
        """
        Generate timetable structure for routes.
        
        Args:
            route_prefix: Optional route prefix to filter by
        
        Returns:
            DataFrame with timetable structure
        """
        trip_data = self.trip_data.copy()
        
        if route_prefix:
            trip_data = trip_data[trip_data['Route Number'].astype(str).str.startswith(route_prefix, na=False)]
        
        # Create timetable
        timetable = trip_data.melt(
            id_vars=['Schedule Number', 'Trip Sequence', 'Direction', 'Route Number'],
            value_vars=['Start Time', 'End Time'],
            var_name='StopType',
            value_name='Time'
        )
        
        # Map stops
        timetable.loc[timetable['StopType'] == 'Start Time', 'Stop'] = trip_data['Start Bus Stop ID'].values
        timetable.loc[timetable['StopType'] == 'End Time', 'Stop'] = trip_data['End Bus Stop ID'].values
        
        # Format time
        timetable['Time'] = pd.to_datetime(timetable['Time']).dt.strftime('%H:%M')
        
        # Pivot to wide format
        timetable_wide = timetable.pivot_table(
            index=['Schedule Number', 'Trip Sequence', 'Direction', 'Route Number'],
            columns='Stop',
            values='Time',
            aggfunc='first'
        ).reset_index()
        
        return timetable_wide


class ScheduleClassifier:
    """
    Classifier for schedules based on route dedication with threshold support.
    """
    
    def __init__(self, trip_data: pd.DataFrame):
        """
        Initialize Schedule Classifier.
        
        Args:
            trip_data: DataFrame with trip data
        """
        self.trip_data = trip_data.copy()
    
    def classify_by_dedication(self, 
                               route_prefix: str,
                               threshold: float = 0.75,
                               depot_keywords: Optional[List[str]] = None) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        Classify schedules by dedication to a route prefix.
        
        Args:
            route_prefix: Route prefix to classify by
            threshold: Minimum percentage of target routes to be considered dedicated (default: 0.75)
            depot_keywords: Optional list of depot keywords to exclude
        
        Returns:
            Tuple of (dedicated_df, non_dedicated_df, summary_df)
        """
        trip_data = self.trip_data.copy()
        
        # Remove depot trips if keywords provided
        if depot_keywords:
            import re
            pattern = "|".join(re.escape(k) for k in depot_keywords)
            target_cols = ["Route Number", "Start Bus Stop ID", "End Bus Stop ID"]
            
            masks = []
            for col in target_cols:
                if col in trip_data.columns:
                    masks.append(trip_data[col].astype(str).str.contains(pattern, case=False, na=False))
            
            if masks:
                depot_mask = masks[0]
                for m in masks[1:]:
                    depot_mask = depot_mask | m
                trip_data = trip_data[~depot_mask]
        
        dedicated_list = []
        non_dedicated_list = []
        summary = []
        
        for schedule in trip_data['Schedule Number'].unique():
            schedule_trips = trip_data[trip_data['Schedule Number'] == schedule]
            route_numbers = schedule_trips['Route Number'].dropna().astype(str).str.strip().tolist()

            # Calculate percentage of target routes
            #target_routes = schedule_trips[schedule_trips['Route Number'].astype(str).str.startswith(route_prefix, na=False)]['Route Number'].dropna().tolist()
            target_routes = schedule_trips[schedule_trips['Route Number'] == route_prefix]['Route Number'].dropna().tolist()
            
            total_routes = len(route_numbers)
            
            if total_routes == 0:
                percent_target = 0.0
            else:
                percent_target = len(target_routes) / total_routes
            
            if percent_target >= threshold:
                dedicated_list.append(schedule)
                status = "Dedicated"
            elif percent_target > 0:
                non_dedicated_list.append(schedule)
                status = "Non-Dedicated"
            else:
                status = "Other"
            
            summary.append({
                'Schedule Number': schedule,
                'Routes Served': ', '.join(sorted(set(route_numbers))) if route_numbers else "None",
                'Target Routes': ', '.join(sorted(set(target_routes))) if target_routes else "None",
                'Percent Target Routes': round(percent_target * 100, 2),
                'Classification': status,
                'Depot': schedule_trips['Depot Identifier'].unique()[0],
                'Schedule Type': schedule_trips['Schedule Type Identifier'].unique()[0]
            })
        
        dedicated_df = self.trip_data[self.trip_data['Schedule Number'].isin(dedicated_list)].copy()
        non_dedicated_df = self.trip_data[self.trip_data['Schedule Number'].isin(non_dedicated_list)].copy()
        summary_df = pd.DataFrame(summary)
        
        logger.info(f"Dedicated schedules: {len(dedicated_list)}, Non-dedicated: {len(non_dedicated_list)}")
        
        return dedicated_df, non_dedicated_df, summary_df


class VisualizationEngine:
    """
    Visualization engine for generating charts and plots.
    """
    
    def __init__(self, trip_data: pd.DataFrame):
        """
        Initialize Visualization Engine.
        
        Args:
            trip_data: DataFrame with trip data
        """
        self.trip_data = trip_data.copy()
    
    def plot_gantt_chart(self, 
                     output_file: str = None,
                     color_by: str = 'Schedule Number',
                     height: int = None,
                     time_format: str = "%Y-%m-%d %H:%M:%S") -> None:
        """
        Generate an interactive Gantt chart of schedule trips using Plotly.

        Args:
            output_file (str, optional): Path to save the chart as an HTML file. 
                                            If None, the chart is shown interactively.
            color_by (str, optional): Column to use for coloring bars. 
                                        Default is 'Schedule Number'.
            height (int, optional): Chart height in pixels. If None, auto-calculated.
            time_format (str, optional): Expected datetime format for Start/End Time.

        Raises:
            ValueError: If required columns are missing.
        """

        # --- Validate and copy data ---
        if not hasattr(self, "trip_data") or self.trip_data is None or self.trip_data.empty:
            raise ValueError("Trip data not found or empty. Please load trip data first.")

        trip_data = self.trip_data.copy()

        # --- Required columns check ---
        required_cols = ["Schedule Number", "Trip Sequence", "Start Time", "End Time"]
        for col in required_cols:
            if col not in trip_data.columns:
                raise ValueError(f"Missing required column: '{col}' in trip data")

        # --- Time conversion (robust) ---
        for t_col in ["Start Time", "End Time"]:
            if not pd.api.types.is_datetime64_any_dtype(trip_data[t_col]):
                trip_data[t_col] = pd.to_datetime(
                    trip_data[t_col],
                    format=time_format,
                    errors='coerce'
                )
        trip_data = trip_data.dropna(subset=["Start Time", "End Time"])

        if trip_data.empty:
            raise ValueError("No valid trips found after parsing Start/End times.")

        # --- Create combined Y-axis (Depot + Schedule) if available ---
        if 'Depot Identifier' in trip_data.columns:
            trip_data['Depot-Schedule'] = (
                trip_data['Depot Identifier'].astype(str).str.strip() + 
                ' | ' + 
                trip_data['Schedule Number'].astype(str).str.strip()
            )
            y_axis = 'Depot-Schedule'
        else:
            y_axis = 'Schedule Number'

        # --- Sort by schedule and trip sequence ---
        trip_data = trip_data.sort_values(['Schedule Number', 'Trip Sequence'])
        schedules_sorted = trip_data[y_axis].unique()

        # --- Choose color column safely ---
        if color_by not in trip_data.columns:
            logger.warning(f"'{color_by}' not found in data. Defaulting to 'Schedule Number'.")
            color_by = 'Schedule Number'

        # --- Define hover information dynamically ---
        default_hover = [
            'Schedule Number', 'Trip Sequence', 'Route Number',
            'Direction', 'Start Bus Stop ID', 'End Bus Stop ID',
            'Start Time', 'End Time'
        ]
        hover_data = [c for c in default_hover if c in trip_data.columns]

        # --- Build Gantt chart ---
        fig = px.timeline(
            trip_data,
            x_start='Start Time',
            x_end='End Time',
            y=y_axis,
            color=color_by,
            hover_data=hover_data
        )

        # --- Improve axis ordering & layout ---
        fig.update_yaxes(
            title=y_axis.replace('_', ' ').title(),
            categoryorder='array',
            categoryarray=schedules_sorted,
            type='category'
        )
        fig.update_xaxes(
            title='Time',
            tickformat='%H:%M\n%b %d',
            showgrid=True
        )

        # --- Adaptive chart height ---
        if height is None:
            height = min(max(600, len(schedules_sorted) * 35), 6000)

        # --- Enhance layout ---
        fig.update_layout(
            title=dict(
                text='Gantt Chart of Trips by Schedule',
                x=0.5,
                xanchor='center',
                font=dict(size=20, family='Arial Black')
            ),
            height=height,
            bargap=0.2,
            legend_title=color_by.replace('_', ' ').title(),
            hoverlabel=dict(bgcolor="white", font_size=12),
            margin=dict(l=100, r=40, t=80, b=60),
            template='plotly_white'
        )

        # --- Output ---
        if output_file:
            fig.write_html(output_file, include_plotlyjs='cdn', full_html=True)
            logger.info(f"Gantt chart saved to {output_file}")
            webbrowser.open(output_file)
        else:
            fig.show()
    
    def plot_utilization_charts(self, utilization_df: pd.DataFrame, output_dir: str = None) -> None:
        """
        Plot utilization analysis charts.
        
        Args:
            utilization_df: DataFrame with utilization data
            output_dir: Optional directory to save plots
        """
        if utilization_df.empty:
            logger.warning("No utilization data to plot")
            return
        
        # Box plot with swarm plot
        plt.figure(figsize=(12, 6))
        sns.boxplot(x='Utilization Rate', data=utilization_df, color='skyblue', orient='h')
        sns.swarmplot(x='Utilization Rate', data=utilization_df, color='black', alpha=0.6, size=4, orient='h')
        plt.axvline(utilization_df['Utilization Rate'].mean(), color='red', linestyle='--', label='Mean')
        plt.title('Vehicle Utilization Rate Across Schedules')
        plt.xlabel('Utilization Rate')
        plt.legend()
        plt.tight_layout()
        
        if output_dir:
            plt.savefig(f"{output_dir}/utilization_boxplot.png", dpi=300, bbox_inches='tight')
        plt.show()
        
        # Histogram
        plt.figure(figsize=(10, 5))
        sns.histplot(utilization_df['Utilization Rate'], bins=20, kde=True, color='skyblue')
        plt.axvline(utilization_df['Utilization Rate'].mean(), color='red', linestyle='--', label='Mean')
        plt.title('Distribution of Vehicle Utilization Rate')
        plt.xlabel('Utilization Rate')
        plt.ylabel('Number of Schedules')
        plt.legend()
        plt.tight_layout()
        
        if output_dir:
            plt.savefig(f"{output_dir}/utilization_histogram.png", dpi=300, bbox_inches='tight')
        plt.show()


class MultiDepotAnalyzer:
    """
    Analyzer for multi-depot analysis.
    """
    
    def __init__(self, trip_data: pd.DataFrame):
        """
        Initialize Multi-Depot Analyzer.
        
        Args:
            trip_data: DataFrame with trip data including depot information
        """
        self.trip_data = trip_data.copy()
        self.depot_summary = pd.DataFrame()
    
    def compute_depot_summary(self) -> pd.DataFrame:
        """
        Compute summary statistics for each depot.
        
        Returns:
            DataFrame with depot summary
        """
        if 'Depot Identifier' not in self.trip_data.columns:
            logger.warning("No depot identifier found in data")
            return pd.DataFrame()
        
        summary_list = []
        
        for depot in self.trip_data['Depot Identifier'].unique():
            depot_data = self.trip_data[self.trip_data['Depot Identifier'] == depot]
            summary = {
                'Depot': depot,
                'Total Schedules': depot_data['Schedule Number'].nunique(),
                'Total Trips': len(depot_data),
                'Total Routes': depot_data['Route Number'].nunique(),
                'Unique Stops': pd.concat([
                    depot_data['Start Bus Stop ID'],
                    depot_data['End Bus Stop ID']
                ]).nunique(),
                'General Shift Trips': depot_data[depot_data['Schedule Type Identifier'] == 'General Shift'].shape[0],
                'Night Service Trips': depot_data[depot_data['Schedule Type Identifier'] == 'Night Service'].shape[0],
                'Day Out Trips': depot_data[depot_data['Schedule Type Identifier'] == 'Day Out'].shape[0],
                'Night Out Trips': depot_data[depot_data['Schedule Type Identifier'] == 'Night Out'].shape[0],
                'Late General Shift Trips': depot_data[depot_data['Schedule Type Identifier'] == 'Late General Shift'].shape[0],
            }
            
            if 'Trip Duration (min)' in depot_data.columns:
                summary['Avg Trip Duration (min)'] = depot_data['Trip Duration (min)'].mean()
                summary['Total Duration (min)'] = depot_data['Trip Duration (min)'].sum()
            
            summary_list.append(summary)
        
        self.depot_summary = pd.DataFrame(summary_list)
        return self.depot_summary


class DataAnalyticsPipeline:
    """
    Main data analytics pipeline combining all analytics capabilities.
    """
    
    def __init__(self, trip_data: pd.DataFrame, depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None):
        """
        Initialize Data Analytics Pipeline.
        
        Args:
            trip_data: DataFrame with trip data
            depot_coordinates: Optional dictionary mapping depot names to (lat, lon) tuples
        """
        self.trip_data = trip_data.copy()
        self.depot_coordinates = depot_coordinates or {}
        
        # Initialize analyzers
        self.utilization_analyzer = UtilizationAnalyzer(self.trip_data)
        self.distance_analyzer = DistanceAnalyzer(self.trip_data)
        self.route_analyzer = RouteAnalyzer(self.trip_data)
        self.schedule_classifier = ScheduleClassifier(self.trip_data)
        self.visualization_engine = VisualizationEngine(self.trip_data)
        self.multi_depot_analyzer = MultiDepotAnalyzer(self.trip_data)
    
    def run_complete_analysis(self,
                              route_prefix: Optional[str] = None,
                              classification_threshold: float = 0.75,
                              generate_plots: bool = True,
                              output_dir: Optional[str] = None) -> Dict:
        """
        Run complete analytics pipeline.
        
        Args:
            route_prefix: Optional route prefix for filtering
            classification_threshold: Threshold for schedule classification
            generate_plots: Whether to generate visualizations
            output_dir: Optional directory for saving outputs
        
        Returns:
            Dictionary with all analysis results

        Example:
            >>> pipeline = DataAnalyticsPipeline(trip_data)
            >>> results = pipeline.run_complete_analysis(
            ...     route_prefix="K-2",
            ...     classification_threshold=0.75,
            ...     generate_plots=True,
            ...     output_dir="outputs"
            ... )
            >>> print(results)
        """
        results = {}
        
        # Utilization Analysis
        logger.info("Running utilization analysis...")
        util_df, idle_df = self.utilization_analyzer.compute_utilization_per_schedule()
        results['utilization'] = {
            'utilization_df': util_df,
            'idleness_df': idle_df,
            'summary': self.utilization_analyzer.get_summary_statistics(),
            'hourly': self.utilization_analyzer.compute_hourly_utilization()
        }
        
        # Distance Analysis
        logger.info("Running distance analysis...")
        # Set depot coordinates if available
        if 'Depot Identifier' in self.trip_data.columns:
            depot = self.trip_data['Depot Identifier'].iloc[0]
            if depot in self.depot_coordinates:
                self.distance_analyzer.depot_coordinates = self.depot_coordinates[depot]
        
        results['distance'] = {
            'schedule_summary': self.distance_analyzer.compute_schedule_distance_summary(),
            'interlining_distances': self.distance_analyzer.compute_interlining_distances()
        }
        
        # Route Analysis
        if route_prefix:
            logger.info(f"Running route analysis for {route_prefix}...")
            results['route'] = {
                'frequency': self.route_analyzer.compute_route_frequency(route_prefix),
                'timetable': self.route_analyzer.generate_timetable(route_prefix)
            }
        
        # Schedule Classification
        if route_prefix:
            logger.info("Running schedule classification...")
            dedicated_df, non_dedicated_df, summary_df = self.schedule_classifier.classify_by_dedication(
                route_prefix, threshold=classification_threshold
            )
            results['classification'] = {
                'dedicated_schedules': dedicated_df,
                'non_dedicated_schedules': non_dedicated_df,
                'summary': summary_df
            }
        
        # Multi-Depot Analysis
        logger.info("Running multi-depot analysis...")
        results['multi_depot'] = {
            'depot_summary': self.multi_depot_analyzer.compute_depot_summary()
        }
        
        # Visualizations
        if generate_plots:
            logger.info("Generating visualizations...")
            if output_dir:
                import os
                os.makedirs(output_dir, exist_ok=True)
            
            # Gantt chart
            gantt_file = f"{output_dir}/gantt_chart.html" if output_dir else None
            self.visualization_engine.plot_gantt_chart(output_file=gantt_file)
            
            # Utilization charts
            if not util_df.empty:
                self.visualization_engine.plot_utilization_charts(util_df, output_dir)
        
        logger.info("Complete analytics pipeline finished")
        return results

