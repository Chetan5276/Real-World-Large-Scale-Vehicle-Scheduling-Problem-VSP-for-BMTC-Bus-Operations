# Route Scheduling Tool

Interactive Streamlit web application for analyzing route schedules, dedicated/non-dedicated schedules, and performing Multi-Depot Vehicle Scheduling Problem (VSP) optimization.

## 🎯 Features

### Route Analysis
- **Route Selection with Autocomplete**: Search and select route numbers with real-time filtering from Route Master
- **Comprehensive Route Analysis**: 
  - Total number of trips served
  - Number of dedicated schedules (configurable threshold, default ≥60% trips on the route)
  - Number of non-dedicated schedules (serving the route and others)
  - List of depots serving the route
- **Schedule Classification**: Detailed breakdown of schedule classifications by dedication
- **Schedule Type Filtering**: Filter analysis by schedule types (General Shift, Day Out, Night Out, etc.)
- **Depot-Wise Analysis**: View dedicated and non-dedicated schedules per depot
- **Data Export**: Download analysis results as CSV files

### Multi-Depot VSP Optimization
- **Custom Timetable Generation**: Variable frequency VSP with customizable inter-departure times
- **Multi-Depot Support**: Optimize vehicle assignments across multiple depots
- **Mandatory Trips**: Add custom mandatory trips with validation
- **Interval Adjustments**: Adjust departure frequencies by time period (Early Morning, Morning Peak, etc.)
- **Extra Vehicles**: Allocate additional vehicles to maximize trips served
- **Pre-Optimization Visualization**: View timetable Gantt chart before optimization
- **Post-Optimization Results**: 
  - Comprehensive statistics (trips served, vehicles used, idleness ratio)
  - Depot-level results and fleet size changes
  - Interactive Gantt charts with trips and deadhead movements
  - Unassigned trips and vehicles tracking

### User Experience
- **Responsive Sidebar**: Collapsible sidebar with 25% increased width
- **Input Validation**: Sanitized route queries and validated mandatory trip inputs
- **User-Friendly Error Messages**: Clear, actionable error messages with troubleshooting steps
- **Performance Optimized**: Cached data loading and route analysis for faster response times
- **Schedule Timing Display**: View start and end times for selected schedule types

## 📋 Installation

### Prerequisites

- Python 3.8+
- Conda environment (recommended)
- Streamlit
- All dependencies from `ts-vsp/requirements.txt`

### Install Dependencies

```bash
# Activate conda environment
conda activate TransportStack

# Install Streamlit and required packages
pip install streamlit pandas plotly pyscipopt

# Or install from requirements.txt
pip install -r requirements.txt
```

## 🚀 Quick Start

### Running the App

**Option 1: Using the Run Script (Recommended)**

```bash
cd ts-vsp
./route_scheduling_tool/run.sh
```

**Option 2: Using Streamlit Directly**

```bash
cd ts-vsp
streamlit run route_scheduling_tool/app.py
```

**Option 3: From the route_scheduling_tool Directory**

```bash
cd route_scheduling_tool
streamlit run app.py
```

The app will automatically open in your default web browser at **http://localhost:8501**

## 📖 Usage Guide

### Basic Workflow

1. **Select a Route**:
   - Use the search box in the sidebar to type route number characters
   - Select from the filtered suggestions
   - Examples: "K-2", "221", "HSS"

2. **Filter by Schedule Types** (Optional):
   - Use the multiselect filter in the main dashboard
   - Select one or more schedule types (e.g., "General Shift", "Day Out")
   - View timing information for selected schedules in the sidebar

3. **View Analysis Results**:
   - Total trips served by the route
   - Dedicated and non-dedicated schedule counts
   - Depots serving the route
   - Detailed schedule classification summary
   - Depot-wise breakdown of schedules and trips

4. **Run Multi-Depot VSP Optimization**:
   - Configure VSP parameters in the sidebar:
     - **Base Inter-Departure Time**: Time between consecutive trips (5-60 minutes)
     - **Extra Vehicles**: Additional vehicles to allocate (0-20)
     - **Dedicated Schedule Threshold**: Threshold for classifying dedicated schedules (0.0-1.0)
   - **Add Mandatory Trips** (Optional):
     - Specify direction (UP/DOWN)
     - Set departure time (must be within schedule time range)
     - Set duration in minutes
     - Select depot from dropdown
   - **Adjust Interval Frequencies** (Optional):
     - Adjust departure frequencies for different time periods
     - Early Morning, Morning Peak, Midday, Evening Peak, Late Night
     - Range: -50% to +100% (default: 0%)
   - Click **"Run Multi-Depot VSP Optimization"** button
   - View results:
     - Pre-optimization timetable Gantt chart
     - Optimization statistics
     - Depot-level results
     - Post-optimization Gantt chart with vehicle assignments

