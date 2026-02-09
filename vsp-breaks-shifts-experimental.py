"""
Synthetic Public Transport Timetable Generator for VSP
Creates a timetable for two terminal stops: KBS and KIA
Runs VSP optimization and generates Gantt chart
"""

import sys
import pandas as pd
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional

# Add ts-vsp root to path
sys.path.insert(0, str(Path(__file__).parent))

try:
    from pyscipopt import Model, quicksum
    SCIP_AVAILABLE = True
except ImportError:
    SCIP_AVAILABLE = False
    print("Warning: pyscipopt not available. VSP solving will be skipped.")
    print("Install with: pip install pyscipopt")

# Constants
STOP_KBS = "KBS"
STOP_KIA = "KIA"
DISTANCE_KM = 40
TRAVEL_TIME_MIN = 40
TURNAROUND_TIME_MIN = 10
HEADWAY_MIN = 15
SERVICE_START = datetime(2024, 1, 1, 0, 0, 0)  # Day 0, 00:00
SERVICE_END = datetime(2024, 1, 1, 23, 59, 59)  # Day 0, 23:59:59
ROUTE_NUMBER = "KBS-KIA"

# Stop coordinates (simplified - using approximate coordinates)
# In a real scenario, these would come from GTFS or a stop database
STOP_COORDINATES = {
    STOP_KBS: (12.9716, 77.5946),  # Example coordinates for KBS
    STOP_KIA: (12.9352, 77.6245),  # Example coordinates for KIA (40 km away)
}

# Depot 0 coordinates - using KBS as the depot location
# Both KBS and KIA are part of Depot 0
DEPOT_0_NAME = "Depot-0"
DEPOT_0_COORDINATES = STOP_COORDINATES[STOP_KBS]  # Depot at KBS location

# Pull-out and pull-in metrics
# Since KBS is the depot, pull-out from depot to KBS = 0 km, to KIA = 40 km
# Pull-in from KBS to depot = 0 km, from KIA to depot = 40 km
PULLOUT_DISTANCE_KBS = 0.0  # km (depot is at KBS)
PULLOUT_DISTANCE_KIA = DISTANCE_KM  # km (depot to KIA)
PULLIN_DISTANCE_KBS = 0.0  # km (KBS to depot)
PULLIN_DISTANCE_KIA = DISTANCE_KM  # km (KIA to depot)

# Break insertion constants
MAX_CONTINUOUS_DRIVING_MIN = 270  # 4.5 hours = 270 minutes
MAX_CUMULATIVE_DRIVING_SHORT_BREAK = 360  # 6 hours = 360 minutes
SHORT_BREAK_DURATION_MIN = 15
LONG_BREAK_DURATION_MIN = 30

# Mandatory meal windows (absolute time, can cross midnight)
MEAL_WINDOWS = {
    'breakfast': {
        'start': datetime(2024, 1, 1, 6, 0, 0),  # 06:00
        'end': datetime(2024, 1, 1, 9, 0, 0),    # 09:00
        'min_duration': 15,
        'type': 'breakfast'
    },
    'lunch': {
        'start': datetime(2024, 1, 1, 12, 30, 0),  # 12:30
        'end': datetime(2024, 1, 1, 15, 0, 0),     # 15:00
        'min_duration': 30,
        'type': 'lunch'
    },
    'dinner': {
        'start': datetime(2024, 1, 1, 19, 0, 0),  # 19:00
        'end': datetime(2024, 1, 1, 22, 0, 0),     # 22:00
        'min_duration': 30,
        'type': 'dinner'
    }
}


def generate_timetable() -> pd.DataFrame:
    """
    Generate a synthetic timetable for KBS-KIA route.
    
    Trips are generated independently from each terminal with 15-minute headway.
    Each terminal starts at 00:00 and continues until trips would cross midnight.
    
    Returns:
        DataFrame with columns: Trip ID, Route Number, Start Bus Stop ID, 
        End Bus Stop ID, Start Time, End Time, Distance (km), Travel Time (min), Direction
    """
    trips = []
    trip_id = 1
    
    # Generate trips from KBS (Up direction)
    current_time = SERVICE_START
    while True:
        start_time = current_time
        end_time = start_time + timedelta(minutes=TRAVEL_TIME_MIN)
        
        # Check if trip would cross midnight (end time would be next day)
        # We check if end_time is after SERVICE_END (23:59:59)
        if end_time > SERVICE_END:
            break
        
        trips.append({
            'Trip ID': f'T{trip_id:04d}',
            'Route Number': ROUTE_NUMBER,
            'Start Bus Stop ID': STOP_KBS,
            'End Bus Stop ID': STOP_KIA,
            'Start Time': start_time,
            'End Time': end_time,
            'Distance (km)': DISTANCE_KM,
            'Travel Time (min)': TRAVEL_TIME_MIN,
            'Direction': 'Up'
        })
        
        trip_id += 1
        current_time += timedelta(minutes=HEADWAY_MIN)
    
    # Generate trips from KIA (Down direction)
    current_time = SERVICE_START
    while True:
        start_time = current_time
        end_time = start_time + timedelta(minutes=TRAVEL_TIME_MIN)
        
        # Check if trip would cross midnight
        if end_time > SERVICE_END:
            break
        
        trips.append({
            'Trip ID': f'T{trip_id:04d}',
            'Route Number': ROUTE_NUMBER,
            'Start Bus Stop ID': STOP_KIA,
            'End Bus Stop ID': STOP_KBS,
            'Start Time': start_time,
            'End Time': end_time,
            'Distance (km)': DISTANCE_KM,
            'Travel Time (min)': TRAVEL_TIME_MIN,
            'Direction': 'Down'
        })
        
        trip_id += 1
        current_time += timedelta(minutes=HEADWAY_MIN)
    
    # Create DataFrame and sort by start time
    df = pd.DataFrame(trips)
    df = df.sort_values('Start Time').reset_index(drop=True)
    
    # Renumber trip IDs to be sequential after sorting
    df['Trip ID'] = [f'T{i+1:04d}' for i in range(len(df))]
    
    return df


