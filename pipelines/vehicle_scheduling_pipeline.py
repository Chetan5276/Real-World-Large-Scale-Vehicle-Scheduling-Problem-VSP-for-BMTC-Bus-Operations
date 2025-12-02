"""
Vehicle Scheduling Problem (VSP) Pipeline.

This module provides Vehicle Scheduling Problem optimization capabilities:
- Network arc generation (trips, deadheads, pull-out/in, circulation)
- VSP optimization using pyscipopt (Version 1: minimize cost, Version 2: maximize trip km - minimize interlining)
- Vehicle schedule construction
- Road network distance integration
- Multi-depot support
- Visualization of vehicle schedules (Gantt charts)

The VSP pipeline integrates with:
- Data Preprocessing Pipeline: Trip data (Schedule Number, Trip Sequence, Start/End Times, Stop IDs)
- Road Network Distance Engine: Distance calculations using road network graphs

Key Classes:
    VSPSolver: Core VSP solver using network flow formulation
    VehicleSchedulingPipeline: Complete VSP pipeline with multi-depot support
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Set, Tuple, Optional, Union
from datetime import datetime, timedelta
import logging
from collections import defaultdict
import time
import re
import pickle
import networkx as nx

try:
    from pyscipopt import Model, quicksum
    SCIP_AVAILABLE = True
except ImportError:
    SCIP_AVAILABLE = False
    logging.warning("pyscipopt not available. VSP optimization will not work.")

try:
    import plotly.express as px
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False
    logging.warning("plotly not available. Visualizations will not work.")

from .road_network_distance_pipeline import RoadNetworkDistanceEngine
from .data_pipeline_config import VSP_CONFIG, VSP_EXCLUDED_DEPOTS, VSP_NON_EXISTENT_DEPOTS, ROAD_NETWORK_CONFIG
from .data_pipeline_utils import remove_depot_trips

logger = logging.getLogger(__name__)


def extract_depot_coordinates_from_data(trip_data: pd.DataFrame, 
                                        depot_names: List[str]) -> Dict[str, Tuple[float, float]]:
    """
    Extract depot coordinates from trip data based on depot names.
    
    Looks for depot-related stops (starting with D{number} or F{number}) in the trip data
    and extracts coordinates from the first trip associated with each depot.
    
    Args:
        trip_data: DataFrame with trip data containing:
            - Start Bus Stop ID, End Bus Stop ID
            - start_lat, start_lon, end_lat, end_lon
            - Depot (optional column)
        depot_names: List of depot names (e.g., ["Depot-08", "Depot-17"])
    
    Returns:
        Dictionary mapping depot names to (lat, lon) tuples
    """
    depot_coordinates = {}
    
    for depot_name in depot_names:
        depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
        depot_prefixes = (f"D{depot_number}", f"F{depot_number}")
        
        # Try to find depot coordinates from trip data
        depot_trips = None
        
        # Method 1: Check if Depot column exists and matches
        if 'Depot' in trip_data.columns:
            depot_trips = trip_data[
                trip_data['Depot'].astype(str).str.strip().str.lower() == depot_name.lower().strip()
            ]
        
        # Method 2: Check for depot-related stops (D{number} or F{number})
        if depot_trips is None or depot_trips.empty:
            depot_mask = (
                trip_data["Start Bus Stop ID"].astype(str).str.startswith(depot_prefixes) |
                trip_data["End Bus Stop ID"].astype(str).str.startswith(depot_prefixes)
            )
            depot_trips = trip_data[depot_mask]
        
        # Extract coordinates from first depot trip
        if not depot_trips.empty:
            first_trip = depot_trips.iloc[0]
            if pd.notna(first_trip.get('start_lat')) and pd.notna(first_trip.get('start_lon')):
                depot_coordinates[depot_name] = (
                    float(first_trip['start_lat']),
                    float(first_trip['start_lon'])
                )
                logger.info(f"Extracted coordinates for {depot_name}: {depot_coordinates[depot_name]}")
            else:
                logger.warning(f"Could not extract coordinates for {depot_name}: missing lat/lon")
        else:
            logger.warning(f"No trips found for {depot_name}, cannot extract coordinates")
    
    return depot_coordinates


class VSPSolver:
    """
    Vehicle Scheduling Problem Solver.
    
    Solves the VSP using network flow formulation to assign trips to vehicles.
    Supports two optimization versions:
    - Version 1: Minimize total cost (operating + fixed) with all trips served
    - Version 2: Maximize trip kilometers minus interlining distance (trips can be dropped)
    
    Uses road network distances for accurate distance calculations.
    Integrates with Road Network Distance Engine for distance computations.
    """
    
    def __init__(self,
                 trip_data: pd.DataFrame,
                 vsp_type: str,
                 depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None,
                 distance_matrix: Optional[Dict[str, Dict[str, float]]] = None,
                 distance_matrix_data: Optional[pd.DataFrame] = None,
                 operating_cost_multiplier: float = 80.0,
                 fixed_cost_multiplier: float = 16000.0,
                 avg_speed: float = 25.0,
                 max_dist_zero_time: float = 1.5):
        """
        Initialize VSP Solver.
        
        Args:
            trip_data: DataFrame with trip data. Required columns:
                - Schedule Number, Trip Sequence
                - Start Time, End Time
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon (for distance calculations)
                - Depot (optional, if not in trip_data, will be inferred)
            depot_coordinates: Dictionary mapping depot names to (lat, lon) tuples
                Example: {"Depot-08": (12.9716, 77.5946)}
            distance_matrix: Optional pre-computed distance matrix.
                Format: {stop_id: {stop_id: distance_km}}
            distance_matrix_data: Optional DataFrame to use for distance matrix computation.
                If provided, this data (which should include depot trips) will be used
                for computing the distance matrix instead of trip_data. This ensures
                depot stops are included in the distance matrix.
            operating_cost_multiplier: Cost per km for operating trips
            fixed_cost_multiplier: Fixed cost per vehicle
            avg_speed: Average speed for deadhead calculations (km/h)
            max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead
        """
        if not SCIP_AVAILABLE:
            raise ImportError("pyscipopt is required for VSP optimization. Install with: pip install pyscipopt")
        
        self.trip_data = trip_data.copy()
        self.vsp_type = vsp_type
        self.depot_coordinates = depot_coordinates or {}
        self.distance_matrix = distance_matrix or {}
        self.distance_matrix_data = distance_matrix_data.copy() if distance_matrix_data is not None else None
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_dist_zero_time = max_dist_zero_time
        
        # Cache for depot number
        self._depot_number = None
        # Cache for route number (used in route VSP type)
        self._route_number = None
        # Route-specific distance matrix (used in route VSP type)
        self.route_distance_matrix = {}
        
        # Ensure time columns are datetime
        if 'Start Time' in self.trip_data.columns:
            self.trip_data['Start Time'] = pd.to_datetime(self.trip_data['Start Time'])
        if 'End Time' in self.trip_data.columns:
            self.trip_data['End Time'] = pd.to_datetime(self.trip_data['End Time'])
        
        # Initialize road network distance engine (lazy loading - only loads graph if needed)
        # First check if distance files exist before loading graph
        self.road_network_engine = None  # Will be initialized lazily if needed
        
        # Generate distance matrix if not provided
        if not self.distance_matrix:
            if self.vsp_type == 'depot':
                self._build_distance_matrix_road_network()
            elif self.vsp_type == 'route':
                self._build_route_distance_matrix_road_network()
            else:
                raise ValueError(f"Invalid VSP type: {self.vsp_type}")
        else:
            # Distance matrix provided - ensure it's in dict format
            if isinstance(self.distance_matrix, pd.DataFrame):
                self.distance_matrix = self.distance_matrix.to_dict(orient='index')
            elif not isinstance(self.distance_matrix, dict):
                raise ValueError(f"distance_matrix must be a dict or DataFrame, got {type(self.distance_matrix)}")
        
        # Prepare trip data
        self._prepare_trip_data()
        
        logger.info(f"VSP Solver initialized with {len(self.trip_data)} trips")
    
    def _extract_depot_number(self) -> Optional[str]:
        """Extract depot number from trip data, checking multiple column names."""
        depot_number = None
        
        # Check multiple possible column names
        depot_col = None
        if 'Depot' in self.trip_data.columns:
            depot_col = 'Depot'
        elif 'Depot Identifier' in self.trip_data.columns:
            depot_col = 'Depot Identifier'
        
        if depot_col:
            depot_names = self.trip_data[depot_col].dropna().unique().tolist()
            if depot_names:
                depot_name = depot_names[0]  # Use first depot
                depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
                # Extract depot coordinates if not provided
                if not self.depot_coordinates:
                    self.depot_coordinates = extract_depot_coordinates_from_data(self.trip_data, depot_names)
        
        return depot_number

    def _extract_route_number(self) -> Optional[str]:
        """
        Extract route number from trip data.
        
        Returns:
            Route number string or None if not found
            
        Raises:
            KeyError: If 'Route Number' column doesn't exist
            IndexError: If trip_data is empty (no value_counts available)
        """
        try:
            route_number = self.trip_data['Route Number'].value_counts().index[0]
            return route_number
        except (KeyError, IndexError) as e:
            logger.warning(f"Could not extract route number: {e}")
            return None

    def _build_route_distance_matrix_road_network(self):
        """Build Route distance matrix using road network distances from parquet files or by computing."""
        logger.info("Building Route distance matrix using road network distances...")
        
        # Extract route number from trip data
        route_number = self._extract_route_number()
        self._route_number = route_number

        logger.info(f"Building Route distance matrix for route {route_number}")
        
        # First check if distance files exist without loading graph
        route_distance_matrix_file_exists = RoadNetworkDistanceEngine.check_route_distance_files_exist(
            route_number=route_number
        )
        
        if route_distance_matrix_file_exists:
            # Files exist - initialize engine without loading graph (will load if needed for other operations)
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=False)
            
            # Load distance files
            route_distance_matrix = self.road_network_engine.load_distance_files(route_number=route_number)

            if route_distance_matrix is not None:
                logger.info(f"Using existing route distance matrix for route {route_number}")
                # Convert DataFrame to nested dict format for _get_distance method
                self.route_distance_matrix = route_distance_matrix.to_dict(orient='index')
            else:
                logger.warning(f"Route distance matrix check passed but loading failed. Computing route distance matrix...")
                # Initialize engine with graph loading
                if self.road_network_engine is None:
                    self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
                self._build_route_distance_matrix_from_computation(route_number)
        else:
            # Files don't exist - need to compute, so load graph
            logger.info(f"Route distance matrix not found for route {route_number}, computing route distance matrix...")
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
            self._build_route_distance_matrix_from_computation(route_number)
    
    def _build_distance_matrix_road_network(self):
        """Build distance matrix using road network distances from parquet files or by computing."""
        logger.info("Building distance matrix using road network distances...")
        
        # Extract depot number from trip data
        depot_number = self._extract_depot_number()
        self._depot_number = depot_number
        
        # First check if distance files exist without loading graph
        distance_matrix_file_exists = RoadNetworkDistanceEngine.check_distance_files_exist(
            depot_number=depot_number
        )
        
        if distance_matrix_file_exists:
            # Files exist - initialize engine without loading graph (will load if needed for other operations)
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=False)
            
            # Load distance files
            distance_matrix = self.road_network_engine.load_distance_files(depot_number=depot_number)
            
            if distance_matrix is not None:
                logger.info(f"Using existing distance matrix for depot {depot_number}")
                # Convert DataFrame to nested dict format for _get_distance method
                self.distance_matrix = distance_matrix.to_dict(orient='index')
            else:
                logger.warning(f"Distance matrix check passed but loading failed. Computing distance matrix...")
                # Initialize engine with graph loading
                if self.road_network_engine is None:
                    self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
                self._build_distance_matrix_from_computation(depot_number)
        else:
            # Files don't exist - need to compute, so load graph
            logger.info(f"Distance matrix not found for depot {depot_number}, computing distance matrix...")
            if self.road_network_engine is None:
                self.road_network_engine = RoadNetworkDistanceEngine(load_graph=True)
            self._build_distance_matrix_from_computation(depot_number)

    def _build_route_distance_matrix_from_computation(self, route_number: Optional[str]):
        """Build route distance matrix by computing distances using in-memory cache."""
        # Use distance_matrix_data if provided (includes depot trips), otherwise use trip_data
        # This ensures depot stops are included in the distance matrix even if depot trips were removed from trip_data
        data_for_distance_matrix = self.distance_matrix_data if self.distance_matrix_data is not None else self.trip_data
        
        # Map stops to nodes
        stop_to_node = self.road_network_engine.map_stops_to_nodes(data_for_distance_matrix)
        
        # Build distance cache in memory (not saved) - needed for distance matrix computation
        logger.info("Building distance cache for route distance matrix computation...")
        distance_cache = self.road_network_engine.build_distance_cache_in_memory(data_for_distance_matrix, stop_to_node)
        
        # Compute route distance matrix
        logger.info("Computing route distance matrix...")
        route_distance_matrix_df = self.road_network_engine.compute_distance_matrix(
            data_for_distance_matrix, stop_to_node, distance_cache
        )
        
        # Save route distance matrix
        self.road_network_engine.save_distance_matrix(route_distance_matrix_df, route_number=route_number)
        
        # Convert DataFrame to nested dict format for _get_distance method
        self.route_distance_matrix = route_distance_matrix_df.to_dict(orient='index')
        
        logger.info(f"Route distance matrix computed: {len(route_distance_matrix_df)} x {len(route_distance_matrix_df)} stops")
    
    def _build_distance_matrix_from_computation(self, depot_number: Optional[str]):
        """Build distance matrix by computing distances using in-memory cache."""
        # Use distance_matrix_data if provided (includes depot trips), otherwise use trip_data
        # This ensures depot stops are included in the distance matrix even if depot trips were removed from trip_data
        data_for_distance_matrix = self.distance_matrix_data if self.distance_matrix_data is not None else self.trip_data
        
        # Map stops to nodes
        stop_to_node = self.road_network_engine.map_stops_to_nodes(data_for_distance_matrix)
        
        
        # Add depot nodes to stop_to_node mapping
        # This ensures depot stops are included in the distance matrix computation
        for depot_name, (lat, lon) in self.depot_coordinates.items():
            depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
            depot_node = f"D{depot_num}"
            depot_coords = np.array([[lat, lon]])
            dists, idxs = self.road_network_engine.kdtree.query(depot_coords, k=1)
            if np.isscalar(idxs):
                idx = idxs
            else:
                idx = idxs[0] if len(idxs) > 0 else 0
            depot_graph_node = self.road_network_engine.node_ids[idx]
            stop_to_node[depot_node] = depot_graph_node
        
        # Build distance cache in memory (not saved) - needed for distance matrix computation
        logger.info("Building distance cache for distance matrix computation...")
        distance_cache = self.road_network_engine.build_distance_cache_in_memory(data_for_distance_matrix, stop_to_node)
        
        # Add depot nodes to distance cache
        # This ensures depot-to-stop distances are computed correctly
        for depot_name, (lat, lon) in self.depot_coordinates.items():
            depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
            depot_node = f"D{depot_num}"
            depot_graph_node = stop_to_node.get(depot_node)
            if depot_graph_node and depot_graph_node in self.road_network_engine.G.nodes:
                try:
                    dist_dict = nx.single_source_dijkstra_path_length(
                        self.road_network_engine.G, depot_graph_node, weight=self.road_network_engine.weight
                    )
                    distance_cache[depot_node] = dist_dict
                except Exception as e:
                    logger.warning(f"Error computing distances for depot {depot_node}: {e}")
        
        # Compute distance matrix
        logger.info("Computing distance matrix...")
        distance_matrix_df = self.road_network_engine.compute_distance_matrix(
            data_for_distance_matrix, stop_to_node, distance_cache
        )
        
        # Add depot nodes to the distance matrix DataFrame
        # This ensures the distance matrix includes depot-to-stop and stop-to-depot distances
        all_stops = set(distance_matrix_df.index) | set(distance_matrix_df.columns)
        for depot_name in self.depot_coordinates.keys():
            depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
            depot_node = f"D{depot_num}"
            all_stops.add(depot_node)
        
        # Reindex DataFrame to include all stops (depots + trip stops)
        all_stops_sorted = sorted(all_stops)
        distance_matrix_df = distance_matrix_df.reindex(index=all_stops_sorted, columns=all_stops_sorted, fill_value=np.inf)
        
        # Fill diagonal with zeros
        np.fill_diagonal(distance_matrix_df.values, 0.0)
        
        # Fill depot distances from cache
        for depot_node in all_stops_sorted:
            if depot_node.startswith("D") and depot_node in distance_cache:
                depot_graph_node = stop_to_node.get(depot_node)
                if depot_graph_node:
                    for other_stop in all_stops_sorted:
                        if other_stop == depot_node:
                            continue
                        other_graph_node = stop_to_node.get(other_stop)
                        if other_graph_node:
                            dist_m = distance_cache[depot_node].get(other_graph_node, np.inf)
                            dist_km = dist_m / 1000.0 if not np.isinf(dist_m) else np.inf
                            distance_matrix_df.loc[depot_node, other_stop] = dist_km
                            distance_matrix_df.loc[other_stop, depot_node] = dist_km
        
        # Save distance matrix
        self.road_network_engine.save_distance_matrix(distance_matrix_df, depot_number=depot_number)
        
        # Convert DataFrame to nested dict format for _get_distance method
        self.distance_matrix = distance_matrix_df.to_dict(orient='index')
        
        logger.info(f"Distance matrix computed: {len(distance_matrix_df)} x {len(distance_matrix_df)} stops")
    
    def _prepare_trip_data(self):
        """Prepare trip data for VSP solver."""
        # Ensure required columns exist
        required_cols = ['Schedule Number', 'Trip Sequence', 'Start Time', 'End Time',
                        'Start Bus Stop ID', 'End Bus Stop ID']
        missing_cols = [c for c in required_cols if c not in self.trip_data.columns]
        
        if missing_cols:
            raise ValueError(f"Missing required columns: {missing_cols}")
        
        # Add TripID if not present
        if 'Trip ID' not in self.trip_data.columns:
            self.trip_data['Trip ID'] = (
                self.trip_data['Schedule Number'].astype(str) + "_" +
                self.trip_data['Trip Sequence'].astype(str) + "_" +
                self.trip_data['Route Number'].astype(str) + "_" +
                self.trip_data['Direction'].astype(str)
            )
        
        # Add trip distance if not present
        if 'Trip Distance (km)' not in self.trip_data.columns:
            # Use distance matrix if available
            # Check route_distance_matrix for route VSP type, otherwise use distance_matrix
            distance_matrix_to_use = None
            if self.vsp_type == 'route' and self.route_distance_matrix:
                distance_matrix_to_use = self.route_distance_matrix
            elif self.distance_matrix is not None and isinstance(self.distance_matrix, dict):
                distance_matrix_to_use = self.distance_matrix
            
            if distance_matrix_to_use:
                logger.info("Extracting trip distances from distance matrix")
                trip_distances = []
                for _, row in self.trip_data.iterrows():
                    start_stop_id = str(row['Start Bus Stop ID'])
                    end_stop_id = str(row['End Bus Stop ID'])
                    # Get distance from matrix (handle missing values)
                    if start_stop_id in distance_matrix_to_use and end_stop_id in distance_matrix_to_use[start_stop_id]:
                        dist = distance_matrix_to_use[start_stop_id][end_stop_id]
                        # Handle inf/nan values
                        if np.isinf(dist) or np.isnan(dist):
                            trip_distances.append(0.0)
                        else:
                            trip_distances.append(float(dist))
                    else:
                        trip_distances.append(0.0)
                self.trip_data['Trip Distance (km)'] = trip_distances
            else:
                # Try to load distance matrix from file
                depot_number = self._depot_number if self._depot_number else self._extract_depot_number()
                
                # Ensure engine is initialized
                if self.road_network_engine is None:
                    self.road_network_engine = RoadNetworkDistanceEngine(load_graph=False)
                
                # Try to load distance matrix from file
                distance_matrix_df = self.road_network_engine.load_distance_files(depot_number=depot_number)
                
                if distance_matrix_df is not None:
                    logger.info(f"Loading distance matrix from file for depot {depot_number}")
                    # Convert DataFrame to nested dict format
                    self.distance_matrix = distance_matrix_df.to_dict(orient='index')
                    
                    # Extract trip distances
                    trip_distances = []
                    for _, row in self.trip_data.iterrows():
                        start_stop_id = str(row['Start Bus Stop ID'])
                        end_stop_id = str(row['End Bus Stop ID'])
                        if start_stop_id in self.distance_matrix and end_stop_id in self.distance_matrix[start_stop_id]:
                            dist = self.distance_matrix[start_stop_id][end_stop_id]
                            if np.isinf(dist) or np.isnan(dist):
                                trip_distances.append(0.0)
                            else:
                                trip_distances.append(float(dist))
                        else:
                            trip_distances.append(0.0)
                    self.trip_data['Trip Distance (km)'] = trip_distances
                else:
                    logger.warning("Distance matrix not available, setting trip distances to 0")
                    self.trip_data['Trip Distance (km)'] = 0.0
    
    def _trips_from_dataframe(self, df: pd.DataFrame) -> List[Dict]:
        """Convert DataFrame to trip format for arc generation."""
        trips = []
        for _, row in df.iterrows():
            trips.append({
                'schedule': str(row['Schedule Number']).strip(),
                'sequence': int(row['Trip Sequence']),
                'start_stop': str(row['Start Bus Stop ID']),
                'start_time': row['Start Time'],
                'end_stop': str(row['End Bus Stop ID']),
                'end_time': row['End Time'],
                'trip_dist': float(row.get('Trip Distance (km)', 0)),
                'Trip ID': str(row['Trip ID']),
                'start_lat': float(row.get('start_lat', 0)),
                'start_lon': float(row.get('start_lon', 0)),
                'end_lat': float(row.get('end_lat', 0)),
                'end_lon': float(row.get('end_lon', 0))
            })
        return trips
    
    def _get_depot_node(self, depot_name: str) -> str:
        """Get depot node identifier from depot name."""
        depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
        return f"D{depot_number}"
    
    def _get_distance(self, stop1: str, stop2: str) -> float:
        """
        Get distance between two stops from distance matrix.
        
        For route VSP type, uses route_distance_matrix if available.
        For depot VSP type, uses distance_matrix.
        
        Args:
            stop1: First stop ID
            stop2: Second stop ID
            
        Returns:
            Distance in kilometers, or 0.0 if not found or invalid
        """
        stop1_str = str(stop1)
        stop2_str = str(stop2)
        
        # Select appropriate distance matrix based on VSP type
        distance_matrix_to_use = None
        if self.vsp_type == 'route' and self.route_distance_matrix:
            distance_matrix_to_use = self.route_distance_matrix
        elif self.distance_matrix:
            distance_matrix_to_use = self.distance_matrix
        
        if not distance_matrix_to_use:
            return 0.0
        
        if stop1_str in distance_matrix_to_use and stop2_str in distance_matrix_to_use[stop1_str]:
            dist = distance_matrix_to_use[stop1_str][stop2_str]
            # Handle inf/nan values
            if np.isinf(dist) or np.isnan(dist):
                return 0.0
            return float(dist)
        
        return 0.0
    
    def _minutes_between(self, t1: datetime, t2: datetime) -> float:
        """Compute difference between two datetimes in minutes."""
        return (t2 - t1).total_seconds() / 60.0
    
    def generate_arcs(self, trips: List[Dict], depot_name: str) -> List[Tuple]:
        """
        Generate network arcs for VSP.
        
        Arc types:
        - trip: Trip arc (must be covered)
        - pull-out: From depot to trip start
        - pull-in: From trip end to depot
        - deadhead: Between consecutive trips
        - circulation: Depot circulation (determines fleet size)
        
        Args:
            trips: List of trip dictionaries
            depot_name: Depot name (e.g., "Depot-08")
        
        Returns:
            List of arcs as tuples: (start_node, end_node, cost, arc_type, trip_id, distance)
            where distance is in km (0 for circulation arcs)
        """
        arcs = []
        depot_A, depot_B = "DA", "DB"
        depot_node = self._get_depot_node(depot_name)

        trips = sorted(trips, key=lambda x: (x['start_time'], x['Trip ID']))
        
        for t in trips:
            tid = t['Trip ID']
            node_A, node_B = f"T[{tid}]A", f"T[{tid}]B"
            
            # Trip arc (must be covered in Version 1, optional in Version 2)
            trip_dist = t['trip_dist']
            trip_cost = trip_dist * self.operating_cost_multiplier
            arcs.append((node_A, node_B, trip_cost, "trip", tid, trip_dist))
            
            # Pull-out arc (depot to trip start)
            po_dist = self._get_distance(depot_node, t['start_stop'])
            arcs.append((depot_A, node_A, po_dist * self.operating_cost_multiplier, 
                        "pull-out", "pullouts", po_dist))
            
            # Pull-in arc (trip end to depot)
            pi_dist = self._get_distance(t['end_stop'], depot_node)
            arcs.append((node_B, depot_B, pi_dist * self.operating_cost_multiplier,
                        "pull-in", "pullins", pi_dist))
        
        # Deadhead arcs (between trips) - these are interlining arcs
        for t1 in trips:
            for t2 in trips:
                if t1['Trip ID'] == t2['Trip ID']:
                    continue
                
                trip_gap = self._minutes_between(t1['end_time'], t2['start_time'])
                if trip_gap < 0.0:
                    continue
                
                dd_dist = self._get_distance(t1['end_stop'], t2['start_stop'])
                dd_time = (dd_dist / self.avg_speed) * 60.0  # minutes
                time_gap = trip_gap - dd_time
                
                # Allow deadhead if time gap is sufficient or zero-time allowed
                if time_gap >= 0.0 or (trip_gap == 0.0 and dd_dist <= self.max_dist_zero_time):
                    arcs.append((f"T[{t1['Trip ID']}]B", f"T[{t2['Trip ID']}]A",
                               dd_dist * self.operating_cost_multiplier, "deadhead", "deadheads", dd_dist))
        
        # Circulation arc (depot to depot) - distance is 0
        arcs.append((depot_B, depot_A, self.fixed_cost_multiplier, "circulation", "Depot", 0.0))
        
        return arcs
    
    def solve_vsp(self, arcs: List[Tuple], fleet_size: int, 
                 solver_output: bool = False, 
                 version: int = 2,
                 min_vehicles: float = 0,
                 max_vehicles: float = float('inf'),
                 additional_vehicles_multiplier: float = 1.0,
                 mandatory_trip_ids: Optional[Set[str]] = None) -> Tuple[Dict, List[str]]:
        """
        Solve Vehicle Scheduling Problem.
        
        Supports three versions:
        - Version 1: Minimize total cost. All trips must be served. Circulation arcs have min/max constraints.
        - Version 2: Maximize trip kilometers and minimize interlining distance. Trips can be dropped. Circulation arcs fixed to adjusted fleet_size.
        - Version 3: Maximize trips served while penalizing non-trip arcs. Supports mandatory trips. Circulation arcs fixed to fleet_size.
        
        Args:
            arcs: List of network arcs as tuples: (start_node, end_node, cost, arc_type, trip_id, distance)
            fleet_size: Number of vehicles available
            solver_output: Whether to show solver output
            version: VSP version (1, 2, or 3). Default: 2
            min_vehicles: Minimum vehicles for Version 1 circulation constraint. Default: 0
            max_vehicles: Maximum vehicles for Version 1 circulation constraint. Default: inf
            additional_vehicles_multiplier: Multiplier for fleet_size in Version 2 (1.0 = no additional vehicles). Default: 1.0
            mandatory_trip_ids: Set of trip IDs that must be served (for Version 3). Default: None
        
        Returns:
            Tuple of (x_vals dictionary, list of trips_served)
        """
        if mandatory_trip_ids is None:
            mandatory_trip_ids = set()
        
        # Store mandatory trip IDs for Version 3
        self._mandatory_trip_ids = mandatory_trip_ids
        
        model = Model(f"VSP_Version_{version}")
        if not solver_output:
            model.hideOutput()

        # Enable deterministic mode in SCIP (SCIP 8+)
        try:
            model.setParam("misc/deterministic", True)
            # Additional deterministic settings
            model.setParam("randomization/permutevars", False)
            model.setParam("randomization/permuteconss", False)
            model.setParam("randomization/randomseedshift", 0)
        except Exception as e:
            logger.warning(f"Could not set deterministic mode: {e}")

        # Sort arcs by (start_node, end_node, trip_id) to ensure deterministic processing order
        # This ensures consistent results across multiple runs by processing arcs in a fixed order
        sorted_arcs = sorted(arcs, key=lambda arc: (arc[0], arc[1], arc[4] if len(arc) > 4 else ""))
        
        # Extract and sort nodes to ensure deterministic iteration order
        # Sets don't guarantee order in Python < 3.7, so convert to sorted list
        nodes = sorted({i for arc in sorted_arcs for i in arc[:2]})
        x = {}
        
        # Version-specific variable creation and constraints
        if version == 3:
            # Version 3: Create variables with mandatory trip constraints
            mandatory_trip_ids = mandatory_trip_ids if mandatory_trip_ids is not None else set()
            for i, j, cost, arc_type, tripid, _ in sorted_arcs:
                if arc_type == "circulation":
                    x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="INTEGER", lb=0)
                elif arc_type == "trip" and tripid in mandatory_trip_ids:
                    # Force mandatory trip arcs to be selected
                    x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY", lb=1, ub=1)
                else:
                    x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY")
        else:
            # Versions 1 and 2: Standard variable creation
            for i, j, cost, arc_type, _, _ in sorted_arcs:
                if arc_type == "circulation":
                    x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="INTEGER", lb=0)
                else:
                    x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY")
        
        # Flow conservation constraints (apply to all versions)
        # Process nodes in sorted order to ensure deterministic constraint creation
        for node in nodes:
            inflow = quicksum(x[i, j] for (i, j, _, _, _, _) in sorted_arcs if j == node)
            outflow = quicksum(x[i, j] for (i, j, _, _, _, _) in sorted_arcs if i == node)
            model.addCons(inflow - outflow == 0)
        
        # Version-specific objective and constraints
        if version == 1:
            # Version 1: Minimize total cost
            model.setObjective(quicksum(cost * x[i, j] for (i, j, cost, _, _, _) in sorted_arcs), sense="minimize")
            
            # Trip constraints: all trips must be served
            for i, j, _, arc_type, _, _ in sorted_arcs:
                if arc_type == 'trip':
                    model.addCons(x[i, j] == 1)
            
            # Circulation constraints: min_vehicles <= circulation <= max_vehicles
            for i, j, _, arc_type, _, _ in sorted_arcs:
                if arc_type == "circulation":
                    model.addCons(x[i, j] >= min_vehicles)
                    model.addCons(x[i, j] <= max_vehicles)
            
            logger.info(f"VSP Version 1: Minimize cost with circulation constraints [{min_vehicles}, {max_vehicles}]")
            logger.info(f"Version 1: All trips must be served")
            
        elif version == 2:
            # Version 2: Maximize trip kilometers and minimize interlining distance
            # Apply additional vehicles multiplier to fleet_size
            adjusted_fleet_size = int(fleet_size * additional_vehicles_multiplier)
            
            obj_terms = []
            for i, j, _, arc_type, _, distance in sorted_arcs:
                if arc_type == "trip":
                    # Maximize trip kilometers
                    obj_terms.append(distance * x[i, j])
                elif arc_type != "circulation":
                    # Minimize interlining distance (deadhead arcs)
                    obj_terms.append(-distance * x[i, j])
            model.setObjective(quicksum(obj_terms), sense="maximize")
            
            # Circulation constraint: fixed to adjusted fleet_size
            for i, j, _, arc_type, _, _ in sorted_arcs:
                if arc_type == "circulation":
                    model.addCons(x[i, j] == adjusted_fleet_size)
            
            # Version 2: Trips can be dropped (no constraint forcing trips to be served)
            trip_arcs = [(i, j) for (i, j, _, arc_type, _, _) in sorted_arcs if arc_type == "trip"]

            logger.info(f"VSP Version 2: Maximize trip km - minimize interlining distance")
            logger.info(f"Version 2: Fleet size adjusted from {fleet_size} to {adjusted_fleet_size} vehicles ({additional_vehicles_multiplier}x)")
            logger.info(f"Version 2: Trips can be dropped (no forced service constraint for {len(trip_arcs)} trips)")
        elif version == 3:
            # Version 3: Maximize trips served while penalizing non-trip arcs
            # Variables already created above with mandatory trip constraints
            
            # Objective: maximize trips served while penalizing non-trip arcs
            obj_terms = []
            for i, j, cost, arc_type, _, _ in sorted_arcs:
                if arc_type == "trip":
                    # Positive contribution encourages selecting trip arcs
                    obj_terms.append(cost * x[i, j])
                elif arc_type != "circulation":
                    # Penalty for non-trip arcs (deadhead, pull-in/out)
                    obj_terms.append(-cost * x[i, j])
            
            model.setObjective(quicksum(obj_terms), sense="maximize")
            
            # Circulation constraint: fixed to fleet_size
            for i, j, _, arc_type, _, _ in sorted_arcs:
                if arc_type == "circulation":
                    model.addCons(x[i, j] == fleet_size)
            
            logger.info(f"VSP Version 3: Maximize trips served while penalizing non-trip arcs")
            logger.info(f"Version 3: Fleet size fixed to {fleet_size} vehicles")
            logger.info(f"Version 3: Mandatory trips: {len(mandatory_trip_ids)}")
        else:
            raise ValueError(f"Invalid VSP version: {version}. Must be 1, 2, or 3.")
        
        # Solve
        start_time = time.time()
        try:
            model.optimize()
        except Exception as e:
            logger.error(f"Error during model optimization: {e}")
            raise ValueError(f"VSP optimization failed during solve: {str(e)}")
        
        solve_time = time.time() - start_time
        
        try:
            status = model.getStatus()
        except Exception as e:
            logger.error(f"Error getting model status: {e}")
            raise ValueError(f"Could not get optimization status: {str(e)}")
        
        logger.info(f"VSP solve time: {solve_time:.2f}s, Status: {status}")
        
        # Check if optimization was successful before extracting values
        # SCIP status codes: "optimal"=2, "infeasible"=3, "unbounded"=4, "inforunbd"=5, "timelimit"=9
        # Also check number of solutions found
        num_solutions = 0
        try:
            num_solutions = model.getNSols()
        except Exception:
            pass
        
        # Check if we have a valid solution
        if num_solutions == 0 and status not in ["optimal", "inforunbd"]:
            if status == "infeasible":
                logger.error(f"VSP optimization infeasible for depot with fleet_size={fleet_size}")
                raise ValueError(f"VSP optimization is infeasible. Fleet size {fleet_size} may be too small for the given trips.")
            elif status == "unbounded":
                logger.error(f"VSP optimization unbounded")
                raise ValueError("VSP optimization is unbounded. Check model constraints.")
            elif status == "timelimit":
                logger.warning(f"VSP optimization hit time limit with {num_solutions} solution(s)")
                if num_solutions == 0:
                    raise ValueError("VSP optimization hit time limit with no solution found.")
            else:
                # Unknown status or stage 10 (not solved)
                logger.error(f"VSP optimization failed with status: {status}, Solutions: {num_solutions}")
                raise ValueError(f"VSP optimization failed with status '{status}' and {num_solutions} solution(s). Model may not have been solved successfully.")
        
        # Extract solution only if optimization was successful
        x_vals = {}
        trips_served = set()  # Use set to avoid duplicates
        
        try:
            for i, j, _, arc_type, tripid, _ in sorted_arcs:
                try:
                    val = model.getVal(x[i, j])
                    x_vals[(i, j)] = val
                    if arc_type == "trip" and val >= 1:
                        trips_served.add(tripid)  # Add to set (automatically handles duplicates)
                except Exception as e:
                    logger.error(f"Error getting value for arc ({i}, {j}): {e}")
                    # Set to 0 if we can't get the value
                    x_vals[(i, j)] = 0.0
        except Exception as e:
            logger.error(f"Error extracting solution values: {e}")
            logger.error(f"Model status: {status}, Solutions found: {num_solutions}")
            raise ValueError(f"Could not extract solution values: {str(e)}. Optimization status: {status}, Solutions: {num_solutions}")
        
        # Sort trips_served list to ensure deterministic return order
        return x_vals, sorted(list(trips_served))
    
    def build_vehicle_paths(self, arcs: List[Tuple], x_vals: Dict, 
                           depot_name: str, fleet_size: int) -> Dict[str, List[str]]:
        """
        Build vehicle schedules from VSP solution.
        
        Only vehicles that serve at least one trip are included in the result.
        Vehicles that don't serve any trips are tracked separately as unused.
        
        Args:
            arcs: List of network arcs
            x_vals: Solution values from VSP solver
            depot_name: Depot name
            fleet_size: Number of vehicles
        
        Returns:
            Dictionary mapping vehicle IDs to lists of trip IDs (only vehicles with trips)
        """
        next_map = defaultdict(list)
        # Process arcs in deterministic order to ensure consistent vehicle path building
        # Sort arcs by (start_node, end_node, trip_id) to ensure consistent processing order
        sorted_arcs = sorted(arcs, key=lambda arc: (arc[0], arc[1], arc[4] if len(arc) > 4 else ""))
        for i, j, _, arc_type, tripid, _ in sorted_arcs:
            val = int(round(x_vals.get((i, j), 0)))
            for _ in range(val):
                next_map[i].append((j, arc_type, tripid))
        
        # Sort lists in next_map to ensure deterministic path traversal order
        # This ensures consistent vehicle path construction across multiple runs
        for node in next_map:
            next_map[node].sort(key=lambda x: (x[0], x[2]))  # Sort by (end_node, trip_id)
        
        depot_A, depot_B = "DA", "DB"
        vehicles = {}
        used_trips = set()
        vehicle_index = 0
        
        # Trace paths from depot - process all vehicles up to fleet_size
        # Continue until we've processed all vehicles OR no more paths exist
        while vehicle_index < fleet_size:
            # Check if there are any more paths from depot
            if not next_map[depot_A]:
                # No more paths, mark remaining vehicles as unused
                remaining_unused = fleet_size - vehicle_index
                if remaining_unused > 0:
                    logger.info(f"Remaining {remaining_unused} vehicles unused (no paths from depot)")
                break
            
            vehicle_index += 1
            vkey = f"{depot_name}/Vehicle-{vehicle_index}"
            vehicle_trips = []
            
            current = depot_A
            while current != depot_B:
                if current not in next_map or not next_map[current]:
                    break
                j, arc_type, tripid = next_map[current].pop(0)
                current = j
                if arc_type == "trip" and tripid not in used_trips:
                    vehicle_trips.append(tripid)
                    used_trips.add(tripid)
            
            # Only add vehicle if it serves at least one trip
            if vehicle_trips:
                vehicles[vkey] = vehicle_trips
            else:
                # This vehicle was created but serves no trips
                logger.debug(f"Vehicle {vkey} created but serves no trips")
        
        # Calculate unused vehicles (fleet_size - vehicles that actually serve trips)
        active_vehicles = len(vehicles)
        unused_vehicles_count = fleet_size - active_vehicles
        
        # Log unused vehicles
        if unused_vehicles_count > 0:
            logger.info(f"Unused vehicles (no trips assigned): {unused_vehicles_count}")
        
        logger.info(f"Active vehicles (serving trips): {active_vehicles}/{fleet_size}")
        
        return vehicles
    
    def solve_for_depot(self, depot_name: str, fleet_size: int,
                       solver_output: bool = False,
                       version: Optional[int] = None,
                       min_vehicles: Optional[float] = None,
                       max_vehicles: Optional[float] = None,
                       excluded_depots: Optional[List[str]] = None,
                       non_existent_depots: Optional[List[str]] = None,
                       additional_vehicles_multiplier: Optional[float] = None) -> Dict[str, any]:
        """
        Solve VSP for a specific depot.
        
        Args:
            depot_name: Depot name (e.g., "Depot-08")
            fleet_size: Number of vehicles available
            solver_output: Whether to show solver output
            version: VSP version (1 or 2). If None, uses VSP_CONFIG['version']
                Version 1: Minimize cost, all trips must be served
                Version 2: Maximize trip km - minimize interlining, trips can be dropped
            min_vehicles: Minimum vehicles for Version 1. If None, uses VSP_CONFIG['min_vehicles']
            max_vehicles: Maximum vehicles for Version 1. If None, uses VSP_CONFIG['max_vehicles']
            excluded_depots: List of excluded depots. If None, uses VSP_EXCLUDED_DEPOTS
            non_existent_depots: List of non-existent depots. If None, uses VSP_NON_EXISTENT_DEPOTS
            additional_vehicles_multiplier: Multiplier for fleet_size in Version 2 (e.g., 1.2 = 20% additional).
                If None, uses VSP_CONFIG['additional_vehicles_multiplier']
        
        Returns:
            Dictionary with solution results:
                - 'x_vals': Solution values
                - 'trips_served': List of trip IDs served
                - 'vehicle_paths': Vehicle schedules (only vehicles with trips included)
                - 'unused_vehicles_count': Number of vehicles with no trips assigned
                - 'active_vehicles': Number of vehicles actually serving trips
                - 'fleet_size': Total fleet size
                - 'arcs': Generated arcs
                - 'depot_trips': Trip data for this depot
        
        Note:
            Vehicles with empty trip lists are automatically filtered out before
            counting. Only vehicles that serve at least one trip are included in
            vehicle_paths. This ensures accurate vehicle counting.
            
            In Version 2, trips can be dropped (not all trips need to be served),
            and the fleet size is adjusted by the additional_vehicles_multiplier.
        """
        # Use defaults from config if not provided
        if version is None:
            version = VSP_CONFIG.get('version', 2)
        if min_vehicles is None:
            min_vehicles = VSP_CONFIG.get('min_vehicles', 0)
        if max_vehicles is None:
            max_vehicles = VSP_CONFIG.get('max_vehicles', float('inf'))
        if excluded_depots is None:
            excluded_depots = VSP_EXCLUDED_DEPOTS
        if non_existent_depots is None:
            non_existent_depots = VSP_NON_EXISTENT_DEPOTS
        if additional_vehicles_multiplier is None:
            additional_vehicles_multiplier = VSP_CONFIG.get('additional_vehicles_multiplier', 1.0)
        
        # Normalize depot name for comparison
        depot_normalized = depot_name.strip()
        
        # Check if depot is excluded
        if depot_normalized in excluded_depots:
            logger.warning(f"Depot {depot_normalized} is excluded from VSP optimization. Skipping.")
            logger.info(f"Excluded depots: {excluded_depots}")
            return {
                'x_vals': {},
                'trips_served': [],
                'vehicle_paths': {},
                'arcs': [],
                'skipped': True,
                'skip_reason': 'excluded'
            }
        
        # Check if depot is non-existent
        if depot_normalized in non_existent_depots:
            logger.warning(f"Depot {depot_normalized} does not exist in the data. Skipping.")
            logger.info(f"Non-existent depots: {non_existent_depots}")
            return {
                'x_vals': {},
                'trips_served': [],
                'vehicle_paths': {},
                'arcs': [],
                'skipped': True,
                'skip_reason': 'non_existent'
            }
        
        # Filter trips for this depot
        depot_col = None
        if 'Depot' in self.trip_data.columns:
            depot_col = 'Depot'
        elif 'Depot Identifier' in self.trip_data.columns:
            depot_col = 'Depot Identifier'
        
        if depot_col:
            depot_trips = self.trip_data[
                self.trip_data[depot_col].astype(str).str.strip().str.lower() == 
                depot_name.lower().strip()
            ].copy()
            # Ensure 'Depot' column exists for downstream processing
            if 'Depot' not in depot_trips.columns:
                depot_trips['Depot'] = depot_name
        else:
            # If no depot column, use all trips and add depot column
            depot_trips = self.trip_data.copy()
            depot_trips['Depot'] = depot_name
        
        if depot_trips.empty:
            logger.warning(f"No trips found for {depot_name}")
            return {
                'x_vals': {},
                'trips_served': [],
                'vehicle_paths': {},
                'arcs': []
            }

        # Convert to trip format
        trips = self._trips_from_dataframe(depot_trips)
        
        # Generate arcs
        arcs = self.generate_arcs(trips, depot_name)
        logger.info(f"Generated {len(arcs)} arcs for {depot_name}")
        
        # Solve VSP with version-specific parameters
        x_vals, trips_served = self.solve_vsp(arcs, fleet_size, solver_output, version, min_vehicles, max_vehicles, additional_vehicles_multiplier)
        
        # Build vehicle paths
        vehicle_paths = self.build_vehicle_paths(arcs, x_vals, depot_name, fleet_size)
        
        # Filter out any vehicles with empty trip lists (safety check)
        vehicle_paths = {k: v for k, v in vehicle_paths.items() if v}
        
        # Calculate unused vehicles (fleet_size - active vehicles)
        active_vehicles = len(vehicle_paths)
        unused_vehicles_count = fleet_size - active_vehicles
        
        return {
            'x_vals': x_vals,
            'trips_served': trips_served,
            'vehicle_paths': vehicle_paths,
            'unused_vehicles_count': unused_vehicles_count,
            'fleet_size': fleet_size,
            'active_vehicles': active_vehicles,
            'arcs': arcs,
            'depot_trips': depot_trips
        }
    
    def plot_vehicle_gantt(self, vehicle_paths: Dict[str, List[str]], 
                          output_file: str = "vehicle_gantt.html"):
        """
        Plot Gantt chart of vehicle schedules.
        
        Only vehicles with at least one trip are included in the chart.
        Vehicles with empty trip lists are automatically filtered out.
        
        Args:
            vehicle_paths: Dictionary mapping vehicle IDs to trip IDs
                (vehicles with empty lists will be excluded from visualization)
            output_file: Output HTML file path
        
        Note:
            This method filters out vehicles with no trips before generating the chart.
            This ensures that only vehicles actually serving trips appear in the
            visualization, providing accurate visual representation of vehicle utilization.
        """
        if not PLOTLY_AVAILABLE:
            logger.warning("Plotly not available, skipping Gantt chart")
            return
        
        records = []
        # Filter out vehicles with no trips
        vehicles_with_trips = {k: v for k, v in vehicle_paths.items() if v}
        
        # Sort vehicle paths to ensure deterministic Gantt chart generation order
        for dv, trips in sorted(vehicles_with_trips.items(), key=lambda x: x[0]):
            for tid in trips:
                row = self.trip_data[self.trip_data['Trip ID'] == tid]
                if not row.empty:
                    row = row.iloc[0]
                    
                    # Ensure Start Time and End Time are datetime objects with proper dates
                    start_time = row['Start Time']
                    end_time = row['End Time']
                    
                    # Convert to datetime if not already
                    if not pd.api.types.is_datetime64_any_dtype(pd.Series([start_time])):
                        start_time = pd.to_datetime(start_time, format='%H:%M:%S', errors='coerce')
                    if not pd.api.types.is_datetime64_any_dtype(pd.Series([end_time])):
                        end_time = pd.to_datetime(end_time, format='%H:%M:%S', errors='coerce')
                    
                    # If times are time-only (no date), use today's date
                    # This handles cases where Start/End Time are time strings without dates
                    if pd.isna(start_time) or pd.isna(end_time):
                        logger.warning(f"Skipping trip {tid} due to invalid datetime")
                        continue
                    
                    # Check if dates are Jan 1 1900 (default for time-only values)
                    default_date = pd.Timestamp('1900-01-01').date()
                    start_date = start_time.date()
                    end_date = end_time.date()
                    
                    # If date is Jan 1 1900, it's likely a time-only value
                    # Try to extract date from trip data if available
                    if start_date == default_date or end_date == default_date:
                        trip_date = None
                        
                        # Try to get date from various possible columns
                        date_columns = ['Date', 'Trip Date', 'Schedule Date', 'Service Date', 'End Date']
                        for date_col in date_columns:
                            if date_col in row.index and pd.notna(row[date_col]):
                                try:
                                    trip_date = pd.to_datetime(row[date_col]).date()
                                    break
                                except:
                                    continue
                        
                        # If no date column found, use today's date as fallback
                        if trip_date is None:
                            trip_date = pd.Timestamp.now().date()
                        
                        # Combine date with time components
                        if start_date == default_date:
                            start_time = pd.Timestamp.combine(trip_date, start_time.time())
                        if end_date == default_date:
                            end_time = pd.Timestamp.combine(trip_date, end_time.time())
                        
                        # Handle overnight trips (end time before start time)
                        if end_time < start_time:
                            end_time = end_time + pd.Timedelta(days=1)
                    
                    records.append({
                        'Depot_Vehicle': dv,
                        'Trip ID': tid,
                        'Schedule': str(row['Schedule Number']),
                        'Start': start_time,
                        'End': end_time,
                        'Start_Stop': row['Start Bus Stop ID'],
                        'End_Stop': row['End Bus Stop ID']
                    })
        
        if not records:
            logger.warning("No trips to plot")
            return
        
        gantt_df = pd.DataFrame(records)
        
        # Ensure datetime columns are properly formatted
        if 'Start' in gantt_df.columns:
            gantt_df['Start'] = pd.to_datetime(gantt_df['Start'], errors='coerce')
        if 'End' in gantt_df.columns:
            gantt_df['End'] = pd.to_datetime(gantt_df['End'], errors='coerce')
        
        # Remove any rows with invalid dates
        gantt_df = gantt_df.dropna(subset=['Start', 'End'])
        
        fig = px.timeline(
            gantt_df,
            x_start='Start',
            x_end='End',
            y='Depot_Vehicle',
            color='Schedule',
            hover_data=['Trip ID', 'Start_Stop', 'End_Stop']
        )
        
        fig.update_yaxes(
            categoryorder='array',
            categoryarray=sorted(gantt_df['Depot_Vehicle'].unique()),
            autorange='reversed'
        )
        
        fig.update_layout(
            title='Vehicle Scheduling Problem - Vehicle Schedules',
            xaxis_title='Time',
            yaxis_title='Depot/Vehicle',
            height=max(600, len(gantt_df['Depot_Vehicle'].unique()) * 30)
        )
        
        fig.write_html(output_file)
        logger.info(f"Vehicle Gantt chart saved to {output_file}")


class VehicleSchedulingPipeline:
    """
    Complete Vehicle Scheduling Pipeline.
    
    Integrates with existing preprocessing and analytics pipelines to solve VSP.
    """
    
    def __init__(self,
                 trip_data: pd.DataFrame,
                 vsp_type: str,
                 depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None,
                 fleet_sizes: Optional[Dict[str, int]] = None,
                 distance_matrix_data: Optional[pd.DataFrame] = None,
                 operating_cost_multiplier: float = 80.0,
                 fixed_cost_multiplier: float = 16000.0,
                 avg_speed: float = 25.0,
                 max_dist_zero_time: float = 1.5,
                 version: Optional[int] = None,
                 min_vehicles: Optional[float] = None,
                 max_vehicles: Optional[float] = None,
                 excluded_depots: Optional[List[str]] = None,
                 non_existent_depots: Optional[List[str]] = None,
                 additional_vehicles_multiplier: Optional[float] = None):
        """
        Initialize Vehicle Scheduling Pipeline.
        
        Args:
            trip_data: Processed trip data from preprocessing pipeline
            depot_coordinates: Dictionary mapping depot names to (lat, lon)
            fleet_sizes: Dictionary mapping depot names to fleet sizes
            distance_matrix_data: Optional DataFrame to use for distance matrix computation.
                If provided, this data (which should include depot trips) will be used
                for computing the distance matrix instead of trip_data. This ensures
                depot stops are included in the distance matrix.
            operating_cost_multiplier: Cost per km for operating trips
            fixed_cost_multiplier: Fixed cost per vehicle
            avg_speed: Average speed for deadhead calculations (km/h)
            max_dist_zero_time: Maximum distance (km) allowed for zero-time deadhead
            version: VSP version (1 or 2). If None, uses VSP_CONFIG['version']
            min_vehicles: Minimum vehicles for Version 1. If None, uses VSP_CONFIG['min_vehicles']
            max_vehicles: Maximum vehicles for Version 1. If None, uses VSP_CONFIG['max_vehicles']
            excluded_depots: List of excluded depots. If None, uses VSP_EXCLUDED_DEPOTS
            non_existent_depots: List of non-existent depots. If None, uses VSP_NON_EXISTENT_DEPOTS
            additional_vehicles_multiplier: Multiplier for fleet_size in Version 2. If None, uses VSP_CONFIG['additional_vehicles_multiplier']
        """
        self.trip_data = trip_data.copy()
        self.vsp_type = vsp_type
        self.depot_coordinates = depot_coordinates or {}
        self.fleet_sizes = fleet_sizes or {}
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_dist_zero_time = max_dist_zero_time
        
        # Store VSP version and depot lists
        self.version = version if version is not None else VSP_CONFIG.get('version', 2)
        self.min_vehicles = min_vehicles if min_vehicles is not None else VSP_CONFIG.get('min_vehicles', 0)
        self.max_vehicles = max_vehicles if max_vehicles is not None else VSP_CONFIG.get('max_vehicles', float('inf'))
        self.excluded_depots = excluded_depots if excluded_depots is not None else VSP_EXCLUDED_DEPOTS
        self.non_existent_depots = non_existent_depots if non_existent_depots is not None else VSP_NON_EXISTENT_DEPOTS
        self.additional_vehicles_multiplier = additional_vehicles_multiplier if additional_vehicles_multiplier is not None else VSP_CONFIG.get('additional_vehicles_multiplier', 1.0)
        
        # Initialize solver
        self.solver = VSPSolver(
            trip_data=self.trip_data,
            vsp_type=vsp_type,
            depot_coordinates=self.depot_coordinates,
            distance_matrix_data=distance_matrix_data,
            operating_cost_multiplier=self.operating_cost_multiplier,
            fixed_cost_multiplier=self.fixed_cost_multiplier,
            avg_speed=self.avg_speed,
            max_dist_zero_time=self.max_dist_zero_time
        )
        
        self.results = {}
        logger.info("Vehicle Scheduling Pipeline initialized")
    
    def solve_multi_depot(self, solver_output: bool = False) -> Dict[str, any]:
        """
        Solve VSP for multiple depots sequentially.
        
        Args:
            solver_output: Whether to show solver output
        
        Returns:
            Dictionary with results for each depot
        """
        all_results = {}

        remaining_trips = self.trip_data.copy()

        # Extract number of Depots from fleet_sizes

        if len(self.fleet_sizes) > 1:
            # Sort depot names to ensure deterministic processing order
            # Dictionary iteration order may vary across Python versions, so sort explicitly
            sorted_depots = sorted(self.fleet_sizes.items(), key=lambda x: x[0])
            
            for depot_name, fleet_size in sorted_depots:
                logger.info(f"\n=== Processing {depot_name} with {fleet_size} vehicles ===")
                
                # Filter remaining trips for this depot
                depot_col = None
                if 'Depot' in remaining_trips.columns:
                    depot_col = 'Depot'
                elif 'Depot Identifier' in remaining_trips.columns:
                    depot_col = 'Depot Identifier'
                
                if depot_col:
                    depot_trips = remaining_trips[
                        remaining_trips[depot_col].astype(str).str.strip().str.lower() == 
                        depot_name.lower().strip()
                    ].copy()
                    # Ensure 'Depot' column exists for downstream processing
                    if 'Depot' not in depot_trips.columns:
                        depot_trips['Depot'] = depot_name
                else:
                    depot_trips = remaining_trips.copy()
                    depot_trips['Depot'] = depot_name
                
                if depot_trips.empty:
                    logger.warning(f"No trips remaining for {depot_name}")
                    all_results[depot_name] = {
                        'trips_served': [],
                        'vehicle_paths': {},
                        'unassigned_trips': []
                    }
                    continue
                
                # Create solver for this depot
                depot_solver = VSPSolver(
                    trip_data=depot_trips,
                    vsp_type=self.vsp_type,
                    depot_coordinates=self.depot_coordinates,
                    operating_cost_multiplier=self.operating_cost_multiplier,
                    fixed_cost_multiplier=self.fixed_cost_multiplier,
                    avg_speed=self.avg_speed,
                    max_dist_zero_time=self.max_dist_zero_time
                )
                
                # Solve with version and depot validation
                result = depot_solver.solve_for_depot(
                    depot_name, 
                    fleet_size, 
                    solver_output,
                    version=self.version,
                    min_vehicles=self.min_vehicles,
                    max_vehicles=self.max_vehicles,
                    excluded_depots=self.excluded_depots,
                    non_existent_depots=self.non_existent_depots,
                    additional_vehicles_multiplier=self.additional_vehicles_multiplier
                )
                
                # Check if depot was skipped
                if result.get('skipped', False):
                    skip_reason = result.get('skip_reason', 'unknown')
                    if skip_reason == 'excluded':
                        logger.warning(f"Skipped {depot_name}: Depot is excluded from optimization")
                    elif skip_reason == 'non_existent':
                        logger.warning(f"Skipped {depot_name}: Depot does not exist in the data")
                    all_results[depot_name] = result
                    continue
                
                # Track assigned trips
                trips_served = set(result['trips_served'])
                all_results[depot_name] = result
                
                # Remove assigned trips from remaining
                if 'Trip ID' in remaining_trips.columns:
                    remaining_trips = remaining_trips[
                        ~remaining_trips['Trip ID'].isin(trips_served)
                    ]
                
                logger.info(f"{depot_name}: Served {len(trips_served)} trips")
        
        else:
            depot_trips = remaining_trips.copy()
            # Sort fleet_sizes keys to ensure deterministic depot selection for single depot case
            sorted_fleet_keys = sorted(self.fleet_sizes.keys())
            depot_name = sorted_fleet_keys[0] if sorted_fleet_keys else None
            if depot_name:
                result = self.solver.solve_for_depot(
                    depot_name, 
                    self.fleet_sizes[depot_name], 
                    solver_output,
                    version=self.version,
                    min_vehicles=self.min_vehicles,
                    max_vehicles=self.max_vehicles,
                    excluded_depots=self.excluded_depots,
                    non_existent_depots=self.non_existent_depots,
                    additional_vehicles_multiplier=self.additional_vehicles_multiplier
                )
                all_results[depot_name] = result
        
        self.results = all_results
        return all_results
    
    def get_vehicle_schedules(self) -> pd.DataFrame:
        """
        Get vehicle schedules as DataFrame.
        
        Returns:
            DataFrame with vehicle schedule information
        """
        records = []
        
        # Sort depot results to ensure deterministic DataFrame row order
        for depot_name, result in sorted(self.results.items(), key=lambda x: x[0]):
            vehicle_paths = result.get('vehicle_paths', {})
            depot_trips = result.get('depot_trips', pd.DataFrame())
            
            # Sort vehicle IDs to ensure deterministic order
            for vehicle_id, trip_ids in sorted(vehicle_paths.items(), key=lambda x: x[0]):
                for seq, trip_id in enumerate(trip_ids, 1):
                    trip_row = depot_trips[depot_trips['Trip ID'] == trip_id]
                    if not trip_row.empty:
                        trip_row = trip_row.iloc[0]
                        records.append({
                            'Depot': depot_name,
                            'Vehicle_ID': vehicle_id,
                            'Sequence': seq,
                            'Schedule Number': trip_row['Schedule Number'],
                            'Trip Sequence': trip_row['Trip Sequence'],
                            'Trip ID': trip_id,
                            'Start Bus Stop ID': trip_row['Start Bus Stop ID'],
                            'End Bus Stop ID': trip_row['End Bus Stop ID'],
                            'Start Time': trip_row['Start Time'],
                            'End Time': trip_row['End Time']
                        })
        
        return pd.DataFrame(records)
    
    def plot_all_vehicles(self, output_file: str = "all_vehicles_gantt.html"):
        """
        Plot Gantt chart for all vehicles across all depots.
        
        Only vehicles with at least one trip are included.
        Vehicles with empty trip lists are automatically filtered out.
        
        Args:
            output_file: Output HTML file path
        
        Note:
            This method applies an additional safety filter to ensure vehicles with
            no trips are excluded from multi-depot visualizations.
        """
        all_vehicle_paths = {}
        
        # Sort depot results to ensure deterministic vehicle path collection order
        for depot_name, result in sorted(self.results.items(), key=lambda x: x[0]):
            vehicle_paths = result.get('vehicle_paths', {})
            # Filter out vehicles with no trips (safety check)
            vehicle_paths_filtered = {k: v for k, v in vehicle_paths.items() if v}
            all_vehicle_paths.update(vehicle_paths_filtered)
        
        if all_vehicle_paths:
            self.solver.plot_vehicle_gantt(all_vehicle_paths, output_file)
        else:
            logger.warning("No vehicle paths to plot")