5. **Export Data**:
   - Download summary CSV
   - Download dedicated schedules CSV
   - Download non-dedicated schedules CSV

### Advanced Features

#### Mandatory Trips
- Add trips that must be served by the optimization
- Validation ensures:
  - Departure time is within selected schedule time range
  - Duration is within valid range (0-300 minutes)
  - Depot is selected from available depots

#### Interval Adjustments
- Fine-tune departure frequencies by time period
- Useful for:
  - Increasing frequency during peak hours
  - Reducing frequency during off-peak hours
  - Handling special events or demand patterns

#### Extra Vehicles
- Allocate additional vehicles beyond base fleet size
- Greedy allocation algorithm assigns vehicles to depots that maximize trips served
- View detailed allocation results showing:
  - Which depots received extra vehicles
  - Fleet size changes
  - Unassigned extra vehicles count

## 📁 Data Requirements

The app requires the following data files (configured in `pipelines/data_pipeline_config.py`):

### Required Files
- `data/Active Form IV (3).xlsx` - Schedule trip data
- `data/GTFS/routes.txt` - GTFS route definitions
- `data/GTFS/trips.txt` - GTFS trip definitions
- `data/GTFS/stop_times.txt` - GTFS stop times
- `data/GTFS/stops.txt` - GTFS stop definitions
- `data/Route Master.xlsx` - Route master data for route selection
- `data/actual_trips.csv` - Actual trip data for VSP optimization

### Optional Files
- `data/distance_matrices/route/Route-{route}-Distance-Matrix.csv` - Pre-computed route distance matrices (will be computed if not present)

The app will automatically check for missing files and display an error message if any are missing.

## 🏗️ Architecture

### Modular Design

The application follows a modular architecture for better maintainability:

```
route_scheduling_tool/
├── app.py                    # Main Streamlit application entry point
├── config/                   # Configuration and constants
│   ├── ui_config.py         # UI constants, styling, color maps
│   └── session_state.py     # Centralized session state management
├── utils/                    # Utility functions
│   ├── data_loader.py       # Cached data loading utilities
│   ├── formatters.py        # Data formatting utilities
│   └── validators.py        # Input validation utilities
├── handlers/                 # Business logic handlers
│   ├── route_handler.py     # Route analysis logic
│   ├── vsp_handler.py       # VSP optimization logic
│   └── validation_handler.py # Input validation logic
├── README.md                 # This file
├── QUICKSTART.md            # Quick start guide
└── run.sh                   # Run script
```

### Key Components

#### SessionStateManager
- Centralized session state management
- Prevents key collisions
- Type-safe access methods
- Consistent state handling across reruns

#### RouteHandler
- Handles route analysis operations
- Cached route analysis (30 minutes TTL)
- Depot list retrieval
- Schedule classification

#### VSPHandler
- Manages VSP optimization workflow
- Handles distance matrix loading/computation
- Error handling with user-friendly messages
- Integration with VSPRouteOptimizer

#### Data Loaders
- Cached data loading (1 hour TTL for route master and actual trips)
- File existence validation
- Error handling and reporting

### Technology Stack

- **Streamlit**: Web framework for interactive UI
- **Pandas**: Data manipulation and analysis
- **Plotly**: Interactive visualizations (Gantt charts)
- **pyscipopt**: VSP optimization solver (SCIP)
- **Data Preprocessing Pipeline**: Loads and processes GTFS data
- **Schedule Classifier**: Classifies schedules by route dedication
- **Road Network Distance Engine**: Computes distances using road network graphs

### Caching Strategy

- **Data Loading**: Cached for 1 hour (route master, actual trips)
- **Route Analysis**: Cached for 30 minutes
- **Depot Lists**: Cached for 30 minutes
- **Distance Matrices**: Loaded from disk or computed once per route

## 🔧 Configuration

### VSP Parameters

Default values can be configured in `pipelines/data_pipeline_config.py`:

- `BASE_INTER_DEPARTURE_TIME`: Default inter-departure time (minutes)
- `EXTRA_VEHICLES`: Default number of extra vehicles
- `DEDICATION_THRESHOLD`: Default threshold for dedicated schedule classification
- `TIME_PERIODS`: Time period definitions for interval adjustments
- `INTERVAL_ADJUSTMENTS`: Default interval adjustment percentages

