# VSP Depot Optimization Script - Quick Reference

## Installation

Ensure dependencies are installed:
```bash
pip install pyscipopt pandas numpy plotly
```

## Quick Start

```bash
# Basic usage - minimize deadheading for specific depot and schedule types
python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize deadheading

# Minimize interlining for multiple schedule types in a depot
python vsp-depot.py --depots 08 --schedule-types "General Shift" "Day Out" "Night Out" --minimize interlining

# Minimize both for multiple depots
python vsp-depot.py --depots 08 17 26 --schedule-types "Day Out" --minimize both
```

## Command Syntax

```bash
python vsp-depot.py [OPTIONS]
```

### Required Options
- `--depots DEPOT [DEPOT ...]`: Depot numbers (e.g., `08 17 26`) or `all`
- `--schedule-types TYPE [TYPE ...]`: Schedule types (e.g., `"General Shift" "Day Out" "Night Out"`)
  - Valid types: `"General Shift"`, `"Day Out"`, `"Night Out"`, `"Late General Shift"`, `"Night Service"`

### Optional Options
- `--minimize {deadheading,interlining,both}`: Optimization objective (default: `both`)
- `--route-prefix PREFIX`: Filter by route prefix (e.g., `K-2`)
- `--depot-coords DEPOT:LAT:LON`: Custom depot coordinates (e.g., `08:12.9716:77.5946`)
- `--solver-output`: Show solver output during optimization
- `--no-plots`: Skip generating visualization plots

## Key Features

- **Fleet Size**: Automatically calculated as (number of unique schedules + 20% safety margin) per depot
- **All Trips Served**: 100% trip coverage guaranteed
- **Output Location**: All files saved to `vsp-output/` folder automatically
- **Unused Vehicles**: Tracked and reported separately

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

## Output Files

All files are saved to `vsp-output/` folder automatically:
- `vehicle_schedules.csv`: Vehicle schedule assignments
- `vsp_summary.csv`: Summary statistics (includes unused vehicles)
- `depot_results.csv`: Per-depot detailed results
- `vehicle_paths_details.csv`: Detailed vehicle paths
- `unused_vehicles.csv`: List of unused vehicles (if any)
- `vehicle_gantt.html`: Interactive Gantt chart (if plots enabled)

## Help

```bash
python vsp-depot.py --help
```

