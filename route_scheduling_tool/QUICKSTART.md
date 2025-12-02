# Quick Start Guide - Route Scheduling Tool

## 🚀 How to Run

### Option 1: Using the Run Script (Recommended)

From the `ts-vsp` directory:

```bash
cd ts-vsp
bash route_scheduling_tool/run.sh
```

Or make it executable and run directly:

```bash
chmod +x route_scheduling_tool/run.sh
./route_scheduling_tool/run.sh
```

### Option 2: Using Streamlit Directly

From the `ts-vsp` root directory:

```bash
cd ts-vsp
streamlit run route_scheduling_tool/app.py
```

### Option 3: From the route_scheduling_tool Directory

```bash
cd ts-vsp/route_scheduling_tool
streamlit run app.py
```

## 📋 Prerequisites

### 1. Activate Your Conda Environment

```bash
conda activate TransportStack
```

### 2. Install Dependencies

Make sure Streamlit and all required packages are installed:

```bash
pip install streamlit pandas plotly pyscipopt
```

Or install from requirements.txt:

```bash
pip install -r requirements.txt
```

## 🌐 Access the Application

After running, the app will automatically open in your default browser at:

**http://localhost:8501**

If it doesn't open automatically, manually navigate to that URL.

## ⚙️ Configuration

### Data Files Required

The app needs these data files (configured in `pipelines/data_pipeline_config.py`):

- `data/Active Form IV (3).xlsx` - Schedule trip data
- `data/GTFS/routes.txt` - GTFS route definitions
- `data/GTFS/trips.txt` - GTFS trip definitions
- `data/GTFS/stop_times.txt` - GTFS stop times
- `data/GTFS/stops.txt` - GTFS stop definitions
- `data/Route Master.xlsx` - Route master data (for route selection)
- `data/actual_trips.csv` - Actual trip data (for VSP optimization)

### Check Data Files

The app will automatically check for missing files and display an error message if any are missing.

## 🎯 Quick Usage

### Basic Route Analysis

1. **Start the app** using one of the methods above
2. **Select a route** using the search box in the sidebar
   - Type route number (e.g., "K-2")
   - Select from filtered suggestions
3. **Filter by schedule types** (optional) using the multiselect filter
   - Select one or more schedule types
   - View timing information in sidebar
4. **View analysis results** in the main dashboard:
   - Total trips, dedicated/non-dedicated schedules
   - Depot-wise breakdown
   - Schedule classification summary

### Multi-Depot VSP Optimization

1. **Select a route** (as above)
2. **Configure VSP parameters** in the sidebar:
   - **Base Inter-Departure Time**: 5-60 minutes (default: 15)
   - **Extra Vehicles**: 0-20 (default: 0)
   - **Dedicated Schedule Threshold**: 0.0-1.0 (default: 0.60)
3. **Add Mandatory Trips** (optional):
   - Direction: UP or DOWN
   - Departure Time: HH:MM:SS (must be within schedule time range)
   - Duration: Minutes (0-300)
   - Depot: Select from dropdown
4. **Adjust Interval Frequencies** (optional):
   - Early Morning: -50% to +100%
   - Morning Peak: -50% to +100%
   - Midday: -50% to +100%
   - Evening Peak: -50% to +100%
   - Late Night: -50% to +100%
5. **Run Optimization**:
   - Click "Run Multi-Depot VSP Optimization" button
   - Wait for results (30 seconds - 5 minutes)
6. **View Results**:
   - Pre-optimization timetable Gantt chart
   - Optimization statistics
   - Depot-level results
   - Post-optimization Gantt chart

## 🐛 Troubleshooting

### Port Already in Use

If port 8501 is already in use:

```bash
streamlit run route_scheduling_tool/app.py --server.port 8502
```

### Import Errors

If you get import errors, make sure you're running from the `ts-vsp` root directory:

```bash
cd ts-vsp
streamlit run route_scheduling_tool/app.py
```

### Data File Errors

If you see "Missing Required Data Files" error:
1. Check that all data files exist in the configured paths
2. Verify file paths in `pipelines/data_pipeline_config.py`
3. Check file permissions

### Module Import Errors

If you see errors about missing modules (`config`, `utils`, `handlers`):
- Make sure you're running from the `ts-vsp` root directory
- The app should automatically add the project root to the Python path
- Check that all new module directories exist:
  - `route_scheduling_tool/config/`
  - `route_scheduling_tool/utils/`
  - `route_scheduling_tool/handlers/`

### VSP Optimization Errors

**"Cannot hash argument 'self'"**:
- Fixed in latest version. Update your code.

**"Method cannot be called in stage 10"**:
- Solver didn't complete successfully
- Check fleet sizes are reasonable
- Verify route has valid trip data

**Distance Matrix Errors**:
- Ensure road network data is available
- Check route has valid stop data
- Verify file permissions

## 📝 Notes

- **First Run**: May be slower as data is loaded and cached
- **Subsequent Runs**: Much faster due to caching
- **Clear Cache**: Use Streamlit's "Clear cache" button (⚙️ → Clear cache) if needed
- **Stop Server**: Press `Ctrl+C` in the terminal

## 🔍 Verify Installation

To verify everything is set up correctly:

```bash
cd ts-vsp
python -c "import streamlit; print('Streamlit:', streamlit.__version__)"
python route_scheduling_tool/test_imports.py
```

If both commands succeed, you're ready to run!

## 📚 Documentation

- **README.md**: Comprehensive documentation
- **USER_GUIDE.md**: Detailed user guide with examples
- **QUICKSTART.md**: This file - quick reference

## 🆕 What's New in Version 2.0

- ✅ Modular architecture (config/, utils/, handlers/)
- ✅ Multi-Depot VSP optimization
- ✅ Mandatory trips management
- ✅ Interval adjustments by time period
- ✅ Pre-optimization visualization
- ✅ Enhanced error handling
- ✅ Improved UI/UX
- ✅ Performance optimizations

---

**Last Updated**: 2025-01-25
