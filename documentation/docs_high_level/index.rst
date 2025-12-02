Transport Stack VSP Pipeline - High-Level Overview
===================================================

Quick overview of the Transport Stack Vehicle Scheduling Pipeline (ts-vsp).

What is ts-vsp?
----------------

The **ts-vsp** pipeline is a comprehensive Python system for processing transit schedule data and optimizing vehicle assignments using network flow formulation. It integrates GTFS data, road network graphs, and actual trip performance data.

Key Features
-------------

- **Data Preprocessing**: Load and clean GTFS data, generate Schedule Trip Master
- **Road Network Distances**: Accurate distance calculations using road network graphs
- **VSP Optimization**: Network flow-based vehicle scheduling (Version 1: minimize cost, Version 2: maximize trip km - minimize interlining)
- **Multi-Depot Support**: Optimize vehicle schedules across multiple depots
- **Visualization**: Gantt charts and analytics plots

Quick Start
-----------

.. code-block:: python

   from pipelines.main_data_pipeline import ScheduleTripDataPipeline
   from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS

   # Initialize pipeline
   pipeline = ScheduleTripDataPipeline(**DEFAULT_DATA_PATHS)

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

Command-Line Usage
------------------

.. code-block:: bash

   # Run VSP optimization
   python vsp-depot.py --depots 52 --schedule-types "General Shift" --version ver2

   # Pre-compute distance files
   python precompute_distance_caches.py

Pipeline Components
-------------------

1. **Data Preprocessing**: GTFS files → Schedule Trip Master
2. **Road Network Distance Engine**: Road graph → Distance matrices
3. **VSP Solver**: Trip data + Distances → Vehicle schedules

VSP Versions
------------

- **Version 1**: Minimize total cost (operating + fixed) with all trips served
- **Version 2**: Maximize trip kilometers minus interlining distance (trips can be dropped)

Output Files
------------

- ``vehicle_schedules_*.csv``: Vehicle schedules
- ``vsp_summary_*.csv``: Optimization summary
- ``vehicle_gantt_*.html``: Gantt chart visualization

For detailed documentation, see the full documentation in ``docs/``.