class SimpleVSPSolver:
    """
    Simplified VSP Solver for synthetic timetable.
    Uses Haversine distance for simplicity.
    """
    
    def __init__(self, operating_cost_multiplier=80.0, fixed_cost_multiplier=16000.0,
                 avg_speed=60.0, max_dist_zero_time=1.5):
        self.operating_cost_multiplier = operating_cost_multiplier
        self.fixed_cost_multiplier = fixed_cost_multiplier
        self.avg_speed = avg_speed
        self.max_dist_zero_time = max_dist_zero_time
        self.stop_coordinates = {}
        self.depot_coordinates = {}
        self.depot_name = 'Depot'
    
    def set_stop_coordinates(self, stop_id: str, lat: float, lon: float):
        """Set coordinates for a stop."""
        self.stop_coordinates[stop_id] = (lat, lon)
    
    def set_depot_coordinates(self, depot_name: str, lat: float, lon: float):
        """Set coordinates for depot."""
        self.depot_coordinates[depot_name] = (lat, lon)
        self.depot_name = depot_name
    
    def _haversine_distance(self, coord1: Tuple[float, float], coord2: Tuple[float, float]) -> float:
        """Calculate Haversine distance between two coordinates in km."""
        from math import radians, sin, cos, sqrt, atan2
        
        lat1, lon1 = radians(coord1[0]), radians(coord1[1])
        lat2, lon2 = radians(coord2[0]), radians(coord2[1])
        
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        
        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        c = 2 * atan2(sqrt(a), sqrt(1-a))
        
        R = 6371  # Earth radius in km
        return R * c
    
    def _get_distance(self, stop1: str, stop2: str) -> float:
        """Get distance between two stops."""
        if stop1 == self.depot_name:
            coord1 = self.depot_coordinates.get(self.depot_name, (0, 0))
        else:
            coord1 = self.stop_coordinates.get(stop1, (0, 0))
        
        if stop2 == self.depot_name:
            coord2 = self.depot_coordinates.get(self.depot_name, (0, 0))
        else:
            coord2 = self.stop_coordinates.get(stop2, (0, 0))
        
        return self._haversine_distance(coord1, coord2)
    
    def _minutes_between(self, t1: datetime, t2: datetime) -> float:
        """Compute difference between two datetimes in minutes."""
        return (t2 - t1).total_seconds() / 60.0
    
    def generate_arcs(self, trips: List[Dict], depot_name: str) -> List[Tuple]:
        """
        Generate network arcs for VSP with integrated break nodes.
        
        Arc format: (start_node, end_node, cost, arc_type, trip_id, distance, driving_time, break_duration, start_time, end_time)
        - driving_time: minutes of continuous driving (for trip/deadhead arcs)
        - break_duration: minutes of break (for break arcs, 0 otherwise)
        - start_time, end_time: datetime for time feasibility and meal window checks
        """
        arcs = []
        depot_A, depot_B = "DA", "DB"
        
        trips = sorted(trips, key=lambda x: (x['start_time'], x['Trip ID']))
        
        # Create break nodes for each terminal stop
        break_nodes_15 = {
            STOP_KBS: f"BREAK_15_{STOP_KBS}",
            STOP_KIA: f"BREAK_15_{STOP_KIA}"
        }
        break_nodes_30 = {
            STOP_KBS: f"BREAK_30_{STOP_KBS}",
            STOP_KIA: f"BREAK_30_{STOP_KIA}"
        }
        
        for t in trips:
            tid = t['Trip ID']
            node_A, node_B = f"T[{tid}]A", f"T[{tid}]B"
            trip_duration = self._minutes_between(t['start_time'], t['end_time'])
            
            # Trip arc (includes driving time)
            trip_dist = t['trip_dist']
            trip_cost = trip_dist * self.operating_cost_multiplier
            arcs.append((node_A, node_B, trip_cost, "trip", tid, trip_dist, 
                        trip_duration, 0, t['start_time'], t['end_time']))
            
            # Pull-out arc (depot to trip start)
            if t['start_stop'] == STOP_KBS:
                po_dist = PULLOUT_DISTANCE_KBS
            elif t['start_stop'] == STOP_KIA:
                po_dist = PULLOUT_DISTANCE_KIA
            else:
                po_dist = self._get_distance(depot_name, t['start_stop'])
            # Pull-out deadhead time counts as driving
            po_driving_time = (po_dist / self.avg_speed) * 60.0 if po_dist > 0 else 0
            po_start_time = t['start_time'] - timedelta(minutes=po_driving_time)
            arcs.append((depot_A, node_A, po_dist * self.operating_cost_multiplier,
                        "pull-out", "pullouts", po_dist, po_driving_time, 0,
                        po_start_time, t['start_time']))
            
            # Pull-in arc (trip end to depot)
            if t['end_stop'] == STOP_KBS:
                pi_dist = PULLIN_DISTANCE_KBS
            elif t['end_stop'] == STOP_KIA:
                pi_dist = PULLIN_DISTANCE_KIA
            else:
                pi_dist = self._get_distance(t['end_stop'], depot_name)
            # Pull-in deadhead time counts as driving
            pi_driving_time = (pi_dist / self.avg_speed) * 60.0 if pi_dist > 0 else 0
            pi_end_time = t['end_time'] + timedelta(minutes=pi_driving_time)
            arcs.append((node_B, depot_B, pi_dist * self.operating_cost_multiplier,
                        "pull-in", "pullins", pi_dist, pi_driving_time, 0,
                        t['end_time'], pi_end_time))
            
            # Break arcs: Trip end → Break nodes (if trip ends at terminal)
            # Create arcs to break nodes - break time will be determined by when break is used
            if t['end_stop'] in [STOP_KBS, STOP_KIA]:
                terminal = t['end_stop']
                trip_end_time = t['end_time']
                
                # Arc from trip end to break node
                # Break can start immediately after trip ends
                # Actual break time will be determined by the from-break arc
                arcs.append((node_B, break_nodes_15[terminal], 0.0, "to-break", 
                           f"{tid}_to_break_15", 0.0, 0.0, 15,
                           trip_end_time, trip_end_time))  # Placeholder times
                
                arcs.append((node_B, break_nodes_30[terminal], 0.0, "to-break",
                           f"{tid}_to_break_30", 0.0, 0.0, 30,
                           trip_end_time, trip_end_time))  # Placeholder times
        
        # Break → Trip arcs: Break nodes → Trip start (if trip starts at same terminal)
        # Create arcs only when breaks can feasibly fit between consecutive trips
        for t in trips:
            tid = t['Trip ID']
            node_A = f"T[{tid}]A"
            trip_start_time = t['start_time']
            
            if t['start_stop'] in [STOP_KBS, STOP_KIA]:
                terminal = t['start_stop']
                
                # Find trips ending at this terminal before this trip starts
                for t_prev in trips:
                    if t_prev['Trip ID'] == tid:
                        continue
                    if t_prev['end_stop'] != terminal:
                        continue
                    if t_prev['end_time'] >= trip_start_time:
                        continue
                    
                    # Check if break can fit in gap
                    gap_minutes = self._minutes_between(t_prev['end_time'], trip_start_time)
                    
                    for break_duration in [15, 30]:
                        if gap_minutes >= break_duration:
                            if break_duration == 15:
                                break_node = break_nodes_15[terminal]
                            else:
                                break_node = break_nodes_30[terminal]
                            
                            # Break starts after prev trip ends, ends before this trip starts
                            break_start = t_prev['end_time']
                            break_end = break_start + timedelta(minutes=break_duration)
                            
                            # Verify break ends before trip starts
                            if break_end <= trip_start_time:
                                # Create consistent break arc
                                # Update the to-break arc time to match
                                arcs.append((break_node, node_A, 0.0, "from-break",
                                           f"break_{break_duration}_{t_prev['Trip ID']}_to_{tid}", 
                                           0.0, 0.0, break_duration,
                                           break_start, break_end))
        
        # Deadhead arcs (between trips) - includes driving time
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
                
                if time_gap >= 0.0 or (trip_gap == 0.0 and dd_dist <= self.max_dist_zero_time):
                    deadhead_start = t1['end_time']
                    deadhead_end = t2['start_time']
                    arcs.append((f"T[{t1['Trip ID']}]B", f"T[{t2['Trip ID']}]A",
                               dd_dist * self.operating_cost_multiplier, "deadhead", "deadheads", 
                               dd_dist, dd_time, 0, deadhead_start, deadhead_end))
        
        # Circulation arc (depot to depot) - distance is 0
        arcs.append((depot_B, depot_A, self.fixed_cost_multiplier, "circulation", "Depot", 
                    0.0, 0.0, 0, SERVICE_START, SERVICE_START))
        
        return arcs
    
    def solve_vsp(self, arcs: List[Tuple], fleet_size: int, solver_output: bool = False,
                  version: int = 2) -> Tuple[Dict, List[str]]:
        """
        Solve VSP Version 2 with integrated break constraints.
        
        Includes:
        - Continuous driving resource constraints (h <= 270 min)
        - Meal window constraints
        - Break nodes integrated into network
        """
        if not SCIP_AVAILABLE:
            raise ImportError("pyscipopt is required for VSP optimization")
        
        model = Model("VSP_Version_2_with_Breaks")
        if not solver_output:
            model.hideOutput()
        
        # Extract nodes and handle extended arc format
        # Arc format: (start_node, end_node, cost, arc_type, trip_id, distance, driving_time, break_duration, start_time, end_time)
        nodes = sorted({i for arc in arcs for i in arc[:2]})
        x = {}
        
        # Create arc lookup with extended information
        arc_info = {}
        for arc in arcs:
            if len(arc) >= 10:
                i, j, cost, arc_type, tripid, dist, driving_time, break_duration, start_time, end_time = arc[:10]
            elif len(arc) >= 6:
                # Backward compatibility: old format
                i, j, cost, arc_type, tripid, dist = arc[:6]
                driving_time = 0.0
                break_duration = 0
                start_time = None
                end_time = None
            else:
                continue
            
            arc_info[(i, j)] = {
                'cost': cost,
                'arc_type': arc_type,
                'trip_id': tripid,
                'distance': dist,
                'driving_time': driving_time,
                'break_duration': break_duration,
                'start_time': start_time,
                'end_time': end_time
            }
        
        # Create variables
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "circulation":
                x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="INTEGER", lb=0)
            else:
                x[i, j] = model.addVar(name=f"x_{i}_{j}", vtype="BINARY")
        
        # Flow conservation constraints
        for node in nodes:
            incoming = quicksum(x[i, j] for (i, j), info in arc_info.items() if j == node)
            outgoing = quicksum(x[i, j] for (i, j), info in arc_info.items() if i == node)
            model.addCons(incoming == outgoing, name=f"flow_{node}")
        
        # Continuous driving resource constraints
        # h[node] = cumulative driving time since last break at node
        h = {}
        for node in nodes:
            h[node] = model.addVar(name=f"h_{node}", vtype="CONTINUOUS", lb=0, ub=MAX_CONTINUOUS_DRIVING_MIN)
        
        # Resource propagation constraints
        # For trip/deadhead/pull-out/pull-in arcs: h_j >= h_i + driving_time * x_ij
        # For break arcs: h_j = 0 (reset)
        # For depot source: h[DA] = 0
        
        depot_A, depot_B = "DA", "DB"
        if depot_A in h:
            model.addCons(h[depot_A] == 0, name="depot_source_h")
        
        for (i, j), info in arc_info.items():
            driving_time = info['driving_time']
            break_duration = info['break_duration']
            arc_type = info['arc_type']
            
            if arc_type in ["to-break", "from-break"]:
                # Break arcs reset continuous driving
                # h_j <= (1 - x_ij) * M, where M is large
                # Simplified: if x_ij = 1, then h_j = 0
                M = MAX_CONTINUOUS_DRIVING_MIN * 2
                model.addCons(h[j] <= (1 - x[i, j]) * M, name=f"break_reset_{i}_{j}")
            elif arc_type == "circulation":
                # Circulation arc resets (new vehicle)
                pass
            else:
                # Trip/deadhead/pull-out/pull-in arcs: h_j >= h_i + driving_time * x_ij
                # Linearized: h_j >= h_i + driving_time * x_ij - (1 - x_ij) * M
                # Simplified: if x_ij = 1, h_j >= h_i + driving_time; if x_ij = 0, no constraint
                M = MAX_CONTINUOUS_DRIVING_MIN * 2
                model.addCons(h[j] >= h[i] + driving_time * x[i, j] - (1 - x[i, j]) * M,
                             name=f"driving_resource_{i}_{j}")
        
        # Time feasibility constraints for break arcs
        # Ensure break arcs are only used when time-feasible
        # For each break node, if used, it must have incoming and outgoing arcs that are time-feasible
        
        # Group break arcs by break node
        break_nodes = {}
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "to-break":
                break_node = j
                if break_node not in break_nodes:
                    break_nodes[break_node] = {'incoming': [], 'outgoing': []}
                break_nodes[break_node]['incoming'].append((i, j))
            elif info['arc_type'] == "from-break":
                break_node = i
                if break_node not in break_nodes:
                    break_nodes[break_node] = {'incoming': [], 'outgoing': []}
                break_nodes[break_node]['outgoing'].append((i, j))
        
        # For each break node, if any outgoing arc is used, at least one incoming arc must be used
        # This ensures breaks are properly connected
        for break_node, arcs_dict in break_nodes.items():
            if arcs_dict['incoming'] and arcs_dict['outgoing']:
                outgoing_sum = quicksum(x[i, j] for (i, j) in arcs_dict['outgoing'])
                incoming_sum = quicksum(x[i, j] for (i, j) in arcs_dict['incoming'])
                # If any outgoing arc is used, at least one incoming arc must be used
                M = len(arcs_dict['outgoing'])
                model.addCons(outgoing_sum <= M * incoming_sum,
                             name=f"break_connectivity_{break_node}")
        
        # Fleet size constraint (circulation arc)
        circulation_arc = None
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "circulation":
                circulation_arc = (i, j)
                break
        
        if circulation_arc:
            i, j = circulation_arc
            model.addCons(x[i, j] <= fleet_size, name="fleet_size_upper_bound")
        
        # Meal window constraints
        # For each vehicle path, if it overlaps a meal window, it must include a break in that window
        # We'll enforce this by checking paths that use trips overlapping meal windows
        
        # Get all trip arcs and their times
        trip_arcs_by_window = {
            'breakfast': [],
            'lunch': [],
            'dinner': []
        }
        
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "trip" and info['start_time'] and info['end_time']:
                start_time = info['start_time']
                end_time = info['end_time']
                
                # Check which meal windows this trip overlaps
                for meal_name, meal_window in MEAL_WINDOWS.items():
                    window_start = meal_window['start']
                    window_end = meal_window['end']
                    
                    # Trip overlaps window if: start_time < window_end AND end_time > window_start
                    if start_time < window_end and end_time > window_start:
                        trip_arcs_by_window[meal_name].append((i, j))
        
        # For each meal window, if any trip in that window is served, 
        # at least one break in that window must be served
        for meal_name, meal_window in MEAL_WINDOWS.items():
            window_start = meal_window['start']
            window_end = meal_window['end']
            min_duration = meal_window['min_duration']
            
            # Find break arcs that fall within this window
            break_arcs_in_window = []
            for (i, j), info in arc_info.items():
                if info['arc_type'] in ["to-break", "from-break"]:
                    if info['start_time'] and info['end_time']:
                        break_start = info['start_time']
                        break_end = info['end_time']
                        # Check if break overlaps window
                        if break_start < window_end and break_end > window_start:
                            # Check if break duration meets minimum
                            if info['break_duration'] >= min_duration:
                                break_arcs_in_window.append((i, j))
            
            # If any trip in window is served, at least one break in window must be served
            if trip_arcs_by_window[meal_name] and break_arcs_in_window:
                # Sum of trip arcs in window
                trips_in_window = quicksum(x[i, j] for (i, j) in trip_arcs_by_window[meal_name])
                # Sum of break arcs in window
                breaks_in_window = quicksum(x[i, j] for (i, j) in break_arcs_in_window)
                
                # If any trip is served, at least one break must be served
                # trips_in_window <= M * breaks_in_window, where M is large
                M = len(trip_arcs_by_window[meal_name])
                model.addCons(trips_in_window <= M * breaks_in_window,
                             name=f"meal_window_{meal_name}")
        
        # Objective: maximize trip kilometers minus costs (including vehicle usage penalty)
        obj_terms = []
        trip_value_multiplier = 1000.0
        
        for (i, j), info in arc_info.items():
            arc_type = info['arc_type']
            cost = info['cost']
            dist = info['distance']
            
            if arc_type == "trip":
                obj_terms.append(dist * trip_value_multiplier * x[i, j])
            elif arc_type == "circulation":
                vehicle_penalty_multiplier = 2.0
                obj_terms.append(-cost * vehicle_penalty_multiplier * x[i, j])
            elif arc_type in ["to-break", "from-break"]:
                # Break arcs have zero cost
                pass
            else:
                # Deadhead/pull-out/pull-in costs
                obj_terms.append(-cost * x[i, j])
        
        model.setObjective(quicksum(obj_terms), "maximize")
        model.optimize()
        
        # Check solver status
        status = model.getStatus()
        if status != 'optimal':
            print(f"  Warning: Solver status is '{status}', not 'optimal'")
            if status == 'infeasible':
                print("  Model is infeasible - check constraints")
            elif status == 'unbounded':
                print("  Model is unbounded - check objective function")
            elif status == 'timelimit':
                print("  Solver hit time limit")
        
        # Get objective value
        try:
            obj_value = model.getObjVal()
            print(f"  Objective value: {obj_value:.2f}")
        except:
            pass
        
        # Extract solution
        x_vals = {}
        for (i, j), var in x.items():
            val = model.getVal(var)
            if val > 0.5:  # Binary threshold
                x_vals[(i, j)] = val
        
        # Extract trips served
        trips_served = []
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "trip" and (i, j) in x_vals:
                trips_served.append(info['trip_id'])
        
        # Extract breaks used
        breaks_used = []
        for (i, j), info in arc_info.items():
            if info['arc_type'] == "from-break" and (i, j) in x_vals:
                breaks_used.append({
                    'break_duration': info['break_duration'],
                    'start_time': info['start_time'],
                    'end_time': info['end_time']
                })
        
        if breaks_used:
            print(f"  Breaks inserted: {len(breaks_used)}")
            break_types = {}
            for b in breaks_used:
                duration = b['break_duration']
                break_types[duration] = break_types.get(duration, 0) + 1
            print(f"  Break breakdown: {break_types}")
        
        return x_vals, trips_served
    
    def build_vehicle_schedules(self, arcs: List[Tuple], x_vals: Dict, trips: List[Dict],
                               depot_name: str) -> pd.DataFrame:
        """
        Build vehicle schedules from solution, including break nodes.
        
        Handles extended arc format with break nodes.
        """
        # Create trip lookup
        trip_lookup = {t['Trip ID']: t for t in trips}
        
        # Create arc info lookup (handle extended format)
        arc_info = {}
        for arc in arcs:
            if len(arc) >= 10:
                i, j, cost, arc_type, tripid, dist, driving_time, break_duration, start_time, end_time = arc[:10]
            elif len(arc) >= 6:
                i, j, cost, arc_type, tripid, dist = arc[:6]
                driving_time = 0.0
                break_duration = 0
                start_time = None
                end_time = None
            else:
                continue
            
            arc_info[(i, j)] = {
                'arc_type': arc_type,
                'trip_id': tripid,
                'start_time': start_time,
                'end_time': end_time,
                'break_duration': break_duration
            }
        
        # Find vehicle paths
        depot_A, depot_B = "DA", "DB"
        vehicle_paths = []
        vehicle_id = 1
        used_arcs = set()
        
        max_iterations = len(trips) * 3  # Safety limit (more iterations for breaks)
        iteration = 0
        
        while iteration < max_iterations:
            iteration += 1
            # Find unused pull-out arc
            pullout_arc_key = None
            for (i, j), info in arc_info.items():
                if info['arc_type'] == "pull-out" and i == depot_A:
                    if (i, j) in x_vals and (i, j) not in used_arcs:
                        pullout_arc_key = (i, j)
                        break
            
            if pullout_arc_key is None:
                break
            
            # Follow path from this pull-out
            path = []
            current_node = pullout_arc_key[1]  # Trip start node
            used_arcs.add(pullout_arc_key)
            sequence = 1
            
            while True:
                # Find next arc from current node
                next_arc_key = None
                for (i, j), info in arc_info.items():
                    if i == current_node and (i, j) in x_vals and (i, j) not in used_arcs:
                        next_arc_key = (i, j)
                        break
                
                if next_arc_key is None:
                    break
                
                used_arcs.add(next_arc_key)
                info = arc_info[next_arc_key]
                arc_type = info['arc_type']
                
                if arc_type == "trip":
                    # Extract trip ID
                    trip_id = info['trip_id']
                    if trip_id in trip_lookup:
                        trip = trip_lookup[trip_id]
                        path.append({
                            'Vehicle_ID': f'Vehicle-{vehicle_id:03d}',
                            'Sequence': sequence,
                            'Trip ID': trip_id,
                            'Start Time': trip['start_time'],
                            'End Time': trip['end_time'],
                            'Start Bus Stop ID': trip['start_stop'],
                            'End Bus Stop ID': trip['end_stop'],
                            'Route Number': trip.get('Route Number', ''),
                            'Direction': trip.get('Direction', ''),
                            'Distance (km)': trip['trip_dist']
                        })
                        sequence += 1
                    current_node = next_arc_key[1]
                elif arc_type == "to-break":
                    # Transition to break node - don't add break yet, wait for from-break arc
                    # Just move to break node
                    current_node = next_arc_key[1]
                elif arc_type == "from-break":
                    # Break arc - extract break information from this arc (has correct times)
                    break_duration = info['break_duration']
                    start_time = info['start_time']
                    end_time = info['end_time']
                    
                    # Determine break type
                    if break_duration == 15:
                        break_type = 'short'
                    else:
                        break_type = 'long'
                    
                    # Check if it's a meal break
                    if start_time and end_time:
                        for meal_name, meal_window in MEAL_WINDOWS.items():
                            if (start_time < meal_window['end'] and 
                                end_time > meal_window['start']):
                                if break_duration >= meal_window['min_duration']:
                                    break_type = meal_window['type']
                                    break
                    
                    # Extract terminal from break node name
                    break_node = next_arc_key[0]  # from-break arc starts at break node
                    terminal = break_node.split('_')[-1] if '_' in break_node else ''
                    
                    path.append({
                        'Vehicle_ID': f'Vehicle-{vehicle_id:03d}',
                        'Sequence': sequence,
                        'Trip ID': 'BREAK',
                        'Start Time': start_time if start_time else datetime.now(),
                        'End Time': end_time if end_time else datetime.now(),
                        'Start Bus Stop ID': terminal,
                        'End Bus Stop ID': terminal,
                        'Route Number': '',
                        'Direction': '',
                        'Distance (km)': 0.0,
                        'Break Type': break_type,
                        'Break Duration': break_duration
                    })
                    sequence += 1
                    current_node = next_arc_key[1]
                elif arc_type == "pull-in":
                    # Reached depot
                    break
                else:
                    # Deadhead or other arc - just move to next node
                    current_node = next_arc_key[1]
            
            if path:
                vehicle_paths.extend(path)
                vehicle_id += 1
        
        if not vehicle_paths:
            print(f"  Warning: Could not build vehicle paths from solution")
            return pd.DataFrame()
        
        return pd.DataFrame(vehicle_paths)


