# Vehicle Scheduling Problem (VSP) Pipeline Integration

## Overview

A new Vehicle Scheduling Problem (VSP) pipeline has been created and integrated with existing pipelines. The VSP pipeline optimizes vehicle assignments to trips using network flow formulation.

## Integration Architecture

### Data Flow

```
Preprocessing Pipeline → VSP Pipeline
     ↓                        ↓
GTFS Data          →    Trip Data
Active Form IV     →    Schedule Info
     ↓                        ↓
Analytics Pipeline →    Distance Matrix
     ↓                        ↓
Distance Calculations →  Deadhead/Pull-out/Pull-in distances
```

### Key Components

1. **VehicleSchedulingPipeline** (`vehicle_scheduling_pipeline.py`)
   - Main pipeline class for VSP optimization
   - Integrates with preprocessing and analytics pipelines
   - Handles multi-depot VSP solving

2. **VSPSolver** (`vehicle_scheduling_pipeline.py`)
   - Core VSP solver using pyscipopt
   - Network arc generation
   - Vehicle schedule construction

3. **Main Pipeline Integration** (`main_data_pipeline.py`)
   - Added `run_vehicle_scheduling()` method
   - Extracts trip data from preprocessing pipeline
   - Uses distance calculations from analytics pipeline

## Data Extraction from Existing Pipelines

### From Preprocessing Pipeline:
- **Trip Data**: Schedule Number, Trip Sequence, Start Time, End Time
- **Stop Information**: Start Bus Stop ID, End Bus Stop ID
- **Coordinates**: start_lat, start_lon, end_lat, end_lon (from GTFS)
- **Depot Information**: Depot Identifier (if available)

### From Analytics Pipeline:
- **Distance Calculations**: Uses `DistanceAnalyzer.haversine()` method
- **Distance Matrix**: Built automatically from stop coordinates
- **Trip Distances**: Already computed in preprocessing pipeline

## Key Features

### 1. Network Arc Generation
- **Trip Arcs**: Must be covered (constraint: x == 1)
- **Pull-out Arcs**: From depot to first trip stop
- **Pull-in Arcs**: From last trip stop to depot
- **Deadhead Arcs**: Between consecutive trips (time-feasible)
- **Circulation Arcs**: Depot circulation (determines fleet size)

### 2. Optimization Model
- **Objective**: Maximize trips served minus operating costs
- **Constraints**: 
  - Flow conservation at each node
  - Fleet size constraint (circulation arcs)
  - Trip arcs must be covered

### 3. Multi-Depot Support
- Sequential solving for multiple depots
- Tracks assigned vs unassigned trips
- Per-depot vehicle schedules

### 4. Vehicle Tracking and Filtering
- Vehicles with no trips are automatically excluded from:
  - Vehicle counts in statistics
  - Gantt chart visualizations
  - Vehicle schedule outputs
- Accurate unused vehicle reporting: `unused_vehicles = fleet_size - vehicles_used`
- Only vehicles that actually serve trips are counted as "used"
- Filtering happens at multiple levels:
  - In `build_vehicle_paths()`: Only vehicles with trips are added to dictionary
  - In `solve_for_depot()`: Additional safety filter removes empty vehicles
  - In `plot_vehicle_gantt()`: Vehicles with no trips excluded from visualization
  - In `plot_all_vehicles()`: Additional safety filter for multi-depot visualizations

### 5. Visualization
- Gantt charts showing vehicle schedules
- Color-coded by schedule number
- Interactive Plotly visualizations
- Only vehicles with trips are shown (vehicles with zero trips automatically excluded)

## Usage Example

```python
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    DEFAULT_DEPOT_COORDINATES,
    DEFAULT_FLEET_SIZES,
    VSP_CONFIG
)

# Initialize pipeline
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

# Run VSP optimization
vsp_results = pipeline.run_vehicle_scheduling(
    depot_coordinates=DEFAULT_DEPOT_COORDINATES,
    fleet_sizes=DEFAULT_FLEET_SIZES,
    operating_cost_multiplier=VSP_CONFIG['operating_cost_multiplier'],
    fixed_cost_multiplier=VSP_CONFIG['fixed_cost_multiplier'],
    avg_speed=VSP_CONFIG['avg_speed'],
    max_dist_zero_time=VSP_CONFIG['max_dist_zero_time']
)

# Get vehicle schedules
vehicle_schedules = pipeline.get_vehicle_schedules()
print(vehicle_schedules)
```

