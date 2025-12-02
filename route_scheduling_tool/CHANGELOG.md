# Changelog - Route Scheduling Tool

All notable changes to the Route Scheduling Tool will be documented in this file.

## [2.0.0] - 2025-01-25

### 🎉 Major Release - Modular Architecture & VSP Integration

### Added

#### Architecture
- **Modular Code Structure**: Split monolithic `app.py` into organized modules
  - `config/`: Configuration and constants management
  - `utils/`: Reusable utility functions
  - `handlers/`: Business logic handlers
- **SessionStateManager**: Centralized session state management class
- **Constants Extraction**: All magic numbers moved to `Constants` and `UIConfig` classes

#### Features
- **Multi-Depot VSP Optimization**: Full integration with VSPRouteOptimizer
  - Custom timetable generation with variable frequency
  - Multi-depot vehicle assignment optimization
  - Greedy extra vehicle allocation algorithm
- **Mandatory Trips Management**: 
  - Add/remove mandatory trips with validation
  - Departure time range validation
  - Depot selection from route-specific depots
- **Interval Adjustments**: 
  - Adjust departure frequencies by time period
  - User-friendly period names (Early Morning, Morning Peak, etc.)
  - Range: -50% to +100% with 5% steps
- **Pre-Optimization Visualization**: 
  - Gantt chart showing all trips before optimization
  - Color-coded by trip type and direction
  - Summary statistics
- **Enhanced Results Display**:
  - Idleness ratio calculation and display
  - Extra vehicles allocation details
  - Unassigned extra vehicles tracking
  - Depot-level fleet size changes

#### UI/UX Improvements
- **Sidebar Enhancements**:
  - Increased width by 25% (26.25rem)
  - Fully collapsible sidebar with proper main content expansion
  - Improved layout and spacing
- **Input Validation**:
  - Route query sanitization
  - Mandatory trip validation (time range, duration, depot)
  - User-friendly error messages
- **Table Improvements**:
  - Left-aligned all table entries
  - Removed "Utilization" and "Unused Vehicles" columns
  - Improved column naming ("Percentage of Target Routes")
- **Terminology Updates**:
  - "VSP" → "Multi-Depot VSP" throughout UI
  - "Total Trips" → "TOTAL DESIRED TRIPS"
  - "Total Vehicles" → "TOTAL VEHICLES USED"

#### Performance
- **Enhanced Caching**:
  - Route master: 1 hour cache
  - Actual trips: 1 hour cache
  - Route analysis: 30 minutes cache
  - Depot lists: 30 minutes cache
- **Optimized Data Loading**: Removed redundant operations

#### Code Quality
- **Type Hints**: Comprehensive type annotations throughout
- **Error Handling**: User-friendly error messages with actionable steps
- **Code Reduction**: ~750 lines removed through modularization
- **Documentation**: Comprehensive docstrings and comments

### Changed

#### Breaking Changes
- **Module Structure**: Code now organized in modules (backward compatible)
- **Session State Keys**: Now managed through SessionStateManager (backward compatible)

#### Improvements
- **Error Messages**: More descriptive and actionable
- **Distance Matrix Loading**: Improved handling of file loading vs. computation
- **Solver Error Handling**: Better handling of SCIP solver failures

### Fixed

- **Sidebar Collapse**: Sidebar now fully collapses to the left
- **Main Content Expansion**: Main content expands to fill space when sidebar collapsed
- **Progress Bar Bug**: Fixed progress indicators in cached functions
- **Schedule Timing Display**: Fixed synchronization issues with schedule type filter
- **Session State Synchronization**: Fixed widget state synchronization issues
- **Distance Matrix Loading**: Fixed bug where file path was passed instead of DataFrame
- **Solver Status Checking**: Added proper status checking before extracting values

### Removed

- **Backup Files**: Removed `Backup/app_backup.py` and `Backup/app_backup_vsp.py`
- **Duplicate Code**: Removed ~250 lines of duplicate code
- **Magic Numbers**: Replaced with named constants

## [1.0.0] - Previous Version

### Features
- Basic route selection and analysis
- Schedule classification
- Data export functionality
- Simple UI with Streamlit

---

## Migration Guide

### For Users

No migration needed! The application is backward compatible. All existing workflows continue to work.

### For Developers

If you're extending the codebase:

1. **Use SessionStateManager** for session state access:
   ```python
   from config.session_state import SessionStateManager
   SessionStateManager.get_schedule_types(route)
   ```

2. **Use Constants** instead of magic numbers:
   ```python
   from config.ui_config import Constants
   Constants.DEFAULT_BASE_INTER_DEPARTURE_TIME
   ```

3. **Use Handlers** for business logic:
   ```python
   from handlers.route_handler import RouteHandler
   handler = RouteHandler(preprocessor, schedule_trip_master)
   ```

4. **Use Utils** for common operations:
   ```python
   from utils.data_loader import load_route_master
   from utils.validators import validate_route_query
   ```

---

**Last Updated**: 2025-01-25