def timetable_to_trip_dicts(timetable_df: pd.DataFrame) -> List[Dict]:
    """
    Convert timetable DataFrame to list of trip dictionaries for VSP.
    
    Args:
        timetable_df: DataFrame with timetable data
        
    Returns:
        List of trip dictionaries with required fields for VSP
    """
    trips = []
    
    for _, row in timetable_df.iterrows():
        trip_dict = {
            'Trip ID': row['Trip ID'],
            'start_time': row['Start Time'],
            'end_time': row['End Time'],
            'start_stop': row['Start Bus Stop ID'],
            'end_stop': row['End Bus Stop ID'],
            'trip_dist': row['Distance (km)'],
            'Route Number': row['Route Number'],
            'Direction': row['Direction']
        }
        trips.append(trip_dict)
    
    return trips


def run_vsp_and_generate_schedules(timetable_df: pd.DataFrame, 
                                     unlimited_vehicles: bool = True,
                                     fleet_size: Optional[int] = None) -> Tuple[pd.DataFrame, Dict]:
    """
    Run VSP optimization and generate vehicle schedules.
    
    Args:
        timetable_df: DataFrame with timetable data
        unlimited_vehicles: If True, use very large fleet size (default: True)
        fleet_size: Optional fixed fleet size. If None and unlimited_vehicles=True, uses len(trips)
        
    Returns:
        Tuple of (vehicle_schedules DataFrame, vsp_results dictionary)
    """
    print("\n" + "="*60)
    print("Running Vehicle Scheduling Problem (VSP)")
    print("="*60)
    
    # Convert timetable to trip dictionaries
    trips = timetable_to_trip_dicts(timetable_df)
    print(f"Processing {len(trips)} trips...")
    
    # Initialize VSP solver
    solver = SimpleVSPSolver(
        operating_cost_multiplier=80.0,
        fixed_cost_multiplier=16000.0,
        avg_speed=60.0,  # 60 km/h as per assumptions
        max_dist_zero_time=1.5
    )
    
    # Set up stop coordinates
    for stop_id, coords in STOP_COORDINATES.items():
        solver.set_stop_coordinates(stop_id, coords[0], coords[1])
    
    # Set Depot 0 coordinates (depot is at KBS location)
    depot_name = DEPOT_0_NAME
    depot_coords = DEPOT_0_COORDINATES
    solver.set_depot_coordinates(depot_name, depot_coords[0], depot_coords[1])
    print(f"Depot: {depot_name} at coordinates {depot_coords}")
    print(f"KBS and KIA stops are part of {depot_name}")
    
    # Determine fleet size
    if unlimited_vehicles:
        # Use number of trips as fleet size (effectively unlimited)
        fleet_size = len(trips)
        print(f"Using unlimited vehicles (fleet_size = {fleet_size})")
    elif fleet_size is None:
        fleet_size = len(trips)  # Default to number of trips
        print(f"Using fleet_size = {fleet_size}")
    else:
        print(f"Using specified fleet_size = {fleet_size}")
    
    # Generate arcs
    print("Generating network arcs...")
    print(f"Pull-out/Pull-in metrics:")
    print(f"  Depot ({depot_name}) to KBS: {PULLOUT_DISTANCE_KBS} km")
    print(f"  Depot ({depot_name}) to KIA: {PULLOUT_DISTANCE_KIA} km")
    print(f"  KBS to Depot ({depot_name}): {PULLIN_DISTANCE_KBS} km")
    print(f"  KIA to Depot ({depot_name}): {PULLIN_DISTANCE_KIA} km")
    arcs = solver.generate_arcs(trips, depot_name)
    print(f"Generated {len(arcs)} arcs")
    
    # Count arc types (handle extended format)
    arc_types = {}
    for arc in arcs:
        if len(arc) >= 4:
            arc_type = arc[3]
            arc_types[arc_type] = arc_types.get(arc_type, 0) + 1
    print(f"Arc breakdown: {arc_types}")
    
    # Calculate total pull-out and pull-in distances (handle extended format)
    total_pullout_dist = 0
    total_pullin_dist = 0
    for arc in arcs:
        if len(arc) >= 6:
            arc_type = arc[3]
            dist = arc[5] if len(arc) > 5 else 0
            if arc_type == "pull-out":
                total_pullout_dist += dist
            elif arc_type == "pull-in":
                total_pullin_dist += dist
    print(f"Total pull-out distance: {total_pullout_dist:.2f} km")
    print(f"Total pull-in distance: {total_pullin_dist:.2f} km")
    
    # Count break arcs
    break_arcs_count = sum(1 for arc in arcs if len(arc) >= 4 and arc[3] in ["to-break", "from-break"])
    print(f"Break arcs: {break_arcs_count}")
    
    # Solve VSP (Version 2: maximize trips minus costs, minimize vehicles, with integrated breaks)
    print("\nSolving VSP (Version 2: maximize trips minus costs, minimize vehicles, with integrated breaks)...")
    print("Objective: Maximize (trip_km × 1000) - deadhead costs - (vehicle_cost × 2)")
    print("  Trip value: 40 km × 1000 = 40,000 per trip")
    print("  Vehicle cost: 16,000 × 2 = 32,000 per vehicle")
    print("  Break arcs: zero cost")
    print("\nConstraints:")
    print(f"  - Continuous driving limit: {MAX_CONTINUOUS_DRIVING_MIN} minutes (4.5 hours)")
    print("  - Break nodes: BREAK_15 and BREAK_30 at terminals (KBS, KIA)")
    print("  - Meal windows: breakfast (06:00-09:00), lunch (12:30-15:00), dinner (19:00-22:00)")
    print("  - Breaks reset continuous driving resource")
    x_vals, trips_served = solver.solve_vsp(
        arcs=arcs,
        fleet_size=fleet_size,
        solver_output=False,
        version=2
    )
    
    print(f"Trips served: {len(trips_served)} / {len(trips)}")
    print(f"Coverage rate: {len(trips_served) / len(trips) * 100:.2f}%")
    
    # Build vehicle schedules from solution
    print("\nBuilding vehicle schedules...")
    vehicle_schedules = solver.build_vehicle_schedules(
        arcs=arcs,
        x_vals=x_vals,
        trips=trips,
        depot_name=depot_name
    )
    
    # Check if vehicle schedules were built successfully
    if vehicle_schedules.empty or 'Vehicle_ID' not in vehicle_schedules.columns:
        print("Warning: No vehicle schedules could be built from the solution.")
        print("This might indicate an issue with the VSP solution or schedule building logic.")
        vehicles_used = 0
        trips_per_vehicle = 0
    else:
        vehicles_used = vehicle_schedules['Vehicle_ID'].nunique()
        trips_per_vehicle = len(vehicle_schedules) / vehicles_used if vehicles_used > 0 else 0
        print(f"Vehicles used: {vehicles_used} / {fleet_size} available")
        if vehicles_used > 0:
            print(f"Average trips per vehicle: {trips_per_vehicle:.2f}")
            print(f"Vehicle utilization: {vehicles_used / fleet_size * 100:.1f}%")
    
    # Prepare results summary
    vsp_results = {
        'summary': {
            'total_trips': len(trips),
            'trips_served': len(trips_served),
            'unassigned_trips': len(trips) - len(trips_served),
            'coverage_rate': len(trips_served) / len(trips) if len(trips) > 0 else 0,
            'vehicles_used': vehicles_used,
            'fleet_size': fleet_size
        },
        'trips_served': trips_served,
        'vehicle_schedules': vehicle_schedules
    }
    
    return vehicle_schedules, vsp_results


