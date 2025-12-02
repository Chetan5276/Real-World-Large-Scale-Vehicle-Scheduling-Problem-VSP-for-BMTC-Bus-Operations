# Transport Stack Vehicle Scheduling Pipeline (ts-vsp)

A comprehensive Python pipeline for transit schedule data processing and Vehicle Scheduling Problem (VSP) optimization using GTFS data and road network distances.

## Overview

The **ts-vsp** pipeline provides end-to-end capabilities for:
- **Data Preprocessing**: Loading and cleaning GTFS data and Active Form IV schedules
- **Data Integration**: Merging schedule data with actual trip performance data
- **Data Analytics**: Utilization analysis, distance calculations, route analysis
- **Vehicle Scheduling Optimization (VSP)**: Network flow-based optimization of vehicle assignments to trips
- **Road Network Distance Calculations**: Accurate distance computations using road network graphs

## Quick Start

### Installation

```bash
# Install dependencies
pip install -r requirements.txt
```

### Basic Usage

```python
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS

# Initialize pipeline
pipeline = ScheduleTripDataPipeline(
    active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
    gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
    gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
    gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
    gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops']
)

# Preprocess data
processed_data = pipeline.preprocess_schedule_data(
    depot_list=["Depot-52"],
    schedule_types=["General Shift"]
)

# Run VSP optimization
vsp_results = pipeline.run_vehicle_scheduling(
    depot_numbers=["52"],
    fleet_sizes={"Depot-52": 8},
    version=2
)
```

### Command-Line Interface

```bash
# Run VSP optimization for a depot
python vsp-depot.py --depots 52 --schedule-types "General Shift" --version ver2

# Pre-compute distance files for all depots
python precompute_distance_caches.py
```

## Key Features

### Vehicle Scheduling Problem (VSP)

- **Version 1**: Minimize total cost with all trips served
- **Version 2**: Maximize trip kilometers minus interlining distance (trips can be dropped)
- Network flow formulation using `pyscipopt`
- Multi-depot support
- Road network distance calculations
- Gantt chart visualization

### Road Network Distance Engine

- Maps bus stops to nearest road network nodes using KD-tree
- Computes shortest-path distances using Dijkstra's algorithm
- Caches distances to avoid recomputation
- Saves trip and interlining distances as parquet files

### Data Processing

- GTFS data loading and processing
- Schedule Trip Master generation from GTFS
- Location information integration
- Data quality validation

## Repository Structure

```
ts-vsp/
├── pipelines/              # Main pipeline modules
│   ├── data_preprocessing_pipeline.py      # GTFS and schedule data preprocessing
│   ├── data_integration_pipeline.py        # Schedule and trip data integration
│   ├── data_analytics_pipeline.py          # Analytics and visualization
│   ├── vehicle_scheduling_pipeline.py       # VSP optimization
│   ├── road_network_distance_pipeline.py   # Road network distance calculations
│   ├── main_data_pipeline.py               # Unified pipeline interface
│   └── data_pipeline_config.py             # Configuration settings
├── vsp-depot.py            # Command-line VSP optimization tool
├── precompute_distance_caches.py  # Pre-compute distance files
├── data/                   # Data files
│   ├── GTFS/               # GTFS files
│   ├── trip_distances/     # Pre-computed trip distances
│   └── interlining_distances/  # Pre-computed interlining distances
├── vsp-output/             # VSP optimization outputs
└── documentation/          # Documentation files
```

## Documentation

Comprehensive documentation is available in multiple formats:

- **High-Level Guide**: `README.md` (this file)
- **Detailed Reference**: `documentation/DOCUMENTATION.md`
- **API Reference**: `documentation/docs/_build/html/index.html` (Sphinx)
- **Pydoc HTML**: `documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html`

### Building Documentation

```bash
cd documentation
make all
```

## Configuration

Key configuration settings are in `pipelines/data_pipeline_config.py`:

- **VSP_CONFIG**: Optimization parameters (costs, speeds, versions)
- **ROAD_NETWORK_CONFIG**: Road network graph paths and settings
- **DEFAULT_DATA_PATHS**: Default file paths

## Examples

See `pipelines/example_pipeline_usage.py` and `pipelines/example_vsp_usage.py` for comprehensive examples.

## Requirements

- Python 3.8+
- pandas, numpy
- networkx, scipy
- pyscipopt (for VSP optimization)
- plotly (for visualizations)
- pyarrow or fastparquet (for parquet file support)

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.
