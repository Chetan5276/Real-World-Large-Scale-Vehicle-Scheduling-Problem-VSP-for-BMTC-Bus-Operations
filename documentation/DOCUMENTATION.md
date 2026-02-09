# Transport Stack Vehicle Scheduling Pipeline - Complete Documentation

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Modules](#modules)
4. [API Reference](#api-reference)
5. [Configuration](#configuration)
6. [Usage Examples](#usage-examples)
7. [Road Network Distance Engine](#road-network-distance-engine)
8. [Vehicle Scheduling Problem](#vehicle-scheduling-problem)
9. [Data Formats](#data-formats)
10. [Troubleshooting](#troubleshooting)

## Overview

The Transport Stack Vehicle Scheduling Pipeline (ts-vsp) is a comprehensive system for processing transit schedule data and optimizing vehicle assignments using network flow formulation. The pipeline integrates GTFS data, road network graphs, and actual trip performance data to provide accurate vehicle scheduling solutions.

### Key Capabilities

- **Data Preprocessing**: Load and clean GTFS data, generate Schedule Trip Master
- **Data Integration**: Merge schedule data with actual trip performance
- **Data Analytics**: Utilization, distance, and route analysis
- **VSP Optimization**: Network flow-based vehicle scheduling
- **Road Network Distances**: Accurate distance calculations using road graphs
- **Visualization**: Gantt charts and analytics plots

## Architecture

### Pipeline Components

```
┌─────────────────────────────────────────────────────────────┐
│                    Data Preprocessing                       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │ Active Form  │  │    GTFS      │  │   Schedule   │     │
│  │     IV       │  │    Files     │  │ Trip Master  │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                    Data Integration                          │
│  ┌──────────────┐  ┌──────────────┐                        │
│  │   Schedule   │  │    Actual    │                        │
│  │     Data     │  │    Trips     │                        │
│  └──────────────┘  └──────────────┘                        │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                  Road Network Distance Engine               │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │   GraphML    │  │   KD-Tree    │  │   Dijkstra   │     │
│  │    Graph     │  │   Mapping    │  │   Cache      │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│              Vehicle Scheduling Problem (VSP)                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │    Arc       │  │   Network    │  │   Vehicle    │     │
│  │ Generation   │  │    Flow      │  │  Schedules   │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────────────────────────────────────────────────┘
```

### Data Flow

1. **Preprocessing**: GTFS files → Schedule Trip Master → Filtered trip data
2. **Integration**: Schedule data + Actual trips → Integrated dataset
3. **Distance Calculation**: Road network graph → Distance matrices
4. **VSP Optimization**: Trip data + Distances → Vehicle schedules

## Modules

### 1. Data Preprocessing Pipeline

**File**: `pipelines/data_preprocessing_pipeline.py`

**Purpose**: Load, clean, and filter schedule data from GTFS and Active Form IV.

**Key Class**: `ScheduleDataPreprocessor`

**Methods**:
- `load_active_form4()`: Load Active Form IV Excel file
- `load_gtfs_data()`: Load GTFS files (routes, trips, stop_times, stops)
- `generate_schedule_trip_master()`: Generate Schedule Trip Master from GTFS
- `process_complete()`: Complete preprocessing workflow

**Example**:
```python
from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor

preprocessor = ScheduleDataPreprocessor(
    active_form4_path="data/Active Form IV (3).xlsx",
    gtfs_routes_path="data/GTFS/routes.txt",
    gtfs_trips_path="data/GTFS/trips.txt",
    gtfs_stop_times_path="data/GTFS/stop_times.txt",
    gtfs_stops_path="data/GTFS/stops.txt"
)

processed_data = preprocessor.process_complete(
    depot_list=["Depot-52"],
    schedule_types=["General Shift"],
    route_prefix=None,
    remove_missing_coords=True
)
```

### 2. Data Integration Pipeline

**File**: `pipelines/data_integration_pipeline.py`

**Purpose**: Integrate schedule data with actual trip performance data.

**Key Class**: `ScheduleTripIntegrator`

**Methods**:
- `load_actual_trips()`: Load actual trips CSV file
- `integrate_with_actual_trips()`: Merge schedule and actual trip data
- `classify_schedules()`: Classify schedules by route dedication
- `validate_integration()`: Validate integration quality

**Example**:
```python
from pipelines.data_integration_pipeline import ScheduleTripIntegrator

integrator = ScheduleTripIntegrator(
    schedule_trip_master=processed_data,
    actual_trips_path="data/actual_trips.csv"
)

integrator.load_actual_trips()
integrated_data = integrator.integrate_with_actual_trips(
    merge_on=['Schedule Number', 'Trip Sequence'],
    merge_strategy='left'
)
```

### 3. Road Network Distance Pipeline

**File**: `pipelines/road_network_distance_pipeline.py`

**Purpose**: Compute accurate distances using road network graphs.

**Key Class**: `RoadNetworkDistanceEngine`

**Methods**:
- `map_stops_to_nodes()`: Map bus stops to nearest graph nodes
- `build_distance_cache_in_memory()`: Build Dijkstra cache (in-memory only)
- `compute_trip_distances()`: Compute trip distances
- `compute_interlining_matrix()`: Compute interlining distance matrix
- `load_distance_files()`: Load pre-computed distance files
- `save_distance_files()`: Save distance files as parquet

**Example**:
```python
from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine

engine = RoadNetworkDistanceEngine(load_graph=True)
stop_to_node = engine.map_stops_to_nodes(trip_data)
distance_cache = engine.build_distance_cache_in_memory(stop_to_node)
trip_distances = engine.compute_trip_distances(trip_data, stop_to_node, distance_cache)
```

### 4. Vehicle Scheduling Pipeline

**File**: `pipelines/vehicle_scheduling_pipeline.py`

**Purpose**: Optimize vehicle assignments to trips using network flow formulation.

**Key Classes**:
- `VSPSolver`: Core VSP solver
- `VehicleSchedulingPipeline`: Complete VSP pipeline

**VSP Versions**:
- **Version 1**: Minimize total cost (operating + fixed) with all trips served
- **Version 2**: Maximize trip kilometers minus interlining distance (trips can be dropped)

**Methods**:
- `solve_vsp()`: Solve VSP optimization problem
- `generate_arcs()`: Generate network arcs (trips, deadheads, pull-out/in, circulation)
- `build_vehicle_paths()`: Construct vehicle schedules from solution
- `plot_vehicle_gantt()`: Generate Gantt chart visualization

**Example**:
```python
from pipelines.vehicle_scheduling_pipeline import VehicleSchedulingPipeline

vsp_pipeline = VehicleSchedulingPipeline(
    trip_data=processed_data,
    depot_coordinates={"Depot-52": (13.15723, 77.65873)},
    fleet_sizes={"Depot-52": 8},
    version=2
)

results = vsp_pipeline.solve_for_depot("Depot-52")
```

### 5. Main Data Pipeline

**File**: `pipelines/main_data_pipeline.py`

**Purpose**: Unified interface for end-to-end workflows.

**Key Class**: `ScheduleTripDataPipeline`

**Methods**:
- `preprocess_schedule_data()`: Preprocess schedule data
- `integrate_with_actual_trips()`: Integrate with actual trips
- `run_vehicle_scheduling()`: Run VSP optimization
- `run_complete_pipeline()`: Run complete workflow

**Example**:
```python
from pipelines.main_data_pipeline import ScheduleTripDataPipeline

pipeline = ScheduleTripDataPipeline(
    active_form4_path="data/Active Form IV (3).xlsx",
    gtfs_routes_path="data/GTFS/routes.txt",
    gtfs_trips_path="data/GTFS/trips.txt",
    gtfs_stop_times_path="data/GTFS/stop_times.txt",
    gtfs_stops_path="data/GTFS/stops.txt"
)

# Complete workflow
result = pipeline.run_complete_pipeline(
    depot_list=["Depot-52"],
    schedule_types=["General Shift"],
    integrate_actual_trips=False
)

# VSP optimization
vsp_results = pipeline.run_vehicle_scheduling(
    depot_numbers=["52"],
    fleet_sizes={"Depot-52": 8},
    version=2
)
```

## API Reference

### ScheduleDataPreprocessor

**Class**: `pipelines.data_preprocessing_pipeline.ScheduleDataPreprocessor`

**Constructor**:
```python
ScheduleDataPreprocessor(
    active_form4_path: str,
    gtfs_routes_path: str,
    gtfs_trips_path: str,
    gtfs_stop_times_path: str,
    gtfs_stops_path: str
)
```

**Key Methods**:
- `process_complete(depot_list, schedule_types, route_prefix=None, remove_missing_coords=True) -> pd.DataFrame`

### RoadNetworkDistanceEngine

**Class**: `pipelines.road_network_distance_pipeline.RoadNetworkDistanceEngine`

**Constructor**:
```python
RoadNetworkDistanceEngine(
    graphml_path: Optional[str] = None,
    weight: str = "length",
    cache_dir: Optional[str] = None,
    load_graph: bool = True
)
```

**Key Methods**:
- `map_stops_to_nodes(trips_df: pd.DataFrame) -> Dict[str, str]`
- `build_distance_cache_in_memory(stop_to_node: Dict[str, str]) -> Dict[str, Dict[str, float]]`
- `compute_trip_distances(trips_df: pd.DataFrame, stop_to_node: Dict[str, str], distance_cache: Dict) -> pd.DataFrame`
- `compute_interlining_matrix(trips_df: pd.DataFrame, stop_to_node: Dict[str, str], distance_cache: Dict) -> pd.DataFrame`

### VSPSolver

**Class**: `pipelines.vehicle_scheduling_pipeline.VSPSolver`

**Constructor**:
```python
VSPSolver(
    trip_data: pd.DataFrame,
    depot_coordinates: Dict[str, Tuple[float, float]],
    operating_cost_multiplier: float = 80.0,
    fixed_cost_multiplier: float = 16000.0,
    avg_speed: float = 25.0,
    max_dist_zero_time: float = 1.5
)
```

**Key Methods**:
- `solve_vsp(fleet_size: int, version: int = 1, min_vehicles: float = 0, max_vehicles: float = inf, additional_vehicles_multiplier: float = 1.0) -> Dict`

### VehicleSchedulingPipeline

**Class**: `pipelines.vehicle_scheduling_pipeline.VehicleSchedulingPipeline`

**Constructor**:
```python
VehicleSchedulingPipeline(
    trip_data: pd.DataFrame,
    depot_coordinates: Optional[Dict[str, Tuple[float, float]]] = None,
    fleet_sizes: Optional[Dict[str, int]] = None,
    operating_cost_multiplier: float = 80.0,
    fixed_cost_multiplier: float = 16000.0,
    avg_speed: float = 25.0,
    max_dist_zero_time: float = 1.5,
    version: Optional[int] = None,
    additional_vehicles_multiplier: Optional[float] = None
)
```

**Key Methods**:
- `solve_for_depot(depot_name: str, generate_plots: bool = True) -> Dict`
- `solve_multi_depot(depot_names: List[str], generate_plots: bool = True) -> Dict`

## Configuration

Configuration settings are in `pipelines/data_pipeline_config.py`:

### VSP Configuration

```python
VSP_CONFIG = {
    'operating_cost_multiplier': 80.0,      # Cost per km
    'fixed_cost_multiplier': 16000.0,       # Fixed cost per vehicle
    'avg_speed': 25.0,                      # Average speed (km/h)
    'max_dist_zero_time': 1.5,             # Max distance for zero-time deadhead (km)
    'version': 2,                           # VSP version (1 or 2)
    'additional_vehicles_multiplier': 1.0   # Fleet size multiplier for Version 2
}
```

### Road Network Configuration

```python
ROAD_NETWORK_CONFIG = {
    'graphml_path': 'data/road_networkcustom_with_stops_final.graphml',
    'cache_dir': 'data/distance_cache',
    'weight': 'length',
    'use_road_network': True
}
```

## Usage Examples

### Example 1: Basic VSP Optimization

```python
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS

pipeline = ScheduleTripDataPipeline(**DEFAULT_DATA_PATHS)

# Preprocess
processed_data = pipeline.preprocess_schedule_data(
    depot_list=["Depot-52"],
    schedule_types=["General Shift"]
)

# Run VSP
vsp_results = pipeline.run_vehicle_scheduling(
    depot_numbers=["52"],
    fleet_sizes={"Depot-52": 8},
    version=2
)
```

### Example 2: Pre-compute Distance Files

```python
# Run pre-computation script
python precompute_distance_caches.py
```

### Example 3: Command-Line VSP

```bash
python vsp-depot.py --depots 52 --schedule-types "General Shift" --version ver2
```

### Example 4: Night Out VSP (before/after distance)

```bash
python night-out-vsp.py --depot 08
```
Requires pre-computed depot distance matrix in `data/distance_matrices/depot/`. See [NIGHT_OUT_VSP.md](../NIGHT_OUT_VSP.md).

### Example 5: Alternate MIP Night Out

```bash
python run_alternate_mip_night_out.py Depot-08
```
See [ALTERNATE_MIP_README.md](../ALTERNATE_MIP_README.md).

## Road Network Distance Engine

### Overview

The Road Network Distance Engine replaces Haversine distance calculations with accurate road network-based distances using NetworkX graphs.

### Features

- **KD-Tree Mapping**: Fast nearest-node search for bus stops
- **Dijkstra Caching**: In-memory cache of shortest paths
- **Parquet Storage**: Efficient storage of trip and interlining distances
- **Lazy Loading**: Graph loaded only when needed

### Distance File Format

**Trip Distances**: `data/trip_distances/Depot-XX-Trip-Distances.parquet`
- Columns: `Trip ID`, `Start Stop ID`, `End Stop ID`, `Distance (km)`

**Interlining Distances**: `data/interlining_distances/Depot-XX-Interlining-Distances.parquet`
- Matrix format with start/end stop IDs as index/columns

**Depot/route distance matrices**: `data/distance_matrices/depot/`, `data/distance_matrices/route/`
- Used by Night Out VSP and alternate MIP; can be produced by pre-computation or road network engine.

## Vehicle Scheduling Problem

### Problem Formulation

The VSP is formulated as a network flow problem with:
- **Nodes**: Trips, depot source/sink, circulation
- **Arcs**: Trip arcs, deadhead arcs, pull-out/in arcs, circulation arcs
- **Constraints**: Flow conservation, fleet size, trip coverage (Version 1)
- **Objective**: Minimize cost (Version 1) or maximize trip km - interlining km (Version 2)

### Version Differences

| Feature | Version 1 | Version 2 |
|---------|-----------|-----------|
| Objective | Minimize cost | Maximize trip km - interlining km |
| Trip Coverage | All trips must be served | Trips can be dropped |
| Fleet Size | Fixed | Configurable multiplier |
| Constraints | Circulation constraints | Fleet size constraint |

### Output Files

- `vehicle_schedules_*.csv`: Vehicle schedules
- `vehicle_paths_details_*.csv`: Detailed vehicle paths
- `vsp_summary_*.csv`: Optimization summary
- `depot_results_*.csv`: Depot-level results
- `vehicle_gantt_*.html`: Gantt chart visualization

## Data Formats

### Input Data

**GTFS Files**:
- `routes.txt`: Route information
- `trips.txt`: Trip information
- `stop_times.txt`: Stop times for trips
- `stops.txt`: Stop locations (lat/lon)

**Active Form IV**:
- Excel file with schedule information
- Columns: Depot, Schedule Number, Schedule Type, Route Number, etc.

### Output Data

**Processed Trip Data**:
- Schedule Number, Trip Sequence
- Start/End Time, Start/End Bus Stop ID
- Coordinates (start_lat, start_lon, end_lat, end_lon)
- Depot Identifier

**VSP Results**:
- Vehicle schedules with trip assignments
- Distance metrics (trip km, interlining km)
- Coverage statistics

## Troubleshooting

### Common Issues

1. **Graph Loading Slow**: Use `.gpickle` file instead of `.graphml`
2. **Distance Files Not Found**: Run `precompute_distance_caches.py`
3. **Memory Issues**: Use lazy graph loading (`load_graph=False`)
4. **VSP Solver Fails**: Check fleet size and trip data validity

### Performance Tips

- Pre-compute distance files for all depots
- Use `.gpickle` graph format for faster loading
- Set `load_graph=False` if distances are pre-computed
- Use appropriate fleet sizes (not too large)

## Additional Resources

- **Root docs**: [README.md](../README.md), [VSP.md](../VSP.md), [NIGHT_OUT_VSP.md](../NIGHT_OUT_VSP.md), [ALTERNATE_MIP_README.md](../ALTERNATE_MIP_README.md)
- **Sphinx**: `documentation/docs/_build/html/index.html`
- **Pydoc**: `documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html`
- **Examples**: `pipelines/example_pipeline_usage.py`, `pipelines/example_vsp_usage.py`