def create_gantt_chart(vehicle_schedules: pd.DataFrame, output_file: str = 'vehicle_gantt.html'):
    """
    Create a Gantt chart visualization of vehicle schedules.
    
    Args:
        vehicle_schedules: DataFrame with vehicle schedule data
        output_file: Output HTML file path
    """
    try:
        import plotly.graph_objects as go
        import plotly.express as px
        from plotly.offline import plot
    except ImportError:
        print("Warning: plotly not available. Skipping Gantt chart generation.")
        print("Install plotly to generate Gantt chart: pip install plotly")
        return
    
    print(f"\nGenerating Gantt chart: {output_file}")
    
    # Check if vehicle_schedules is empty
    if vehicle_schedules.empty:
        print("Warning: Vehicle schedules DataFrame is empty. Cannot generate Gantt chart.")
        print("This might indicate that VSP solver didn't find any feasible solutions.")
        return
    
    # Get unique vehicles
    vehicles = sorted(vehicle_schedules['Vehicle_ID'].unique())
    print(f"Number of vehicles: {len(vehicles)}")
    print(f"Total trips in schedules: {len(vehicle_schedules)}")
    
    # Try using plotly express timeline first (simpler approach)
    try:
        # Prepare data for timeline
        timeline_df = vehicle_schedules.copy()
        timeline_df['Start'] = pd.to_datetime(timeline_df['Start Time'])
        timeline_df['Finish'] = pd.to_datetime(timeline_df['End Time'])
        timeline_df['Task'] = timeline_df['Vehicle_ID']
        timeline_df['Resource'] = timeline_df['Trip ID']
        
        # Create timeline chart
        fig = px.timeline(
            timeline_df,
            x_start='Start',
            x_end='Finish',
            y='Task',
            color='Direction',
            color_discrete_map=color_map,
            text='Resource',
            title='Vehicle Schedule Gantt Chart - KBS-KIA Route'
        )
        
        fig.update_traces(textposition='inside', textfont_size=9)
        fig.update_layout(
            height=max(600, len(vehicles) * 40),
            xaxis_title='Time',
            yaxis_title='Vehicle',
            hovermode='closest'
        )
        
        fig.write_html(output_file)
        print(f"Gantt chart saved to: {output_file}")
        print(f"Chart contains {len(vehicles)} vehicles and {len(vehicle_schedules)} trips")
        return fig
        
    except Exception as e:
        print(f"Timeline approach failed: {e}")
        print("Falling back to bar chart approach...")
    
    # Fallback to bar chart approach
    fig = go.Figure()
    
    # Color map for directions
    color_map = {'Up': '#1f77b4', 'Down': '#2ca02c', 'Unknown': '#d62728'}
    
    # Prepare data for Gantt chart using plotly's timeline approach
    # Create a DataFrame-like structure for easier processing
    gantt_df = vehicle_schedules.copy()
    
    # Ensure datetime columns are datetime objects
    gantt_df['Start Time'] = pd.to_datetime(gantt_df['Start Time'])
    gantt_df['End Time'] = pd.to_datetime(gantt_df['End Time'])
    
    # Sort by vehicle and start time
    gantt_df = gantt_df.sort_values(['Vehicle_ID', 'Start Time'])
    
    # Create traces for each vehicle
    for vehicle in vehicles:
        vehicle_trips = gantt_df[gantt_df['Vehicle_ID'] == vehicle]
        
        for _, trip in vehicle_trips.iterrows():
            start_time = trip['Start Time']
            end_time = trip['End Time']
            duration = (end_time - start_time).total_seconds() / 3600  # hours
            
            # Get direction for color
            direction = trip.get('Direction', 'Unknown')
            color = color_map.get(direction, 'gray')
            
            hover_text = (
                f"Vehicle: {vehicle}<br>"
                f"Trip: {trip.get('Trip ID', 'N/A')}<br>"
                f"Route: {trip.get('Route Number', 'N/A')}<br>"
                f"Direction: {direction}<br>"
                f"Start: {start_time.strftime('%H:%M')}<br>"
                f"End: {end_time.strftime('%H:%M')}<br>"
                f"Duration: {duration:.2f}h"
            )
            
            # Calculate duration in milliseconds for datetime axis
            duration_ms = (end_time - start_time).total_seconds() * 1000
            
            # Use bar chart - Plotly should handle datetime base correctly
            fig.add_trace(go.Bar(
                name=trip.get('Trip ID', ''),
                x=[duration_ms],  # Duration in milliseconds
                y=[vehicle],
                base=[start_time],  # Base as datetime object
                orientation='h',
                marker_color=color,
                marker_line_color='black',
                marker_line_width=0.5,
                text=trip.get('Trip ID', ''),
                textposition='inside',
                textfont=dict(color='white', size=9),
                hovertemplate=hover_text + "<extra></extra>",
                showlegend=False,
                width=0.6
            ))
    
    # Find min and max times for axis range
    if not gantt_df.empty:
        min_time = gantt_df['Start Time'].min()
        max_time = gantt_df['End Time'].max()
        # Add some padding
        time_range = (max_time - min_time).total_seconds() * 1000  # milliseconds
        min_time = min_time - pd.Timedelta(milliseconds=time_range * 0.05)
        max_time = max_time + pd.Timedelta(milliseconds=time_range * 0.05)
    else:
        # Default to service period
        min_time = SERVICE_START
        max_time = SERVICE_END
    
    # Update layout with proper datetime axis formatting
    fig.update_layout(
        title='Vehicle Schedule Gantt Chart - KBS-KIA Route',
        xaxis_title='Time',
        yaxis_title='Vehicle',
        barmode='overlay',
        height=max(600, len(vehicles) * 40),
        xaxis=dict(
            type='date',
            tickformat='%H:%M',
            dtick=3600000,  # 1 hour intervals in milliseconds
            showgrid=True,
            gridcolor='lightgray',
            range=[min_time, max_time]  # Set range as datetime objects
        ),
        yaxis=dict(
            showgrid=True,
            gridcolor='lightgray',
            categoryorder='array',
            categoryarray=vehicles
        ),
        hovermode='closest',
        plot_bgcolor='white'
    )
    
    # Save to HTML
    fig.write_html(output_file)
    print(f"Gantt chart saved to: {output_file}")
    print(f"Chart contains {len(vehicles)} vehicles and {len(vehicle_schedules)} trips")
    
    return fig


