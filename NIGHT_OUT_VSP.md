# Night Out VSP (Before/After Optimization)

`night-out-vsp.py` runs Night Out vehicle scheduling for a depot and compares **total distance before** (naive one vehicle per schedule) vs **after** (optimized assignment).

## Requirements

- Pre-computed depot distance matrix: `data/distance_matrices/depot/Depot-{NN}-Distance-Matrix.parquet`
- Generate with: `python precompute_distance_caches.py` (or equivalent depot distance step)

## Usage

```bash
# All Night Out schedules for the depot
python night-out-vsp.py --depot 08

# Limit to a number of schedules
python night-out-vsp.py --depot 08 --schedules 10

# Custom average speed for deadhead time (km/h)
python night-out-vsp.py --depot 52 --avg-speed 30.0
```

## What it does

1. Loads and preprocesses Night Out data for the given depot (GTFS + Active Form IV).
2. Loads the depot distance matrix from `data/distance_matrices/depot/`.
3. **Before**: Assigns each schedule to its own vehicle (no optimization); computes total distance.
4. **After**: Solves the VSP to assign trips to vehicles and computes total distance.
5. Writes Gantt charts and results under `vsp-output/night-out/`.

Use this script to quantify how much total distance is reduced by optimization compared to the naive one-vehicle-per-schedule assignment.

## See also

- [VSP.md](VSP.md) – Depot VSP (all schedule types)
- [ALTERNATE_MIP_README.md](ALTERNATE_MIP_README.md) – Alternate MIP formulation for Night Out
