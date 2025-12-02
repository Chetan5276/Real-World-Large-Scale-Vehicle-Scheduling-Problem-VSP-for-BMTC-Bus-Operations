# Bug Report for ts-vsp Codebase

This document summarizes all bugs and potential bugs identified during code review.

## Critical Bugs

### 1. Missing Initialization of Route-Related Attributes
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Lines:** 171-172  
**Issue:** `_route_number` and `route_distance_matrix` attributes are not initialized in `VSPSolver.__init__`. This will cause `AttributeError` when accessing these attributes for route VSP type.

### 2. Missing Error Handling in Route Number Extraction
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Line:** 227  
**Issue:** `_extract_route_number()` will raise `KeyError` if 'Route Number' column doesn't exist, and `IndexError` if trip_data is empty. No error handling is present.

### 3. Incorrect Distance Matrix Lookup for Route VSP Type
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Lines:** 518-533  
**Issue:** `_get_distance()` only checks `self.distance_matrix` but doesn't check `self.route_distance_matrix` when `vsp_type == 'route'`. This causes all distance lookups to return 0.0 for route VSP type.

### 4. Missing Route Distance Matrix Check in Trip Data Preparation
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Line:** 442  
**Issue:** `_prepare_trip_data()` only checks `self.distance_matrix` but doesn't check `self.route_distance_matrix` for route VSP type. Trip distances will be incorrectly set to 0.0.

### 5. Missing vsp_type Parameter in Multi-Depot Solver Creation
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Line:** 1262  
**Issue:** When creating `VSPSolver` for each depot in `solve_multi_depot()`, the `vsp_type` parameter is not passed. This will cause `TypeError: __init__() missing 1 required positional argument: 'vsp_type'`.

### 6. Critical Code Commented Out - Depot Node Handling
**File:** `pipelines/vehicle_scheduling_pipeline.py`  
**Lines:** 344-356, 361-374, 382-410  
**Issue:** Three critical code blocks are commented out:
- Depot nodes are not added to `stop_to_node` mapping
- Depot nodes are not added to distance cache
- Depot nodes are not added to distance matrix DataFrame

This means depot-to-stop and stop-to-depot distances will not be computed correctly, leading to incorrect pull-out and pull-in arc costs.

## Type Mismatch Bugs

### 7. Return Type Annotation Mismatch
**File:** `pipelines/road_network_distance_pipeline.py`  
**Lines:** 140, 163  
**Issue:** `check_route_distance_files_exist()` and `check_distance_files_exist()` have return type annotation `Tuple[bool, bool]` but actually return only a single `bool`. This is a type mismatch.

## Path/Directory Bugs

### 8. Incorrect Directory Usage for Route Distance Files
**File:** `pipelines/road_network_distance_pipeline.py`  
**Lines:** 227-243, 487-508  
**Issue:** When `route_number` is provided, `get_distance_file_paths()` uses `self.distance_matrix_dir` (which points to 'depot' directory) instead of `self.route_distance_matrix_dir` (which points to 'route' directory). This causes route distance matrices to be saved/loaded from the wrong directory.

## Code Quality Issues

### 9. Debug Print Statements in Production Code
**File:** `pipelines/road_network_distance_pipeline.py`  
**Lines:** 523, 601, 604  
**Issue:** Multiple `print()` statements are left in production code. These should be replaced with `logger.debug()` calls.

### 10. Unused Import
**File:** `vsp-route.py`  
**Line:** 23  
**Issue:** `from os import pread` is imported but never used. This is likely a typo or leftover import.

## Summary

**Total Bugs Found:** 10  
**Critical Bugs:** 6  
**Type Mismatch Bugs:** 1  
**Path/Directory Bugs:** 1  
**Code Quality Issues:** 2

## Recommendations

1. **Immediate Fixes Required:**
   - Initialize `_route_number` and `route_distance_matrix` attributes
   - Add error handling to `_extract_route_number()`
   - Fix `_get_distance()` to check route_distance_matrix for route VSP type
   - Fix `_prepare_trip_data()` to handle route_distance_matrix
   - Add `vsp_type` parameter when creating VSPSolver in `solve_multi_depot()`
   - Uncomment and fix depot node handling code blocks

2. **Type Safety:**
   - Fix return type annotations for `check_route_distance_files_exist()` and `check_distance_files_exist()`

3. **Path Handling:**
   - Fix `get_distance_file_paths()` to use correct directory based on depot_number vs route_number

4. **Code Cleanup:**
   - Replace `print()` statements with `logger.debug()`
   - Remove unused imports

