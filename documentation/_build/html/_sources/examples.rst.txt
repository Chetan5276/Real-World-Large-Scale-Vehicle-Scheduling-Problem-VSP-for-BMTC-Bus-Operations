Examples
========

This section provides comprehensive examples of using the Transport Stack Data Pipelines.

Basic Usage
-----------

Complete pipeline example:

.. code-block:: python

   from main_data_pipeline import ScheduleTripDataPipeline
   from data_pipeline_config import DEFAULT_DATA_PATHS
   
   # Initialize pipeline with default paths
   pipeline = ScheduleTripDataPipeline(
       active_form4_path=DEFAULT_DATA_PATHS['active_form4'],
       gtfs_routes_path=DEFAULT_DATA_PATHS['gtfs_routes'],
       gtfs_trips_path=DEFAULT_DATA_PATHS['gtfs_trips'],
       gtfs_stop_times_path=DEFAULT_DATA_PATHS['gtfs_stop_times'],
       gtfs_stops_path=DEFAULT_DATA_PATHS['gtfs_stops'],
       actual_trips_path=DEFAULT_DATA_PATHS['actual_trips']
   )
   
   # Preprocess schedule data
   processed_data = pipeline.preprocess_schedule_data(
       depot_list=["Depot-08", "Depot-17", "Depot-26"],
       schedule_types=["Day Out"],
       route_prefix="K-2",
       remove_missing_coords=True
   )
   
   # Integrate with actual trips
   integrated_data = pipeline.integrate_with_actual_trips(
       merge_on=['Schedule Number', 'Trip Sequence'],
       merge_strategy='left'
   )
   
   # Run analytics
   analytics_results = pipeline.run_analytics(
       route_prefix="K-2",
       classification_threshold=0.75,
       generate_plots=True,
       output_dir="analytics_output"
   )

Preprocessing Only
------------------

.. code-block:: python

   from data_preprocessing_pipeline import ScheduleDataPreprocessor
   
   preprocessor = ScheduleDataPreprocessor(
       active_form4_path="Data/BMTC/Active Form IV (3).xlsx",
       gtfs_routes_path="Data/GTFS/routes.txt",
       gtfs_trips_path="Data/GTFS/trips.txt",
       gtfs_stop_times_path="Data/GTFS/stop_times.txt",
       gtfs_stops_path="Data/GTFS/stops.txt"
   )
   
   # Load and process
   processed_data = preprocessor.process_complete(
       depot_list=["Depot-08"],
       schedule_types=["Day Out", "General Shift"],
       route_prefix="K-2"
   )

Integration Only
----------------

.. code-block:: python

   from data_integration_pipeline import ScheduleTripIntegrator
   
   integrator = ScheduleTripIntegrator(
       schedule_trip_master=processed_data,
       actual_trips_path="Data/actual_trips.csv"
   )
   
   integrator.load_actual_trips()
   integrated = integrator.integrate_with_actual_trips()
   
   # Classify schedules
   dedicated, non_dedicated, summary = integrator.classify_schedules_by_dedication(
       trip_df=integrated,
       route_prefix="K-2"
   )

Analytics Only
--------------

.. code-block:: python

   from data_analytics_pipeline import DataAnalyticsPipeline
   
   analytics = DataAnalyticsPipeline(trip_data=processed_data)
   
   # Utilization analysis
   utilization = analytics.run_utilization_analysis()
   
   # Distance analysis
   depot_coords = {
       "Depot-08": (12.9716, 77.5946),
       "Depot-17": (12.9716, 77.5946)
   }
   distance = analytics.run_distance_analysis(depot_coordinates=depot_coords)
   
   # Route analysis
   route = analytics.run_route_analysis(route_prefix="K-2")

