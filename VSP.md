# VSP Depot Optimization

Command-line vehicle scheduling for specific depot(s) and schedule type(s) using the main pipeline.

## Quick start

```bash
# Minimize deadheading for a depot and schedule types
python vsp-depot.py --depots 08 --schedule-types "Day Out" "Night Out" --minimize deadheading

# Minimize interlining or both (default)
python vsp-depot.py --depots 08 --schedule-types "General Shift" "Day Out" "Night Out" --minimize interlining
python vsp-depot.py --depots 08 17 26 --schedule-types "Day Out" --minimize both
```

## Overview

`vsp-depot.py` runs the Vehicle Scheduling Problem (VSP) for chosen depot(s) and schedule type(s). It uses the preprocessing, analytics, and VSP pipelines and writes all outputs to `vsp-output/`.

**Features**

- Depot and schedule-type filtering
- Objectives: minimize deadheading, interlining, or both
- Fleet size: unique schedules + 20% safety margin per depot
- All trips are served (100% coverage)
- Outputs: schedules, summaries, depot results, unused vehicles, Gantt chart

## Usage

### Required

- `--depots`: Depot numbers (e.g. `08`, `08 17 26`) or `all`
- `--schedule-types`: One or more of `"General Shift"`, `"Day Out"`, `"Night Out"`, `"Late General Shift"`, `"Night Service"`

### Optional

- `--minimize {deadheading|interlining|both}` (default: `both`)
- `--route-prefix`: Filter by route prefix (e.g. `K-2`)
- `--depot-coords DEPOT:LAT:LON`: Override depot coordinates
- `--solver-output`: Print solver log
- `--no-plots`: Skip Gantt chart

## Outputs

All files are written to `vsp-output/`:

| File | Description |
|------|-------------|
| `vehicle_schedules.csv` | Trip–vehicle assignments |
| `vsp_summary.csv` | Totals, coverage, vehicles used/unused |
| `depot_results.csv` | Per-depot stats |
| `vehicle_paths_details.csv` | Vehicle paths |
| `unused_vehicles.csv` | Unused vehicles (if any) |
| `vehicle_gantt.html` | Gantt chart (unless `--no-plots`) |

## Fleet size

Per depot: **Fleet size = # unique schedules × 1.2** (20% margin). Only vehicles that serve at least one trip are counted as “used”; the rest are reported as unused.

## See also

- [ALTERNATE_MIP_README.md](ALTERNATE_MIP_README.md) – Alternate MIP formulation for Night Out
- [NIGHT_OUT_VSP.md](NIGHT_OUT_VSP.md) – Night Out VSP with before/after distance comparison
- `pipelines/vehicle_scheduling_pipeline.py` – Core VSP
- `pipelines/data_pipeline_config.py` – Configuration
