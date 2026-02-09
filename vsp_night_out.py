#!/usr/bin/env python3
"""
VSP Night Out Optimization Script - Alternate MIP Formulation

Implements the Alternate MIP Formulation for Vehicle Scheduling Problem (VSP)
specifically for Night Out schedules. This formulation uses trip duplication
to model two time horizons while ensuring each trip is served exactly once.

Key Features:
- Trip duplication: Original trips T_1...T_n and copies T_{n+1}...T_{2n}
- Variable k represents terminal stop locations (depots), not vehicles
- MTZ-like constraints for sequencing and rotation duration bounds
- Minimizes total cost (operating + deadhead + fixed)

Usage:
    # Basic usage (fleet size = number of schedules)
    python vsp_night_out.py --depot 08
    
    # With custom rotation hours
    python vsp_night_out.py --depot 52 --max-rotation-hours 12
    
    # With solver output visible
    python vsp_night_out.py --depot 08 --solver-output
    
    # With custom fleet size (overrides automatic calculation)
    python vsp_night_out.py --depot 08 --fleet-size 10
    
    # With all custom parameters
    python vsp_night_out.py --depot 52 --max-rotation-hours 12 --operating-cost 80 --fixed-cost 16000 --avg-speed 60

Note:
    - Depot input: depot number (e.g., 08, 52)
    - Schedule type: Fixed to "Night Out"
    - Fleet size: Automatically set to number of schedules (unless --fleet-size is specified)
    - Distance matrix: Loads from Depot-{number}-Distance-Matrix.parquet if available, otherwise computes
    - Uses existing pipelines for data loading and preprocessing
    - All outputs are saved to 'vsp-output/night-out/' folder automatically
"""

import sys
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Set
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from collections import defaultdict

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

# Add ts-vsp root to path
sys.path.insert(0, str(Path(__file__).parent))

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


