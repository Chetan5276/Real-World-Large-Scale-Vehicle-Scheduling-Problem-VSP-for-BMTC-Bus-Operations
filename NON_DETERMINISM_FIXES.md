# Non-Determinism Fixes Summary

This document summarizes all fixes applied to ensure deterministic results when running VSP optimization.

## Issues Fixed

### 1. SCIP Solver Settings (`vehicle_scheduling_pipeline.py`)
**Lines:** 665-673
- Added deterministic mode: `misc/deterministic = True`
- Disabled variable/constraint permutation
- Set random seed shift to 0

### 2. Arc Processing Order (`vehicle_scheduling_pipeline.py`)
**Line:** 675
- Sort arcs once at the beginning by `(start_node, end_node, trip_id)`
- Use `sorted_arcs` consistently throughout `solve_vsp()` method

### 3. Node Processing Order (`vehicle_scheduling_pipeline.py`)
**Line:** 677
- Sort nodes before iterating to ensure deterministic constraint creation

### 4. Depot Processing Order (`vehicle_scheduling_pipeline.py`, `vsp-depot.py`)
**Lines:** 1259, 1269 (vehicle_scheduling_pipeline.py), 154, 161, 318 (vsp-depot.py)
- Sort depot names before processing in multi-depot scenarios
- Sort groupby results to ensure deterministic fleet size calculation

### 5. Vehicle Path Building (`vehicle_scheduling_pipeline.py`)
**Lines:** 834, 842
- Sort arcs before building paths
- Sort lists in `next_map` to ensure deterministic path traversal

### 6. Solution Extraction (`vehicle_scheduling_pipeline.py`)
**Line:** 812
- Sort `trips_served` list before returning

### 7. File Identifier Generation (`vsp-depot.py`)
**Lines:** 217, 236
- Sort depot numbers and schedule types to ensure deterministic file names

### 8. CSV Output Order (`vsp-depot.py`)
**Lines:** 381, 399, 416
- Sort depot results before writing to CSV
- Sort vehicle IDs and trip lists within each depot

### 9. Print Output Order (`vsp-depot.py`)
**Lines:** 467, 600, 606
- Sort depot summaries before printing

### 10. Summary Generation (`main_data_pipeline.py`)
**Lines:** 589, 597, 636
- Sort depot results before generating summary statistics

### 11. Vehicle Schedule DataFrame (`vehicle_scheduling_pipeline.py`)
**Lines:** 1368, 1373
- Sort depot results and vehicle IDs to ensure deterministic DataFrame row order

### 12. Gantt Chart Generation (`vehicle_scheduling_pipeline.py`)
**Lines:** 1056, 1409
- Sort vehicle paths before generating Gantt charts

## Testing

After these fixes, running the same command multiple times should produce:
- Identical optimization results (same trips served, same vehicle assignments)
- Identical CSV file contents (same row order and content)
- Identical console output (same print order)
- Identical file identifiers (same file names)

## Commands to Test

```bash
# Test Version 2
python vsp-depot.py --depots 52 --schedule-types "General Shift" --minimize both --version ver2

# Test Version 1
python vsp-depot.py --depots 52 --schedule-types "General Shift" --minimize both --version ver1

# Test Route Version 3
python vsp-route.py --route-id K-2 --schedule-types "General Shift" --version ver3
```

Each command should produce identical results when run multiple times.

