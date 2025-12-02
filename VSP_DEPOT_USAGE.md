# VSP Depot Optimization Script

## Overview

`vsp-depot.py` is a command-line script for running Vehicle Scheduling Problem (VSP) optimization for specific depot(s) and schedule type(s). It uses the existing pipeline infrastructure and supports multiple optimization objectives.

## Features

- **Depot and Schedule Type Filtering**: Run optimization for specific depot numbers and schedule types
- **Multiple Objectives**: Minimize deadheading, interlining, or both
- **Automatic Fleet Size Calculation**: Fleet size calculated as number of unique schedules + 20% safety margin per depot
- **Integrated with Existing Pipelines**: Uses preprocessing, analytics, and VSP pipelines
- **Automatic Output Management**: All outputs saved to `vsp-output` folder automatically
- **Comprehensive Results**: Vehicle schedules, summaries, depot results, and unused vehicle tracking
- **All Trips Guaranteed**: VSP solver ensures all trips are served

## Usage

### Basic Usage

```bash
# Minimize deadheading for specific depot and schedule types
python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize deadheading

# Minimize interlining for multiple schedule types in a depot
python vsp-depot.py --depots 08 --schedule-types "General Shift" "Day Out" "Night Out" --minimize interlining

# Minimize both for multiple depots
python vsp-depot.py --depots 08 17 26 --schedule-types "Day Out" --minimize both
```

### Advanced Usage

```bash
# Custom depot coordinates
python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize both \
    --depot-coords 08:12.9716:77.5946

# Filter by route prefix
python vsp-depot.py --depots 08 --schedule-types "General Shift" --minimize both \
    --route-prefix K-2

# Show solver output and skip plots
python vsp-depot.py --depots 08 --schedule-types "Day Out" --minimize both \
    --solver-output --no-plots
```

## Command Line Arguments

### Required Arguments

- `--depots`: Depot numbers (e.g., `08 17 26`) or `all` for all depots
  - Example: `--depots 08` or `--depots 08 17 26`
  - Depot numbers are automatically converted to depot names (e.g., `08` → `Depot-08`)

- `--schedule-types`: Schedule types (e.g., `"General Shift" "Day Out" "Night Out"`)
  - Valid types: `"General Shift"`, `"Day Out"`, `"Night Out"`, `"Late General Shift"`, `"Night Service"`
  - Multiple types can be specified

### Optional Arguments

- `--minimize`: Optimization objective
  - `deadheading`: Minimize deadhead distances (distance between trips)
  - `interlining`: Minimize interlining distances
  - `both`: Balance both objectives (default)

- `--route-prefix`: Route prefix to filter (e.g., `K-2`)

- `--solver-output`: Show solver output during optimization

- `--no-plots`: Skip generating visualization plots

- `--depot-coords`: Custom depot coordinates as `depot_number:lat:lon`
  - Example: `08:12.9716:77.5946`
  - Overrides default coordinates from config

## Fleet Size Calculation

Fleet size is automatically calculated as:
```
Fleet Size = Number of Unique Schedules + (Number of Unique Schedules × 20%)
```

This provides a 20% safety margin for each depot. The calculation is done per depot based on the number of unique schedules in the filtered data.

**Example**: If depot has 10 unique schedules:
- Fleet size = 10 + (10 × 0.20) = 12 vehicles

## Output Files