class NightOutVSPSolver:
    """
    Night Out VSP Solver using Alternate MIP Formulation.
    
    Implements the Alternate MIP Formulation from the Night_Out_Model.pdf:
    - Duplicates trips: T_1...T_n (original) and T_{n+1}...T_{2n} (copies)
    - Variable k represents terminal stop locations (depots)
    - Decision variables: x_{ij}^k (arc selection) and z_i (end of service time)
    - Constraints: trip coverage, flow balance, sequencing, rotation bounds
    - Objective: minimize total cost
    
    Attributes:
        trip_data: DataFrame with trip data
        depot_name: Depot name (e.g., "Depot-08")
        depot_coordinates: Dictionary mapping depot names to (lat, lon)
        distance_matrix: Nested dictionary {stop_id: {stop_id: distance_km}}
        max_rotation_hours: Maximum rotation duration in hours
        operating_cost_multiplier: Cost per km for operating trips
        fixed_cost_multiplier: Fixed cost per vehicle
        avg_speed: Average speed for deadhead calculations (km/h)
    """
    
    def __init__(self,
                 trip_data: pd.DataFrame,
                 depot_name: str,
                 depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None,
                 distance_matrix: Optional[Dict[str, Dict[str, float]]] = None,
                 max_rotation_hours: float = 12.0,
                 operating_cost_multiplier: float = 80.0,
                 fixed_cost_multiplier: float = 16000.0,
                 avg_speed: float = 60.0,
                 max_dist_zero_time: float = 1.5,
                 enable_idle_arcs: bool = True,
                 max_waiting_time_minutes: Optional[float] = None,
                 idle_penalty_per_minute: float = 0.0,
                 enable_waiting_states: bool = False,
                 waiting_state_penalty_per_minute: float = 0.0,
                 early_pullin_penalty: Optional[float] = None,
                 early_pullin_threshold_minutes: float = 60.0):
        """
        Initialize Night Out VSP Solver.
        
        Args:
            trip_data: DataFrame with trip data. Required columns:
                - Schedule Number, Trip Sequence
                - Start Time, End Time
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon
            depot_name: Depot name (e.g., "Depot-08")
            depot_coordinates: Dictionary mapping depot names to (lat, lon) tuples
            distance_matrix: Optional pre-computed distance matrix
                Format: {stop_id: {stop_id: distance_km}}
            max_rotation_hours: Maximum rotation duration in hours (H in the formulation)
            operating_cost_multiplier: Cost per km for operating trips
            fixed_cost_multiplier: Fixed cost per vehicle
            avg_speed: Average speed for deadhead calculations (km/h)
            max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead
            enable_idle_arcs: If True, add idle continuation arcs for vehicles waiting at same location
            max_waiting_time_minutes: Maximum waiting time allowed for idle arcs (None = no limit)
            idle_penalty_per_minute: Cost penalty per minute of waiting/idle time (0 = free waiting)
            enable_waiting_states: If True, add explicit waiting states per location (Option B, fallback to Option A)
            waiting_state_penalty_per_minute: Cost penalty per minute for waiting states (0 = free waiting)
            early_pullin_penalty: Penalty for vehicles returning to depot early (None = no penalty, auto-calculated if None)
            early_pullin_threshold_minutes: Minutes before end of horizon to consider "early" (default: 60.0)
        """
        if not SCIP_AVAILABLE:
            raise ImportError("pyscipopt is required for VSP optimization. Install with: pip install pyscipopt")
        
        self.trip_data = trip_data.copy()
        self.depot_name = depot_name
        self.depot_coordinates = depot_coordinates or {}
        self.distance_matrix = distance_matrix or {}
        self.max_rotation_hours = max_rotation_hours
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_dist_zero_time = max_dist_zero_time
        self.enable_idle_arcs = enable_idle_arcs
        self.max_waiting_time_minutes = max_waiting_time_minutes
        self.idle_penalty_per_minute = idle_penalty_per_minute
        self.enable_waiting_states = enable_waiting_states
        self.waiting_state_penalty_per_minute = waiting_state_penalty_per_minute
        self.early_pullin_penalty = early_pullin_penalty
        self.early_pullin_threshold_minutes = early_pullin_threshold_minutes
        
        # Calculate end of planning horizon (max end time of all trips)
        # This will be computed after trips are prepared
        self.planning_horizon_end = None
        
        # Ensure time columns are datetime
        if 'Start Time' in self.trip_data.columns:
            self.trip_data['Start Time'] = pd.to_datetime(self.trip_data['Start Time'])
        if 'End Time' in self.trip_data.columns:
            self.trip_data['End Time'] = pd.to_datetime(self.trip_data['End Time'])
        
        # Extract depot number for node identification
        depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
        self.depot_node = f"D{depot_number}"
        
        # Initialize road network engine (lazy loading)
        self.road_network_engine = None
        
        # Generate distance matrix if not provided
        if not self.distance_matrix:
            self._build_distance_matrix()
        
        # Prepare trips for optimization
        self.trips = self._prepare_trips()
        self.n_trips = len(self.trips)
        
        # Calculate end of planning horizon (max end time of all trips)
        if self.trips:
            self.planning_horizon_end = max(t['end_time'] for t in self.trips)
        else:
            self.planning_horizon_end = None
        
        # Auto-calculate early pull-in penalty if not provided
        # Use a large penalty that dominates deadhead and waiting costs
        if self.early_pullin_penalty is None and self.planning_horizon_end is not None:
            # Set penalty to be much larger than typical costs
            # Typical costs: fixed_cost (~16000) + operating costs
            # Use 10x fixed cost to ensure early termination is never optimal
            self.early_pullin_penalty = self.fixed_cost_multiplier * 10.0
            logger.info(f"Early pull-in penalty auto-calculated: {self.early_pullin_penalty:.2f}")
        
        # Build arc sets A^k for depot k
        self.arcs_by_depot = self._build_arc_sets()
        
        logger.info(f"Initialized Night Out VSP Solver for {depot_name}")
        logger.info(f"  Total trips: {self.n_trips}")
        logger.info(f"  Max rotation hours: {max_rotation_hours}")
    
    def _build_distance_matrix(self):
        """Build distance matrix using road network engine."""
        logger.info("Building distance matrix using road network engine...")
        
        # Extract depot number from depot_name (e.g., "Depot-08" -> "08")
        depot_number = self.depot_name.split("-")[-1].lstrip("0") or "0"
        
        # Initialize road network engine (without loading graph first)
        self.road_network_engine = RoadNetworkDistanceEngine(load_graph=False)
        
        # Check if distance matrix file exists
        distance_matrix_df = self.road_network_engine.load_distance_files(depot_number=depot_number)
        
        if distance_matrix_df is not None:
            logger.info(f"Using existing distance matrix from Depot-{depot_number}-Distance-Matrix.parquet")
            # Convert DataFrame to nested dict format
            # DataFrame index and columns are stop IDs, values are distances in km
            # Ensure index and columns are strings for consistent lookup
            distance_matrix_df.index = distance_matrix_df.index.astype(str)
            distance_matrix_df.columns = distance_matrix_df.columns.astype(str)
            self.distance_matrix = distance_matrix_df.to_dict(orient='index')
            logger.info(f"Distance matrix loaded: {len(distance_matrix_df)} stops")
            return
        
        # Distance matrix file doesn't exist - need to compute
        logger.info(f"Distance matrix file not found. Computing distance matrix...")
        
        # Load graph for computation
        if self.road_network_engine.G is None:
            self.road_network_engine._load_graph()
        
        # Prepare trip data for distance computation
        # Need to add depot stops to trip_data for mapping
        trip_data_for_dist = self.trip_data.copy()
        
        # Add depot stops as dummy trips if depot coordinates are available
        if self.depot_name in self.depot_coordinates:
            lat, lon = self.depot_coordinates[self.depot_name]
            depot_row = {
                'Start Bus Stop ID': self.depot_node,
                'End Bus Stop ID': self.depot_node,
                'start_lat': lat,
                'start_lon': lon,
                'end_lat': lat,
                'end_lon': lon
            }
            depot_df = pd.DataFrame([depot_row])
            trip_data_for_dist = pd.concat([trip_data_for_dist, depot_df], ignore_index=True)
        
        # Map stops to nodes
        stop_to_node = self.road_network_engine.map_stops_to_nodes(trip_data_for_dist)
        
        # Add depot node to stop_to_node if not already mapped
        if self.depot_node not in stop_to_node and self.depot_name in self.depot_coordinates:
            lat, lon = self.depot_coordinates[self.depot_name]
            depot_coords = np.array([[lat, lon]])
            dists, idxs = self.road_network_engine.kdtree.query(depot_coords, k=1)
            if np.isscalar(idxs):
                idx = idxs
            else:
                idx = idxs[0] if len(idxs) > 0 else 0
            depot_graph_node = self.road_network_engine.node_ids[idx]
            stop_to_node[self.depot_node] = depot_graph_node
        
        # Build distance cache in memory
        logger.info("Building distance cache...")
        distance_cache = self.road_network_engine.build_distance_cache_in_memory(
            trip_data_for_dist,
            stop_to_node
        )
        
        # Get all unique stops (including depot)
        all_stops = set()
        all_stops.add(self.depot_node)
        for _, row in self.trip_data.iterrows():
            all_stops.add(str(row['Start Bus Stop ID']))
            all_stops.add(str(row['End Bus Stop ID']))
        
        # Convert distance cache to nested dictionary format
        # Distance cache uses stop IDs as keys and node IDs as nested keys
        # Distances are in meters, convert to km
        self.distance_matrix = {}
        for start_stop in all_stops:
            self.distance_matrix[start_stop] = {}
            start_node = stop_to_node.get(start_stop)
            
            if start_stop in distance_cache and start_node is not None:
                # Get distances from cache (in meters)
                node_distances = distance_cache[start_stop]
                
                for end_stop in all_stops:
                    end_node = stop_to_node.get(end_stop)
                    if end_node is not None and end_node in node_distances:
                        # Convert from meters to km
                        dist_km = node_distances[end_node] / 1000.0
                        self.distance_matrix[start_stop][end_stop] = dist_km
                    else:
                        self.distance_matrix[start_stop][end_stop] = float('inf')
            else:
                # No cache entry for this stop
                for end_stop in all_stops:
                    self.distance_matrix[start_stop][end_stop] = float('inf')
        
        logger.info(f"Distance matrix built successfully: {len(all_stops)} stops")
    
    def _prepare_trips(self) -> List[Dict]:
        """
        Prepare trips from trip_data.
        
        Filters out trips with zero duration (start_time == end_time) as these are invalid.
        Note: Zero deadhead time between consecutive trips is still allowed (handled separately).
        
        Returns:
            List of trip dictionaries with keys:
                - trip_id: Unique trip identifier (1-indexed)
                - start_stop: Start bus stop ID
                - end_stop: End bus stop ID
                - start_time: Start time (datetime)
                - end_time: End time (datetime)
                - arrival_time: Arrival time reference (a_i in formulation)
                - trip_dist: Trip distance in km
        """
        trips = []
        
        # Sort trips by start time for consistent ordering
        sorted_data = self.trip_data.sort_values(by=['Start Time', 'Schedule Number', 'Trip Sequence'])
        
        # Track trips with zero duration that will be filtered out
        filtered_zero_duration_trips = []
        
        for idx, (_, row) in enumerate(sorted_data.iterrows(), start=1):
            # Calculate arrival time reference (a_i) as minutes from midnight
            start_time = pd.to_datetime(row['Start Time'])
            end_time = pd.to_datetime(row['End Time'])
            
            # Check for zero trip duration (start_time == end_time)
            travel_time = (end_time - start_time).total_seconds() / 60.0  # minutes
            
            # Filter out trips with zero or negative duration
            if abs(travel_time) < 0.01:
                filtered_zero_duration_trips.append({
                    'original_index': idx,
                    'schedule_number': row.get('Schedule Number', ''),
                    'trip_sequence': row.get('Trip Sequence', 0),
                    'start_stop': str(row['Start Bus Stop ID']),
                    'end_stop': str(row['End Bus Stop ID']),
                    'start_time': start_time,
                    'end_time': end_time,
                    'travel_time_minutes': travel_time
                })
                continue  # Skip this trip - it has zero duration
            
            # Get trip distance
            trip_dist = self._get_distance(
                str(row['Start Bus Stop ID']),
                str(row['End Bus Stop ID'])
            )
            
            arrival_time_ref = (end_time - start_time.replace(hour=0, minute=0, second=0)).total_seconds() / 60.0
            
            # Assign new trip_id (1-indexed, sequential after filtering)
            trip_id = len(trips) + 1
            
            trips.append({
                'trip_id': trip_id,
                'start_stop': str(row['Start Bus Stop ID']),
                'end_stop': str(row['End Bus Stop ID']),
                'start_time': start_time,
                'end_time': end_time,
                'arrival_time': arrival_time_ref,
                'trip_dist': trip_dist,
                'schedule_number': row.get('Schedule Number', ''),
                'trip_sequence': row.get('Trip Sequence', 0)
            })
        
        # Log filtered trips if found
        if filtered_zero_duration_trips:
            logger.warning(f"Filtered out {len(filtered_zero_duration_trips)} trips with ZERO duration (start_time == end_time):")
            logger.warning("  These trips are invalid and have been excluded from optimization.")
            for trip in filtered_zero_duration_trips[:10]:  # Show first 10
                logger.warning(f"    Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}: "
                             f"{trip['start_stop']} -> {trip['end_stop']}, "
                             f"Time: {trip['start_time']} to {trip['end_time']} (duration: {trip['travel_time_minutes']:.3f} min)")
            if len(filtered_zero_duration_trips) > 10:
                logger.warning(f"    ... and {len(filtered_zero_duration_trips) - 10} more trips filtered")
            logger.info(f"  Continuing with {len(trips)} valid trips (down from {len(sorted_data)})")
        
        return trips
    
    def _get_distance(self, start_stop: str, end_stop: str) -> float:
        """Get distance between two stops from distance matrix."""
        return self.distance_matrix.get(start_stop, {}).get(end_stop, float('inf'))
    
    def analyze_zero_time_impact(self) -> Dict:
        """
        Analyze the impact of trips with zero travel time but non-zero distance on VSP.
        
        This method identifies:
        1. Trips with zero travel time but non-zero distance (data quality issues)
        2. Consecutive trips in schedules that have zero time gap but non-zero deadhead distance
        3. How these issues affect arc creation and schedule connectivity
        4. Estimated impact on unserved trips
        
        Returns:
            Dictionary with analysis results including:
                - zero_time_trips: List of trips with zero travel time but non-zero distance
                - zero_gap_consecutive_pairs: List of consecutive trip pairs with zero gap but non-zero distance
                - affected_schedules: Set of schedule numbers affected
                - estimated_unserved_impact: Estimated number of trips that may be unserved due to these issues
        """
        logger.info("=" * 80)
        logger.info("ZERO-TIME TRIP IMPACT ANALYSIS")
        logger.info("=" * 80)
        
        analysis = {
            'zero_time_trips': [],
            'zero_gap_consecutive_pairs': [],
            'affected_schedules': set(),
            'estimated_unserved_impact': 0,
            'max_dist_zero_time': self.max_dist_zero_time
        }
        
        # 1. Check for trips with zero travel time but non-zero distance
        # NOTE: Trips with zero duration are already filtered out in _prepare_trips()
        # This check is for informational purposes only
        logger.info("\n1. Checking for trips with zero travel time but non-zero distance...")
        logger.info("   NOTE: Trips with zero duration are automatically filtered out during trip preparation.")
        for trip in self.trips:
            travel_time = (trip['end_time'] - trip['start_time']).total_seconds() / 60.0
            if abs(travel_time) < 0.01 and trip['trip_dist'] > 0.001:
                analysis['zero_time_trips'].append({
                    'trip_id': trip['trip_id'],
                    'schedule_number': trip.get('schedule_number', ''),
                    'trip_sequence': trip.get('trip_sequence', 0),
                    'start_stop': trip['start_stop'],
                    'end_stop': trip['end_stop'],
                    'travel_time_minutes': travel_time,
                    'distance_km': trip['trip_dist']
                })
                analysis['affected_schedules'].add(trip.get('schedule_number', ''))
        
        if analysis['zero_time_trips']:
            logger.warning(f"   Found {len(analysis['zero_time_trips'])} trips with zero travel time but non-zero distance")
            logger.warning("   These should have been filtered out - this indicates a bug!")
        else:
            logger.info("   ✓ No trips with zero travel time found (all zero-duration trips were filtered out)")
        
        # 2. Check consecutive trips in schedules with zero time gap but non-zero deadhead distance
        logger.info("\n2. Checking consecutive trips with zero time gap but non-zero deadhead distance...")
        
        # Group trips by schedule
        trips_by_schedule = {}
        for trip in self.trips:
            schedule_num = trip.get('schedule_number', '')
            if schedule_num not in trips_by_schedule:
                trips_by_schedule[schedule_num] = []
            trips_by_schedule[schedule_num].append(trip)
        
        # Sort by trip sequence within each schedule
        for schedule_num in trips_by_schedule:
            trips_by_schedule[schedule_num].sort(key=lambda x: x.get('trip_sequence', 0))
        
        # Check consecutive trips
        for schedule_num, schedule_trips in trips_by_schedule.items():
            if len(schedule_trips) < 2:
                continue
            
            for i in range(len(schedule_trips) - 1):
                trip_i = schedule_trips[i]
                trip_j = schedule_trips[i + 1]
                
                # Check if consecutive (sequence difference should be 1)
                seq_i = trip_i.get('trip_sequence', 0)
                seq_j = trip_j.get('trip_sequence', 0)
                if seq_j - seq_i != 1:
                    continue
                
                # Calculate time gap
                trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0
                
                # Get deadhead distance
                deadhead_dist = self._get_distance(trip_i['end_stop'], trip_j['start_stop'])
                
                # Check for zero gap with non-zero distance
                if abs(trip_gap) < 0.01 and deadhead_dist > self.max_dist_zero_time and deadhead_dist < float('inf'):
                    analysis['zero_gap_consecutive_pairs'].append({
                        'schedule_number': schedule_num,
                        'trip_i_id': trip_i['trip_id'],
                        'trip_j_id': trip_j['trip_id'],
                        'trip_i_sequence': seq_i,
                        'trip_j_sequence': seq_j,
                        'trip_gap_minutes': trip_gap,
                        'deadhead_distance_km': deadhead_dist,
                        'max_allowed_zero_time_km': self.max_dist_zero_time,
                        'end_stop_i': trip_i['end_stop'],
                        'start_stop_j': trip_j['start_stop']
                    })
                    analysis['affected_schedules'].add(schedule_num)
        
        if analysis['zero_gap_consecutive_pairs']:
            logger.error(f"   ⚠️  Found {len(analysis['zero_gap_consecutive_pairs'])} consecutive trip pairs with ZERO time gap but NON-ZERO distance")
            logger.error(f"   These pairs CANNOT be connected - vehicle cannot teleport between locations!")
            logger.error(f"   Current max_dist_zero_time setting: {self.max_dist_zero_time} km")
            logger.error(f"   Pairs with distance > {self.max_dist_zero_time} km will NOT have arcs created")
        else:
            logger.info("   ✓ No consecutive trip pairs with zero gap issues found")
        
        # 3. Estimate impact on unserved trips
        logger.info("\n3. Estimating impact on unserved trips...")
        
        # Each zero-gap pair that cannot be connected breaks a schedule chain
        # This means at least one trip in the pair may be unserved
        # More conservatively, if a schedule has multiple breaks, the entire schedule may be unservable
        broken_schedules = {}
        for pair in analysis['zero_gap_consecutive_pairs']:
            schedule_num = pair['schedule_number']
            if schedule_num not in broken_schedules:
                broken_schedules[schedule_num] = []
            broken_schedules[schedule_num].append(pair)
        
        # Estimate: Each broken schedule chain may result in unserved trips
        # If a schedule has broken chains, trips may be isolated
        estimated_impact = 0
        for schedule_num, pairs in broken_schedules.items():
            # Count unique trips affected
            affected_trips = set()
            for pair in pairs:
                affected_trips.add(pair['trip_i_id'])
                affected_trips.add(pair['trip_j_id'])
            # Conservative estimate: all trips in affected schedules may be unserved
            schedule_trip_count = len([t for t in self.trips if t.get('schedule_number') == schedule_num])
            estimated_impact += min(len(affected_trips), schedule_trip_count)
        
        analysis['estimated_unserved_impact'] = estimated_impact
        analysis['affected_schedules'] = list(analysis['affected_schedules'])
        analysis['broken_schedules'] = broken_schedules
        
        if estimated_impact > 0:
            logger.warning(f"   Estimated impact: ~{estimated_impact} trips may be unserved due to zero-time issues")
            logger.warning(f"   Affected schedules: {len(broken_schedules)}")
        else:
            logger.info("   ✓ No estimated impact on trip service")
        
        # 4. Recommendations
        logger.info("\n4. Recommendations:")
        if analysis['zero_gap_consecutive_pairs']:
            logger.info("   a) DATA FIX (RECOMMENDED): Fix trip timing in source data")
            logger.info("      - Add minimum travel time between consecutive trips")
            logger.info("      - Verify trip end times and next trip start times are correct")
            logger.info(f"   b) INCREASE max_dist_zero_time: Set --max-dist-zero-time > {max([p['deadhead_distance_km'] for p in analysis['zero_gap_consecutive_pairs']]):.2f} km")
            logger.info("      - WARNING: This allows 'teleportation' and may not reflect reality")
            logger.info("   c) ACCEPT UNSERVED TRIPS: Some trips may remain unserved due to data issues")
        else:
            logger.info("   ✓ No action needed - no zero-time issues detected")
        
        logger.info("=" * 80)
        
        return analysis
    
    def _build_arc_sets(self) -> Dict[str, List[Tuple[int, int]]]:
        """
        Build arc sets A^k for depot k.
        
        CRITICAL: Vehicles are allowed to wait/idle between trips.
        An arc from trip i to trip j is created if:
        - Trip j starts after (or at) trip i ends
        - There is sufficient time for deadhead travel OR vehicle can wait at destination
        - Zero-time deadhead is allowed if trip_gap == 0.0 and distance <= max_dist_zero_time
        
        Example: If Trip A ends at 12:40 and Trip B starts at 13:11:
        - Trip gap = 31 minutes
        - If deadhead time = 5 minutes, then time_gap = 26 minutes >= 0
        - Arc is created: vehicle travels (5 min) then waits (26 min) at Trip B start location
        
        Arcs include:
        - Pull-out arcs: depot -> trip start (only if distance is finite)
        - Pull-in arcs: trip end -> depot (only if distance is finite)
        - Compatible arcs: trip i -> trip j (if feasible, allowing waiting)
        
        Returns:
            Dictionary mapping depot name to list of (i, j) arc tuples
            where i, j are trip indices:
            - 0: depot start node
            - 1..n: original trips T_1...T_n
            - n+1..2n: duplicate trips T_{n+1}...T_{2n} (where T_{n+i} is copy of T_i)
            - 2n+1: depot end node
        """
        arcs = []
        n = self.n_trips
        
        # Pull-out arcs: depot -> trip start (for both original and copies)
        # Only create if distance from depot to trip start is finite
        for trip_idx in range(1, 2 * n + 1):
            orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
            trip = self.trips[orig_trip_idx - 1]
            depot_to_start_dist = self._get_distance(self.depot_node, trip['start_stop'])
            if depot_to_start_dist < float('inf'):
                arcs.append((0, trip_idx))  # 0 represents depot start
        
        # Pull-in arcs: trip end -> depot (for both original and copies)
        # Only create if distance from trip end to depot is finite
        for trip_idx in range(1, 2 * n + 1):
            orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
            trip = self.trips[orig_trip_idx - 1]
            end_to_depot_dist = self._get_distance(trip['end_stop'], self.depot_node)
            if end_to_depot_dist < float('inf'):
                arcs.append((trip_idx, 2 * n + 1))  # 2*n+1 represents depot end
        
        # Compatible arcs between trips
        # Original trips (1..n) can connect to any trip (original or copy)
        # Duplicate trips (n+1..2n) can connect to any trip (original or copy)
        # But we need to ensure feasibility based on timing
        for i in range(1, 2 * n + 1):
            for j in range(1, 2 * n + 1):
                if i == j:
                    continue  # Skip self-loops
                
                # Map to original trip indices for data lookup
                orig_i = i if i <= n else i - n
                orig_j = j if j <= n else j - n
                
                trip_i = self.trips[orig_i - 1]
                trip_j = self.trips[orig_j - 1]
                
                # Check if idle continuation arc is feasible (waiting at same location)
                # Idle arcs take precedence when same location (no deadhead cost)
                is_idle_arc = self._is_idle_arc_feasible(trip_i, trip_j)
                
                if is_idle_arc:
                    # Add idle arc (vehicle waits at same location)
                    arcs.append((i, j))
                else:
                    # Check if regular arc (i, j) is feasible (with deadhead travel)
                    if self._is_arc_feasible(trip_i, trip_j):
                        arcs.append((i, j))
                    # Option B: If Option A not feasible and waiting states enabled,
                    # check if waiting state arc is feasible (fallback mechanism)
                    elif self.enable_waiting_states and self._is_waiting_state_arc_feasible(trip_i, trip_j):
                        # Add waiting state arc (explicit waiting at location)
                        arcs.append((i, j))
        
        return {self.depot_name: arcs}
    
    def _is_arc_feasible(self, trip_i: Dict, trip_j: Dict) -> bool:
        """
        Check if arc from trip_i to trip_j is feasible.
        
        IMPORTANT: Vehicles are allowed to wait/idle between trips.
        An arc is feasible if:
        - Trip j starts after trip i ends (or at the same time with zero-time deadhead)
        - There is sufficient time for deadhead travel OR vehicle can wait at destination
        - Zero-time deadhead is allowed if trip_gap == 0.0 and distance <= max_dist_zero_time
        
        Key insight: If trip_gap >= deadhead_time, the vehicle can:
        1. Complete trip i
        2. Travel from trip_i end to trip_j start (deadhead)
        3. Wait/idle at trip_j start location until trip_j begins
        
        Args:
            trip_i: First trip dictionary
            trip_j: Second trip dictionary
        
        Returns:
            True if arc is feasible, False otherwise
        """
        # Time gap between trips (trip_gap in vsp-depot.py terminology)
        trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0  # minutes
        
        if trip_gap < 0.0:
            return False  # Cannot go backwards in time
        
        # Deadhead distance
        deadhead_dist = self._get_distance(trip_i['end_stop'], trip_j['start_stop'])
        
        if deadhead_dist == float('inf'):
            return False
        
        # Deadhead time in minutes
        deadhead_time = (deadhead_dist / self.avg_speed) * 60.0
        
        # Time gap after accounting for deadhead travel
        # This represents the waiting/idle time available at trip_j start location
        time_gap = trip_gap - deadhead_time
        
        # Arc is feasible if:
        # 1. time_gap >= 0: Vehicle can complete deadhead and wait at destination (IDLE ALLOWED)
        # 2. trip_gap == 0.0 and deadhead_dist <= max_dist_zero_time: Zero-time deadhead allowed
        # 
        # CRITICAL: We allow time_gap >= 0, which means vehicles CAN wait/idle.
        # The vehicle will arrive at trip_j start location and wait until trip_j begins.
        if time_gap >= 0.0 or (trip_gap == 0.0 and deadhead_dist <= self.max_dist_zero_time):
            return True
        
        return False
    
    def _is_idle_arc_feasible(self, trip_i: Dict, trip_j: Dict) -> bool:
        """
        Check if idle continuation arc from trip_i to trip_j is feasible.
        
        Idle arcs allow vehicles to wait at the same location between trips.
        An idle arc is feasible if:
        - end_location(i) == start_location(j) (same location)
        - start_time(j) >= end_time(i) (no backwards time travel)
        - waiting_time <= max_waiting_time_minutes (if configured)
        
        Args:
            trip_i: First trip dictionary
            trip_j: Second trip dictionary
        
        Returns:
            True if idle arc is feasible, False otherwise
        """
        if not self.enable_idle_arcs:
            return False
        
        # Check if same location
        if trip_i['end_stop'] != trip_j['start_stop']:
            return False
        
        # Check time ordering
        trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0  # minutes
        if trip_gap < 0.0:
            return False  # Cannot go backwards in time
        
        # Check waiting time limit if configured
        if self.max_waiting_time_minutes is not None:
            if trip_gap > self.max_waiting_time_minutes:
                return False
        
        return True
    
    def _is_waiting_state_arc_feasible(self, trip_i: Dict, trip_j: Dict) -> bool:
        """
        Check if waiting state arc from trip_i to trip_j is feasible (Option B).
        
        Waiting state arcs are used as a fallback when Option A (idle arcs) is not feasible.
        They allow vehicles to wait at the same location between trips.
        
        An arc is feasible if:
        - end_location(i) == start_location(j) (same location)
        - start_time(j) >= end_time(i) (no backwards time travel)
        - Regular arc (with deadhead) is NOT feasible (Option A fallback)
        
        This creates explicit waiting states: trip → wait → trip
        
        Args:
            trip_i: First trip dictionary
            trip_j: Second trip dictionary
        
        Returns:
            True if waiting state arc is feasible, False otherwise
        """
        if not self.enable_waiting_states:
            return False
        
        # Only use waiting states if Option A (idle arcs) is not feasible
        # Check if Option A would be feasible
        if self._is_idle_arc_feasible(trip_i, trip_j):
            return False  # Use Option A instead
        
        # Check if same location
        if trip_i['end_stop'] != trip_j['start_stop']:
            return False
        
        # Check time ordering
        trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0  # minutes
        if trip_gap < 0.0:
            return False  # Cannot go backwards in time
        
        # Check waiting time limit if configured
        if self.max_waiting_time_minutes is not None:
            if trip_gap > self.max_waiting_time_minutes:
                return False
        
        # Only create waiting state arc if regular arc is NOT feasible
        # (i.e., this is a fallback when deadhead travel is not possible)
        if self._is_arc_feasible(trip_i, trip_j):
            return False  # Regular arc is feasible, use that instead
        
        return True
    
    def _get_arc_cost(self, i: int, j: int) -> float:
        """
        Get cost for arc (i, j).
        
        Args:
            i: Start node index (0 = depot start, 1..2n = trips, 2n+1 = depot end)
            j: End node index
        
        Returns:
            Cost for the arc
        """
        n = self.n_trips
        
        # Pull-out arc: depot -> trip
        if i == 0 and 1 <= j <= 2 * n:
            orig_j = j if j <= n else j - n
            trip = self.trips[orig_j - 1]
            dist = self._get_distance(self.depot_node, trip['start_stop'])
            return dist * self.operating_cost_multiplier
        
        # Pull-in arc: trip -> depot
        if 1 <= i <= 2 * n and j == 2 * n + 1:
            orig_i = i if i <= n else i - n
            trip = self.trips[orig_i - 1]
            dist = self._get_distance(trip['end_stop'], self.depot_node)
            base_cost = dist * self.operating_cost_multiplier
            
            # Option 1: Penalize early pull-in to prevent early vehicle termination
            # Add large penalty if vehicle returns to depot before end of planning horizon
            if self.early_pullin_penalty is not None and self.planning_horizon_end is not None:
                trip_end_time = trip['end_time']
                # Calculate time remaining until end of planning horizon
                time_remaining = (self.planning_horizon_end - trip_end_time).total_seconds() / 60.0  # minutes
                
                # If trip ends more than threshold minutes before horizon end, penalize
                if time_remaining > self.early_pullin_threshold_minutes:
                    penalty = self.early_pullin_penalty
                    logger.debug(f"Early pull-in penalty applied: Trip {orig_i} ends {time_remaining:.1f} min before horizon end, penalty: {penalty:.2f}")
                    return base_cost + penalty
            
            return base_cost
        
        # Trip arc: trip i -> trip j
        if 1 <= i <= 2 * n and 1 <= j <= 2 * n:
            orig_i = i if i <= n else i - n
            orig_j = j if j <= n else j - n
            
            trip_i = self.trips[orig_i - 1]
            trip_j = self.trips[orig_j - 1]
            
            # Operating cost for trip j
            trip_cost = trip_j['trip_dist'] * self.operating_cost_multiplier
            
            # Check if this is an idle continuation arc or waiting state arc (same location)
            if trip_i['end_stop'] == trip_j['start_stop']:
                # Idle arc (Option A) or waiting state arc (Option B): vehicle waits at same location
                trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0  # minutes
                
                # Determine which penalty to use
                if self._is_idle_arc_feasible(trip_i, trip_j):
                    # Option A: Idle arc
                    waiting_cost = trip_gap * self.idle_penalty_per_minute
                else:
                    # Option B: Waiting state arc (fallback)
                    waiting_cost = trip_gap * self.waiting_state_penalty_per_minute
                
                # No deadhead cost for idle/waiting arcs (vehicle stays in place)
                return trip_cost + waiting_cost
            
            # Regular arc: deadhead travel required
            deadhead_dist = self._get_distance(trip_i['end_stop'], trip_j['start_stop'])
            
            # Check for zero-time deadhead (same logic as vsp-depot.py)
            trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0
            deadhead_time = (deadhead_dist / self.avg_speed) * 60.0
            time_gap = trip_gap - deadhead_time
            
            # If zero-time deadhead is allowed (trip_gap == 0.0 and distance <= max_dist_zero_time), cost is still based on distance
            # But if time_gap >= 0, normal deadhead cost applies
            deadhead_cost = deadhead_dist * self.operating_cost_multiplier
            
            # Add waiting cost if vehicle waits after deadhead (time_gap > 0)
            waiting_cost = max(0.0, time_gap) * self.idle_penalty_per_minute
            
            return trip_cost + deadhead_cost + waiting_cost
        
        return float('inf')
    
    def _diagnose_trip_timing_and_locations(self, arcs: List[Tuple[int, int]]) -> Dict:
        """
        Diagnose trip timing and location issues for consecutive trips only.
        
        Specifically identifies:
        - Trips with zero time gap but non-zero distance (infeasible arcs)
        - Negative time gaps (backwards in time)
        - Insufficient time gaps for deadhead travel
        
        Only checks consecutive trips within the same schedule (trip_sequence i -> trip_sequence i+1).
        
        Args:
            arcs: List of arcs in the model (for reference)
        
        Returns:
            Dictionary with timing and location diagnostic information
        """
        n = self.n_trips
        timing_issues = {
            'zero_gap_nonzero_distance': [],  # List of (trip_i, trip_j, time_gap, distance) tuples
            'negative_time_gaps': [],  # List of (trip_i, trip_j, time_gap) tuples
            'insufficient_time_gaps': [],  # List of (trip_i, trip_j, time_gap, deadhead_time, distance) tuples
            'depot_pullout_issues': [],  # List of (trip_j, time_gap, distance) tuples
            'depot_pullin_issues': [],  # List of (trip_i, time_gap, distance) tuples
        }
        
        # Check consecutive trips only within each schedule (using trip_sequence)
        logger.info("Checking consecutive trips within each schedule for timing and location issues...")
        
        # Group trips by schedule number
        trips_by_schedule = {}
        for idx in range(n):
            trip = self.trips[idx]
            schedule_num = trip.get('schedule_number', '')
            if schedule_num not in trips_by_schedule:
                trips_by_schedule[schedule_num] = []
            trips_by_schedule[schedule_num].append({
                'trip_id': idx + 1,
                'trip': trip,
                'trip_sequence': trip.get('trip_sequence', 0)
            })
        
        # Sort trips within each schedule by trip_sequence
        for schedule_num in trips_by_schedule:
            trips_by_schedule[schedule_num].sort(key=lambda x: x['trip_sequence'])
        
        # Check consecutive trips within each schedule
        checked_pairs = 0
        schedules_checked = 0
        
        for schedule_num, schedule_trips in trips_by_schedule.items():
            if len(schedule_trips) < 2:
                continue  # Skip schedules with less than 2 trips
            
            schedules_checked += 1
            
            # Check consecutive trips within this schedule (sequence i -> sequence i+1)
            for i_idx in range(len(schedule_trips) - 1):
                trip_i_data = schedule_trips[i_idx]
                trip_j_data = schedule_trips[i_idx + 1]
                
                orig_i = trip_i_data['trip_id']
                orig_j = trip_j_data['trip_id']
                trip_i = trip_i_data['trip']
                trip_j = trip_j_data['trip']
                seq_i = trip_i_data['trip_sequence']
                seq_j = trip_j_data['trip_sequence']
                
                # Verify they are consecutive (sequence difference should be 1)
                if seq_j - seq_i != 1:
                    # Log warning if sequences are not consecutive
                    logger.debug(f"Schedule {schedule_num}: Skipping non-consecutive sequence pair ({seq_i} -> {seq_j})")
                    continue
                
                checked_pairs += 1
                
                # Time gap between trips (in minutes)
                time_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0
                
                # Deadhead distance
                deadhead_dist = self._get_distance(trip_i['end_stop'], trip_j['start_stop'])
                
                if deadhead_dist == float('inf'):
                    continue  # Skip infinite distance (already handled elsewhere)
                
                # Deadhead time in minutes
                deadhead_time = (deadhead_dist / self.avg_speed) * 60.0
                
                # Check for zero time gap with non-zero distance
                if abs(time_gap) < 0.01 and deadhead_dist > 0.001:  # Allow small tolerance for floating point
                    # Get full trip data from trip_data DataFrame
                    trip_i_full = None
                    trip_j_full = None
                    
                    # Find the corresponding rows in trip_data
                    if hasattr(self, 'trip_data') and self.trip_data is not None:
                        # Match by schedule number and trip sequence
                        trip_i_rows = self.trip_data[
                            (self.trip_data['Schedule Number'] == schedule_num) &
                            (self.trip_data['Trip Sequence'] == seq_i)
                        ]
                        trip_j_rows = self.trip_data[
                            (self.trip_data['Schedule Number'] == schedule_num) &
                            (self.trip_data['Trip Sequence'] == seq_j)
                        ]
                        
                        if not trip_i_rows.empty:
                            trip_i_full = trip_i_rows.iloc[0].to_dict()
                        if not trip_j_rows.empty:
                            trip_j_full = trip_j_rows.iloc[0].to_dict()
                    
                    timing_issues['zero_gap_nonzero_distance'].append({
                        'trip_i_id': orig_i,
                        'trip_j_id': orig_j,
                        'schedule_number': schedule_num,
                        'trip_i_sequence': seq_i,
                        'trip_j_sequence': seq_j,
                        'trip_i_end_time': trip_i['end_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'trip_j_start_time': trip_j['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'time_gap_minutes': time_gap,
                        'end_location': trip_i['end_stop'],
                        'start_location': trip_j['start_stop'],
                        'distance_km': deadhead_dist,
                        'deadhead_time_minutes': deadhead_time,
                        'trip_i_full': trip_i_full,  # Full trip data with all columns
                        'trip_j_full': trip_j_full   # Full trip data with all columns
                    })
                
                # Check for negative time gaps
                if time_gap < -0.01:  # Allow small tolerance
                    # Get full trip data from trip_data DataFrame
                    trip_i_full = None
                    trip_j_full = None
                    
                    # Find the corresponding rows in trip_data
                    if hasattr(self, 'trip_data') and self.trip_data is not None:
                        # Match by schedule number and trip sequence
                        trip_i_rows = self.trip_data[
                            (self.trip_data['Schedule Number'] == schedule_num) &
                            (self.trip_data['Trip Sequence'] == seq_i)
                        ]
                        trip_j_rows = self.trip_data[
                            (self.trip_data['Schedule Number'] == schedule_num) &
                            (self.trip_data['Trip Sequence'] == seq_j)
                        ]
                        
                        if not trip_i_rows.empty:
                            trip_i_full = trip_i_rows.iloc[0].to_dict()
                        if not trip_j_rows.empty:
                            trip_j_full = trip_j_rows.iloc[0].to_dict()
                    
                    timing_issues['negative_time_gaps'].append({
                        'trip_i_id': orig_i,
                        'trip_j_id': orig_j,
                        'schedule_number': schedule_num,
                        'trip_i_sequence': seq_i,
                        'trip_j_sequence': seq_j,
                        'trip_i_end_time': trip_i['end_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'trip_j_start_time': trip_j['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'time_gap_minutes': time_gap,
                        'end_location': trip_i['end_stop'],
                        'start_location': trip_j['start_stop'],
                        'distance_km': deadhead_dist,
                        'trip_i_full': trip_i_full,  # Full trip data with all columns
                        'trip_j_full': trip_j_full   # Full trip data with all columns
                    })
                
                # Check for insufficient time gaps (time gap < deadhead time)
                if 0 <= time_gap < deadhead_time - 0.01:  # Allow small tolerance
                    timing_issues['insufficient_time_gaps'].append({
                        'trip_i_id': orig_i,
                        'trip_j_id': orig_j,
                        'schedule_number': schedule_num,
                        'trip_i_sequence': seq_i,
                        'trip_j_sequence': seq_j,
                        'trip_i_end_time': trip_i['end_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'trip_j_start_time': trip_j['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                        'time_gap_minutes': time_gap,
                        'deadhead_time_minutes': deadhead_time,
                        'shortage_minutes': deadhead_time - time_gap,
                        'end_location': trip_i['end_stop'],
                        'start_location': trip_j['start_stop'],
                        'distance_km': deadhead_dist
                    })
        
        logger.info(f"Checked {checked_pairs} consecutive trip pairs across {schedules_checked} schedules")
        
        return timing_issues
    
    def _diagnose_arc_connectivity(self, arcs: List[Tuple[int, int]]) -> Dict:
        """
        Comprehensive diagnosis of arc connectivity issues.
        
        Identifies:
        - Trips missing pull-out arcs (cannot be reached from depot)
        - Trips missing pull-in arcs (cannot return to depot)
        - Trips with no incoming arcs from other trips
        - Trips with no outgoing arcs to other trips
        - Trips that are completely isolated
        - Zero-time gap issues that prevent arc creation
        
        Args:
            arcs: List of arcs in the model
        
        Returns:
            Dictionary with detailed connectivity analysis
        """
        n = self.n_trips
        connectivity = {
            'trips_missing_pullout': [],  # Trips that cannot be reached from depot
            'trips_missing_pullin': [],   # Trips that cannot return to depot
            'trips_no_incoming': [],     # Trips with no incoming arcs from other trips
            'trips_no_outgoing': [],      # Trips with no outgoing arcs to other trips
            'trips_isolated': [],         # Trips with no arcs at all
            'zero_time_arc_issues': [],  # Trip pairs with zero time gap preventing arc creation
            'infinite_distance_issues': []  # Trip pairs with infinite distance
        }
        
        # Build arc sets for analysis
        pullout_arcs = set()
        pullin_arcs = set()
        trip_to_trip_arcs = set()
        
        for i, j in arcs:
            if i == 0:  # Pull-out arc
                pullout_arcs.add(j)
            elif j == 2 * n + 1:  # Pull-in arc
                pullin_arcs.add(i)
            elif 1 <= i <= 2 * n and 1 <= j <= 2 * n:  # Trip-to-trip arc
                trip_to_trip_arcs.add((i, j))
        
        # Check each trip (original and copy) for connectivity issues
        for trip_idx in range(1, 2 * n + 1):
            orig_trip_idx = trip_idx if trip_idx <= n else trip_idx - n
            trip = self.trips[orig_trip_idx - 1]
            
            # Check pull-out connectivity
            has_pullout = trip_idx in pullout_arcs
            depot_to_start_dist = self._get_distance(self.depot_node, trip['start_stop'])
            
            if not has_pullout:
                connectivity['trips_missing_pullout'].append({
                    'trip_idx': trip_idx,
                    'orig_trip_idx': orig_trip_idx,
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'start_stop': trip['start_stop'],
                    'start_time': trip['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                    'depot_distance': depot_to_start_dist,
                    'reason': 'infinite_distance' if depot_to_start_dist == float('inf') else 'unknown'
                })
            
            # Check pull-in connectivity
            has_pullin = trip_idx in pullin_arcs
            end_to_depot_dist = self._get_distance(trip['end_stop'], self.depot_node)
            
            if not has_pullin:
                connectivity['trips_missing_pullin'].append({
                    'trip_idx': trip_idx,
                    'orig_trip_idx': orig_trip_idx,
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'end_stop': trip['end_stop'],
                    'end_time': trip['end_time'].strftime('%Y-%m-%d %H:%M:%S'),
                    'depot_distance': end_to_depot_dist,
                    'reason': 'infinite_distance' if end_to_depot_dist == float('inf') else 'unknown'
                })
            
            # Check incoming arcs from other trips
            incoming_from_trips = [i for i, j in trip_to_trip_arcs if j == trip_idx]
            if not incoming_from_trips and not has_pullout:
                connectivity['trips_no_incoming'].append({
                    'trip_idx': trip_idx,
                    'orig_trip_idx': orig_trip_idx,
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'start_stop': trip['start_stop'],
                    'start_time': trip['start_time'].strftime('%Y-%m-%d %H:%M:%S')
                })
            
            # Check outgoing arcs to other trips
            outgoing_to_trips = [j for i, j in trip_to_trip_arcs if i == trip_idx]
            if not outgoing_to_trips and not has_pullin:
                connectivity['trips_no_outgoing'].append({
                    'trip_idx': trip_idx,
                    'orig_trip_idx': orig_trip_idx,
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'end_stop': trip['end_stop'],
                    'end_time': trip['end_time'].strftime('%Y-%m-%d %H:%M:%S')
                })
            
            # Check if completely isolated
            if not has_pullout and not has_pullin and not incoming_from_trips and not outgoing_to_trips:
                connectivity['trips_isolated'].append({
                    'trip_idx': trip_idx,
                    'orig_trip_idx': orig_trip_idx,
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'start_stop': trip['start_stop'],
                    'end_stop': trip['end_stop'],
                    'start_time': trip['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                    'end_time': trip['end_time'].strftime('%Y-%m-%d %H:%M:%S')
                })
        
        # Check for zero-time gap issues that prevent arc creation
        # Check all trip pairs (not just consecutive)
        for i in range(1, n + 1):
            for j in range(1, n + 1):
                if i == j:
                    continue
                
                trip_i = self.trips[i - 1]
                trip_j = self.trips[j - 1]
                
                # Time gap
                trip_gap = (trip_j['start_time'] - trip_i['end_time']).total_seconds() / 60.0
                
                # Deadhead distance
                deadhead_dist = self._get_distance(trip_i['end_stop'], trip_j['start_stop'])
                
                # Check if arc should exist but doesn't
                # Arc exists if: (i, j) or (i, j+n) or (i+n, j) or (i+n, j+n) in trip_to_trip_arcs
                arc_exists = any(
                    (arc_i, arc_j) in trip_to_trip_arcs
                    for arc_i in [i, i + n]
                    for arc_j in [j, j + n]
                )
                
                # Zero time gap with non-zero distance (should not create arc)
                if abs(trip_gap) < 0.01 and deadhead_dist > self.max_dist_zero_time and deadhead_dist < float('inf'):
                    connectivity['zero_time_arc_issues'].append({
                        'trip_i_idx': i,
                        'trip_j_idx': j,
                        'schedule_i': trip_i.get('schedule_number', 'N/A'),
                        'schedule_j': trip_j.get('schedule_number', 'N/A'),
                        'seq_i': trip_i.get('trip_sequence', 'N/A'),
                        'seq_j': trip_j.get('trip_sequence', 'N/A'),
                        'trip_gap_minutes': trip_gap,
                        'distance_km': deadhead_dist,
                        'end_stop': trip_i['end_stop'],
                        'start_stop': trip_j['start_stop'],
                        'arc_exists': arc_exists,
                        'issue': 'zero_time_nonzero_distance'
                    })
                
                # Check for arcs that SHOULD exist but don't (insufficient time gap)
                # CRITICAL: Vehicles CAN wait/idle, so arcs should exist if trip_gap >= deadhead_time
                deadhead_time = (deadhead_dist / self.avg_speed) * 60.0 if deadhead_dist < float('inf') else float('inf')
                time_gap = trip_gap - deadhead_time if deadhead_time < float('inf') else float('-inf')
                
                # Arc should exist if time_gap >= 0 (waiting allowed) but doesn't
                if (trip_gap >= 0 and deadhead_dist < float('inf') and 
                    time_gap < 0 and not arc_exists and 
                    not (abs(trip_gap) < 0.01 and deadhead_dist > self.max_dist_zero_time)):
                    connectivity['zero_time_arc_issues'].append({
                        'trip_i_idx': i,
                        'trip_j_idx': j,
                        'schedule_i': trip_i.get('schedule_number', 'N/A'),
                        'schedule_j': trip_j.get('schedule_number', 'N/A'),
                        'seq_i': trip_i.get('trip_sequence', 'N/A'),
                        'seq_j': trip_j.get('trip_sequence', 'N/A'),
                        'trip_gap_minutes': trip_gap,
                        'distance_km': deadhead_dist,
                        'deadhead_time_minutes': deadhead_time,
                        'time_gap_minutes': time_gap,
                        'end_stop': trip_i['end_stop'],
                        'start_stop': trip_j['start_stop'],
                        'arc_exists': arc_exists,
                        'issue': 'insufficient_time_for_deadhead'
                    })
                
                # Infinite distance preventing arc creation
                if deadhead_dist == float('inf') and trip_gap >= 0:
                    connectivity['infinite_distance_issues'].append({
                        'trip_i_idx': i,
                        'trip_j_idx': j,
                        'schedule_i': trip_i.get('schedule_number', 'N/A'),
                        'schedule_j': trip_j.get('schedule_number', 'N/A'),
                        'seq_i': trip_i.get('trip_sequence', 'N/A'),
                        'seq_j': trip_j.get('trip_sequence', 'N/A'),
                        'trip_gap_minutes': trip_gap,
                        'end_stop': trip_i['end_stop'],
                        'start_stop': trip_j['start_stop'],
                        'arc_exists': arc_exists
                    })
        
        return connectivity
    
    def _diagnose_feasibility(self, fleet_size: Optional[int], arcs: List[Tuple[int, int]]) -> Dict:
        """
        Diagnose potential feasibility issues before solving.
        
        Args:
            fleet_size: Fleet size constraint
            arcs: List of arcs in the model
        
        Returns:
            Dictionary with diagnostic information
        """
        n = self.n_trips
        diagnostics = {
            'n_trips': n,
            'fleet_size': fleet_size,
            'max_rotation_hours': self.max_rotation_hours,
            'max_rotation_minutes': self.max_rotation_hours * 60.0,
            'n_arcs': len(arcs),
            'pull_out_arcs': len([(i, j) for i, j in arcs if i == 0]),
            'pull_in_arcs': len([(i, j) for i, j in arcs if j == 2 * n + 1]),
            'trip_to_trip_arcs': len([(i, j) for i, j in arcs if 1 <= i <= 2 * n and 1 <= j <= 2 * n]),
            'isolated_trips': [],
            'time_span_hours': None,
            'warnings': []
        }
        
        # Check time span of trips
        if self.trips:
            min_start = min(t['start_time'] for t in self.trips)
            max_end = max(t['end_time'] for t in self.trips)
            time_span = (max_end - min_start).total_seconds() / 3600.0
            diagnostics['time_span_hours'] = time_span
            
            if time_span > self.max_rotation_hours:
                diagnostics['warnings'].append(
                    f"Time span of trips ({time_span:.2f}h) exceeds max rotation hours ({self.max_rotation_hours}h)"
                )
        
        # Check for isolated trips (no feasible arcs in or out)
        trip_inflow = {i: 0 for i in range(1, 2 * n + 1)}
        trip_outflow = {i: 0 for i in range(1, 2 * n + 1)}
        
        for i, j in arcs:
            if 1 <= i <= 2 * n:
                trip_outflow[i] += 1
            if 1 <= j <= 2 * n:
                trip_inflow[j] += 1
        
        for trip_idx in range(1, 2 * n + 1):
            if trip_inflow[trip_idx] == 0 and trip_outflow[trip_idx] == 0:
                diagnostics['isolated_trips'].append(trip_idx)
        
        # Check fleet size vs trips
        if fleet_size is not None:
            if fleet_size < 1:
                diagnostics['warnings'].append(f"Fleet size ({fleet_size}) is less than 1")
            elif fleet_size > n:
                diagnostics['warnings'].append(
                    f"Fleet size ({fleet_size}) is greater than number of trips ({n})"
                )
        
        # Check depot connectivity
        pull_out_count = diagnostics['pull_out_arcs']
        pull_in_count = diagnostics['pull_in_arcs']
        
        if pull_out_count == 0:
            diagnostics['warnings'].append("No pull-out arcs found - depot cannot reach any trips")
        if pull_in_count == 0:
            diagnostics['warnings'].append("No pull-in arcs found - trips cannot return to depot")
        
        # Check if enough arcs exist for fleet size
        if fleet_size is not None and pull_out_count < fleet_size:
            diagnostics['warnings'].append(
                f"Only {pull_out_count} pull-out arcs available but fleet size is {fleet_size}"
            )
        
        # Check trip timing and location issues
        timing_issues = self._diagnose_trip_timing_and_locations(arcs)
        diagnostics['timing_issues'] = timing_issues
        
        # Check arc connectivity issues
        connectivity_issues = self._diagnose_arc_connectivity(arcs)
        diagnostics['connectivity_issues'] = connectivity_issues
        
        # Add warnings for critical timing issues
        if timing_issues['zero_gap_nonzero_distance']:
            diagnostics['warnings'].append(
                f"Found {len(timing_issues['zero_gap_nonzero_distance'])} trip pairs with zero time gap but non-zero distance (CRITICAL)"
            )
        if timing_issues['negative_time_gaps']:
            diagnostics['warnings'].append(
                f"Found {len(timing_issues['negative_time_gaps'])} trip pairs with negative time gaps (CRITICAL)"
            )
        if timing_issues['insufficient_time_gaps']:
            diagnostics['warnings'].append(
                f"Found {len(timing_issues['insufficient_time_gaps'])} trip pairs with insufficient time gaps for deadhead travel"
            )
        
        return diagnostics
    
    def _estimate_min_vehicles_needed(self) -> int:
        """
        Estimate minimum vehicles needed based on trip timing and rotation constraints.
        
        Returns:
            Estimated minimum number of vehicles needed
        """
        n = self.n_trips
        if n == 0:
            return 0
        
        # Group trips by schedule if available
        if 'Schedule Number' in self.trip_data.columns:
            num_schedules = self.trip_data['Schedule Number'].nunique()
            # Each schedule needs at least one vehicle
            return max(1, num_schedules)
        
        # Fallback: estimate based on time span and rotation hours
        if self.trips:
            min_start = min(t['start_time'] for t in self.trips)
            max_end = max(t['end_time'] for t in self.trips)
            time_span_hours = (max_end - min_start).total_seconds() / 3600.0
            
            # Estimate: need at least ceil(time_span / max_rotation) vehicles
            if self.max_rotation_hours > 0:
                return max(1, int(np.ceil(time_span_hours / self.max_rotation_hours)))
        
        return 1
    
    def solve(self, fleet_size: Optional[int] = None, solver_output: bool = False) -> Dict:
        """
        Solve the Night Out VSP using Alternate MIP Formulation.
        
        Args:
            fleet_size: Optional fleet size constraint. If None, determined by optimization.
            solver_output: Whether to show solver output
        
        Returns:
            Dictionary with keys:
                - status: Solver status
                - objective_value: Objective value
                - trips_served: List of trip IDs served
                - vehicle_assignments: Dictionary mapping vehicle to list of trips
                - solve_time: Solve time in seconds
        """
        logger.info("Building MIP model for Night Out VSP...")
        
        n = self.n_trips
        k = self.depot_name  # Terminal stop location (depot)
        arcs = self.arcs_by_depot[k]
        
        # Run zero-time impact analysis first
        zero_time_analysis = self.analyze_zero_time_impact()
        
        # Run feasibility diagnostics before building model
        logger.info("")
        logger.info("=" * 80)
        logger.info("FEASIBILITY DIAGNOSTICS")
        logger.info("=" * 80)
        diagnostics = self._diagnose_feasibility(fleet_size, arcs)
        
        # Add zero-time analysis to diagnostics
        diagnostics['zero_time_analysis'] = zero_time_analysis
        
        # Add number of schedules to diagnostics
        if 'Schedule Number' in self.trip_data.columns:
            diagnostics['n_schedules'] = self.trip_data['Schedule Number'].nunique()
        else:
            diagnostics['n_schedules'] = None
        
        logger.info(f"Number of trips: {diagnostics['n_trips']}")
        logger.info(f"Fleet size constraint: {diagnostics['fleet_size']}")
        logger.info(f"Max rotation hours: {diagnostics['max_rotation_hours']} ({diagnostics['max_rotation_minutes']:.1f} minutes)")
        if diagnostics['time_span_hours'] is not None:
            logger.info(f"Time span of trips: {diagnostics['time_span_hours']:.2f} hours")
        logger.info(f"Total arcs: {diagnostics['n_arcs']}")
        logger.info(f"  - Pull-out arcs (depot -> trip): {diagnostics['pull_out_arcs']}")
        logger.info(f"  - Pull-in arcs (trip -> depot): {diagnostics['pull_in_arcs']}")
        logger.info(f"  - Trip-to-trip arcs: {diagnostics['trip_to_trip_arcs']}")
        
        if diagnostics['isolated_trips']:
            logger.warning(f"Isolated trips (no arcs): {len(diagnostics['isolated_trips'])} trips")
            logger.warning(f"  Isolated trip indices: {diagnostics['isolated_trips'][:10]}..." if len(diagnostics['isolated_trips']) > 10 else f"  Isolated trip indices: {diagnostics['isolated_trips']}")
        
        if diagnostics['warnings']:
            logger.warning("POTENTIAL FEASIBILITY ISSUES:")
            for warning in diagnostics['warnings']:
                logger.warning(f"  - {warning}")
        
        # Log trip timing and location issues in detail
        timing_issues = diagnostics.get('timing_issues', {})
        
        logger.info("")
        logger.info("TRIP TIMING AND LOCATION ANALYSIS")
        logger.info("-" * 80)
        
        # Zero gap with non-zero distance (CRITICAL)
        if timing_issues.get('zero_gap_nonzero_distance'):
            logger.error(f"CRITICAL: Found {len(timing_issues['zero_gap_nonzero_distance'])} consecutive trip pairs with ZERO time gap but NON-ZERO distance:")
            logger.error("  These arcs are INFEASIBLE - vehicle cannot teleport between locations!")
            for idx, issue in enumerate(timing_issues['zero_gap_nonzero_distance'][:20], 1):  # Show first 20
                logger.error(f"  {idx}. Schedule {issue.get('schedule_number', 'N/A')}: Trip {issue['trip_i_id']} (seq {issue.get('trip_i_sequence', 'N/A')}) -> Trip {issue['trip_j_id']} (seq {issue.get('trip_j_sequence', 'N/A')}):")
                logger.error(f"     - Trip {issue['trip_i_id']} ends at: {issue['trip_i_end_time']} (location: {issue['end_location']})")
                logger.error(f"     - Trip {issue['trip_j_id']} starts at: {issue['trip_j_start_time']} (location: {issue['start_location']})")
                logger.error(f"     - Time gap: {issue['time_gap_minutes']:.2f} minutes")
                logger.error(f"     - Distance: {issue['distance_km']:.3f} km")
                logger.error(f"     - Required deadhead time: {issue['deadhead_time_minutes']:.2f} minutes")
                
                # Print full trip details with all columns
                logger.error("")
                logger.error(f"     FULL TRIP DETAILS:")
                logger.error(f"     Trip {issue['trip_i_id']} (Trip i - ends first):")
                if issue.get('trip_i_full'):
                    trip_i_full = issue['trip_i_full']
                    for col, val in trip_i_full.items():
                        logger.error(f"       {col}: {val}")
                else:
                    logger.error(f"       (Full trip data not available)")
                
                logger.error(f"     Trip {issue['trip_j_id']} (Trip j - starts second):")
                if issue.get('trip_j_full'):
                    trip_j_full = issue['trip_j_full']
                    for col, val in trip_j_full.items():
                        logger.error(f"       {col}: {val}")
                else:
                    logger.error(f"       (Full trip data not available)")
                logger.error("")
            if len(timing_issues['zero_gap_nonzero_distance']) > 20:
                logger.error(f"  ... and {len(timing_issues['zero_gap_nonzero_distance']) - 20} more similar issues")
        
        # Negative time gaps (CRITICAL)
        if timing_issues.get('negative_time_gaps'):
            logger.error(f"CRITICAL: Found {len(timing_issues['negative_time_gaps'])} consecutive trip pairs with NEGATIVE time gaps:")
            logger.error("  These arcs are INFEASIBLE - trips cannot occur backwards in time!")
            for idx, issue in enumerate(timing_issues['negative_time_gaps'][:20], 1):  # Show first 20
                logger.error(f"  {idx}. Schedule {issue.get('schedule_number', 'N/A')}: Trip {issue['trip_i_id']} (seq {issue.get('trip_i_sequence', 'N/A')}) -> Trip {issue['trip_j_id']} (seq {issue.get('trip_j_sequence', 'N/A')}):")
                logger.error(f"     - Trip {issue['trip_i_id']} ends at: {issue['trip_i_end_time']} (location: {issue['end_location']})")
                logger.error(f"     - Trip {issue['trip_j_id']} starts at: {issue['trip_j_start_time']} (location: {issue['start_location']})")
                logger.error(f"     - Time gap: {issue['time_gap_minutes']:.2f} minutes (NEGATIVE!)")
                logger.error(f"     - Distance: {issue['distance_km']:.3f} km")
                
                # Print full trip details with all columns
                logger.error("")
                logger.error(f"     FULL TRIP DETAILS:")
                logger.error(f"     Trip {issue['trip_i_id']} (Trip i - ends first):")
                if issue.get('trip_i_full'):
                    trip_i_full = issue['trip_i_full']
                    for col, val in trip_i_full.items():
                        logger.error(f"       {col}: {val}")
                else:
                    logger.error(f"       (Full trip data not available)")
                
                logger.error(f"     Trip {issue['trip_j_id']} (Trip j - starts second):")
                if issue.get('trip_j_full'):
                    trip_j_full = issue['trip_j_full']
                    for col, val in trip_j_full.items():
                        logger.error(f"       {col}: {val}")
                else:
                    logger.error(f"       (Full trip data not available)")
                logger.error("")
            if len(timing_issues['negative_time_gaps']) > 20:
                logger.error(f"  ... and {len(timing_issues['negative_time_gaps']) - 20} more similar issues")
        
        # Insufficient time gaps
        if timing_issues.get('insufficient_time_gaps'):
            logger.warning(f"Found {len(timing_issues['insufficient_time_gaps'])} consecutive trip pairs with INSUFFICIENT time gaps:")
            logger.warning("  Time gap is less than required deadhead travel time")
            for idx, issue in enumerate(timing_issues['insufficient_time_gaps'][:10], 1):  # Show first 10
                logger.warning(f"  {idx}. Schedule {issue.get('schedule_number', 'N/A')}: Trip {issue['trip_i_id']} (seq {issue.get('trip_i_sequence', 'N/A')}) -> Trip {issue['trip_j_id']} (seq {issue.get('trip_j_sequence', 'N/A')}):")
                logger.warning(f"     - Trip {issue['trip_i_id']} ends at: {issue['trip_i_end_time']} (location: {issue['end_location']})")
                logger.warning(f"     - Trip {issue['trip_j_id']} starts at: {issue['trip_j_start_time']} (location: {issue['start_location']})")
                logger.warning(f"     - Time gap: {issue['time_gap_minutes']:.2f} minutes")
                logger.warning(f"     - Required deadhead time: {issue['deadhead_time_minutes']:.2f} minutes")
                logger.warning(f"     - Shortage: {issue['shortage_minutes']:.2f} minutes")
                logger.warning(f"     - Distance: {issue['distance_km']:.3f} km")
            if len(timing_issues['insufficient_time_gaps']) > 10:
                logger.warning(f"  ... and {len(timing_issues['insufficient_time_gaps']) - 10} more similar issues")
        
        # Summary
        total_critical = len(timing_issues.get('zero_gap_nonzero_distance', [])) + len(timing_issues.get('negative_time_gaps', []))
        if total_critical > 0:
            logger.error(f"")
            logger.error(f"SUMMARY: {total_critical} CRITICAL timing issues found that will cause infeasibility!")
        elif timing_issues.get('insufficient_time_gaps'):
            logger.warning(f"")
            logger.warning(f"SUMMARY: {len(timing_issues['insufficient_time_gaps'])} timing issues found (may cause infeasibility)")
        else:
            logger.info("No timing or location issues detected")
        
        logger.info("-" * 80)
        logger.info("=" * 80)
        
        # Log arc connectivity analysis
        connectivity_issues = diagnostics.get('connectivity_issues', {})
        if connectivity_issues:
            logger.info("")
            logger.info("ARC CONNECTIVITY ANALYSIS")
            logger.info("-" * 80)
            
            # Trips missing pull-out arcs
            if connectivity_issues.get('trips_missing_pullout'):
                missing_pullout = connectivity_issues['trips_missing_pullout']
                logger.warning(f"Trips missing pull-out arcs (cannot be reached from depot): {len(missing_pullout)}")
                # Group by reason
                infinite_dist = [t for t in missing_pullout if t['reason'] == 'infinite_distance']
                if infinite_dist:
                    logger.warning(f"  - {len(infinite_dist)} trips due to infinite distance from depot")
                    for trip in infinite_dist[:10]:  # Show first 10
                        logger.warning(f"    Trip {trip['orig_trip_idx']} (Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}): "
                                     f"Start at {trip['start_stop']}, Distance: {trip['depot_distance']:.2f} km")
                if len(missing_pullout) > 10:
                    logger.warning(f"  ... and {len(missing_pullout) - 10} more trips")
            
            # Trips missing pull-in arcs
            if connectivity_issues.get('trips_missing_pullin'):
                missing_pullin = connectivity_issues['trips_missing_pullin']
                logger.warning(f"Trips missing pull-in arcs (cannot return to depot): {len(missing_pullin)}")
                infinite_dist = [t for t in missing_pullin if t['reason'] == 'infinite_distance']
                if infinite_dist:
                    logger.warning(f"  - {len(infinite_dist)} trips due to infinite distance to depot")
                    for trip in infinite_dist[:10]:  # Show first 10
                        logger.warning(f"    Trip {trip['orig_trip_idx']} (Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}): "
                                     f"End at {trip['end_stop']}, Distance: {trip['depot_distance']:.2f} km")
                if len(missing_pullin) > 10:
                    logger.warning(f"  ... and {len(missing_pullin) - 10} more trips")
            
            # Trips with no incoming arcs
            if connectivity_issues.get('trips_no_incoming'):
                no_incoming = connectivity_issues['trips_no_incoming']
                logger.warning(f"Trips with no incoming arcs from other trips: {len(no_incoming)}")
                for trip in no_incoming[:20]:  # Show first 20
                    logger.warning(f"  Trip {trip['orig_trip_idx']} (Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}): "
                                 f"Start at {trip['start_stop']} at {trip['start_time']}")
                if len(no_incoming) > 20:
                    logger.warning(f"  ... and {len(no_incoming) - 20} more trips")
            
            # Trips with no outgoing arcs
            if connectivity_issues.get('trips_no_outgoing'):
                no_outgoing = connectivity_issues['trips_no_outgoing']
                logger.warning(f"Trips with no outgoing arcs to other trips: {len(no_outgoing)}")
                for trip in no_outgoing[:20]:  # Show first 20
                    logger.warning(f"  Trip {trip['orig_trip_idx']} (Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}): "
                                 f"End at {trip['end_stop']} at {trip['end_time']}")
                if len(no_outgoing) > 20:
                    logger.warning(f"  ... and {len(no_outgoing) - 20} more trips")
            
            # Completely isolated trips
            if connectivity_issues.get('trips_isolated'):
                isolated = connectivity_issues['trips_isolated']
                logger.error(f"CRITICAL: Completely isolated trips (no arcs at all): {len(isolated)}")
                for trip in isolated[:20]:  # Show first 20
                    logger.error(f"  Trip {trip['orig_trip_idx']} (Schedule {trip['schedule_number']}, Seq {trip['trip_sequence']}): "
                               f"{trip['start_stop']} -> {trip['end_stop']}, "
                               f"{trip['start_time']} to {trip['end_time']}")
                if len(isolated) > 20:
                    logger.error(f"  ... and {len(isolated) - 20} more trips")
            
            # Zero-time gap and insufficient time issues
            if connectivity_issues.get('zero_time_arc_issues'):
                zero_time_issues = connectivity_issues['zero_time_arc_issues']
                logger.warning(f"Trip pairs with timing issues preventing arc creation: {len(zero_time_issues)}")
                
                # Separate by issue type
                zero_time_nonzero_dist = [i for i in zero_time_issues if i.get('issue') == 'zero_time_nonzero_distance']
                insufficient_time = [i for i in zero_time_issues if i.get('issue') == 'insufficient_time_for_deadhead']
                
                if zero_time_nonzero_dist:
                    logger.warning(f"  - Zero time gap with non-zero distance: {len(zero_time_nonzero_dist)} pairs")
                    for issue in zero_time_nonzero_dist[:5]:
                        logger.warning(f"    Trip {issue['trip_i_idx']} -> Trip {issue['trip_j_idx']}: "
                                     f"Time gap: {issue['trip_gap_minutes']:.2f} min, "
                                     f"Distance: {issue['distance_km']:.3f} km")
                
                if insufficient_time:
                    logger.error(f"  - CRITICAL: Insufficient time for deadhead (arcs missing): {len(insufficient_time)} pairs")
                    logger.error(f"    These arcs SHOULD exist but don't - vehicles CAN wait/idle!")
                    for issue in insufficient_time[:10]:
                        logger.error(f"    Trip {issue['trip_i_idx']} -> Trip {issue['trip_j_idx']}: "
                                    f"Trip gap: {issue['trip_gap_minutes']:.2f} min, "
                                    f"Deadhead time: {issue.get('deadhead_time_minutes', 'N/A'):.2f} min, "
                                    f"Time gap: {issue.get('time_gap_minutes', 'N/A'):.2f} min, "
                                    f"Distance: {issue['distance_km']:.3f} km")
                    if len(insufficient_time) > 10:
                        logger.error(f"    ... and {len(insufficient_time) - 10} more pairs")
                
                if len(zero_time_issues) > (len(zero_time_nonzero_dist) + len(insufficient_time)):
                    remaining = len(zero_time_issues) - len(zero_time_nonzero_dist) - len(insufficient_time)
                    logger.warning(f"  - Other timing issues: {remaining} pairs")
            
            # Infinite distance issues
            if connectivity_issues.get('infinite_distance_issues'):
                inf_dist_issues = connectivity_issues['infinite_distance_issues']
                logger.warning(f"Trip pairs with infinite distance preventing arc creation: {len(inf_dist_issues)}")
                for issue in inf_dist_issues[:10]:  # Show first 10
                    logger.warning(f"  Trip {issue['trip_i_idx']} -> Trip {issue['trip_j_idx']}: "
                                 f"Time gap: {issue['trip_gap_minutes']:.2f} min, "
                                 f"{issue['end_stop']} -> {issue['start_stop']}, "
                                 f"Arc exists: {issue['arc_exists']}")
                if len(inf_dist_issues) > 10:
                    logger.warning(f"  ... and {len(inf_dist_issues) - 10} more pairs")
            
            logger.info("-" * 80)
            logger.info("")
        
        model = Model("NightOut_VSP_AlternateMIP")
        if not solver_output:
            model.hideOutput()
        
        n = self.n_trips
        k = self.depot_name  # Terminal stop location (depot)
        arcs = self.arcs_by_depot[k]
        
        # Decision variables
        # x_{ij}^k: binary variable for arc (i, j) in depot k
        x = {}
        for i, j in arcs:
            x[i, j] = model.addVar(name=f"x_{i}_{j}_{k}", vtype="BINARY")
        
        # z_i: continuous variable for end of service time of trip i
        z = {}
        for i in range(1, 2 * n + 1):
            z[i] = model.addVar(name=f"z_{i}", vtype="C", lb=0.0)
        
        # Objective: minimize total cost
        # min sum_{k} sum_{(i,j) in A^k} c_{ij}^k * x_{ij}^k
        obj_terms = []
        for i, j in arcs:
            cost = self._get_arc_cost(i, j)
            obj_terms.append(cost * x[i, j])
        
        # Add fixed cost per vehicle (number of vehicles = number of pull-out arcs used)
        pull_out_arcs = [(i, j) for i, j in arcs if i == 0]
        vehicle_count = quicksum(x[i, j] for i, j in pull_out_arcs)
        obj_terms.append(self.fixed_cost_multiplier * vehicle_count)
        
        model.setObjective(quicksum(obj_terms), sense="minimize")
        
        # Constraint (9): Each trip must be covered exactly once
        # sum_{k} sum_{(i,j) in A^k: j = T_i or j = T_{n+i}} x_{ij}^k = 1
        # This ensures either original trip T_i or its copy T_{n+i} is served
        # Note: A trip is "covered" if there's an arc entering it (from depot or another trip)
        for trip_idx in range(1, n + 1):
            # Count arcs entering trip T_i (original) - from depot or other trips
            arcs_into_original = quicksum(
                x[i, j] for i, j in arcs if j == trip_idx
            )
            # Count arcs entering trip T_{n+i} (copy) - from depot or other trips
            arcs_into_copy = quicksum(
                x[i, j] for i, j in arcs if j == trip_idx + n
            )
            # Exactly one of them must be served (either original or copy)
            model.addCons(arcs_into_original + arcs_into_copy == 1, 
                         name=f"trip_coverage_{trip_idx}")

        # NEW Constraint: chosen trip (original or copy) must continue
        for trip_idx in range(1, n + 1):
            # Outgoing arcs from original trip
            outgoing_original = quicksum(
                x[i, j] for i, j in arcs if i == trip_idx
            )
            # Outgoing arcs from copy trip
            outgoing_copy = quicksum(
                x[i, j] for i, j in arcs if i == trip_idx + n
            )
            # Exactly one of them must be served (either original or copy)
            model.addCons(
                outgoing_original + outgoing_copy == 1,
                name=f"trip_continuation_{trip_idx}"
            )
        
        # Constraint (10): Flow balance for trips
        # sum_{j:(i,j) in A^k} x_{ij}^k = sum_{h:(h,i) in A^k} x_{hi}^k
        # for all trips i in {T_1, ..., T_{2n}}
        for trip_idx in range(1, 2 * n + 1):
            inflow = quicksum(x[i, j] for i, j in arcs if j == trip_idx)
            outflow = quicksum(x[i, j] for i, j in arcs if i == trip_idx)
            model.addCons(inflow == outflow, name=f"flow_balance_{trip_idx}")
        
        # Constraint (11): Flow balance for depot start (node 0)
        # Vehicles leaving depot = vehicles returning to depot
        depot_start_outflow = quicksum(x[i, j] for i, j in arcs if i == 0)
        depot_end_inflow = quicksum(x[i, j] for i, j in arcs if j == 2 * n + 1)
        model.addCons(depot_start_outflow == depot_end_inflow,
                     name="depot_flow_balance")
        
        # Constraint (12): Sequencing constraint (MTZ-like) with waiting support
        # z_j >= z_i + (a_j - a_i) - M * (1 - x_{ij}^k)
        # for all trips i, j and depot k
        # This ensures that if arc (i,j) is used, then trip j's end time
        # is at least trip i's end time plus the scheduled time difference
        # 
        # CRITICAL: This constraint naturally handles waiting/idle time:
        # - If trip i ends and vehicle waits before trip j starts, the waiting time
        #   is implicitly accounted for in the time difference (a_j - a_i)
        # - The constraint z_j >= z_i ensures proper sequencing regardless of waiting
        # - Waiting does NOT weaken the constraint - it's already properly handled
        M = self.max_rotation_hours * 60.0  # Big-M in minutes
        
        for i, j in arcs:
            if 1 <= i <= 2 * n and 1 <= j <= 2 * n:
                # Map to original trip indices for data lookup
                orig_i = i if i <= n else i - n
                orig_j = j if j <= n else j - n
                
                trip_i = self.trips[orig_i - 1]
                trip_j = self.trips[orig_j - 1]
                
                a_i = trip_i['arrival_time']
                a_j = trip_j['arrival_time']
                
                # z_j >= z_i + (a_j - a_i) - M * (1 - x_{ij}^k)
                # If x_{ij}^k = 1, then z_j >= z_i + (a_j - a_i)
                # If x_{ij}^k = 0, constraint is relaxed (z_j >= z_i + (a_j - a_i) - M)
                model.addCons(
                    z[j] >= z[i] + (a_j - a_i) - M * (1 - x[i, j]),
                    name=f"sequencing_{i}_{j}"
                )
        
        # Constraint (13): Sequencing with vehicle-specific deadhead
        # z_j >= z_i + (a_j - a_i + d_{jk}) - M * (2 - x_{ij}^k - x_{jk}^k)
        # This is a more specific constraint when vehicle k does consecutive arcs
        # For simplicity, we use the general sequencing constraint above
        
        # Constraint (14): Rotation length upper bound
        # z_i <= H for all trips i
        H = self.max_rotation_hours * 60.0  # H in minutes
        for i in range(1, 2 * n + 1):
            model.addCons(z[i] <= H, name=f"rotation_bound_{i}")
        
        # Constraint (15): Nonnegativity (already enforced by lb=0.0)
        
        # Optional: Fleet size constraint
        # Use pull-out arcs to count vehicles (more direct)
        # Use <= instead of == to allow solver flexibility
        # This prevents forcing exactly N vehicles which can create inefficient paths
        # and leave trips unserved when fewer vehicles could serve more trips efficiently
        # 
        # Example: With ==, forcing exactly 25 vehicles might create 5 vehicles with
        # only 1-2 trips each, breaking optimal chains and leaving trips unserved.
        # With <=, solver can use 20 vehicles efficiently to serve more trips.
        vehicle_count_from_pullouts = quicksum(x[i, j] for i, j in arcs if i == 0)
        if fleet_size is not None:
            # Allow up to fleet_size vehicles (not exactly fleet_size)
            # This gives solver flexibility to use fewer vehicles more efficiently
            model.addCons(vehicle_count_from_pullouts <= fleet_size, name="fleet_size_constraint")
        
        # Solve
        logger.info("Solving MIP model...")
        start_time = datetime.now()
        model.optimize()
        solve_time = (datetime.now() - start_time).total_seconds()
        
        status = model.getStatus()
        logger.info(f"Solve completed. Status: {status}, Time: {solve_time:.2f}s")
        
        # Enhanced infeasibility diagnosis
        infeasibility_reasons = []
        if status == 'infeasible':
            logger.error("=" * 80)
            logger.error("OPTIMIZATION INFEASIBLE - DETAILED DIAGNOSIS")
            logger.error("=" * 80)
            logger.error(f"Problem: Cannot find feasible solution with given constraints")
            logger.error("")
            
            # Analyze constraint conflicts
            logger.error("CONSTRAINT ANALYSIS:")
            logger.error("-" * 80)
            
            # Check 1: Fleet size vs trip coverage constraint conflict
            if fleet_size is not None:
                logger.error(f"1. Fleet Size Constraint:")
                logger.error(f"   - Fleet size: {fleet_size}")
                logger.error(f"   - Number of trips: {n}")
                logger.error(f"   - Number of schedules: {diagnostics.get('n_schedules', 'N/A')}")
                
                # Check if each schedule can be served by exactly one vehicle
                if 'Schedule Number' in self.trip_data.columns:
                    num_schedules = self.trip_data['Schedule Number'].nunique()
                    logger.error(f"   - Number of unique schedules: {num_schedules}")
                    
                    if fleet_size == num_schedules:
                        logger.error(f"   ⚠️ CRITICAL: Fleet size ({fleet_size}) equals number of schedules ({num_schedules})")
                        logger.error(f"   → This requires each schedule to be served by exactly one vehicle")
                        logger.error(f"   → If schedules cannot be served independently, this causes infeasibility")
                        
                        # Check if schedules can be partitioned
                        schedules_with_feasible_arcs = set()
                        schedules_with_pullout = set()
                        schedules_with_pullin = set()
                        
                        for i, j in arcs:
                            if i == 0:  # Pull-out arc
                                orig_j = j if j <= n else j - n
                                trip = self.trips[orig_j - 1]
                                schedule_num = trip.get('schedule_number')
                                if schedule_num:
                                    schedules_with_pullout.add(schedule_num)
                            if j == 2 * n + 1:  # Pull-in arc
                                orig_i = i if i <= n else i - n
                                trip = self.trips[orig_i - 1]
                                schedule_num = trip.get('schedule_number')
                                if schedule_num:
                                    schedules_with_pullin.add(schedule_num)
                        
                        logger.error(f"   - Schedules with pull-out arcs: {len(schedules_with_pullout)}/{num_schedules}")
                        logger.error(f"   - Schedules with pull-in arcs: {len(schedules_with_pullin)}/{num_schedules}")
                        
                        if len(schedules_with_pullout) < num_schedules:
                            missing = num_schedules - len(schedules_with_pullout)
                            logger.error(f"   ⚠️ {missing} schedules cannot be reached from depot")
                            infeasibility_reasons.append(f"{missing} schedules cannot be reached from depot")
                        
                        if len(schedules_with_pullin) < num_schedules:
                            missing = num_schedules - len(schedules_with_pullin)
                            logger.error(f"   ⚠️ {missing} schedules cannot return to depot")
                            infeasibility_reasons.append(f"{missing} schedules cannot return to depot")
                        
                        # Check if schedules can be completed within rotation time
                        schedules_exceeding_rotation = []
                        for schedule_num in self.trip_data['Schedule Number'].unique():
                            schedule_trips = self.trip_data[self.trip_data['Schedule Number'] == schedule_num]
                            if len(schedule_trips) > 0:
                                min_start = pd.to_datetime(schedule_trips['Start Time']).min()
                                max_end = pd.to_datetime(schedule_trips['End Time']).max()
                                schedule_duration = (max_end - min_start).total_seconds() / 3600.0
                                if schedule_duration > self.max_rotation_hours:
                                    schedules_exceeding_rotation.append((schedule_num, schedule_duration))
                        
                        if schedules_exceeding_rotation:
                            logger.error(f"   ⚠️ {len(schedules_exceeding_rotation)} schedules exceed max rotation time:")
                            for sched_num, duration in schedules_exceeding_rotation[:5]:
                                logger.error(f"      - Schedule {sched_num}: {duration:.2f}h > {self.max_rotation_hours}h")
                            infeasibility_reasons.append(f"{len(schedules_exceeding_rotation)} schedules exceed max rotation time ({self.max_rotation_hours}h)")
                    
                    # Check minimum vehicles needed
                    min_vehicles_needed = self._estimate_min_vehicles_needed()
                    logger.error(f"   - Estimated minimum vehicles needed: {min_vehicles_needed}")
                    if fleet_size < min_vehicles_needed:
                        logger.error(f"   ⚠️ Fleet size ({fleet_size}) is less than estimated minimum ({min_vehicles_needed})")
                        infeasibility_reasons.append(f"Fleet size ({fleet_size}) is less than estimated minimum ({min_vehicles_needed})")
            
            # Check 2: Rotation time constraint too tight
            logger.error("")
            logger.error(f"2. Rotation Time Constraint:")
            logger.error(f"   - Max rotation hours: {self.max_rotation_hours}")
            if diagnostics['time_span_hours'] is not None:
                logger.error(f"   - Time span of all trips: {diagnostics['time_span_hours']:.2f} hours")
                if diagnostics['time_span_hours'] > self.max_rotation_hours:
                    logger.error(f"   ⚠️ Time span ({diagnostics['time_span_hours']:.2f}h) exceeds max rotation ({self.max_rotation_hours}h)")
                    logger.error(f"   → Consider increasing --max-rotation-hours to at least {diagnostics['time_span_hours']:.1f}")
                    infeasibility_reasons.append(f"Time span ({diagnostics['time_span_hours']:.2f}h) exceeds max rotation ({self.max_rotation_hours}h)")
            
            # Check 3: Arc connectivity issues
            logger.error("")
            logger.error(f"3. Arc Connectivity:")
            logger.error(f"   - Pull-out arcs: {diagnostics['pull_out_arcs']} (need at least {fleet_size if fleet_size else 1})")
            logger.error(f"   - Pull-in arcs: {diagnostics['pull_in_arcs']}")
            logger.error(f"   - Trip-to-trip arcs: {diagnostics['trip_to_trip_arcs']}")
            if diagnostics['pull_out_arcs'] == 0:
                logger.error(f"   ⚠️ No pull-out arcs - depot cannot reach any trips")
                logger.error(f"   → Check depot coordinates and distance matrix")
                infeasibility_reasons.append("No pull-out arcs - depot cannot reach any trips")
            elif fleet_size is not None and diagnostics['pull_out_arcs'] < fleet_size:
                logger.error(f"   ⚠️ Only {diagnostics['pull_out_arcs']} pull-out arcs but fleet size is {fleet_size}")
                infeasibility_reasons.append(f"Only {diagnostics['pull_out_arcs']} pull-out arcs available but fleet size is {fleet_size}")
            if diagnostics['pull_in_arcs'] == 0:
                logger.error(f"   ⚠️ No pull-in arcs - trips cannot return to depot")
                logger.error(f"   → Check depot coordinates and distance matrix")
                infeasibility_reasons.append("No pull-in arcs - trips cannot return to depot")
            if diagnostics['trip_to_trip_arcs'] == 0:
                logger.error(f"   ⚠️ No trip-to-trip arcs - trips cannot be chained")
                logger.error(f"   → Check trip timing and deadhead distances")
                infeasibility_reasons.append("No trip-to-trip arcs - trips cannot be chained")
            
            # Check 4: Isolated trips
            if diagnostics['isolated_trips']:
                logger.error("")
                logger.error(f"4. Isolated Trips:")
                logger.error(f"   - Number of isolated trips: {len(diagnostics['isolated_trips'])}")
                logger.error(f"   ⚠️ These trips have no feasible arcs in or out")
                logger.error(f"   → Check trip timing and distance matrix for these trips")
                infeasibility_reasons.append(f"{len(diagnostics['isolated_trips'])} isolated trips with no feasible arcs")
            
            # Check 5: Distance matrix issues
            logger.error("")
            logger.error(f"5. Distance Matrix:")
            depot_reachable = sum(1 for j in range(1, 2 * n + 1) 
                                 if self._get_distance(self.depot_node, self.trips[(j if j <= n else j - n) - 1]['start_stop']) < float('inf'))
            depot_returnable = sum(1 for i in range(1, 2 * n + 1)
                                  if self._get_distance(self.trips[(i if i <= n else i - n) - 1]['end_stop'], self.depot_node) < float('inf'))
            logger.error(f"   - Trips reachable from depot: {depot_reachable}/{2 * n}")
            logger.error(f"   - Trips that can return to depot: {depot_returnable}/{2 * n}")
            if depot_reachable == 0:
                logger.error(f"   ⚠️ No trips are reachable from depot")
                infeasibility_reasons.append("No trips are reachable from depot")
            if depot_returnable == 0:
                logger.error(f"   ⚠️ No trips can return to depot")
                infeasibility_reasons.append("No trips can return to depot")
            
            # Check 6: Trip timing and location issues
            logger.error("")
            logger.error(f"6. Trip Timing and Location Issues:")
            timing_issues = diagnostics.get('timing_issues', {})
            zero_gap_count = len(timing_issues.get('zero_gap_nonzero_distance', []))
            negative_gap_count = len(timing_issues.get('negative_time_gaps', []))
            insufficient_gap_count = len(timing_issues.get('insufficient_time_gaps', []))
            
            logger.error(f"   - Zero time gap with non-zero distance: {zero_gap_count} (CRITICAL)")
            logger.error(f"   - Negative time gaps: {negative_gap_count} (CRITICAL)")
            logger.error(f"   - Insufficient time gaps: {insufficient_gap_count}")
            
            if zero_gap_count > 0:
                logger.error(f"   ⚠️ {zero_gap_count} trip pairs have zero time gap but require travel distance")
                logger.error(f"   → These arcs are INFEASIBLE - check trip timing data")
                infeasibility_reasons.append(f"{zero_gap_count} trip pairs with zero time gap but non-zero distance (CRITICAL)")
            
            if negative_gap_count > 0:
                logger.error(f"   ⚠️ {negative_gap_count} trip pairs have negative time gaps (backwards in time)")
                logger.error(f"   → These arcs are INFEASIBLE - check trip timing data")
                infeasibility_reasons.append(f"{negative_gap_count} trip pairs with negative time gaps (CRITICAL)")
            
            if insufficient_gap_count > 0:
                logger.error(f"   ⚠️ {insufficient_gap_count} trip pairs have insufficient time for deadhead travel")
                infeasibility_reasons.append(f"{insufficient_gap_count} trip pairs with insufficient time gaps")
            
            logger.error("")
            logger.error("SUGGESTIONS TO FIX:")
            logger.error("  1. Fix trip timing issues:")
            logger.error("     - Check for trips with zero time gap but non-zero distance")
            logger.error("     - Verify trip end times and start times are correct")
            logger.error("     - Add buffer time between consecutive trips if needed")
            logger.error("  2. Increase --max-rotation-hours if time span is too large")
            logger.error("  3. Remove --fleet-size constraint or increase it")
            logger.error("  4. Check distance matrix file (Depot-{number}-Distance-Matrix.parquet)")
            logger.error("  5. Verify depot coordinates are correct")
            logger.error("  6. Review trip data for timing and location inconsistencies")
            logger.error("=" * 80)
            
            # Store infeasibility reasons for saving to file
            diagnostics['infeasibility_reasons'] = infeasibility_reasons if infeasibility_reasons else ["General constraint conflicts detected"]
        
        # Extract solution
        trips_served = []
        vehicle_assignments = defaultdict(list)
        vehicle_id = 0
        
        if status == 'optimal' or status == 'feasible':
            # Get arc values
            x_vals = {}
            for i, j in arcs:
                val = model.getVal(x[i, j])
                x_vals[(i, j)] = val
            
            # Build vehicle paths from solution
            # Start from depot (node 0) and follow arcs to depot end (node 2n+1)
            visited_arcs = set()
            
            # Get all pull-out arcs (depot -> trip)
            pull_out_arcs = [(i, j) for i, j in arcs if i == 0]
            
            for pull_out_i, pull_out_j in pull_out_arcs:
                if x_vals.get((pull_out_i, pull_out_j), 0) >= 0.5:
                    # Start a new vehicle path
                    current_node = pull_out_j
                    vehicle_path = []
                    
                    # Follow path until reaching depot end
                    while current_node != 2 * n + 1:
                        # Find next arc from current node
                        found_next = False
                        for next_i, next_j in arcs:
                            if (next_i == current_node and 
                                x_vals.get((next_i, next_j), 0) >= 0.5 and
                                (next_i, next_j) not in visited_arcs):
                                
                                visited_arcs.add((next_i, next_j))
                                
                                # Add trip to path (map to original trip index)
                                if 1 <= next_j <= 2 * n:
                                    orig_trip_idx = next_j if next_j <= n else next_j - n
                                    trips_served.append(orig_trip_idx)
                                    vehicle_path.append(orig_trip_idx)
                                
                                current_node = next_j
                                found_next = True
                                break
                        
                        if not found_next:
                            break
                    
                    if vehicle_path:
                        vehicle_assignments[f"Vehicle_{vehicle_id}"] = vehicle_path
                        vehicle_id += 1
        
        objective_value = model.getObjVal() if status in ['optimal', 'feasible'] else None
        
        # Identify unserved trips and analyze why they weren't served
        trips_served_set = set(trips_served)  # Convert to set to remove duplicates and for set operations
        all_trip_indices = set(range(1, n + 1))  # Original trips are 1-indexed (1 to n)
        unserved_trips = all_trip_indices - trips_served_set
        
        unserved_analysis = {}
        if unserved_trips and (status == 'optimal' or status == 'feasible'):
            logger.warning("")
            logger.warning("=" * 80)
            logger.warning("UNSERVED TRIPS ANALYSIS")
            logger.warning("=" * 80)
            logger.warning(f"Total trips: {n}")
            logger.warning(f"Trips served: {len(trips_served_set)}")
            logger.warning(f"Trips NOT served: {len(unserved_trips)}")
            logger.warning("")
            
            # Analyze why each unserved trip wasn't served
            for trip_idx in sorted(unserved_trips):
                trip = self.trips[trip_idx - 1]  # Convert to 0-indexed
                trip_info = {
                    'trip_id': trip.get('trip_id', f'Trip_{trip_idx}'),
                    'schedule_number': trip.get('schedule_number', 'N/A'),
                    'trip_sequence': trip.get('trip_sequence', 'N/A'),
                    'start_time': trip.get('start_time', 'N/A'),
                    'end_time': trip.get('end_time', 'N/A'),
                    'start_stop': trip.get('start_stop', 'N/A'),
                    'end_stop': trip.get('end_stop', 'N/A'),
                    'reasons': []
                }
                
                # Check if trip has pull-out arc (can be reached from depot)
                has_pullout = False
                for i, j in arcs:
                    if i == 0 and (j == trip_idx or j == trip_idx + n):
                        if x_vals.get((i, j), 0) >= 0.5:
                            has_pullout = True
                        break
                
                # Check if trip has pull-in arc (can return to depot)
                has_pullin = False
                for i, j in arcs:
                    if j == 2 * n + 1 and (i == trip_idx or i == trip_idx + n):
                        if x_vals.get((i, j), 0) >= 0.5:
                            has_pullin = True
                        break
                
                # Check if trip has any incoming arcs (from other trips or depot)
                has_incoming = False
                for i, j in arcs:
                    if (j == trip_idx or j == trip_idx + n) and i != 0:
                        if x_vals.get((i, j), 0) >= 0.5:
                            has_incoming = True
                            break
                
                # Check if trip has any outgoing arcs (to other trips or depot)
                has_outgoing = False
                for i, j in arcs:
                    if (i == trip_idx or i == trip_idx + n) and j != 2 * n + 1:
                        if x_vals.get((i, j), 0) >= 0.5:
                            has_outgoing = True
                            break
                
                # Check if trip has feasible pull-out arc (even if not selected)
                feasible_pullout_exists = False
                feasible_pullout_cost = None
                for i, j in arcs:
                    if i == 0 and (j == trip_idx or j == trip_idx + n):
                        feasible_pullout_exists = True
                        feasible_pullout_cost = self._get_arc_cost(i, j)
                        break
                
                # Check if trip has feasible pull-in arc (even if not selected)
                feasible_pullin_exists = False
                feasible_pullin_cost = None
                for i, j in arcs:
                    if j == 2 * n + 1 and (i == trip_idx or i == trip_idx + n):
                        feasible_pullin_exists = True
                        feasible_pullin_cost = self._get_arc_cost(i, j)
                        break
                
                # Check if trip has feasible incoming arcs from other trips
                feasible_incoming_arcs = []
                for i, j in arcs:
                    if (j == trip_idx or j == trip_idx + n) and i != 0 and 1 <= i <= 2 * n:
                        feasible_incoming_arcs.append((i, j, self._get_arc_cost(i, j)))
                
                # Check if trip has feasible outgoing arcs to other trips
                feasible_outgoing_arcs = []
                for i, j in arcs:
                    if (i == trip_idx or i == trip_idx + n) and j != 2 * n + 1 and 1 <= j <= 2 * n:
                        feasible_outgoing_arcs.append((i, j, self._get_arc_cost(i, j)))
                
                # Check if trip arc itself exists and its cost
                trip_arc_cost = None
                trip_arc_selected = False
                # Trip arcs: from trip start to trip end (within same trip)
                # In the alternate formulation, trip arcs might be implicit
                # Check if trip appears as a node that can be reached
                
                # Determine reasons with more detail
                if not feasible_pullout_exists:
                    trip_info['reasons'].append("No feasible pull-out arc from depot (cannot be reached from depot)")
                elif not has_pullout:
                    trip_info['reasons'].append(f"Pull-out arc exists (cost: {feasible_pullout_cost:.2f}) but not selected - likely no path to reach this trip")
                
                if not feasible_pullin_exists:
                    trip_info['reasons'].append("No feasible pull-in arc to depot (cannot return to depot)")
                elif not has_pullin:
                    trip_info['reasons'].append(f"Pull-in arc exists (cost: {feasible_pullin_cost:.2f}) but not selected - trip not in any vehicle path")
                
                if len(feasible_incoming_arcs) == 0 and not has_pullout:
                    trip_info['reasons'].append(f"No incoming arcs from other trips (isolated - {len(feasible_incoming_arcs)} feasible incoming arcs)")
                elif len(feasible_incoming_arcs) > 0 and not has_incoming:
                    trip_info['reasons'].append(f"Has {len(feasible_incoming_arcs)} feasible incoming arcs but none selected - not reachable from served trips")
                
                if len(feasible_outgoing_arcs) == 0 and not has_pullin:
                    trip_info['reasons'].append(f"No outgoing arcs to other trips (isolated - {len(feasible_outgoing_arcs)} feasible outgoing arcs)")
                elif len(feasible_outgoing_arcs) > 0 and not has_outgoing:
                    trip_info['reasons'].append(f"Has {len(feasible_outgoing_arcs)} feasible outgoing arcs but none selected - no path from this trip to served trips")
                
                # Key insight: If pull-in exists but pull-out doesn't, trip can't be served
                if feasible_pullin_exists and not feasible_pullout_exists:
                    trip_info['reasons'].append("CRITICAL: Can return to depot but CANNOT be reached from depot - trip is unreachable")
                
                # Key insight: If both exist but trip not served, it's likely cost/connectivity
                if feasible_pullout_exists and feasible_pullin_exists and not has_pullout and not has_pullin:
                    if len(feasible_incoming_arcs) == 0 and len(feasible_outgoing_arcs) == 0:
                        trip_info['reasons'].append("CRITICAL: Completely isolated trip - no connections to other trips, would require dedicated vehicle")
                    else:
                        trip_info['reasons'].append("Both pull-out and pull-in arcs exist but trip not served - likely cost optimization or connectivity issue")
                
                if not trip_info['reasons']:
                    trip_info['reasons'].append("Trip exists in arcs but not selected (likely due to cost/constraints)")
                
                # Add detailed arc information
                trip_info['feasible_pullout_exists'] = feasible_pullout_exists
                trip_info['feasible_pullout_cost'] = feasible_pullout_cost
                trip_info['feasible_pullin_exists'] = feasible_pullin_exists
                trip_info['feasible_pullin_cost'] = feasible_pullin_cost
                trip_info['num_feasible_incoming'] = len(feasible_incoming_arcs)
                trip_info['num_feasible_outgoing'] = len(feasible_outgoing_arcs)
                
                unserved_analysis[trip_idx] = trip_info
                
                # Log unserved trip details
                logger.warning(f"Unserved Trip {trip_idx}:")
                logger.warning(f"  Trip ID: {trip_info['trip_id']}")
                logger.warning(f"  Schedule: {trip_info['schedule_number']}, Sequence: {trip_info['trip_sequence']}")
                logger.warning(f"  Start: {trip_info['start_time']} at {trip_info['start_stop']}")
                logger.warning(f"  End: {trip_info['end_time']} at {trip_info['end_stop']}")
                logger.warning(f"  Reasons: {', '.join(trip_info['reasons'])}")
                logger.warning(f"  Arc Analysis:")
                logger.warning(f"    - Feasible pull-out arc: {trip_info.get('feasible_pullout_exists', False)} (cost: {trip_info.get('feasible_pullout_cost', 'N/A')})")
                logger.warning(f"    - Feasible pull-in arc: {trip_info.get('feasible_pullin_exists', False)} (cost: {trip_info.get('feasible_pullin_cost', 'N/A')})")
                logger.warning(f"    - Feasible incoming arcs from other trips: {trip_info.get('num_feasible_incoming', 0)}")
                logger.warning(f"    - Feasible outgoing arcs to other trips: {trip_info.get('num_feasible_outgoing', 0)}")
                logger.warning("")
            
            logger.warning("=" * 80)
            logger.warning("")
        
        result = {
            'status': status,
            'objective_value': objective_value,
            'trips_served': trips_served,
            'unserved_trips': sorted(list(unserved_trips)) if unserved_trips else [],
            'unserved_analysis': unserved_analysis,
            'vehicle_assignments': dict(vehicle_assignments),
            'solve_time': solve_time,
            'n_vehicles': vehicle_id,
            'diagnostics': diagnostics
        }
        
        # Add infeasibility reasons if status is infeasible
        if status == 'infeasible':
            result['infeasibility_reasons'] = diagnostics.get('infeasibility_reasons', [])
        
        return result


class NightOutVSPOptimizer:
    """
    Night Out VSP Optimizer.
    
    High-level interface for Night Out VSP optimization using existing pipelines.
    """
    
    def __init__(self,
                 operating_cost_multiplier: float = 80.0,
                 fixed_cost_multiplier: float = 16000.0,
                 avg_speed: float = 60.0,
                 max_rotation_hours: float = 12.0,
                 max_dist_zero_time: float = 1.5,
                 enable_idle_arcs: bool = True,
                 max_waiting_time_minutes: Optional[float] = None,
                 idle_penalty_per_minute: float = 0.0,
                 enable_waiting_states: bool = False,
                 waiting_state_penalty_per_minute: float = 0.0,
                 early_pullin_penalty: Optional[float] = None,
                 early_pullin_threshold_minutes: float = 60.0):
        """
        Initialize Night Out VSP Optimizer.
        
        Args:
            operating_cost_multiplier: Cost per km for operating trips
            fixed_cost_multiplier: Fixed cost per vehicle
            avg_speed: Average speed for deadhead calculations (km/h)
            max_rotation_hours: Maximum rotation duration in hours
            max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead
            enable_idle_arcs: If True, add idle continuation arcs for vehicles waiting at same location (Option A)
            max_waiting_time_minutes: Maximum waiting time allowed for idle arcs (None = no limit)
            idle_penalty_per_minute: Cost penalty per minute of waiting/idle time (0 = free waiting)
            enable_waiting_states: If True, add explicit waiting states per location (Option B, fallback to Option A)
            waiting_state_penalty_per_minute: Cost penalty per minute for waiting states (0 = free waiting)
            early_pullin_penalty: Penalty for vehicles returning to depot early (None = no penalty, auto-calculated if None)
            early_pullin_threshold_minutes: Minutes before end of horizon to consider "early" (default: 60.0)
        """
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_rotation_hours = max_rotation_hours
        self.max_dist_zero_time = max_dist_zero_time
        self.enable_idle_arcs = enable_idle_arcs
        self.max_waiting_time_minutes = max_waiting_time_minutes
        self.idle_penalty_per_minute = idle_penalty_per_minute
        self.enable_waiting_states = enable_waiting_states
        self.waiting_state_penalty_per_minute = waiting_state_penalty_per_minute
        self.early_pullin_penalty = early_pullin_penalty
        self.early_pullin_threshold_minutes = early_pullin_threshold_minutes
        
        self.pipeline = None
        self.processed_data = None
        self.time_shifted_data = None
        self.solver = None
        self.results = None
    
    def load_and_preprocess(self, depot_number: str) -> pd.DataFrame:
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
        self.pipeline = ScheduleTripDataPipeline(
            active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
            gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
            gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
            gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
            gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
        )
        
        # Preprocess for Night Out schedule
        self.processed_data = self.pipeline.preprocess_schedule_data(
            depot_list=[depot_name],
            schedule_types=['Night Out'],
            route_prefix=None,
            remove_missing_coords=True
        )
        
        logger.info(f"Preprocessed {len(self.processed_data)} trips")
        return self.processed_data
    
    def apply_time_shift(self, depot_number: str) -> pd.DataFrame:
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
        if self.processed_data is None or self.processed_data.empty:
            raise ValueError("No processed data available. Run load_and_preprocess() first.")
        
        logger.info("Applying time shift to Night Out schedules...")
        
        depot_number_clean = depot_number.lstrip("0") or "0"
        depot_prefixes = [f"D{depot_number_clean}", f"D-{depot_number_clean}", 
                         f"F{depot_number_clean}", f"F-{depot_number_clean}"]
        
        # Copy data to avoid modifying original
        time_shifted_data = self.processed_data.copy()
        
        # Ensure time columns are datetime
        time_shifted_data['Start Time'] = pd.to_datetime(time_shifted_data['Start Time'])
        time_shifted_data['End Time'] = pd.to_datetime(time_shifted_data['End Time'])
        
        # Group by schedule
        if 'Schedule Number' not in time_shifted_data.columns:
            logger.warning("Schedule Number column not found. Cannot apply time shift.")
            self.time_shifted_data = time_shifted_data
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
                    logger.debug(f"Schedule {schedule_num}: Found first trip after 12 AM: seq {trip_seq} at {start_time}")
                    break
            
            if first_after_midnight_idx is not None:
                # Shift all trips starting from this trip onwards (in sequence order)
                trips_to_shift = []
                reference_seq = first_after_midnight_seq
                logger.info(f"Schedule {schedule_num}: First trip after 12 AM is seq {reference_seq}. Shifting all trips from seq {reference_seq} onwards.")
                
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
        self.time_shifted_data = time_shifted_data
        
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
        print("")
        
        # Print the entire dataframe
        pd.set_option('display.max_columns', None)
        pd.set_option('display.width', None)
        pd.set_option('display.max_colwidth', None)
        pd.set_option('display.max_rows', None)
        
        print(time_shifted_sorted.to_string())
        
        print("")
        print("=" * 80)
        print("")
        
        return time_shifted_data
    
    def run_optimization(self, depot_number: str, fleet_size: Optional[int] = None,
                        solver_output: bool = False) -> Dict:
        """
        Run Night Out VSP optimization.
        
        Args:
            depot_number: Depot number (e.g., "08", "52")
            fleet_size: Optional fleet size constraint. If None, set to number of schedules.
            solver_output: Whether to show solver output
        
        Returns:
            Optimization results dictionary
        """
        if self.processed_data is None or self.processed_data.empty:
            self.load_and_preprocess(depot_number)
        
        depot_name = f"Depot-{depot_number.zfill(2)}"
        
        # Calculate fleet size as number of schedules if not provided
        if fleet_size is None:
            if 'Schedule Number' in self.processed_data.columns:
                num_schedules = self.processed_data['Schedule Number'].nunique()
                fleet_size = num_schedules
                logger.info(f"Fleet size set to number of schedules: {fleet_size}")
            else:
                logger.warning("Schedule Number column not found. Fleet size will be determined by optimization.")
        
        # Get depot coordinates
        depot_coords = extract_depot_coordinates_from_data(
            self.processed_data,
            [depot_name]
        )
        
        # Apply time shift to schedules
        time_shifted_data = self.apply_time_shift(depot_number)
        
        # Initialize solver with time-shifted data
        self.solver = NightOutVSPSolver(
            trip_data=time_shifted_data,
            depot_name=depot_name,
            depot_coordinates=depot_coords,
            distance_matrix=None,  # Will be built automatically
            max_rotation_hours=self.max_rotation_hours,
            operating_cost_multiplier=self.operating_cost_multiplier,
            fixed_cost_multiplier=self.fixed_cost_multiplier,
            avg_speed=self.avg_speed,
            max_dist_zero_time=self.max_dist_zero_time,
            enable_idle_arcs=self.enable_idle_arcs,
            max_waiting_time_minutes=self.max_waiting_time_minutes,
            idle_penalty_per_minute=self.idle_penalty_per_minute
        )
        
        # Solve
        self.results = self.solver.solve(
            fleet_size=fleet_size,
            solver_output=solver_output
        )
        
        return self.results
    
    def convert_to_schedule_trip_master(self, vehicle_assignments: Optional[Dict[str, List[int]]] = None) -> pd.DataFrame:
        """
        Convert VSP optimization results to schedule_trip_master format.
        
        This function takes vehicle assignments from the VSP solution and converts them
        to the schedule_trip_master DataFrame format used for optimization.
        
        Args:
            vehicle_assignments: Dictionary mapping vehicle IDs to lists of trip indices.
                If None, uses self.results['vehicle_assignments']
        
        Returns:
            DataFrame in schedule_trip_master format with Vehicle_ID column added.
            Columns include: Schedule Number, Trip Sequence, Route Number, Direction,
            Start Bus Stop ID, Start Time, End Bus Stop ID, End Time, start_lat, start_lon,
            end_lat, end_lon, Vehicle_ID, and other columns from original trip data.
        """
        if vehicle_assignments is None:
            if self.results is None:
                raise ValueError("No results available. Run optimization first.")
            vehicle_assignments = self.results.get('vehicle_assignments', {})
        
        if not vehicle_assignments:
            logger.warning("No vehicle assignments found. Returning empty DataFrame.")
            return pd.DataFrame()
        
        # Use time-shifted data if available, otherwise use processed_data
        trip_data = self.time_shifted_data if self.time_shifted_data is not None else self.processed_data
        
        if trip_data is None or trip_data.empty:
            raise ValueError("No trip data available. Run load_and_preprocess() first.")
        
        # Sort trip_data by start time for consistent ordering (matching solver's trip indexing)
        trip_data_sorted = trip_data.sort_values(by=['Start Time', 'Schedule Number', 'Trip Sequence']).reset_index(drop=True)
        
        # Build vehicle timetables
        vehicle_timetables = []
        
        for vehicle_id, trip_indices in vehicle_assignments.items():
            for trip_idx in trip_indices:
                # Map trip index (1-indexed) to DataFrame row (0-indexed)
                if trip_idx < 1 or trip_idx > len(trip_data_sorted):
                    logger.warning(f"Trip index {trip_idx} out of range. Skipping.")
                    continue
                
                trip_row_idx = trip_idx - 1
                trip_row = trip_data_sorted.iloc[trip_row_idx].copy()
                
                # Add Vehicle_ID column
                trip_row['Vehicle_ID'] = vehicle_id
                
                vehicle_timetables.append(trip_row.to_dict())
        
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
    
    def save_results(self, depot_number: str, output_dir: Optional[str] = None):
        """
        Save optimization results to files.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory (default: vsp-output/)
        """
        if self.results is None:
            logger.warning("No results to save. Run optimization first.")
            return
        
        if output_dir is None:
            output_dir = TS_VSP_ROOT / 'vsp-output' / 'night-out'
        else:
            output_dir = Path(output_dir)
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        depot_name = f"Depot-{depot_number.zfill(2)}"
        timestamp = datetime.now().strftime("%Y%m%d")
        
        # Save results summary
        summary_file = output_dir / f"Depot{depot_number.zfill(2)}_NightOut_Summary_{timestamp}.txt"
        with open(summary_file, 'w') as f:
            f.write("=" * 80 + "\n")
            f.write("Night Out VSP Optimization Results\n")
            f.write("=" * 80 + "\n\n")
            f.write(f"Depot: {depot_name}\n")
            f.write(f"Schedule Type: Night Out\n")
            f.write(f"Status: {self.results['status']}\n")
            f.write(f"Objective Value: {self.results.get('objective_value', 'N/A')}\n")
            f.write(f"Solve Time: {self.results['solve_time']:.2f}s\n")
            f.write(f"Number of Vehicles: {self.results.get('n_vehicles', 0)}\n")
            f.write(f"Trips Served: {len(self.results['trips_served'])}\n")
            f.write(f"Total Trips: {self.solver.n_trips}\n")
            
            # Add diagnostics information
            diagnostics = self.results.get('diagnostics', {})
            if diagnostics:
                f.write("\n" + "=" * 80 + "\n")
                f.write("Problem Diagnostics:\n")
                f.write("=" * 80 + "\n")
                f.write(f"Number of Trips: {diagnostics.get('n_trips', 'N/A')}\n")
                f.write(f"Fleet Size Constraint: {diagnostics.get('fleet_size', 'N/A')}\n")
                f.write(f"Max Rotation Hours: {diagnostics.get('max_rotation_hours', 'N/A')}\n")
                if diagnostics.get('n_schedules'):
                    f.write(f"Number of Schedules: {diagnostics.get('n_schedules', 'N/A')}\n")
                if diagnostics.get('time_span_hours'):
                    f.write(f"Time Span of Trips: {diagnostics.get('time_span_hours', 0):.2f} hours\n")
                f.write(f"Pull-out Arcs: {diagnostics.get('pull_out_arcs', 0)}\n")
                f.write(f"Pull-in Arcs: {diagnostics.get('pull_in_arcs', 0)}\n")
                f.write(f"Trip-to-Trip Arcs: {diagnostics.get('trip_to_trip_arcs', 0)}\n")
                if diagnostics.get('isolated_trips'):
                    f.write(f"Isolated Trips: {len(diagnostics.get('isolated_trips', []))}\n")
            
            # Add infeasibility reasons if status is infeasible
            if self.results['status'] == 'infeasible':
                # Try to get from result first, then from diagnostics
                infeasibility_reasons = self.results.get('infeasibility_reasons', 
                                                         diagnostics.get('infeasibility_reasons', []))
                f.write("\n" + "=" * 80 + "\n")
                f.write("INFEASIBILITY ANALYSIS:\n")
                f.write("=" * 80 + "\n")
                if infeasibility_reasons:
                    f.write("Identified Reasons for Infeasibility:\n\n")
                    for idx, reason in enumerate(infeasibility_reasons, 1):
                        f.write(f"{idx}. {reason}\n")
                else:
                    f.write("No specific reasons identified. General constraint conflicts detected.\n")
                f.write("\n")
                f.write("Suggestions to Fix:\n")
                f.write("1. Fix trip timing issues (zero time gaps with non-zero distances)\n")
                f.write("2. Increase --max-rotation-hours if time span is too large\n")
                f.write("3. Remove --fleet-size constraint or increase it\n")
                f.write("4. Check distance matrix file (Depot-{number}-Distance-Matrix.parquet)\n")
                f.write("5. Verify depot coordinates are correct\n")
                f.write("6. Review trip data for timing and location inconsistencies\n")
            
            f.write("\n" + "=" * 80 + "\n")
            f.write("Vehicle Assignments:\n")
            f.write("=" * 80 + "\n")
            if self.results['vehicle_assignments']:
                for vehicle, trips in self.results['vehicle_assignments'].items():
                    f.write(f"{vehicle}: {trips}\n")
            else:
                f.write("No vehicle assignments (infeasible solution)\n")
        
        logger.info(f"Results saved to {summary_file}")
        
        # Save disconnected trips analysis
        self._save_disconnected_trips_analysis(depot_number, output_dir, timestamp)
        
        # Generate Gantt charts
        try:
            self._plot_gantt_charts(depot_number, output_dir, timestamp)
            logger.info("Gantt charts generated successfully")
        except Exception as e:
            logger.warning(f"Could not generate Gantt charts: {e}")
    
    def _save_disconnected_trips_analysis(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Save detailed analysis of disconnected trips to a file.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filename
        """
        if self.results is None or 'diagnostics' not in self.results:
            return
        
        diagnostics = self.results.get('diagnostics', {})
        connectivity_issues = diagnostics.get('connectivity_issues', {})
        
        if not connectivity_issues:
            return
        
        analysis_file = output_dir / f"Depot{depot_number.zfill(2)}_NightOut_DisconnectedTrips_{timestamp}.txt"
        
        with open(analysis_file, 'w') as f:
            f.write("=" * 80 + "\n")
            f.write("DISCONNECTED TRIPS ANALYSIS\n")
            f.write("=" * 80 + "\n\n")
            f.write(f"Depot: Depot-{depot_number.zfill(2)}\n")
            f.write(f"Analysis Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            # Summary statistics
            f.write("SUMMARY STATISTICS\n")
            f.write("-" * 80 + "\n")
            f.write(f"Total trips: {diagnostics.get('n_trips', 'N/A')}\n")
            f.write(f"Trips missing pull-out arcs: {len(connectivity_issues.get('trips_missing_pullout', []))}\n")
            f.write(f"Trips missing pull-in arcs: {len(connectivity_issues.get('trips_missing_pullin', []))}\n")
            f.write(f"Trips with no incoming arcs: {len(connectivity_issues.get('trips_no_incoming', []))}\n")
            f.write(f"Trips with no outgoing arcs: {len(connectivity_issues.get('trips_no_outgoing', []))}\n")
            f.write(f"Completely isolated trips: {len(connectivity_issues.get('trips_isolated', []))}\n")
            f.write(f"Zero-time gap issues: {len(connectivity_issues.get('zero_time_arc_issues', []))}\n")
            f.write(f"Infinite distance issues: {len(connectivity_issues.get('infinite_distance_issues', []))}\n")
            f.write("\n")
            
            # Detailed lists
            if connectivity_issues.get('trips_missing_pullout'):
                f.write("=" * 80 + "\n")
                f.write("TRIPS MISSING PULL-OUT ARCS (Cannot be reached from depot)\n")
                f.write("=" * 80 + "\n")
                for trip in connectivity_issues['trips_missing_pullout']:
                    f.write(f"Trip {trip['orig_trip_idx']}:\n")
                    f.write(f"  Schedule: {trip['schedule_number']}, Sequence: {trip['trip_sequence']}\n")
                    f.write(f"  Start Stop: {trip['start_stop']}, Start Time: {trip['start_time']}\n")
                    f.write(f"  Depot Distance: {trip['depot_distance']:.3f} km\n")
                    f.write(f"  Reason: {trip['reason']}\n")
                    f.write("\n")
            
            if connectivity_issues.get('trips_missing_pullin'):
                f.write("=" * 80 + "\n")
                f.write("TRIPS MISSING PULL-IN ARCS (Cannot return to depot)\n")
                f.write("=" * 80 + "\n")
                for trip in connectivity_issues['trips_missing_pullin']:
                    f.write(f"Trip {trip['orig_trip_idx']}:\n")
                    f.write(f"  Schedule: {trip['schedule_number']}, Sequence: {trip['trip_sequence']}\n")
                    f.write(f"  End Stop: {trip['end_stop']}, End Time: {trip['end_time']}\n")
                    f.write(f"  Depot Distance: {trip['depot_distance']:.3f} km\n")
                    f.write(f"  Reason: {trip['reason']}\n")
                    f.write("\n")
            
            if connectivity_issues.get('trips_isolated'):
                f.write("=" * 80 + "\n")
                f.write("COMPLETELY ISOLATED TRIPS (No arcs at all)\n")
                f.write("=" * 80 + "\n")
                for trip in connectivity_issues['trips_isolated']:
                    f.write(f"Trip {trip['orig_trip_idx']}:\n")
                    f.write(f"  Schedule: {trip['schedule_number']}, Sequence: {trip['trip_sequence']}\n")
                    f.write(f"  Route: {trip['start_stop']} -> {trip['end_stop']}\n")
                    f.write(f"  Time: {trip['start_time']} to {trip['end_time']}\n")
                    f.write("\n")
            
            if connectivity_issues.get('zero_time_arc_issues'):
                f.write("=" * 80 + "\n")
                f.write("ZERO-TIME GAP ISSUES (Preventing arc creation)\n")
                f.write("=" * 80 + "\n")
                for issue in connectivity_issues['zero_time_arc_issues']:
                    f.write(f"Trip {issue['trip_i_idx']} -> Trip {issue['trip_j_idx']}:\n")
                    f.write(f"  Schedule I: {issue['schedule_i']}, Sequence: {issue['seq_i']}\n")
                    f.write(f"  Schedule J: {issue['schedule_j']}, Sequence: {issue['seq_j']}\n")
                    f.write(f"  Time Gap: {issue['trip_gap_minutes']:.3f} minutes\n")
                    f.write(f"  Distance: {issue['distance_km']:.3f} km\n")
                    f.write(f"  Route: {issue['end_stop']} -> {issue['start_stop']}\n")
                    f.write(f"  Arc Exists: {issue['arc_exists']}\n")
                    f.write("\n")
            
            if connectivity_issues.get('infinite_distance_issues'):
                f.write("=" * 80 + "\n")
                f.write("INFINITE DISTANCE ISSUES (Preventing arc creation)\n")
                f.write("=" * 80 + "\n")
                for issue in connectivity_issues['infinite_distance_issues']:
                    f.write(f"Trip {issue['trip_i_idx']} -> Trip {issue['trip_j_idx']}:\n")
                    f.write(f"  Schedule I: {issue['schedule_i']}, Sequence: {issue['seq_i']}\n")
                    f.write(f"  Schedule J: {issue['schedule_j']}, Sequence: {issue['seq_j']}\n")
                    f.write(f"  Time Gap: {issue['trip_gap_minutes']:.3f} minutes\n")
                    f.write(f"  Route: {issue['end_stop']} -> {issue['start_stop']}\n")
                    f.write(f"  Arc Exists: {issue['arc_exists']}\n")
                    f.write("\n")
        
        logger.info(f"Disconnected trips analysis saved to {analysis_file}")
    
    def _plot_gantt_charts(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Plot before and after Gantt charts using Plotly (HTML format).
        Also plots unserved trips chart if there are unserved trips.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filenames
        """
        if not PLOTLY_AVAILABLE:
            logger.warning("Plotly not available, skipping Gantt charts")
            return
        
        if self.processed_data is None or self.results is None:
            logger.warning("Cannot generate Gantt charts: missing data or results")
            return
        
        try:
            # Plot before chart (original schedules)
            self._plot_before_gantt(depot_number, output_dir, timestamp)
            
            # Plot time-shifted chart (if available)
            if self.time_shifted_data is not None:
                self._plot_time_shifted_gantt(depot_number, output_dir, timestamp)
            
            # Plot after chart (optimized vehicle assignments)
            self._plot_after_gantt(depot_number, output_dir, timestamp)
            
            # Plot unserved trips chart (if there are unserved trips)
            if self.results.get('unserved_trips'):
                self._plot_unserved_gantt(depot_number, output_dir, timestamp)
            
        except Exception as e:
            logger.error(f"Error generating Gantt charts: {e}", exc_info=True)
        
        # Save schedule_trip_master format
        try:
            schedule_trip_master = self.convert_to_schedule_trip_master()
            if not schedule_trip_master.empty:
                schedule_trip_master_file = output_dir / f"Depot{depot_number.zfill(2)}_NightOut_ScheduleTripMaster_{timestamp}.csv"
                schedule_trip_master.to_csv(schedule_trip_master_file, index=False)
                logger.info(f"Schedule trip master saved to {schedule_trip_master_file}")
            else:
                logger.warning("Schedule trip master is empty. Not saving.")
        except Exception as e:
            logger.error(f"Error saving schedule trip master: {e}", exc_info=True)
    
    def _plot_time_shifted_gantt(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Plot Gantt chart showing time-shifted schedule assignments.
        Uses Plotly to create interactive HTML chart.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filename
        """
        if self.time_shifted_data is None:
            logger.warning("Cannot plot time-shifted chart: time_shifted_data not available")
            return
        
        if 'Schedule Number' not in self.time_shifted_data.columns:
            logger.warning("Cannot plot time-shifted chart: Schedule Number column missing")
            return
        
        records = []
        
        # Group trips by schedule and create records
        schedules = self.time_shifted_data.groupby('Schedule Number')
        
        for schedule_num, schedule_trips in schedules:
            schedule_trips = schedule_trips.sort_values('Trip Sequence')
            
            for _, trip in schedule_trips.iterrows():
                start_time = pd.to_datetime(trip['Start Time'])
                end_time = pd.to_datetime(trip['End Time'])
                
                # Handle day wrap-around
                if end_time < start_time:
                    end_time = end_time + pd.Timedelta(days=1)
                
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
            logger.warning("No records to plot for time-shifted chart")
            return
        
        gantt_df = pd.DataFrame(records)
        
        # Ensure datetime columns are properly formatted
        gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
        gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
        
        # Remove any rows with invalid dates
        gantt_df = gantt_df.dropna(subset=['Start', 'End'])
        
        if gantt_df.empty:
            logger.warning("No valid trips to plot in time-shifted chart")
            return
        
        # Create timeline plot
        fig = px.timeline(
            gantt_df,
            x_start='Start',
            x_end='End',
            y='Schedule',
            color='Schedule Number',
            hover_data=['Trip ID', 'Trip Sequence', 'Start_Stop', 'End_Stop'],
            title=f'Time-Shifted Night Out Schedules - Depot {depot_number.zfill(2)}'
        )
        
        fig.update_layout(
            height=max(600, len(gantt_df['Schedule'].unique()) * 30),
            showlegend=True,
            xaxis_title='Time',
            yaxis_title='Schedule Number'
        )
        
        # Save to file
        filename = output_dir / f"Depot{depot_number.zfill(2)}_NightOut_TimeShifted_{timestamp}.html"
        fig.write_html(str(filename))
        logger.info(f"Time-shifted Gantt chart saved to {filename}")
    
    def _plot_before_gantt(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Plot Gantt chart showing original schedule assignments (before optimization).
        Uses Plotly to create interactive HTML chart.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filename
        """
        if 'Schedule Number' not in self.processed_data.columns:
            logger.warning("Cannot plot before chart: Schedule Number column missing")
            return
        
        records = []
        
        # Group trips by schedule and create records
        schedules = self.processed_data.groupby('Schedule Number')
        
        for schedule_num, schedule_trips in schedules:
            schedule_trips = schedule_trips.sort_values('Trip Sequence')
            
            for _, trip in schedule_trips.iterrows():
                start_time = pd.to_datetime(trip['Start Time'])
                end_time = pd.to_datetime(trip['End Time'])
                
                # Handle day wrap-around
                if end_time < start_time:
                    end_time = end_time + pd.Timedelta(days=1)
                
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
            logger.warning("No trips to plot in before chart")
            return
        
        gantt_df = pd.DataFrame(records)
        
        # Ensure datetime columns are properly formatted
        gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
        gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
        
        # Remove any rows with invalid dates
        gantt_df = gantt_df.dropna(subset=['Start', 'End'])
        
        if gantt_df.empty:
            logger.warning("No valid trips to plot in before chart")
            return
        
        # Create timeline plot
        fig = px.timeline(
            gantt_df,
            x_start='Start',
            x_end='End',
            y='Schedule',
            color='Schedule Number',
            hover_data=['Trip ID', 'Trip Sequence', 'Start_Stop', 'End_Stop'],
            title='Before Optimization: Original Schedule Assignments'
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
            height=max(600, len(schedule_list) * 30),
            xaxis_title='Time',
            yaxis_title='Schedule',
            title_x=0.5
        )
        
        # Save as HTML
        output_file = output_dir / f"gantt_before_Depot{depot_number.zfill(2)}_{timestamp}.html"
        fig.write_html(str(output_file))
        logger.info(f"Before Gantt chart saved to {output_file}")
    
    def _plot_after_gantt(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Plot Gantt chart showing optimized vehicle assignments (after optimization).
        Uses Plotly to create interactive HTML chart.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filename
        """
        if not self.results or 'vehicle_assignments' not in self.results:
            logger.warning("Cannot plot after chart: vehicle assignments missing")
            return
        
        vehicle_assignments = self.results['vehicle_assignments']
        
        if not vehicle_assignments:
            logger.warning("Cannot plot after chart: no vehicle assignments")
            return
        
        # Create mapping from trip_id (1-indexed) to trip data
        # trip_id matches the order in which trips were sorted in _prepare_trips
        # Use time-shifted data if available, otherwise use original processed data
        data_to_use = self.time_shifted_data if self.time_shifted_data is not None else self.processed_data
        sorted_data = data_to_use.sort_values(by=['Start Time', 'Schedule Number', 'Trip Sequence'])
        trip_map = {}
        for idx, (_, row) in enumerate(sorted_data.iterrows(), start=1):
            trip_map[idx] = {
                'start_time': pd.to_datetime(row['Start Time']),
                'end_time': pd.to_datetime(row['End Time']),
                'schedule_number': row.get('Schedule Number', ''),
                'trip_sequence': row.get('Trip Sequence', 0),
                'start_stop': str(row.get('Start Bus Stop ID', '')),
                'end_stop': str(row.get('End Bus Stop ID', ''))
            }
        
        records = []
        
        # Create records for each vehicle and trip assignment
        for vehicle_id, trip_ids in sorted(vehicle_assignments.items()):
            for trip_id in trip_ids:
                if trip_id in trip_map:
                    trip_data = trip_map[trip_id]
                    start_time = trip_data['start_time']
                    end_time = trip_data['end_time']
                    
                    # Handle day wrap-around
                    if end_time < start_time:
                        end_time = end_time + pd.Timedelta(days=1)
                    
                    records.append({
                        'Vehicle': vehicle_id,
                        'Trip ID': trip_id,
                        'Schedule': str(trip_data['schedule_number']),
                        'Trip Sequence': trip_data['trip_sequence'],
                        'Start': start_time,
                        'End': end_time,
                        'Start_Stop': trip_data['start_stop'],
                        'End_Stop': trip_data['end_stop']
                    })
        
        if not records:
            logger.warning("No trips to plot in after chart")
            return
        
        gantt_df = pd.DataFrame(records)
        
        # Ensure datetime columns are properly formatted
        gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
        gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
        
        # Remove any rows with invalid dates
        gantt_df = gantt_df.dropna(subset=['Start', 'End'])
        
        if gantt_df.empty:
            logger.warning("No valid trips to plot in after chart")
            return
        
        # Create timeline plot
        fig = px.timeline(
            gantt_df,
            x_start='Start',
            x_end='End',
            y='Vehicle',
            color='Schedule',
            hover_data=['Trip ID', 'Trip Sequence', 'Start_Stop', 'End_Stop'],
            title='After Optimization: Vehicle Assignments'
        )
        
        # Configure y-axis
        vehicle_list = sorted(gantt_df['Vehicle'].unique())
        fig.update_yaxes(
            categoryorder='array',
            categoryarray=vehicle_list,
            autorange='reversed',
            tickfont=dict(size=10)
        )
        
        # Configure layout
        fig.update_layout(
            height=max(600, len(vehicle_list) * 30),
            xaxis_title='Time',
            yaxis_title='Vehicle',
            title_x=0.5
        )
        
        # Save as HTML
        output_file = output_dir / f"gantt_after_Depot{depot_number.zfill(2)}_{timestamp}.html"
        fig.write_html(str(output_file))
        logger.info(f"After Gantt chart saved to {output_file}")
    
    def _plot_unserved_gantt(self, depot_number: str, output_dir: Path, timestamp: str):
        """
        Plot Gantt chart showing unserved trips (trips not assigned to any vehicle).
        Uses Plotly to create interactive HTML chart.
        
        Args:
            depot_number: Depot number
            output_dir: Output directory
            timestamp: Timestamp string for filename
        """
        if not self.results or 'unserved_trips' not in self.results:
            logger.warning("Cannot plot unserved trips chart: unserved trips data missing")
            return
        
        unserved_trip_indices = self.results['unserved_trips']
        
        if not unserved_trip_indices:
            logger.info("No unserved trips to plot")
            return
        
        # Create mapping from trip_id (1-indexed) to trip data
        # Use time-shifted data if available, otherwise use original processed data
        data_to_use = self.time_shifted_data if self.time_shifted_data is not None else self.processed_data
        sorted_data = data_to_use.sort_values(by=['Start Time', 'Schedule Number', 'Trip Sequence'])
        trip_map = {}
        for idx, (_, row) in enumerate(sorted_data.iterrows(), start=1):
            trip_map[idx] = {
                'start_time': pd.to_datetime(row['Start Time']),
                'end_time': pd.to_datetime(row['End Time']),
                'schedule_number': row.get('Schedule Number', ''),
                'trip_sequence': row.get('Trip Sequence', 0),
                'start_stop': str(row.get('Start Bus Stop ID', '')),
                'end_stop': str(row.get('End Bus Stop ID', ''))
            }
        
        records = []
        
        # Create records for each unserved trip
        for trip_id in sorted(unserved_trip_indices):
            if trip_id in trip_map:
                trip_data = trip_map[trip_id]
                start_time = trip_data['start_time']
                end_time = trip_data['end_time']
                
                # Handle day wrap-around
                if end_time < start_time:
                    end_time = end_time + pd.Timedelta(days=1)
                
                # Get unserved analysis if available
                unserved_analysis = self.results.get('unserved_analysis', {})
                trip_analysis = unserved_analysis.get(trip_id, {})
                reasons = trip_analysis.get('reasons', [])
                reason_text = '; '.join(reasons[:2]) if reasons else 'Not assigned'  # Show first 2 reasons
                
                records.append({
                    'Schedule': f"Schedule {trip_data['schedule_number']}",
                    'Trip ID': trip_id,
                    'Schedule Number': str(trip_data['schedule_number']),
                    'Trip Sequence': trip_data['trip_sequence'],
                    'Start': start_time,
                    'End': end_time,
                    'Start_Stop': trip_data['start_stop'],
                    'End_Stop': trip_data['end_stop'],
                    'Reason': reason_text
                })
        
        if not records:
            logger.warning("No valid unserved trips to plot")
            return
        
        gantt_df = pd.DataFrame(records)
        
        # Ensure datetime columns are properly formatted
        gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
        gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
        
        # Remove any rows with invalid dates
        gantt_df = gantt_df.dropna(subset=['Start', 'End'])
        
        if gantt_df.empty:
            logger.warning("No valid trips to plot in unserved trips chart")
            return
        
        # Create timeline plot
        fig = px.timeline(
            gantt_df,
            x_start='Start',
            x_end='End',
            y='Schedule',
            color='Schedule Number',
            hover_data=['Trip ID', 'Trip Sequence', 'Start_Stop', 'End_Stop', 'Reason'],
            title=f'Unserved Trips - Depot {depot_number.zfill(2)}'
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
            height=max(600, len(schedule_list) * 30),
            xaxis_title='Time',
            yaxis_title='Schedule',
            title_x=0.5
        )
        
        # Save as HTML
        output_file = output_dir / f"gantt_unserved_Depot{depot_number.zfill(2)}_{timestamp}.html"
        fig.write_html(str(output_file))
        logger.info(f"Unserved trips Gantt chart saved to {output_file}")


def main():
    """Main entry point for Night Out VSP optimization."""
    parser = argparse.ArgumentParser(
        description="Night Out VSP Optimization using Alternate MIP Formulation"
    )
    parser.add_argument(
        '--depot',
        type=str,
        required=True,
        help='Depot number (e.g., 08, 52)'
    )
    parser.add_argument(
        '--max-rotation-hours',
        type=float,
        default=12.0,
        help='Maximum rotation duration in hours (default: 12.0)'
    )
    parser.add_argument(
        '--fleet-size',
        type=int,
        default=None,
        help='Optional fleet size constraint (default: number of schedules)'
    )
    parser.add_argument(
        '--solver-output',
        action='store_true',
        help='Show solver output'
    )
    parser.add_argument(
        '--operating-cost',
        type=float,
        default=80.0,
        help='Operating cost per km (default: 80.0)'
    )
    parser.add_argument(
        '--fixed-cost',
        type=float,
        default=16000.0,
        help='Fixed cost per vehicle (default: 16000.0)'
    )
    parser.add_argument(
        '--avg-speed',
        type=float,
        default=60.0,
        help='Average speed for deadhead calculations in km/h (default: 60.0)'
    )
    parser.add_argument(
        '--max-dist-zero-time',
        type=float,
        default=1.5,
        help='Maximum distance (km) allowed for zero-time deadhead (default: 1.5)'
    )
    parser.add_argument(
        '--enable-idle-arcs',
        action='store_true',
        default=True,
        help='Enable idle continuation arcs for vehicles waiting at same location (default: True)'
    )
    parser.add_argument(
        '--disable-idle-arcs',
        action='store_false',
        dest='enable_idle_arcs',
        help='Disable idle continuation arcs'
    )
    parser.add_argument(
        '--max-waiting-time',
        type=float,
        default=None,
        help='Maximum waiting time in minutes for idle arcs (default: None = no limit)'
    )
    parser.add_argument(
        '--idle-penalty',
        type=float,
        default=0.0,
        help='Cost penalty per minute of waiting/idle time (default: 0.0 = free waiting)'
    )
    parser.add_argument(
        '--enable-waiting-states',
        action='store_true',
        default=False,
        help='Enable explicit waiting states per location (Option B, fallback to Option A)'
    )
    parser.add_argument(
        '--waiting-state-penalty',
        type=float,
        default=0.0,
        help='Cost penalty per minute for waiting states (default: 0.0 = free waiting)'
    )
    parser.add_argument(
        '--early-pullin-penalty',
        type=float,
        default=None,
        help='Penalty for vehicles returning to depot early (default: None = auto-calculated as 10x fixed cost)'
    )
    parser.add_argument(
        '--early-pullin-threshold',
        type=float,
        default=60.0,
        help='Minutes before end of horizon to consider "early" pull-in (default: 60.0)'
    )
    parser.add_argument(
        '--disable-early-pullin-penalty',
        action='store_const',
        const=0.0,
        dest='early_pullin_penalty',
        help='Disable early pull-in penalty (allow early vehicle termination)'
    )
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("Night Out VSP Optimization - Alternate MIP Formulation")
    print("=" * 80)
    print(f"Depot: {args.depot}")
    print(f"Schedule Type: Night Out")
    print(f"Max Rotation Hours: {args.max_rotation_hours}")
    print(f"Fleet Size: {'Specified: ' + str(args.fleet_size) if args.fleet_size else 'Auto (number of schedules)'}")
    print(f"Distance Matrix: Will check for Depot-{args.depot.zfill(2)}-Distance-Matrix.parquet")
    print(f"Output: vsp-output/night-out/ (all results will be saved here)")
    print("=" * 80)
    print()
    
    # Initialize optimizer
    optimizer = NightOutVSPOptimizer(
        operating_cost_multiplier=args.operating_cost,
        fixed_cost_multiplier=args.fixed_cost,
        avg_speed=args.avg_speed,
        max_rotation_hours=args.max_rotation_hours,
        max_dist_zero_time=args.max_dist_zero_time,
        enable_idle_arcs=args.enable_idle_arcs,
        max_waiting_time_minutes=args.max_waiting_time,
        idle_penalty_per_minute=args.idle_penalty,
        enable_waiting_states=args.enable_waiting_states,
        waiting_state_penalty_per_minute=args.waiting_state_penalty,
        early_pullin_penalty=args.early_pullin_penalty,
        early_pullin_threshold_minutes=args.early_pullin_threshold
    )
    
    # Load and preprocess
    optimizer.load_and_preprocess(args.depot)
    
    # Run optimization
    results = optimizer.run_optimization(
        depot_number=args.depot,
        fleet_size=args.fleet_size,
        solver_output=args.solver_output
    )
    
    # Print results
    print("\n" + "=" * 80)
    print("Optimization Results")
    print("=" * 80)
    print(f"Status: {results['status']}")
    print(f"Objective Value: {results.get('objective_value', 'N/A')}")
    print(f"Solve Time: {results['solve_time']:.2f}s")
    print(f"Number of Vehicles: {results.get('n_vehicles', 0)}")
    print(f"Trips Served: {len(results['trips_served'])}")
    print(f"Total Trips: {optimizer.solver.n_trips}")
    if results.get('unserved_trips'):
        print(f"Trips NOT Served: {len(results['unserved_trips'])}")
        print(f"Unserved Trip Indices: {results['unserved_trips']}")
    print("=" * 80)
    
    # Save results
    optimizer.save_results(args.depot)
    
    print(f"\nResults saved to vsp-output/night-out/")
    print(f"Gantt charts (before, after, and unserved trips if applicable) saved as HTML files to vsp-output/night-out/")


if __name__ == "__main__":
    main()