### UI Constants

UI-related constants are defined in `config/ui_config.py`:

- Sidebar width
- Input validation limits
- Table display settings
- Color maps for visualizations
- Period display information

## 🐛 Troubleshooting

### Common Issues

#### Port Already in Use

```bash
streamlit run route_scheduling_tool/app.py --server.port 8502
```

#### Import Errors

If you see errors about missing modules (`config`, `utils`, `handlers`):
- Make sure you're running from the `ts-vsp` root directory
- The app automatically adds the project root to Python path
- Verify all module directories exist

#### Data Loading Errors

If you encounter data loading errors:
- Verify data files exist in the `data/` directory
- Check file paths in `pipelines/data_pipeline_config.py`
- Check Streamlit logs for detailed error messages
- Verify file permissions

#### VSP Optimization Errors

**"Cannot hash argument 'self'"**:
- This was fixed in recent updates. Make sure you're using the latest version.

**"Method cannot be called in stage 10"**:
- This indicates the solver didn't complete successfully
- Check that fleet sizes are reasonable
- Verify route has valid trip data
- Check solver logs for details

**Distance Matrix Errors**:
- Ensure road network data is available
- Check that route has valid stop data
- Verify file permissions for distance matrix directory

#### Performance Issues

- **First Load**: May be slow as data is loaded and cached
- **Subsequent Runs**: Much faster due to caching
- **Clear Cache**: Use Streamlit's "Clear cache" button (⚙️ → Clear cache) if needed
- **Large Routes**: Routes with many trips may take longer to optimize

### Debug Mode

Enable debug logging by setting the log level:

```python
# In app.py, change:
logging.basicConfig(level=logging.DEBUG)
```

## 📊 Performance

### Optimization

- **Caching**: Aggressive caching reduces redundant operations
- **Lazy Loading**: Data loaded only when needed
- **Efficient Data Structures**: Optimized DataFrame operations

### Benchmarks

- **Data Loading**: ~5-10 seconds (first load), <1 second (cached)
- **Route Analysis**: ~2-5 seconds (first run), <1 second (cached)
- **VSP Optimization**: Varies by route size (typically 30 seconds - 5 minutes)

## 🔄 Recent Updates

### Version 2.0 (Latest)

#### Architecture Improvements
- ✅ Modular code structure (config/, utils/, handlers/)
- ✅ Centralized session state management (SessionStateManager)
- ✅ Constants extraction (no magic numbers)
- ✅ Comprehensive type hints
- ✅ Improved error handling

#### Features Added
- ✅ Multi-Depot VSP optimization integration
- ✅ Mandatory trips management with validation
- ✅ Interval adjustments by time period
- ✅ Pre-optimization timetable visualization
- ✅ Extra vehicles allocation with detailed reporting
- ✅ Idleness ratio calculation
- ✅ Schedule timing display

#### UI/UX Improvements
- ✅ Increased sidebar width (25%)
- ✅ Improved sidebar collapse behavior
- ✅ Better error messages with actionable steps
- ✅ Input validation and sanitization
- ✅ Left-aligned tables
- ✅ User-friendly period names

#### Performance Improvements
- ✅ Enhanced caching strategy
- ✅ Optimized data loading
- ✅ Reduced code duplication (~750 lines removed)

## 📝 Development

### Code Structure

The codebase follows these principles:
- **Separation of Concerns**: UI, business logic, and utilities are separated
- **DRY (Don't Repeat Yourself)**: Common functionality extracted to utilities
- **Type Safety**: Comprehensive type hints for better IDE support
- **Error Handling**: User-friendly error messages with actionable steps
- **Documentation**: Comprehensive docstrings and comments

### Adding New Features

1. **UI Components**: Add to `app.py` or create new UI module
2. **Business Logic**: Add to appropriate handler in `handlers/`
3. **Utilities**: Add to `utils/` if reusable
4. **Constants**: Add to `config/ui_config.py`
5. **State Management**: Use `SessionStateManager` for session state

### Testing

Run import test:

```bash
python route_scheduling_tool/test_imports.py
```

## 📄 License

Same as the parent ts-vsp project (MIT License).

## 🤝 Contributing

When contributing:
1. Follow the modular architecture
2. Add type hints to new functions
3. Update documentation
4. Test your changes
5. Ensure error messages are user-friendly

## 📞 Support

For issues or questions:
1. Check the troubleshooting section
2. Review Streamlit logs
3. Check error messages for actionable steps
4. Contact the development team

---

**Last Updated**: 2025-01-25  
**Version**: 2.0