def insert_breaks(vehicle_schedules: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Insert mandatory breaks into vehicle schedules based on:
    1. Continuous driving limits (4.5 hours max)
    2. Mandatory meal windows (breakfast, lunch, dinner)
    
    Args:
        vehicle_schedules: DataFrame with columns:
            - Vehicle_ID
            - Sequence (trip sequence number)
            - Trip ID
            - Start Time (datetime)
            - End Time (datetime)
            - Other trip fields
    
    Returns:
        Tuple of (breaks_df, updated_schedules_df):
            - breaks_df: DataFrame with break records
            - updated_schedules_df: Original schedules with BREAK entries inserted
    """
    if vehicle_schedules.empty:
        return pd.DataFrame(), vehicle_schedules.copy()
    
    # Ensure datetime columns
    vehicle_schedules = vehicle_schedules.copy()
    vehicle_schedules['Start Time'] = pd.to_datetime(vehicle_schedules['Start Time'])
    vehicle_schedules['End Time'] = pd.to_datetime(vehicle_schedules['End Time'])
    
    breaks_list = []
    updated_schedules_list = []
    infeasible_vehicles = []
    
    # Process each vehicle
    for vehicle_id in sorted(vehicle_schedules['Vehicle_ID'].unique()):
        vehicle_trips = vehicle_schedules[vehicle_schedules['Vehicle_ID'] == vehicle_id].copy()
        vehicle_trips = vehicle_trips.sort_values('Sequence').reset_index(drop=True)
        
        if vehicle_trips.empty:
            continue
        
        # Get shift start and end times
        shift_start = vehicle_trips['Start Time'].min()
        shift_end = vehicle_trips['End Time'].max()
        
        # Track breaks inserted for this vehicle
        vehicle_breaks = []
        updated_sequence = []
        
        # Track cumulative driving time since last break
        cumulative_driving_min = 0.0
        last_break_end = shift_start  # Start of shift is like a break
        
        # Process trips in sequence
        for idx, trip in vehicle_trips.iterrows():
            trip_start = trip['Start Time']
            trip_end = trip['End Time']
            trip_duration = (trip_end - trip_start).total_seconds() / 60.0  # minutes
            
            # Calculate time since last break (includes deadhead time)
            gap_minutes = 0.0
            if idx > 0:
                prev_trip_end = vehicle_trips.iloc[idx - 1]['End Time']
                gap_minutes = (trip_start - prev_trip_end).total_seconds() / 60.0
                cumulative_driving_min += gap_minutes  # Deadhead time counts as driving
            
            # Check if adding this trip would exceed continuous driving limit
            # We need to check BEFORE adding trip duration
            projected_cumulative = cumulative_driving_min + trip_duration
            
            if projected_cumulative > MAX_CONTINUOUS_DRIVING_MIN:
                # Need to insert break before this trip
                if idx > 0 and gap_minutes > 0:
                    # Determine break duration based on cumulative time (including this trip)
                    if projected_cumulative <= MAX_CUMULATIVE_DRIVING_SHORT_BREAK:
                        break_duration = SHORT_BREAK_DURATION_MIN
                        break_type = 'short'
                    else:
                        break_duration = LONG_BREAK_DURATION_MIN
                        break_type = 'long'
                    
                    # Check if there's enough slack
                    if gap_minutes >= break_duration:
                        # Insert break
                        prev_trip_end = vehicle_trips.iloc[idx - 1]['End Time']
                        break_start = prev_trip_end
                        break_end = break_start + timedelta(minutes=break_duration)
                        
                        vehicle_breaks.append({
                            'vehicle_id': vehicle_id,
                            'break_start': break_start,
                            'break_end': break_end,
                            'break_type': break_type,
                            'reason': 'continuous_driving'
                        })
                        
                        # Add break to updated sequence
                        updated_sequence.append({
                            'Vehicle_ID': vehicle_id,
                            'Sequence': len(updated_sequence) + 1,
                            'Trip ID': 'BREAK',
                            'Start Time': break_start,
                            'End Time': break_end,
                            'Break Type': break_type,
                            'Reason': 'continuous_driving'
                        })
                        
                        # Reset cumulative driving time (after break)
                        cumulative_driving_min = trip_duration
                        last_break_end = break_end
                    else:
                        # Not enough slack - mark as infeasible
                        infeasible_vehicles.append({
                            'vehicle_id': vehicle_id,
                            'reason': f'Insufficient slack ({gap_minutes:.1f} min) for required break ({break_duration} min) before trip {idx+1}',
                            'required_break': break_duration,
                            'available_slack': gap_minutes,
                            'projected_cumulative': projected_cumulative
                        })
                        # Still add trip but mark as infeasible
                        cumulative_driving_min += trip_duration
                elif idx == 0:
                    # First trip - can't insert break before it
                    # This means shift started with too much driving time already
                    infeasible_vehicles.append({
                        'vehicle_id': vehicle_id,
                        'reason': f'First trip would exceed continuous driving limit (projected: {projected_cumulative:.1f} min)',
                        'projected_cumulative': projected_cumulative
                    })
                    cumulative_driving_min += trip_duration
                else:
                    # No gap (trips back-to-back) - mark as infeasible
                    infeasible_vehicles.append({
                        'vehicle_id': vehicle_id,
                        'reason': f'No gap between trips {idx} and {idx+1} to insert required break',
                        'projected_cumulative': projected_cumulative
                    })
                    cumulative_driving_min += trip_duration
            else:
                # No break needed - add trip duration to cumulative
                cumulative_driving_min += trip_duration
            
            # Add trip to updated sequence
            trip_dict = trip.to_dict()
            trip_dict['Sequence'] = len(updated_sequence) + 1
            updated_sequence.append(trip_dict)
        
        # Check meal window requirements
        for meal_name, meal_window in MEAL_WINDOWS.items():
            window_start = meal_window['start']
            window_end = meal_window['end']
            min_duration = meal_window['min_duration']
            meal_type = meal_window['type']
            
            # Check if shift overlaps meal window
            # Shift overlaps if: shift_start < window_end AND shift_end > window_start
            # AND shift didn't start after window
            shift_overlaps = (shift_start < window_end) and (shift_end > window_start)
            shift_started_after = shift_start >= window_end
            
            if shift_overlaps and not shift_started_after:
                # Check if there's already a break in this window
                has_break_in_window = False
                for break_record in vehicle_breaks:
                    break_start = break_record['break_start']
                    break_end = break_record['break_end']
                    # Check if break overlaps window
                    if (break_start < window_end) and (break_end > window_start):
                        # Check if break duration meets minimum
                        break_duration = (break_end - break_start).total_seconds() / 60.0
                        if break_duration >= min_duration:
                            has_break_in_window = True
                            # Update break type if needed
                            if break_record['break_type'] != meal_type:
                                break_record['break_type'] = f"{break_record['break_type']}/{meal_type}"
                            break
                
                if not has_break_in_window:
                    # Need to insert meal break
                    # Work with updated_sequence to find gaps (may already have breaks)
                    break_inserted = False
                    
                    # Sort updated_sequence by start time to find gaps
                    sorted_sequence = sorted(updated_sequence, 
                                            key=lambda x: pd.to_datetime(x.get('Start Time', shift_start)))
                    
                    for i in range(len(sorted_sequence)):
                        if i == 0:
                            # Check gap before first entry
                            first_start = pd.to_datetime(sorted_sequence[i].get('Start Time', shift_start))
                            if first_start > window_start:
                                gap_start = max(window_start, shift_start)
                                gap_end = first_start
                                gap_minutes = (gap_end - gap_start).total_seconds() / 60.0
                                
                                if gap_minutes >= min_duration:
                                    # Insert break
                                    break_start = gap_start
                                    break_end = break_start + timedelta(minutes=min_duration)
                                    
                                    vehicle_breaks.append({
                                        'vehicle_id': vehicle_id,
                                        'break_start': break_start,
                                        'break_end': break_end,
                                        'break_type': meal_type,
                                        'reason': 'meal_window'
                                    })
                                    
                                    # Find position in updated_sequence to insert
                                    insert_pos = 0
                                    for j, item in enumerate(updated_sequence):
                                        item_start = pd.to_datetime(item.get('Start Time', shift_start))
                                        if item_start == first_start:
                                            insert_pos = j
                                            break
                                    
                                    updated_sequence.insert(insert_pos, {
                                        'Vehicle_ID': vehicle_id,
                                        'Sequence': insert_pos + 1,
                                        'Trip ID': 'BREAK',
                                        'Start Time': break_start,
                                        'End Time': break_end,
                                        'Break Type': meal_type,
                                        'Reason': 'meal_window'
                                    })
                                    
                                    # Renumber sequences
                                    for j, item in enumerate(updated_sequence):
                                        if isinstance(item, dict):
                                            item['Sequence'] = j + 1
                                    
                                    break_inserted = True
                                    break
                        else:
                            # Check gap between entries
                            prev_end = pd.to_datetime(sorted_sequence[i-1].get('End Time', shift_start))
                            curr_start = pd.to_datetime(sorted_sequence[i].get('Start Time', shift_start))
                            
                            # Skip if prev entry is already a break (gap already has break)
                            if sorted_sequence[i-1].get('Trip ID') == 'BREAK':
                                continue
                            
                            # Check if gap overlaps window
                            gap_start = max(window_start, prev_end)
                            gap_end = min(window_end, curr_start)
                            gap_minutes = (gap_end - gap_start).total_seconds() / 60.0
                            
                            if gap_minutes >= min_duration:
                                # Insert break
                                break_start = gap_start
                                break_end = break_start + timedelta(minutes=min_duration)
                                
                                vehicle_breaks.append({
                                    'vehicle_id': vehicle_id,
                                    'break_start': break_start,
                                    'break_end': break_end,
                                    'break_type': meal_type,
                                    'reason': 'meal_window'
                                })
                                
                                # Find position in updated_sequence to insert (before curr_start)
                                insert_pos = None
                                for j, item in enumerate(updated_sequence):
                                    item_start = pd.to_datetime(item.get('Start Time', shift_start))
                                    if item_start == curr_start:
                                        insert_pos = j
                                        break
                                
                                if insert_pos is not None:
                                    updated_sequence.insert(insert_pos, {
                                        'Vehicle_ID': vehicle_id,
                                        'Sequence': insert_pos + 1,
                                        'Trip ID': 'BREAK',
                                        'Start Time': break_start,
                                        'End Time': break_end,
                                        'Break Type': meal_type,
                                        'Reason': 'meal_window'
                                    })
                                    
                                    # Renumber sequences
                                    for j, item in enumerate(updated_sequence):
                                        if isinstance(item, dict):
                                            item['Sequence'] = j + 1
                                
                                break_inserted = True
                                break
                    
                    if not break_inserted:
                        # Could not insert meal break - mark as infeasible
                        infeasible_vehicles.append({
                            'vehicle_id': vehicle_id,
                            'reason': f'Could not insert required {meal_type} break in window {window_start.strftime("%H:%M")}-{window_end.strftime("%H:%M")}',
                            'meal_type': meal_type,
                            'window': f'{window_start.strftime("%H:%M")}-{window_end.strftime("%H:%M")}'
                        })
        
        # Add breaks to breaks list
        breaks_list.extend(vehicle_breaks)
        
        # Add updated sequence to schedules
        updated_schedules_list.extend(updated_sequence)
    
    # Create breaks DataFrame
    breaks_df = pd.DataFrame(breaks_list)
    if not breaks_df.empty:
        breaks_df = breaks_df.sort_values(['vehicle_id', 'break_start']).reset_index(drop=True)
    
    # Create updated schedules DataFrame
    updated_schedules_df = pd.DataFrame(updated_schedules_list)
    if not updated_schedules_df.empty:
        # Preserve original columns from vehicle_schedules
        original_cols = vehicle_schedules.columns.tolist()
        for col in original_cols:
            if col not in updated_schedules_df.columns and col != 'Sequence':
                updated_schedules_df[col] = None
        
        updated_schedules_df = updated_schedules_df.sort_values(['Vehicle_ID', 'Sequence']).reset_index(drop=True)
    
    # Report infeasible vehicles
    if infeasible_vehicles:
        print("\n" + "="*60)
        print("INFEASIBLE VEHICLE SCHEDULES")
        print("="*60)
        for infeasible in infeasible_vehicles:
            print(f"Vehicle {infeasible['vehicle_id']}: {infeasible['reason']}")
    
    return breaks_df, updated_schedules_df


def main():
    """Main function to generate timetable and save to CSV."""
    output_file = 'timetable_kbs_kia.csv'
    
    # Check if timetable file already exists
    if os.path.exists(output_file):
        print(f"Timetable file '{output_file}' already exists. Loading from file...")
        timetable_df = pd.read_csv(output_file)
        # Convert datetime columns from string to datetime
        timetable_df['Start Time'] = pd.to_datetime(timetable_df['Start Time'])
        timetable_df['End Time'] = pd.to_datetime(timetable_df['End Time'])
        print(f"Loaded {len(timetable_df)} trips from existing file.")
        print()
    else:
        print("Generating synthetic public transport timetable...")
        print(f"Route: {STOP_KBS} <-> {STOP_KIA}")
        print(f"Depot: {DEPOT_0_NAME} (located at KBS)")
        print(f"Stops KBS and KIA are part of {DEPOT_0_NAME}")
        print(f"Distance: {DISTANCE_KM} km")
        print(f"Travel Time: {TRAVEL_TIME_MIN} minutes")
        print(f"Headway: {HEADWAY_MIN} minutes")
        print(f"Service Period: {SERVICE_START.strftime('%Y-%m-%d %H:%M')} to {SERVICE_END.strftime('%Y-%m-%d %H:%M')}")
        print()
        
        # Generate timetable
        timetable_df = generate_timetable()
        
        # Display summary
        print(f"Generated {len(timetable_df)} trips")
        print(f"Up trips (KBS->KIA): {len(timetable_df[timetable_df['Direction'] == 'Up'])}")
        print(f"Down trips (KIA->KBS): {len(timetable_df[timetable_df['Direction'] == 'Down'])}")
        print()
        
        # Save to CSV
        timetable_df.to_csv(output_file, index=False)
        print(f"Timetable saved to: {output_file}")
        print()
    
    # Display first few trips
    print("First 10 trips:")
    print(timetable_df.head(10).to_string(index=False))
    print()
    
    # Display last few trips
    print("Last 10 trips:")
    print(timetable_df.tail(10).to_string(index=False))
    print()
    
    # Verify VSP suitability
    print("\nVSP Suitability Checks:")
    
    # Check 1: All trips are time-feasible (end_time > start_time)
    feasible = (timetable_df['End Time'] > timetable_df['Start Time']).all()
    print(f"✓ All trips are time-feasible: {feasible}")
    
    # Check 2: No trips cross midnight (same day)
    same_day = (timetable_df['Start Time'].dt.date == timetable_df['End Time'].dt.date).all()
    print(f"✓ No trips cross midnight: {same_day}")
    
    # Check 3: Trips are sorted by start time
    sorted_check = timetable_df['Start Time'].is_monotonic_increasing
    print(f"✓ Trips are sorted by start time: {sorted_check}")
    
    # Check 4: Headway maintained (for same direction)
    up_trips = timetable_df[timetable_df['Direction'] == 'Up'].copy()
    if len(up_trips) > 1:
        up_trips = up_trips.sort_values('Start Time')
        up_headways = up_trips['Start Time'].diff().dt.total_seconds() / 60
        min_up_headway = up_headways.min()
        print(f"✓ Minimum headway for Up trips: {min_up_headway:.1f} minutes")
    
    down_trips = timetable_df[timetable_df['Direction'] == 'Down'].copy()
    if len(down_trips) > 1:
        down_trips = down_trips.sort_values('Start Time')
        down_headways = down_trips['Start Time'].diff().dt.total_seconds() / 60
        min_down_headway = down_headways.min()
        print(f"✓ Minimum headway for Down trips: {min_down_headway:.1f} minutes")
    
    # Run VSP optimization
    if not SCIP_AVAILABLE:
        print("\n" + "="*60)
        print("VSP Optimization Skipped")
        print("="*60)
        print("pyscipopt is not available. Install with: pip install pyscipopt")
        print("Skipping VSP solving and Gantt chart generation.")
        return timetable_df
    
    try:
        vehicle_schedules, vsp_results = run_vsp_and_generate_schedules(
            timetable_df,
            unlimited_vehicles=True
        )
        
        # Display VSP results summary
        summary = vsp_results['summary']
        print("\n" + "="*60)
        print("VSP Optimization Results")
        print("="*60)
        print(f"Depot: {DEPOT_0_NAME} (located at KBS)")
        print(f"Stops: KBS and KIA are part of {DEPOT_0_NAME}")
        print(f"\nTrip Coverage:")
        print(f"  Total Trips: {summary['total_trips']}")
        print(f"  Trips Served: {summary['trips_served']}")
        print(f"  Unassigned Trips: {summary['unassigned_trips']}")
        print(f"  Coverage Rate: {summary['coverage_rate']:.2%}")
        print(f"\nVehicle Optimization:")
        print(f"  Vehicles Used: {summary['vehicles_used']} / {summary['fleet_size']} available")
        if summary['vehicles_used'] > 0:
            trips_per_vehicle = summary['trips_served'] / summary['vehicles_used']
            print(f"  Average Trips per Vehicle: {trips_per_vehicle:.2f}")
            print(f"  Vehicle Utilization: {summary['vehicles_used'] / summary['fleet_size'] * 100:.1f}%")
            print(f"  Vehicle Efficiency: {summary['trips_served'] / summary['vehicles_used']:.2f} trips/vehicle")
        
        # Save vehicle schedules
        schedules_file = 'vehicle_schedules_kbs_kia.csv'
        vehicle_schedules.to_csv(schedules_file, index=False)
        print(f"\nVehicle schedules saved to: {schedules_file}")
        
        # Insert mandatory breaks into vehicle schedules
        if not vehicle_schedules.empty and 'Vehicle_ID' in vehicle_schedules.columns:
            print("\n" + "="*60)
            print("Inserting Mandatory Breaks")
            print("="*60)
            print("Break Rules:")
            print(f"  - Max continuous driving: {MAX_CONTINUOUS_DRIVING_MIN} minutes (4.5 hours)")
            print(f"  - Short break: {SHORT_BREAK_DURATION_MIN} min (if cumulative ≤ {MAX_CUMULATIVE_DRIVING_SHORT_BREAK} min)")
            print(f"  - Long break: {LONG_BREAK_DURATION_MIN} min (if cumulative > {MAX_CUMULATIVE_DRIVING_SHORT_BREAK} min)")
            print("  - Meal windows:")
            for meal_name, meal_window in MEAL_WINDOWS.items():
                print(f"    {meal_window['type']}: {meal_window['start'].strftime('%H:%M')}-{meal_window['end'].strftime('%H:%M')} (min {meal_window['min_duration']} min)")
            
            breaks_df, updated_schedules_df = insert_breaks(vehicle_schedules)
            
            # Save breaks
            if not breaks_df.empty:
                breaks_file = 'vehicle_breaks_kbs_kia.csv'
                breaks_df.to_csv(breaks_file, index=False)
                print(f"\nBreaks inserted: {len(breaks_df)}")
                print(f"Break types: {breaks_df['break_type'].value_counts().to_dict()}")
                print(f"Breaks saved to: {breaks_file}")
                
                # Display sample breaks
                print("\nSample breaks:")
                print(breaks_df.head(10).to_string(index=False))
            else:
                print("\nNo breaks inserted (all vehicles comply with rules)")
            
            # Save updated schedules with breaks
            if not updated_schedules_df.empty:
                updated_schedules_file = 'vehicle_schedules_with_breaks_kbs_kia.csv'
                updated_schedules_df.to_csv(updated_schedules_file, index=False)
                print(f"\nUpdated schedules with breaks saved to: {updated_schedules_file}")
                
                # Count breaks vs trips
                breaks_count = len(updated_schedules_df[updated_schedules_df['Trip ID'] == 'BREAK'])
                trips_count = len(updated_schedules_df[updated_schedules_df['Trip ID'] != 'BREAK'])
                print(f"Total entries: {len(updated_schedules_df)} ({trips_count} trips + {breaks_count} breaks)")
        
        # Generate Gantt chart
        gantt_file = 'vehicle_gantt_kbs_kia.html'
        create_gantt_chart(vehicle_schedules, gantt_file)
        
    except Exception as e:
        print(f"\nError running VSP: {e}")
        import traceback
        traceback.print_exc()
    
    return timetable_df


if __name__ == "__main__":
    timetable = main()
