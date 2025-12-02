Overview
========

The Transport Stack Data Pipelines provide a comprehensive solution for processing transit schedule and trip data. The system is built around GTFS (General Transit Feed Specification) data and integrates with actual trip performance data.

Architecture
-----------

The pipeline system consists of four main components:

1. **Data Preprocessing Pipeline** (`data_preprocessing_pipeline`)
   - Loads Active Form IV schedule data
   - Generates Schedule Trip Master from GTFS files
   - Cleans and filters data by depot, schedule type, and route
   - Adds location information from GTFS stops

2. **Data Integration Pipeline** (`data_integration_pipeline`)
   - Integrates schedule data with actual trip data
   - Merges performance metrics with schedule information
   - Classifies schedules by route dedication

3. **Data Analytics Pipeline** (`data_analytics_pipeline`)
   - Utilization and idleness analysis
   - Distance calculations (trip, deadhead, depot, interlining)
   - Route analysis and frequency computation
   - Schedule classification with thresholds
   - Multi-depot analysis

4. **Main Data Pipeline** (`main_data_pipeline`)
   - Unified interface for all pipeline operations
   - End-to-end workflow management
   - Integration with analytics

Data Flow
---------

.. graphviz::

   digraph pipeline {
       GTFS[label="GTFS Files\n(routes, trips, stop_times, stops)"]
       FormIV[label="Active Form IV\n(Excel)"]
       Actual[label="Actual Trips\n(CSV)"]
       
       Preprocess[label="Preprocessing Pipeline"]
       Integrate[label="Integration Pipeline"]
       Analytics[label="Analytics Pipeline"]
       
       GTFS -> Preprocess
       FormIV -> Preprocess
       Preprocess -> Integrate
       Actual -> Integrate
       Integrate -> Analytics
   }

Quick Start
-----------

Basic usage example:

.. code-block:: python

   from main_data_pipeline import ScheduleTripDataPipeline
   
   # Initialize pipeline
   pipeline = ScheduleTripDataPipeline(
       active_form4_path="Data/BMTC/Active Form IV (3).xlsx",
       gtfs_routes_path="Data/GTFS/routes.txt",
       gtfs_trips_path="Data/GTFS/trips.txt",
       gtfs_stop_times_path="Data/GTFS/stop_times.txt",
       gtfs_stops_path="Data/GTFS/stops.txt",
       actual_trips_path="Data/actual_trips.csv"
   )
   
   # Run complete pipeline
   result = pipeline.run_complete_pipeline(
       depot_list=["Depot-08", "Depot-17"],
       schedule_types=["Day Out"],
       route_prefix="K-2",
       integrate_actual_trips=True
   )

Key Features
-----------

- **GTFS-Based**: Uses standard GTFS format for schedule data
- **Comprehensive**: Handles preprocessing, integration, and analytics
- **Flexible**: Supports filtering by depot, schedule type, and route
- **Validated**: Includes data quality checks and validation
- **Documented**: Extensive documentation with examples

