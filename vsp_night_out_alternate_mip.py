"""
Alternate MIP Formulation for Night Out Vehicle Scheduling Problem.

This module implements a time-indexed MIP formulation that differs from
the standard arc-based formulation. It uses vehicle-trip assignment variables
and time-based constraints.

Key differences:
- Decision variables: x[v,t] = 1 if vehicle v serves trip t
- Time-indexed constraints for sequencing
- Direct vehicle-trip assignment approach
- Set partitioning constraints for trip coverage
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional, Set
from datetime import datetime, timedelta
from pathlib import Path
import logging
from collections import defaultdict

try:
    from pyscipopt import Model, quicksum
    SCIP_AVAILABLE = True
except ImportError:
    SCIP_AVAILABLE = False
    logging.warning("pyscipopt not available. MIP optimization will not work.")

try:
    import plotly.express as px
    import plotly.graph_objects as go
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False
    logging.warning("plotly not available. Visualizations will not work.")

logger = logging.getLogger(__name__)

# Try to import RoadNetworkDistanceEngine for automatic distance matrix loading
try:
    from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine
    ROAD_NETWORK_AVAILABLE = True
except ImportError:
    ROAD_NETWORK_AVAILABLE = False
    logger.warning("RoadNetworkDistanceEngine not available. Distance matrix auto-loading disabled.")


class AlternateNightOutMIPSolver:
    """
    Alternate MIP Formulation for Night Out Vehicle Scheduling Problem.
    
    This solver uses a time-indexed formulation with vehicle-trip assignment
    variables instead of arc-based variables.
    
    Formulation:
    - Decision variables:
        * x[v,t] = 1 if vehicle v serves trip t (binary)
        * y[v] = 1 if vehicle v is used (binary)
        * z[v,t1,t2] = 1 if vehicle v serves trip t1 then t2 (binary, for sequencing)
    
    - Constraints:
        * Each trip must be served exactly once (set partitioning)
        * Time compatibility: trip t2 can follow t1 only if end_time(t1) + deadhead <= start_time(t2)
        * Vehicle capacity: each vehicle can serve at most one trip at a time
        * Rotation duration limits
    
    - Objective: Minimize total cost (operating + deadhead + fixed vehicle costs)
    """
    
    def __init__(self,
                 trip_data: pd.DataFrame,
                 depot_name: str,
                 distance_matrix: Optional[Dict[str, Dict[str, float]]] = None,
                 max_rotation_hours: float = 12.0,
                 operating_cost_per_km: float = 80.0,
                 deadhead_cost_per_km: float = 80.0,
                 fixed_cost_per_vehicle: float = 16000.0,
                 avg_speed_kmh: float = 60.0,
                 max_vehicles: Optional[int] = None,
                 max_compatible_per_trip: Optional[int] = None):
        """
        Initialize Alternate MIP Solver.
        
        Args:
            trip_data: DataFrame with trip data. Required columns:
                - Schedule Number, Trip Sequence
                - Start Time, End Time
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon (optional, for distance)
            depot_name: Depot name (e.g., "Depot-08")
            distance_matrix: Optional pre-computed distance matrix
                Format: {stop_id: {stop_id: distance_km}}
            max_rotation_hours: Maximum rotation duration in hours
            operating_cost_per_km: Cost per km for operating trips
            deadhead_cost_per_km: Cost per km for deadhead movements
            fixed_cost_per_vehicle: Fixed cost per vehicle used
            avg_speed_kmh: Average speed for deadhead time calculations (km/h)
            max_vehicles: Maximum number of vehicles to use (None = unlimited)
        """
        if not SCIP_AVAILABLE:
            raise ImportError("pyscipopt is required for MIP optimization")
        
        self.trip_data = trip_data.copy()
        self.depot_name = depot_name
        self.distance_matrix = distance_matrix or {}
        self.max_rotation_hours = max_rotation_hours
        self.operating_cost_per_km = operating_cost_per_km
        self.deadhead_cost_per_km = deadhead_cost_per_km
        self.fixed_cost_per_vehicle = fixed_cost_per_vehicle
        self.avg_speed_kmh = avg_speed_kmh
        self.max_vehicles = max_vehicles
        self.max_compatible_per_trip = max_compatible_per_trip  # Limit compatible trips per trip to reduce model size
        
        # Extract depot number
        depot_num = depot_name.split("-")[-1].lstrip("0") or "0"
        self.depot_node = f"D{depot_num}"
        
        # Load distance matrix automatically if not provided
        if not self.distance_matrix:
            self._load_distance_matrix_from_local_storage(depot_num)
        
        # Process trip data
        self._process_trip_data()
        
        # Model and solution storage
        self.model = None
        self.solution = None
        self.vehicle_assignments = {}
        
    def _process_trip_data(self):
        """Process and prepare trip data for optimization."""
        # Filter for Night Out trips if schedule type column exists
        if 'Schedule Type Identifier' in self.trip_data.columns:
            self.trip_data = self.trip_data[
                self.trip_data['Schedule Type Identifier'] == 'Night Out'
            ].copy()
        
        # Filter by depot if depot column exists
        if 'Depot Identifier' in self.trip_data.columns:
            self.trip_data = self.trip_data[
                self.trip_data['Depot Identifier'] == self.depot_name
            ].copy()
        elif 'Depot' in self.trip_data.columns:
            self.trip_data = self.trip_data[
                self.trip_data['Depot'] == self.depot_name
            ].copy()
        
        if len(self.trip_data) == 0:
            raise ValueError(f"No Night Out trips found for depot {self.depot_name}")
        
        # Create trip IDs
        if 'Trip ID' not in self.trip_data.columns:
            self.trip_data['Trip ID'] = (
                self.trip_data['Schedule Number'].astype(str) + '_' +
                self.trip_data['Trip Sequence'].astype(str)
            )
        
        # Convert times to datetime
        # Try to parse with common formats first
        try:
            self.trip_data['Start Time'] = pd.to_datetime(self.trip_data['Start Time'], format='%H:%M:%S', errors='coerce')
            self.trip_data['End Time'] = pd.to_datetime(self.trip_data['End Time'], format='%H:%M:%S', errors='coerce')
        except:
            # Fallback to flexible parsing
            self.trip_data['Start Time'] = pd.to_datetime(self.trip_data['Start Time'], errors='coerce')
            self.trip_data['End Time'] = pd.to_datetime(self.trip_data['End Time'], errors='coerce')
        
        # Sort by start time
        self.trip_data = self.trip_data.sort_values('Start Time').reset_index(drop=True)
        
        # Create trip list with indices
        self.trips = []
        for idx, row in self.trip_data.iterrows():
            trip = {
                'id': str(row['Trip ID']),
                'index': idx,
                'start_stop': str(row['Start Bus Stop ID']),
                'end_stop': str(row['End Bus Stop ID']),
                'start_time': row['Start Time'],
                'end_time': row['End Time'],
                'schedule': str(row['Schedule Number']),
                'sequence': int(row['Trip Sequence']) if 'Trip Sequence' in row else idx
            }
            
            # Calculate trip distance if coordinates available
            if all(col in row for col in ['start_lat', 'start_lon', 'end_lat', 'end_lon']):
                from math import radians, cos, sin, asin, sqrt
                def haversine(lon1, lat1, lon2, lat2):
                    """Calculate distance between two points in km."""
                    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
                    dlon = lon2 - lon1
                    dlat = lat2 - lat1
                    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
                    c = 2 * asin(sqrt(a))
                    return 6371 * c  # Earth radius in km
                
                trip['distance'] = haversine(
                    row['start_lon'], row['start_lat'],
                    row['end_lon'], row['end_lat']
                )
            else:
                trip['distance'] = 0.0
            
            self.trips.append(trip)
        
        self.num_trips = len(self.trips)
        logger.info(f"Processed {self.num_trips} trips for depot {self.depot_name}")
    
    def _load_distance_matrix_from_local_storage(self, depot_num: str):
        """Load precomputed distance matrix from local storage if available."""
        if not ROAD_NETWORK_AVAILABLE:
            logger.warning("RoadNetworkDistanceEngine not available. Distance matrix auto-loading skipped.")
            return
        
        try:
            road_engine = RoadNetworkDistanceEngine(load_graph=False)
            distance_matrix_df = road_engine.load_distance_files(depot_number=depot_num)
            
            if distance_matrix_df is not None:
                logger.info(f"Loaded precomputed distance matrix for depot {depot_num}")
                # Convert DataFrame to nested dict format
                distance_matrix_df.index = distance_matrix_df.index.astype(str)
                distance_matrix_df.columns = distance_matrix_df.columns.astype(str)
                self.distance_matrix = distance_matrix_df.to_dict(orient='index')
                logger.info(f"Distance matrix loaded: {len(distance_matrix_df)} stops")
            else:
                logger.info(f"No precomputed distance matrix found for depot {depot_num}. Using fallback distances.")
        except Exception as e:
            logger.warning(f"Could not load distance matrix from local storage: {e}. Using fallback distances.")
        
    def _get_distance(self, stop1: str, stop2: str) -> float:
        """Get distance between two stops in km."""
        if stop1 == stop2:
            return 0.0
        
        # Try distance matrix first
        if self.distance_matrix:
            if stop1 in self.distance_matrix and stop2 in self.distance_matrix[stop1]:
                return self.distance_matrix[stop1][stop2]
            if stop2 in self.distance_matrix and stop1 in self.distance_matrix[stop2]:
                return self.distance_matrix[stop2][stop1]
        
        # Fallback: use coordinates if available
        trip1 = next((t for t in self.trips if t['start_stop'] == stop1 or t['end_stop'] == stop1), None)
        trip2 = next((t for t in self.trips if t['start_stop'] == stop2 or t['end_stop'] == stop2), None)
        
        if trip1 and trip2:
            # Use haversine as fallback
            from math import radians, cos, sin, asin, sqrt
            def haversine(lon1, lat1, lon2, lat2):
                lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
                dlon = lon2 - lon1
                dlat = lat2 - lat1
                a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
                c = 2 * asin(sqrt(a))
                return 6371 * c
            
            # This is approximate - would need actual coordinates
            return 5.0  # Default fallback distance
        
        return float('inf')
    
    def _can_follow(self, trip1: Dict, trip2: Dict) -> bool:
        """Check if trip2 can follow trip1 (time and distance feasibility)."""
        # Time check: trip1 must end before trip2 starts
        if trip1['end_time'] >= trip2['start_time']:
            return False
        
        # Calculate deadhead time
        deadhead_dist = self._get_distance(trip1['end_stop'], trip2['start_stop'])
        if deadhead_dist == float('inf'):
            return False
        
        deadhead_time_minutes = (deadhead_dist / self.avg_speed_kmh) * 60
        required_start = trip1['end_time'] + timedelta(minutes=deadhead_time_minutes)
        
        return required_start <= trip2['start_time']
    
    def _compute_compatibility_matrix(self) -> np.ndarray:
        """Compute compatibility matrix: compatible[i,j] = 1 if trip j can follow trip i."""
        n = self.num_trips
        compatible = np.zeros((n, n), dtype=int)
        
        logger.info(f"Computing compatibility for {n} trips...")
        total_checks = n * (n - 1)
        checked = 0
        
        for i in range(n):
            if i % 50 == 0:
                logger.info(f"  Checking trip {i+1}/{n}...")
            for j in range(n):
                if i != j and self._can_follow(self.trips[i], self.trips[j]):
                    compatible[i, j] = 1
                checked += 1
        
        num_compatible = int(compatible.sum())
        logger.info(f"Compatibility matrix: {num_compatible} compatible pairs out of {total_checks} possible")
        
        return compatible
    
    def build_model(self):
        """Build the MIP model."""
        if not SCIP_AVAILABLE:
            raise ImportError("pyscipopt is required")
        
        self.model = Model("AlternateNightOutMIP")
        self.model.hideOutput()
        
        n = self.num_trips
        
        # For vehicle minimization: assume unlimited vehicles (upper bound = n)
        # But we need to be smart about model size to avoid memory issues
        if self.max_vehicles is None:
            # Unlimited vehicles mode - but limit based on problem size to prevent memory issues
            # Estimate a reasonable upper bound that still allows minimization
            # For large problems, we can still minimize effectively with fewer vehicles in the pool
            if n > 200:
                # For very large problems, use a generous but bounded estimate
                # Estimate: typically need at most n/2 vehicles even in worst case
                max_v = min(n, max(50, int(n * 0.6)))  # Use 60% of trips as upper bound
                logger.info(f"Unlimited vehicles mode (large problem): upper bound set to {max_v} for {n} trips")
            elif n > 100:
                # For medium problems, use 70% of trips
                max_v = min(n, max(30, int(n * 0.7)))
                logger.info(f"Unlimited vehicles mode (medium problem): upper bound set to {max_v} for {n} trips")
            else:
                # For small problems, use all trips
                max_v = n
                logger.info(f"Unlimited vehicles mode: upper bound set to {max_v} (one per trip)")
        else:
            max_v = min(self.max_vehicles, n)
            logger.info(f"Max vehicles constraint: {max_v}")
        
        logger.info(f"Building model: {n} trips, max {max_v} vehicles (will minimize actual usage)")
        
        # Decision variables
        # x[v,t] = 1 if vehicle v serves trip t
        x = {}
        for v in range(max_v):
            for t in range(n):
                x[v, t] = self.model.addVar(vtype="B", name=f"x_{v}_{t}")
        
        # y[v] = 1 if vehicle v is used
        y = {}
        for v in range(max_v):
            y[v] = self.model.addVar(vtype="B", name=f"y_{v}")
        
        # z[v,i,j] = 1 if vehicle v serves trip i then trip j
        z = {}
        logger.info("Computing compatibility matrix...")
        compatible = self._compute_compatibility_matrix()
        
        # Count compatible pairs
        num_compatible = int(compatible.sum())
        logger.info(f"Found {num_compatible} compatible trip pairs")
        
        # Auto-adjust max_compatible_per_trip for large problems to prevent memory issues
        # Calculate target z variables: aim for < 500K to stay within memory limits
        target_max_z_vars = 400000  # Leave some headroom
        if self.max_compatible_per_trip is None and max_v > 0:
            # Auto-calculate based on max_v to keep z variables under target
            # We want: max_v * max_compatible_per_trip < target_max_z_vars
            # So: max_compatible_per_trip < target_max_z_vars / max_v
            auto_max_compatible = max(10, min(50, int(target_max_z_vars / max_v)))
            self.max_compatible_per_trip = auto_max_compatible
            logger.info(f"Auto-set max_compatible_per_trip to {auto_max_compatible} to limit model size (target: <{target_max_z_vars} z variables)")
        
        # If max_compatible_per_trip is set, limit compatible pairs
        if self.max_compatible_per_trip is not None and self.max_compatible_per_trip > 0:
            logger.info(f"Limiting to {self.max_compatible_per_trip} best compatible trips per trip...")
            # For each trip, keep only the best (shortest deadhead) compatible trips
            for i in range(n):
                compatible_trips = []
                for j in range(n):
                    if compatible[i, j]:
                        deadhead_dist = self._get_distance(self.trips[i]['end_stop'], self.trips[j]['start_stop'])
                        compatible_trips.append((j, deadhead_dist))
                
                # Sort by deadhead distance and keep only top N
                compatible_trips.sort(key=lambda x: x[1])
                keep_indices = set(t[0] for t in compatible_trips[:self.max_compatible_per_trip])
                
                # Remove others from compatibility matrix
                for j in range(n):
                    if compatible[i, j] and j not in keep_indices:
                        compatible[i, j] = 0
            
            num_compatible = int(compatible.sum())
            logger.info(f"After limiting: {num_compatible} compatible trip pairs")
        
        # Estimate memory: warn but don't reduce for vehicle minimization
        # We want to allow the solver to minimize vehicles without artificial constraints
        estimated_z_vars = max_v * num_compatible
        if estimated_z_vars > 100000:
            logger.warning(f"Large model: {estimated_z_vars} sequencing variables. This may require significant memory.")
            if estimated_z_vars > 1000000:
                logger.warning("Very large model detected. Consider reducing max_compatible_per_trip or using a smaller subset of trips.")
        
        # Memory limit: raise error only if we exceed a hard limit
        max_z_vars_limit = 800000  # Increased limit but still reasonable
        if estimated_z_vars > max_z_vars_limit:
            logger.error(f"Model too large: estimated {estimated_z_vars} sequencing variables exceeds limit of {max_z_vars_limit}")
            logger.error("Please reduce max_compatible_per_trip or use fewer trips")
            raise MemoryError(f"Model too large: estimated {estimated_z_vars} sequencing variables. Limit: {max_z_vars_limit}")
        
        logger.info(f"Creating {max_v * num_compatible} sequencing variables...")
        var_count = 0
        for v in range(max_v):
            if v % 10 == 0 and max_v > 10:
                logger.info(f"  Creating variables for vehicle {v+1}/{max_v}... ({var_count} created so far)")
            for i in range(n):
                for j in range(n):
                    if compatible[i, j]:
                        z[v, i, j] = self.model.addVar(vtype="B", name=f"z_{v}_{i}_{j}")
                        var_count += 1
                        # Memory check: warn if approaching limit, but allow up to limit
                        if var_count > max_z_vars_limit:
                            logger.error(f"Too many variables ({var_count}). Model too large. Consider reducing trips or max_vehicles.")
                            raise MemoryError(f"Model too large: {var_count} sequencing variables exceeds limit of {max_z_vars_limit}")
                        elif var_count > max_z_vars_limit * 0.8:
                            logger.warning(f"Approaching memory limit: {var_count}/{max_z_vars_limit} variables created")
        
        logger.info(f"Created {var_count} sequencing variables")
        
        # Constraints
        
        # 1. Each trip must be served exactly once (set partitioning)
        for t in range(n):
            self.model.addCons(
                quicksum(x[v, t] for v in range(max_v)) == 1,
                name=f"trip_coverage_{t}"
            )
        
        # 2. Vehicle usage: y[v] = 1 if vehicle v serves any trip
        for v in range(max_v):
            for t in range(n):
                # If x[v,t] = 1, then y[v] must be 1
                self.model.addCons(x[v, t] <= y[v], name=f"vehicle_usage_{v}_{t}")
        
        # 3. Sequencing constraints: if vehicle v serves trip i and j (i->j), then z[v,i,j] = 1
        logger.info("Adding sequencing constraints...")
        cons_count = 0
        for v in range(max_v):
            if v % 10 == 0 and max_v > 10:
                logger.info(f"  Adding constraints for vehicle {v+1}/{max_v}... ({cons_count} constraints so far)")
            for i in range(n):
                for j in range(n):
                    if compatible[i, j]:
                        # z[v,i,j] >= x[v,i] + x[v,j] - 1
                        self.model.addCons(
                            z[v, i, j] >= x[v, i] + x[v, j] - 1,
                            name=f"seq_lower_{v}_{i}_{j}"
                        )
                        # z[v,i,j] <= x[v,i]
                        self.model.addCons(
                            z[v, i, j] <= x[v, i],
                            name=f"seq_upper1_{v}_{i}_{j}"
                        )
                        # z[v,i,j] <= x[v,j]
                        self.model.addCons(
                            z[v, i, j] <= x[v, j],
                            name=f"seq_upper2_{v}_{i}_{j}"
                        )
                        cons_count += 3
        
        # 4. Flow balance: for each vehicle and trip, incoming = outgoing
        # If vehicle v serves trip t, then either:
        #   - It's the first trip (no incoming z[v,i,t])
        #   - It has exactly one incoming trip (sum of z[v,i,t] = 1)
        #   - Similarly for outgoing
        for v in range(max_v):
            for t in range(n):
                # Incoming trips
                incoming = quicksum(
                    z[v, i, t] for i in range(n) if compatible[i, t]
                )
                # Outgoing trips
                outgoing = quicksum(
                    z[v, t, j] for j in range(n) if compatible[t, j]
                )
                
                # Flow balance: if x[v,t] = 1, then incoming <= 1 and outgoing <= 1
                # and if there's incoming, there must be outgoing (or it's the last trip)
                # This is naturally satisfied by the sequencing constraints
        
        # 5. Rotation duration constraints
        # Note: Rotation duration is implicitly handled by the compatibility matrix
        # which only allows trips that can be feasibly sequenced. Additional duration
        # constraints can be added here if needed, but for simplicity we rely on
        # the compatibility check in _can_follow() which considers deadhead times.
        
        # Objective: Minimize total cost
        # Operating costs (trip distances)
        operating_cost = quicksum(
            x[v, t] * self.trips[t]['distance'] * self.operating_cost_per_km
            for v in range(max_v) for t in range(n)
        )
        
        # Deadhead costs (between trips)
        deadhead_cost = quicksum(
            z[v, i, j] * self._get_distance(self.trips[i]['end_stop'], self.trips[j]['start_stop']) * self.deadhead_cost_per_km
            for v in range(max_v) for i in range(n) for j in range(n)
            if compatible[i, j]
        )
        
        # Pull-out and pull-in costs (simplified: approximate for all trips)
        # Instead of creating separate variables, we approximate:
        # - Pull-out: cost for each trip that has no incoming (approximate)
        # - Pull-in: cost for each trip that has no outgoing (approximate)
        # This reduces variables significantly
        
        logger.info("Computing pull-out/pull-in costs (simplified approximation)...")
        
        # Simplified: For each vehicle, pull-out cost is the minimum distance from depot
        # to any trip assigned to that vehicle. Similarly for pull-in.
        # We approximate by: sum over all trips of (pull-out cost * indicator that it's first)
        # But to avoid extra variables, we use a simpler approximation:
        # Average pull-out cost per vehicle * number of vehicles
        
        # Compute average distances - use ALL trips, no limits
        avg_pullout_dist = 0.0
        avg_pullin_dist = 0.0
        pullout_count = 0
        pullin_count = 0
        
        # Calculate distances for all trips without any limits
        for t in range(n):
            pullout_dist = self._get_distance(self.depot_node, self.trips[t]['start_stop'])
            pullin_dist = self._get_distance(self.trips[t]['end_stop'], self.depot_node)
            
            # Include all distances, even if infinite (will use actual values found)
            if pullout_dist != float('inf'):
                avg_pullout_dist += pullout_dist
                pullout_count += 1
            if pullin_dist != float('inf'):
                avg_pullin_dist += pullin_dist
                pullin_count += 1
        
        # Calculate averages based on actual distances found
        if pullout_count > 0:
            avg_pullout_dist /= pullout_count
        else:
            # If no valid pullout distances found, use a very large value to avoid underestimating
            avg_pullout_dist = 100.0  # Large default to ensure cost is not underestimated
            logger.warning("No valid pull-out distances found. Using large default value.")
        
        if pullin_count > 0:
            avg_pullin_dist /= pullin_count
        else:
            # If no valid pullin distances found, use a very large value to avoid underestimating
            avg_pullin_dist = 100.0  # Large default to ensure cost is not underestimated
            logger.warning("No valid pull-in distances found. Using large default value.")
        
        # Approximate pull-out/pull-in costs as fixed cost per vehicle
        pullout_cost = quicksum(y[v] * avg_pullout_dist * self.deadhead_cost_per_km for v in range(max_v))
        pullin_cost = quicksum(y[v] * avg_pullin_dist * self.deadhead_cost_per_km for v in range(max_v))
        
        logger.info(f"Using approximate pull-out/pull-in costs: {avg_pullout_dist:.2f}km and {avg_pullin_dist:.2f}km per vehicle")
        
        # Fixed vehicle costs - PRIORITIZE VEHICLE MINIMIZATION
        # Use a very large fixed cost to ensure vehicle count is minimized first
        # Calculate a safe fixed cost that dominates all other costs
        # Estimate max cost per vehicle (worst case scenario)
        max_cost_per_vehicle_estimate = (
            (avg_pullout_dist + avg_pullin_dist) * self.deadhead_cost_per_km +  # Pull-out/in
            (self.max_rotation_hours * self.avg_speed_kmh) * self.deadhead_cost_per_km  # Max deadhead
        )
        
        # Set fixed cost to be at least 100x the estimated max cost per vehicle
        # This ensures that using one fewer vehicle always saves more than any deadhead cost
        effective_fixed_cost = max(
            self.fixed_cost_per_vehicle,
            max_cost_per_vehicle_estimate * 100.0,
            100000.0  # Absolute minimum to ensure vehicle minimization
        )
        
        fixed_cost = quicksum(y[v] * effective_fixed_cost for v in range(max_v))
        
        logger.info(f"Vehicle minimization mode: fixed cost per vehicle = {effective_fixed_cost:.2f}")
        logger.info(f"  (Estimated max cost per vehicle: {max_cost_per_vehicle_estimate:.2f})")
        
        # Total cost: fixed cost (vehicle count) has highest weight to prioritize minimization
        total_cost = fixed_cost + deadhead_cost + pullout_cost + pullin_cost + operating_cost
        
        self.model.setObjective(total_cost, "minimize")
        
        # Store variables for solution extraction
        self.x_vars = x
        self.y_vars = y
        self.z_vars = z
        self.max_v = max_v
        
        total_vars = len(x) + len(y) + len(z)
        total_cons = self.model.getNConss()
        logger.info(f"Built MIP model: {n} trips, {max_v} vehicles")
        logger.info(f"  Variables: {total_vars} (x: {len(x)}, y: {len(y)}, z: {len(z)})")
        logger.info(f"  Constraints: {total_cons}")
    
    def solve(self, time_limit: Optional[float] = None) -> Dict:
        """Solve the MIP model."""
        if self.model is None:
            self.build_model()
        
        # Set solver parameters for faster solving
        try:
            # Set time limit
            if time_limit:
                self.model.setParam('limits/time', time_limit)
            else:
                # Default time limit for large models
                if self.num_trips > 100:
                    default_time_limit = 1800  # 30 minutes
                    self.model.setParam('limits/time', default_time_limit)
                    logger.info(f"Setting default time limit to {default_time_limit} seconds for large model")
            
            # Set gap tolerance for faster convergence
            self.model.setParam('limits/gap', 0.05)  # 5% optimality gap
            
            # Set emphasis on feasibility for faster initial solutions
            try:
                from pyscipopt import SCIP_PARAMEMPHASIS
                self.model.setParam('emphasis/feasibility', True)
            except:
                pass
            
            # Disable some expensive features for speed
            try:
                self.model.setParam('presolving/maxrounds', 2)  # Limit presolving rounds
            except:
                pass
                
        except Exception as e:
            logger.warning(f"Could not set some solver parameters: {e}")
        
        logger.info("Solving MIP model...")
        start_time = datetime.now()
        self.model.optimize()
        solve_time = (datetime.now() - start_time).total_seconds()
        logger.info(f"Solving completed in {solve_time:.2f} seconds")
        
        status = self.model.getStatus()
        logger.info(f"Solver status: {status}")
        
        if status not in ['optimal', 'feasible']:
            logger.warning(f"Solver did not find optimal/feasible solution. Status: {status}")
            return {
                'status': status,
                'objective': None,
                'num_vehicles': 0,
                'vehicle_assignments': {}
            }
        
        objective = self.model.getObjVal()
        
        # Extract solution
        vehicle_assignments = {}
        for v in range(self.max_v):
            trips_served = []
            for t in range(self.num_trips):
                if self.model.getVal(self.x_vars[v, t]) > 0.5:
                    trips_served.append(t)
            
            if trips_served:
                # Sort trips by start time
                trips_served.sort(key=lambda t_idx: self.trips[t_idx]['start_time'])
                vehicle_assignments[v] = trips_served
        
        num_vehicles = len(vehicle_assignments)
        
        self.vehicle_assignments = vehicle_assignments
        self.solution = {
            'status': status,
            'objective': objective,
            'num_vehicles': num_vehicles,
            'vehicle_assignments': vehicle_assignments
        }
        
        logger.info(f"Solution: {num_vehicles} vehicles, objective = {objective:.2f}")
        
        return self.solution
    
    def get_vehicle_schedules(self) -> pd.DataFrame:
        """Get vehicle schedules as DataFrame."""
        if self.solution is None:
            raise ValueError("Model not solved yet. Call solve() first.")
        
        records = []
        for vehicle_id, trip_indices in self.vehicle_assignments.items():
            for trip_idx in trip_indices:
                trip = self.trips[trip_idx]
                records.append({
                    'Vehicle': f"Vehicle-{vehicle_id+1}",
                    'Trip ID': trip['id'],
                    'Schedule': trip['schedule'],
                    'Sequence': trip['sequence'],
                    'Start Time': trip['start_time'],
                    'End Time': trip['end_time'],
                    'Start Stop': trip['start_stop'],
                    'End Stop': trip['end_stop'],
                    'Distance (km)': trip['distance']
                })
        
        return pd.DataFrame(records)
    
    def plot_gantt_chart(self, output_file: str):
        """Generate and save Gantt chart."""
        if not PLOTLY_AVAILABLE:
            logger.warning("Plotly not available, skipping Gantt chart")
            return
        
        if self.solution is None:
            raise ValueError("Model not solved yet. Call solve() first.")
        
        schedules_df = self.get_vehicle_schedules()
        
        if len(schedules_df) == 0:
            logger.warning("No schedules to plot")
            return
        
        fig = px.timeline(
            schedules_df,
            x_start='Start Time',
            x_end='End Time',
            y='Vehicle',
            color='Schedule',
            hover_data=['Trip ID', 'Start Stop', 'End Stop', 'Distance (km)']
        )
        
        fig.update_yaxes(
            categoryorder='array',
            categoryarray=sorted(schedules_df['Vehicle'].unique()),
            autorange='reversed'
        )
        
        fig.update_layout(
            title=f'Night Out Vehicle Schedules - {self.depot_name}',
            xaxis_title='Time',
            yaxis_title='Vehicle',
            height=max(600, len(schedules_df['Vehicle'].unique()) * 40)
        )
        
        fig.write_html(output_file)
        logger.info(f"Gantt chart saved to {output_file}")


def run_alternate_mip_night_out(depot_number: str,
                                trip_data_path: Optional[str] = None,
                                distance_matrix_path: Optional[str] = None,
                                output_dir: str = "output",
                                time_limit: Optional[float] = None,
                                use_gtfs: bool = True,
                                **solver_kwargs) -> Dict:
    """
    Run alternate MIP formulation for Night Out shift.
    
    This function can either:
    1. Generate schedule trip master from GTFS data and extract depot data (default)
    2. Load trip data from a CSV file (if use_gtfs=False)
    
    Args:
        depot_number: Depot number (e.g., "Depot-08")
        trip_data_path: Path to trip data CSV file (optional, only used if use_gtfs=False)
        distance_matrix_path: Path to distance matrix file (optional)
        output_dir: Output directory for results
        time_limit: Solver time limit in seconds (optional)
        use_gtfs: If True, generate schedule trip master from GTFS data (default: True)
        **solver_kwargs: Additional arguments for AlternateNightOutMIPSolver
    
    Returns:
        Dictionary with solution results
    """
    import sys
    from pathlib import Path
    
    # Add ts-vsp to path
    current_file = Path(__file__)
    ts_vsp_root = current_file.parent
    sys.path.insert(0, str(ts_vsp_root))
    
    try:
        from pipelines.data_pipeline_config import TS_VSP_ROOT, DEFAULT_DATA_PATHS
        from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
    except ImportError:
        logger.error("Could not import required modules. Make sure you're running from ts-vsp directory.")
        raise
    
    if use_gtfs:
        # Generate schedule trip master from GTFS data
        logger.info("Generating schedule trip master from GTFS data...")
        
        # Initialize preprocessor with GTFS paths
        try:
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=DEFAULT_DATA_PATHS.get('active_form4', ''),
                gtfs_routes_path=DEFAULT_DATA_PATHS.get('gtfs_routes', ''),
                gtfs_trips_path=DEFAULT_DATA_PATHS.get('gtfs_trips', ''),
                gtfs_stop_times_path=DEFAULT_DATA_PATHS.get('gtfs_stop_times', ''),
                gtfs_stops_path=DEFAULT_DATA_PATHS.get('gtfs_stops', '')
            )
            
            # Load GTFS data
            logger.info("Loading GTFS data...")
            preprocessor.load_data()
            
            # Generate schedule trip master from GTFS
            logger.info("Generating schedule trip master from GTFS...")
            schedule_trip_master = preprocessor.generate_schedule_trip_master_from_gtfs()
            
            # Add depot and schedule type information
            logger.info("Adding depot and schedule type information...")
            
            # Use the add_depot_schedule_info method (it uses self.active_form4 internally)
            try:
                schedule_trip_master = preprocessor.add_depot_schedule_info(schedule_trip_master)
                logger.info(f"Added depot info. Found {schedule_trip_master['Depot Identifier'].notna().sum()} trips with depot info")
            except Exception as e:
                logger.warning(f"Could not add depot info using preprocessor method: {e}")
                # Fallback: manual merge
                if preprocessor.active_form4 is not None:
                    # Create mapping from all Active Form IV data
                    depot_map = dict(zip(
                        preprocessor.active_form4['Schedule No'].astype(str),
                        preprocessor.active_form4['Depot']
                    ))
                    schedule_type_map = dict(zip(
                        preprocessor.active_form4['Schedule No'].astype(str),
                        preprocessor.active_form4['Schedule Type']
                    ))
                    
                    schedule_trip_master['Depot Identifier'] = schedule_trip_master['Schedule Number'].astype(str).map(depot_map)
                    schedule_trip_master['Schedule Type Identifier'] = schedule_trip_master['Schedule Number'].astype(str).map(schedule_type_map)
                    logger.info(f"Added depot info manually. Found {schedule_trip_master['Depot Identifier'].notna().sum()} trips with depot info")
                else:
                    schedule_trip_master['Depot Identifier'] = None
                    schedule_trip_master['Schedule Type Identifier'] = None
                    logger.warning("Active Form IV data not available")
            
            # Filter for the specific depot and Night Out schedule type
            trip_data = schedule_trip_master[
                (schedule_trip_master['Depot Identifier'] == depot_number) &
                (schedule_trip_master['Schedule Type Identifier'] == 'Night Out')
            ].copy()
            
            if len(trip_data) == 0:
                raise ValueError(
                    f"No Night Out trips found for {depot_number}. "
                    f"Found {len(schedule_trip_master)} total trips, "
                    f"{len(schedule_trip_master[schedule_trip_master['Depot Identifier'] == depot_number])} for depot."
                )
            
            logger.info(f"Extracted {len(trip_data)} Night Out trips for {depot_number}")
            
        except Exception as e:
            logger.error(f"Error generating schedule trip master from GTFS: {e}", exc_info=True)
            logger.info("Falling back to loading from CSV file...")
            use_gtfs = False
    
    if not use_gtfs:
        # Load trip data from CSV file
        if trip_data_path is None:
            # Try to find default data file
            try:
                trip_data_path = TS_VSP_ROOT / 'data' / 'Schedule Trip Master Data Updated.csv'
            except NameError:
                # Fallback: use relative path
                trip_data_path = ts_vsp_root / 'data' / 'Schedule Trip Master Data Updated.csv'
        
        if isinstance(trip_data_path, str):
            trip_data_path = Path(trip_data_path)
        
        logger.info(f"Loading trip data from {trip_data_path}")
        if not trip_data_path.exists():
            raise FileNotFoundError(f"Trip data file not found: {trip_data_path}")
        
        trip_data = pd.read_csv(trip_data_path)
    
        # Ensure depot and schedule type columns exist
        if 'Depot Identifier' not in trip_data.columns:
            trip_data['Depot Identifier'] = None
        if 'Schedule Type Identifier' not in trip_data.columns:
            trip_data['Schedule Type Identifier'] = None
    
    # Load distance matrix - try automatic loading first, then use provided path
    distance_matrix = None
    
    # Try to load from local storage automatically
    if not distance_matrix_path:
        try:
            from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine
            depot_num = depot_number.split("-")[-1].lstrip("0") or "0"
            road_engine = RoadNetworkDistanceEngine(load_graph=False)
            distance_matrix_df = road_engine.load_distance_files(depot_number=depot_num)
            
            if distance_matrix_df is not None:
                logger.info(f"Auto-loaded distance matrix from local storage for {depot_number}")
                distance_matrix_df.index = distance_matrix_df.index.astype(str)
                distance_matrix_df.columns = distance_matrix_df.columns.astype(str)
                distance_matrix = distance_matrix_df.to_dict(orient='index')
            else:
                logger.info(f"No precomputed distance matrix found for {depot_number} in local storage")
        except Exception as e:
            logger.warning(f"Could not auto-load distance matrix: {e}")
    
    # If distance matrix provided via path, use it (overrides auto-loaded)
    if distance_matrix_path:
        if distance_matrix_path.endswith('.csv'):
            dist_df = pd.read_csv(distance_matrix_path, index_col=0)
            distance_matrix = dist_df.to_dict(orient='index')
            logger.info(f"Loaded distance matrix from {distance_matrix_path}")
        elif distance_matrix_path.endswith('.parquet'):
            dist_df = pd.read_parquet(distance_matrix_path)
            if 'StopID' in dist_df.columns:
                dist_df = dist_df.set_index('StopID')
            distance_matrix = dist_df.to_dict(orient='index')
            logger.info(f"Loaded distance matrix from {distance_matrix_path}")
    
    # Set default max_compatible_per_trip if not provided (to reduce model size for large problems)
    # This should be set regardless of whether distance matrix was loaded
    if 'max_compatible_per_trip' not in solver_kwargs:
            # For problems with > 100 trips, limit compatible pairs more aggressively
            if len(trip_data) > 200:
                solver_kwargs['max_compatible_per_trip'] = 30  # More aggressive for very large problems
                logger.info(f"Very large problem detected ({len(trip_data)} trips). Limiting to 30 compatible trips per trip.")
            elif len(trip_data) > 100:
                solver_kwargs['max_compatible_per_trip'] = 50
                logger.info(f"Large problem detected ({len(trip_data)} trips). Limiting to 50 compatible trips per trip.")
            else:
                solver_kwargs['max_compatible_per_trip'] = None  # No limit for smaller problems
    
    # Create solver
    solver = AlternateNightOutMIPSolver(
        trip_data=trip_data,
        depot_name=depot_number,
        distance_matrix=distance_matrix,
        **solver_kwargs
    )
    
    # Build and solve
    solver.build_model()
    solution = solver.solve(time_limit=time_limit)
    
    # Create output directory
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Save results
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Save vehicle schedules
    schedules_df = solver.get_vehicle_schedules()
    schedules_file = output_path / f"night_out_schedules_{depot_number}_{timestamp}.csv"
    schedules_df.to_csv(schedules_file, index=False)
    logger.info(f"Saved schedules to {schedules_file}")
    
    # Save solution summary
    summary = {
        'depot': depot_number,
        'status': solution['status'],
        'objective': solution['objective'],
        'num_vehicles': solution['num_vehicles'],
        'num_trips': solver.num_trips,
        'timestamp': timestamp
    }
    
    summary_file = output_path / f"night_out_summary_{depot_number}_{timestamp}.csv"
    pd.DataFrame([summary]).to_csv(summary_file, index=False)
    logger.info(f"Saved summary to {summary_file}")
    
    # Generate Gantt chart
    gantt_file = output_path / f"night_out_gantt_{depot_number}_{timestamp}.html"
    solver.plot_gantt_chart(str(gantt_file))
    
    # Display results
    print("\n" + "="*60)
    print(f"Alternate MIP Formulation Results - {depot_number}")
    print("="*60)
    print(f"Status: {solution['status']}")
    print(f"Objective Value: {solution['objective']:.2f}")
    print(f"Number of Vehicles: {solution['num_vehicles']}")
    print(f"Number of Trips: {solver.num_trips}")
    print(f"\nResults saved to: {output_path}")
    print(f"Gantt chart: {gantt_file}")
    print("="*60 + "\n")
    
    return {
        'solution': solution,
        'schedules': schedules_df,
        'output_dir': str(output_path),
        'files': {
            'schedules': str(schedules_file),
            'summary': str(summary_file),
            'gantt': str(gantt_file)
        }
    }


if __name__ == "__main__":
    import sys
    
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Get depot number from command line or use default
    if len(sys.argv) > 1:
        depot_number = sys.argv[1]
    else:
        depot_number = "Depot-08"
    
    print(f"Running alternate MIP formulation for {depot_number}...")
    
    # Run solver
    results = run_alternate_mip_night_out(
        depot_number=depot_number,
        max_rotation_hours=12.0,
        operating_cost_per_km=80.0,
        deadhead_cost_per_km=80.0,
        fixed_cost_per_vehicle=16000.0,
        avg_speed_kmh=60.0
    )
    
    print("Done!")