## Configuration

VSP configuration is available in `data_pipeline_config.py`:

```python
VSP_CONFIG = {
    'operating_cost_multiplier': 80.0,  # Cost per km
    'fixed_cost_multiplier': 16000.0,   # Fixed cost per vehicle
    'avg_speed': 25.0,                   # km/h for deadhead
    'max_dist_zero_time': 1.5,          # km for zero-time deadhead
    'solver_output': False,
    'generate_plots': True
}

DEFAULT_DEPOT_COORDINATES = {
    'Depot-08': (12.9716, 77.5946),
    'Depot-17': (12.9352, 77.6245),
    'Depot-26': (12.9716, 77.5946)
}

DEFAULT_FLEET_SIZES = {
    'Depot-08': 5,
    'Depot-17': 2,
    'Depot-26': 4
}
```

## Outputs

### VSP Results Dictionary:
```python
{
    'results': {
        'Depot-08': {
            'x_vals': {...},           # Solution values
            'trips_served': [...],     # List of trip IDs served
            'vehicle_paths': {...},    # Vehicle schedules
            'arcs': [...]              # Generated arcs
        },
        ...
    },
    'vehicle_schedules': DataFrame,    # Vehicle schedule DataFrame
    'summary': {
        'total_trips': int,
        'total_trips_served': int,
        'total_unassigned_trips': int,
        'coverage_rate': float,
        'total_vehicles_used': int,  # Only vehicles with trips (vehicles with zero trips excluded)
        'total_unused_vehicles': int,  # fleet_size - vehicles_used
        'depot_summary': {...}
    }
}
```

### Vehicle Schedules DataFrame:
Columns:
- Depot
- Vehicle_ID
- Sequence
- Schedule Number
- Trip Sequence
- TripID
- Start Bus Stop ID
- End Bus Stop ID
- Start Time
- End Time

## Dependencies

- **pyscipopt**: Required for VSP optimization
  ```bash
  pip install pyscipopt
  ```

- **plotly**: Required for visualizations (optional)
  ```bash
  pip install plotly
  ```

## Integration Points

### No Changes to Existing Pipelines
 **Preprocessing Pipeline**: No changes required
 **Analytics Pipeline**: Only added `build_distance_matrix()` method (non-breaking)
 **Integration Pipeline**: No changes required

### New Methods Added

1. **Analytics Pipeline** (`data_analytics_pipeline.py`):
   - `DistanceAnalyzer.build_distance_matrix()`: Builds distance matrix from stops

2. **Main Pipeline** (`main_data_pipeline.py`):
   - `run_vehicle_scheduling()`: Main VSP optimization method
   - `get_vsp_results()`: Get VSP results
   - `get_vehicle_schedules()`: Get vehicle schedules DataFrame

## Files Created

1. **`pipelines/vehicle_scheduling_pipeline.py`**: Main VSP pipeline module
2. **`pipelines/example_vsp_usage.py`**: Usage examples for VSP
3. **`VSP_INTEGRATION_SUMMARY.md`**: This document

## Files Modified

1. **`pipelines/main_data_pipeline.py`**: Added VSP integration methods
2. **`pipelines/data_analytics_pipeline.py`**: Added `build_distance_matrix()` method
3. **`pipelines/data_pipeline_config.py`**: Added VSP configuration
4. **`requirements.txt`**: Added pyscipopt dependency

## Testing

To test VSP pipeline:

```python
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS, DEFAULT_DEPOT_COORDINATES, DEFAULT_FLEET_SIZES

pipeline = ScheduleTripDataPipeline(...)
processed_data = pipeline.preprocess_schedule_data(...)
vsp_results = pipeline.run_vehicle_scheduling(
    depot_coordinates=DEFAULT_DEPOT_COORDINATES,
    fleet_sizes=DEFAULT_FLEET_SIZES
)
```

## Notes

- VSP requires coordinates (`start_lat`, `start_lon`, `end_lat`, `end_lon`) which are provided by GTFS data
- Distance matrix is built automatically from stop coordinates
- Fleet sizes and depot coordinates should be configured based on actual operations
- Solver output can be enabled for debugging by setting `solver_output=True`

