# User Guide - Route Scheduling Tool

## Table of Contents
1. [Getting Started](#getting-started)
2. [Route Analysis](#route-analysis)
3. [Multi-Depot VSP Optimization](#multi-depot-vsp-optimization)
4. [Understanding Results](#understanding-results)
5. [Tips and Best Practices](#tips-and-best-practices)

---

## Getting Started

### First Time Setup

1. **Activate Environment**:
   ```bash
   conda activate TransportStack
   ```

2. **Run the Application**:
   ```bash
   cd ts-vsp
   streamlit run route_scheduling_tool/app.py
   ```

3. **Access the App**:
   - Browser will open automatically at `http://localhost:8501`
   - Or manually navigate to that URL

### Interface Overview

- **Sidebar (Left)**: Route selection, VSP parameters, mandatory trips
- **Main Dashboard (Right)**: Route analysis results, filters, VSP optimization results

---

## Route Analysis

### Selecting a Route

1. **Search Route**:
   - Type route number in the sidebar search box
   - Examples: "K-2", "221", "HSS"
   - Matching routes appear below

2. **Select Route**:
   - Click on a route from the filtered list
   - Analysis results appear in the main dashboard

### Filtering by Schedule Types

1. **Select Schedule Types**:
   - Use the multiselect filter in the main dashboard
   - Options: General Shift, Day Out, Night Out, Late General Shift, Night Service
   - Select one or more schedule types

2. **View Timing Information**:
   - Selected schedule timing appears in the sidebar
   - Shows start and end times for each selected schedule type

### Understanding Analysis Results

#### Summary Statistics
- **Total Trips**: Number of trips served by the route
- **Dedicated Schedules**: Schedules with ≥threshold% trips on this route
- **Non-Dedicated Schedules**: Schedules serving this route and others
- **Depots**: List of depots serving this route

#### Schedule Classification Summary
- **Schedule Number**: Unique schedule identifier
- **Total Trips**: Total trips in the schedule
- **Route Trips**: Trips on the selected route
- **Percentage of Target Routes**: Percentage of trips on target route
- **Classification**: Dedicated or Non-Dedicated

#### Depot-Wise Breakdown
- View dedicated and non-dedicated schedules per depot
- See trip sequences and details
- Export depot-specific data

---

## Multi-Depot VSP Optimization

### Prerequisites

Before running optimization:
1. Select a route
2. Ensure route IDs are matched (UP and DOWN directions)
3. Select schedule types to optimize

### Configuring VSP Parameters

#### Base Inter-Departure Time
- **Range**: 5-60 minutes
- **Default**: 15 minutes
- **Description**: Base time between consecutive trips
- **Recommendation**: 
  - Peak hours: 5-10 minutes
  - Off-peak: 15-30 minutes

#### Extra Vehicles
- **Range**: 0-20 vehicles
- **Default**: 0
- **Description**: Additional vehicles to allocate beyond base fleet
- **Use Case**: Maximize trips served when base fleet is insufficient

#### Dedicated Schedule Threshold
- **Range**: 0.0-1.0 (0% to 100%)
- **Default**: 0.60 (60%)
- **Description**: Threshold for classifying schedules as dedicated
- **Impact**: Affects fleet size calculation

### Adding Mandatory Trips

Mandatory trips are trips that must be served by the optimization.

#### Steps to Add Mandatory Trip

1. **Fill Trip Details**:
   - **Direction**: Select UP or DOWN
   - **Departure Time**: Enter time in HH:MM:SS format (e.g., 09:15:00)
     - Must be within selected schedule time range
     - Validation message appears if out of range
   - **Duration**: Enter duration in minutes (0-300)
   - **Depot**: Select from dropdown (depots relevant to selected route and schedule types)

2. **Add Trip**:
   - Click "Add Mandatory Trip" button
   - Trip appears in the list below

3. **Remove Trip**:
   - Click "Remove" button below the trip entry

#### Validation Rules

- ✅ Departure time must be within selected schedule time range
- ✅ Duration must be 0-300 minutes
- ✅ Depot must be selected (not "Select")
- ✅ Time format must be HH:MM:SS

### Adjusting Interval Frequencies

Adjust departure frequencies for different time periods to match demand patterns.

#### Available Periods

1. **Early Morning (Midnight - 7:00 AM)**
   - Low demand period
   - Default: 0% (no adjustment)

2. **Morning Peak (7:00 AM - 11:00 AM)**
   - High demand - commuter rush
   - Default: 0%
   - **Recommendation**: +20% to +50% for increased frequency

3. **Midday (11:00 AM - 4:30 PM)**
   - Moderate demand period
   - Default: 0%

4. **Evening Peak (4:30 PM - 9:00 PM)**
   - High demand - evening rush
   - Default: 0%
   - **Recommendation**: +20% to +50% for increased frequency

5. **Late Night (9:00 PM - Midnight)**
   - Low demand period
   - Default: 0%

#### Adjustment Range

- **Minimum**: -50% (reduce frequency by 50%)
- **Maximum**: +100% (double the frequency)
- **Step**: 5%
- **Default**: 0% (no adjustment)

#### Example Scenarios

**Scenario 1: Peak Hour Boost**
- Morning Peak: +30%
- Evening Peak: +30%
- Others: 0%

**Scenario 2: Off-Peak Reduction**
- Early Morning: -30%
- Late Night: -30%
- Others: 0%

### Running Optimization

1. **Configure Parameters**:
   - Set Base Inter-Departure Time
   - Set Extra Vehicles (if needed)
   - Add Mandatory Trips (optional)
   - Adjust Interval Frequencies (optional)

2. **Run Optimization**:
   - Click "Run Multi-Depot VSP Optimization" button in sidebar
   - Wait for optimization to complete (may take 30 seconds - 5 minutes)

3. **View Results**:
   - Pre-optimization timetable Gantt chart
   - Optimization statistics
   - Depot-level results
   - Post-optimization Gantt chart

---

## Understanding Results

### Pre-Optimization Timetable

Shows all trips (regular and mandatory) before optimization:
- **Color Coding**:
  - Blue: Regular UP trips
  - Red: Regular DOWN trips
  - Green: Mandatory UP trips
  - Gold: Mandatory DOWN trips
- **Summary**: Total trips, regular trips, mandatory trips, UP/DOWN breakdown

### Multi-Depot VSP Summary

#### Key Metrics

- **TOTAL DESIRED TRIPS**: Total trips in the timetable
- **Trips Served**: Number of trips successfully assigned to vehicles
- **Unassigned Trips**: Trips that couldn't be assigned (may need more vehicles)
- **TOTAL VEHICLES USED**: Total vehicles assigned across all depots
- **Idleness Ratio**: Average idle time ratio across all vehicles
  - Lower is better (more efficient vehicle utilization)

### Extra Vehicles Allocation

If extra vehicles were used, this section shows:
- **Summary**: Number of extra vehicles allocated and depots affected
- **Fleet Size Changes**: Original → Final fleet sizes
- **Depot-Level Changes**: 
  - Original Fleet Size
  - New Fleet Size
  - Extra Vehicles Added
- **Unassigned Extra Vehicles**: Count of allocated extra vehicles not assigned to trips

### Depot-Level Results

For each depot:
- **Depot**: Depot identifier
- **Vehicles Used**: Number of vehicles assigned trips
- **Trips Served**: Number of trips served by this depot

### Post-Optimization Gantt Chart

Interactive visualization showing:
- **Trips**: Regular and mandatory trips assigned to vehicles
- **Deadhead Movements**: 
  - Pull-out (dark green): From depot to first trip
  - Pull-in (dark orange): From last trip to depot
- **Vehicle Paths**: Complete vehicle schedules with trip sequences

#### Interpreting the Chart

- **Each Row**: Represents a vehicle (format: Depot-X/Vehicle-Y)
- **Bars**: Show trip duration and timing
- **Gaps**: Idle time between trips
- **Colors**: Indicate trip type and direction

---

## Tips and Best Practices

### Route Selection

- ✅ Use specific route numbers for better results
- ✅ Verify route exists in Route Master before analysis
- ✅ Check that route has trip data in actual_trips.csv

### Schedule Type Filtering

- ✅ Select relevant schedule types for your analysis
- ✅ Use "General Shift" for standard daytime operations
- ✅ Combine multiple schedule types for comprehensive analysis

### VSP Optimization

#### Parameter Selection

**Base Inter-Departure Time**:
- Start with default (15 minutes)
- Reduce for high-demand routes (5-10 minutes)
- Increase for low-demand routes (20-30 minutes)

**Extra Vehicles**:
- Start with 0 to see baseline results
- Add vehicles incrementally (1-2 at a time)
- Monitor unassigned trips to determine optimal number

**Dedication Threshold**:
- Default (0.60) works for most cases
- Lower threshold = more schedules classified as dedicated
- Higher threshold = stricter dedication criteria

#### Mandatory Trips

- ✅ Add trips that must be served (e.g., school routes, special events)
- ✅ Ensure departure times are within schedule time range
- ✅ Verify depot selection matches route coverage
- ✅ Keep mandatory trips minimal for best optimization results

#### Interval Adjustments

- ✅ Adjust based on actual demand patterns
- ✅ Use positive adjustments (+20% to +50%) for peak hours
- ✅ Use negative adjustments (-20% to -30%) for off-peak hours
- ✅ Monitor results to find optimal adjustments

### Performance Tips

- **First Load**: Be patient - data loading takes 5-10 seconds
- **Caching**: Results are cached - subsequent runs are faster
- **Large Routes**: Routes with many trips take longer to optimize
- **Clear Cache**: Use Streamlit's cache clear if results seem stale

### Troubleshooting

#### No Routes Found
- Check route number spelling
- Verify route exists in Route Master
- Check data files are loaded correctly

#### Optimization Fails
- **Infeasible**: Fleet size may be too small - try adding extra vehicles
- **No Solution**: Check that route has valid trip data
- **Time Limit**: Optimization may be taking too long - check route size

#### Results Don't Match Expectations
- Verify schedule type filter is correct
- Check dedication threshold setting
- Review mandatory trips for conflicts
- Clear cache and rerun

---

## Keyboard Shortcuts

- **Ctrl+R**: Refresh page (rerun Streamlit app)
- **Ctrl+C**: Stop server (in terminal)
- **Esc**: Close modals/dialogs

---

## Exporting Results

### Available Exports

1. **Summary CSV**: Overall statistics
2. **Dedicated Schedules CSV**: Dedicated schedule details
3. **Non-Dedicated Schedules CSV**: Non-dedicated schedule details

### Export Location

- Files download to your default download directory
- Filenames include route number and timestamp

---

## Advanced Features

### Session State Management

The app maintains state across interactions:
- Selected route persists
- VSP parameters are remembered
- Mandatory trips are preserved
- Schedule type filters are maintained

### Caching

- Data loading is cached for 1 hour
- Route analysis is cached for 30 minutes
- Clear cache if data seems outdated

### Error Recovery

- User-friendly error messages guide resolution
- Validation prevents invalid inputs
- Graceful handling of missing data

---

## Support and Feedback

For issues or questions:
1. Check error messages for actionable steps
2. Review Streamlit logs in the terminal
3. Verify data files and configurations
4. Contact the development team

---

**Last Updated**: 2025-01-25

