Main Data Pipeline
==================

The Main Data Pipeline provides a unified interface for all pipeline operations, enabling end-to-end data processing workflows.

.. automodule:: main_data_pipeline
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
-----------

- **Unified Interface**: Single entry point for all pipeline operations
- **End-to-End Workflow**: Complete preprocessing, integration, and analytics
- **Simplified API**: Easy-to-use methods for common operations
- **Integrated Analytics**: Built-in analytics pipeline integration

Usage Example
-------------

.. code-block:: python

   from main_data_pipeline import ScheduleTripDataPipeline
   
   # Initialize main pipeline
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
   
   # Run analytics
   analytics_results = pipeline.run_analytics(
       route_prefix="K-2",
       generate_plots=True
   )

Class: ScheduleTripDataPipeline
--------------------------------

.. autoclass:: ScheduleTripDataPipeline
   :members:
   :special-members: __init__

Methods
-------

.. automethod:: ScheduleTripDataPipeline.preprocess_schedule_data

.. automethod:: ScheduleTripDataPipeline.integrate_with_actual_trips

.. automethod:: ScheduleTripDataPipeline.run_complete_pipeline

.. automethod:: ScheduleTripDataPipeline.run_analytics