All outputs are automatically saved to the `vsp-output/` folder (created if it doesn't exist):

1. **`vehicle_schedules.csv`**: Vehicle schedule assignments
   - Columns: Depot, Vehicle_ID, Sequence, Schedule Number, Trip Sequence, TripID, Start/End Bus Stop ID, Start/End Time

2. **`vsp_summary.csv`**: Overall summary statistics
   - Total trips, trips served, coverage rate, vehicles used, unused vehicles, depot-level summary

3. **`depot_results.csv`**: Per-depot detailed results
   - Depot, trips served, vehicles used, unused vehicles, fleet size, trips served list

4. **`vehicle_paths_details.csv`**: Detailed vehicle paths
   - Depot, vehicle_id, number of trips, trip IDs

5. **`unused_vehicles.csv`**: List of unused vehicles (if any)
   - Depot, vehicle_id, status
   - Only created if there are unused vehicles

6. **`vehicle_gantt.html`**: Interactive Gantt chart visualization (if plots enabled)
   - Only vehicles with trips are shown (vehicles with zero trips are automatically excluded)
   - Color-coded by schedule number
   - Vehicles with no trips assigned will not appear in the chart

## Optimization Objectives

### Deadheading Minimization
- Increases weight on deadhead arc costs
- Reduces distance traveled between consecutive trips
- Good for reducing fuel costs and travel time

### Interlining Minimization
- Similar to deadheading but emphasizes interlining specifically
- Reduces distance when vehicles switch between routes
- Good for maintaining route consistency

### Both
- Balances deadheading and interlining objectives
- Provides compromise solution
- Default option

## Key Features

### All Trips Must Be Served
- The VSP solver includes a constraint that ensures ALL trips are served
- No trips will be left unassigned
- Coverage rate will always be 100%

### Unused Vehicles Tracking
- Vehicles that don't serve any trips are tracked separately
- Reported in summary statistics and saved to `unused_vehicles.csv`
- Only vehicles that actually serve trips are counted as "used"
- **Vehicle filtering**: Vehicles with empty trip lists are automatically excluded from:
  - Vehicle counts in statistics
  - Gantt chart visualizations
  - Vehicle schedule outputs
- This ensures accurate reporting: `vehicles_used` = only vehicles serving trips, `unused_vehicles` = fleet_size - vehicles_used

### Automatic Output Management
- All outputs saved to `vsp-output/` folder automatically
- Folder is created if it doesn't exist
- Consistent output location for all runs

## Examples

### Example 1: Single Depot, Multiple Schedule Types
```bash
python vsp-depot.py \
    --depots 08 \
    --schedule-types "Day Out" "Night Out" "Late General Shift" \
    --minimize deadheading
```

### Example 2: Multiple Depots, Single Schedule Type
```bash
python vsp-depot.py \
    --depots 08 17 26 \
    --schedule-types "General Shift" \
    --minimize both
```

### Example 3: Custom Configuration
```bash
python vsp-depot.py \
    --depots 08 \
    --schedule-types "Day Out" "Night Out" \
    --minimize interlining \
    --route-prefix K-2 \
    --depot-coords 08:12.9716:77.5946 \
    --solver-output
```

## Integration with Existing Pipelines

The script uses:
- **Preprocessing Pipeline**: Loads and filters GTFS data
- **Analytics Pipeline**: Computes distances for VSP
- **VSP Pipeline**: Runs optimization and generates vehicle schedules

All pipeline configurations are inherited from `data_pipeline_config.py`.

## Results Interpretation

### Summary Statistics
- **Total Trips**: All trips in the filtered data
- **Trips Served**: Always equals Total Trips (100% coverage guaranteed)
- **Total Vehicles Used**: Number of vehicles that actually serve trips (vehicles with zero trips are excluded)
- **Total Unused Vehicles**: Number of vehicles that don't serve any trips (fleet_size - vehicles_used)
- **Fleet Utilization**: Percentage of fleet size actually used
- **Note**: Vehicle counting is accurate - vehicles with no trips are automatically filtered out before counting

### Depot-Level Summary
For each depot:
- **Trips Served**: Number of trips served by this depot
- **Vehicles Used**: Number of vehicles serving trips / Fleet size
- **Unused Vehicles**: Number of vehicles not serving trips
- **Fleet Utilization**: Percentage of fleet size used

### Output Files Location
All files are saved in `vsp-output/` folder:
- Check `vsp_summary.csv` for overall statistics
- Check `depot_results.csv` for per-depot breakdown
- Check `unused_vehicles.csv` for list of unused vehicles (if any)
- Check `vehicle_gantt.html` for visual schedule representation

## Troubleshooting

### No Data Found
If you get "No data found" error:
- Check that depot numbers are correct (e.g., `08`, `17`, `26`)
- Verify schedule types match exactly: `"General Shift"`, `"Day Out"`, `"Night Out"`, `"Late General Shift"`, `"Night Service"`
- Check that GTFS files are properly loaded

### Missing Coordinates
If coordinates are missing:
- Ensure GTFS files are properly loaded
- Use `--depot-coords` to provide custom coordinates
- Check that `start_lat`, `start_lon`, `end_lat`, `end_lon` columns exist

### Solver Errors
If solver fails:
- Check that pyscipopt is installed: `pip install pyscipopt`
- Fleet size is automatically calculated (may be large with 20% safety margin)
- Enable `--solver-output` to see detailed error messages

### Unused Vehicles
If you see unused vehicles:
- This is normal when fleet size includes safety margin
- Unused vehicles are tracked and reported separately
- Only vehicles that serve trips are counted as "used"
- Vehicles with zero trips are automatically excluded from:
  - Vehicle counts in statistics
  - Gantt chart visualizations
  - Vehicle schedule outputs
- The system ensures accurate counting: if a vehicle has no trips, it will be listed as unused and won't appear in the Gantt chart

## See Also

- `pipelines/vehicle_scheduling_pipeline.py`: Core VSP implementation
- `pipelines/main_data_pipeline.py`: Main pipeline integration
- `pipelines/data_pipeline_config.py`: Configuration defaults

