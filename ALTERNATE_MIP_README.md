# Alternate MIP Formulation for Night Out Vehicle Scheduling

This module implements an alternate Mixed Integer Programming (MIP) formulation for the Night Out Vehicle Scheduling Problem (VSP). This formulation differs from the standard arc-based approach by using direct vehicle-trip assignment variables.

## Key Features

- **Time-indexed formulation**: Uses vehicle-trip assignment variables instead of arc-based variables
- **Set partitioning constraints**: Ensures each trip is served exactly once
- **Sequencing constraints**: Handles trip sequencing and compatibility
- **Cost minimization**: Minimizes total operating, deadhead, and fixed vehicle costs
- **Gantt chart visualization**: Generates interactive HTML Gantt charts

## Formulation Details

### Decision Variables

- `x[v,t]`: Binary variable = 1 if vehicle v serves trip t
- `y[v]`: Binary variable = 1 if vehicle v is used
- `z[v,i,j]`: Binary variable = 1 if vehicle v serves trip i then trip j (sequencing)
- `pullout[v,t]`: Binary variable = 1 if trip t is the first trip for vehicle v
- `pullin[v,t]`: Binary variable = 1 if trip t is the last trip for vehicle v

### Constraints

1. **Trip Coverage**: Each trip must be served exactly once (set partitioning)
2. **Vehicle Usage**: Vehicle v is used if it serves any trip
3. **Sequencing**: If vehicle v serves trips i and j in sequence, z[v,i,j] = 1
4. **Flow Balance**: Ensures proper trip sequencing for each vehicle
5. **Pull-out/Pull-in**: Identifies first and last trips for each vehicle

### Objective Function

Minimize total cost:
- Operating costs: Trip distances × operating cost per km
- Deadhead costs: Distances between trips × deadhead cost per km
- Pull-out costs: Depot to first trip distances
- Pull-in costs: Last trip to depot distances
- Fixed costs: Fixed cost per vehicle used

## Usage

### Command Line

```bash
# Basic usage - automatically generates schedule trip master from GTFS data
python run_alternate_mip_night_out.py Depot-08

# Use CSV file instead of GTFS data
python run_alternate_mip_night_out.py Depot-08 --no-gtfs --trip-data path/to/data.csv

# With distance matrix
python run_alternate_mip_night_out.py Depot-08 --distance-matrix path/to/distances.csv

# With custom parameters
python run_alternate_mip_night_out.py Depot-08 \
    --max-rotation-hours 10.0 \
    --max-vehicles 20 \
    --time-limit 3600 \
    --output-dir results
```

### Python API

```python
from vsp_night_out_alternate_mip import run_alternate_mip_night_out

results = run_alternate_mip_night_out(
    depot_number="Depot-08",
    trip_data_path="path/to/trip_data.csv",
    distance_matrix_path="path/to/distance_matrix.csv",
    output_dir="output",
    max_rotation_hours=12.0,
    max_vehicles=None,
    operating_cost_per_km=80.0,
    deadhead_cost_per_km=80.0,
    fixed_cost_per_vehicle=16000.0,
    avg_speed_kmh=60.0,
    time_limit=3600.0
)

print(f"Status: {results['solution']['status']}")
print(f"Vehicles used: {results['solution']['num_vehicles']}")
print(f"Objective: {results['solution']['objective']}")
```

### Direct Class Usage

```python
from vsp_night_out_alternate_mip import AlternateNightOutMIPSolver
import pandas as pd

# Load trip data
trip_data = pd.read_csv("trip_data.csv")

# Create solver
solver = AlternateNightOutMIPSolver(
    trip_data=trip_data,
    depot_name="Depot-08",
    max_rotation_hours=12.0
)

# Build and solve
solver.build_model()
solution = solver.solve(time_limit=3600)

# Get results
schedules_df = solver.get_vehicle_schedules()
solver.plot_gantt_chart("gantt_chart.html")
```

## Distances

The solver uses a **pre-computed distance matrix** when available: it loads depot distance files (e.g. from `RoadNetworkDistanceEngine` or `data/distance_matrices/depot/`). If none is provided, distances can be supplied via the `--distance-matrix` CSV or the API `distance_matrix_path` / `distance_matrix` parameter. Pull-out and pull-in arcs use the same distance matrix; there are no separate limits on pull-out/pull-in.

## Data Sources

The solver can work with two data sources:

1. **GTFS Data (Default)**: Automatically generates schedule trip master from GTFS files
   - Loads GTFS files (routes.txt, trips.txt, stop_times.txt, stops.txt)
   - Generates schedule trip master with trip information
   - Merges with Active Form IV to get depot and schedule type information
   - Filters for the specified depot and Night Out schedule type

2. **CSV File**: Load trip data directly from a CSV file
   - Use `--no-gtfs` flag to disable GTFS processing
   - Provide `--trip-data` path to CSV file

## Input Data Format

The trip data CSV file should contain the following columns:

- `Schedule Number`: Schedule identifier
- `Trip Sequence`: Trip sequence number within schedule
- `Start Time`: Trip start time (datetime format)
- `End Time`: Trip end time (datetime format)
- `Start Bus Stop ID`: Starting bus stop identifier
- `End Bus Stop ID`: Ending bus stop identifier
- `Schedule Type Identifier`: Should include "Night Out" trips
- `Depot Identifier` or `Depot`: Depot name (e.g., "Depot-08")
- `start_lat`, `start_lon`, `end_lat`, `end_lon`: Optional coordinates for distance calculation

## Output Files

The solver generates the following output files:

1. **Schedules CSV**: `night_out_schedules_{depot}_{timestamp}.csv`
   - Contains vehicle assignments with trip details

2. **Summary CSV**: `night_out_summary_{depot}_{timestamp}.csv`
   - Contains solution summary (status, objective, number of vehicles)

3. **Gantt Chart HTML**: `night_out_gantt_{depot}_{timestamp}.html`
   - Interactive Plotly Gantt chart visualization

## Parameters

- `depot_number`: Depot identifier (e.g., "Depot-08")
- `max_rotation_hours`: Maximum rotation duration in hours (default: 12.0)
- `operating_cost_per_km`: Cost per km for operating trips (default: 80.0)
- `deadhead_cost_per_km`: Cost per km for deadhead movements (default: 80.0)
- `fixed_cost_per_vehicle`: Fixed cost per vehicle used (default: 16000.0)
- `avg_speed_kmh`: Average speed for deadhead time calculations (default: 60.0)
- `max_vehicles`: Maximum number of vehicles to use (default: None = unlimited)
- `time_limit`: Solver time limit in seconds (default: None = unlimited)

## Differences from Standard Formulation

1. **Variable Structure**: Uses vehicle-trip assignments directly instead of arc-based variables
2. **Constraint Structure**: Set partitioning approach with explicit sequencing variables
3. **Time Handling**: Time compatibility is pre-computed in compatibility matrix
4. **Pull-out/Pull-in**: Explicit variables for first/last trips instead of implicit arcs

## Requirements

- Python 3.7+
- pyscipopt (SCIP solver)
- pandas
- numpy
- plotly (for visualization)

## Notes

- The formulation uses a compatibility matrix to pre-filter infeasible trip sequences
- Rotation duration constraints are implicitly handled through the compatibility check
- Distance calculations use provided distance matrix or fallback to Haversine formula
- The solver automatically filters for Night Out trips and the specified depot
