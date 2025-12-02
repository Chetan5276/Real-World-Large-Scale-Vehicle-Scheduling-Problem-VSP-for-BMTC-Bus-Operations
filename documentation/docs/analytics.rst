Data Analytics Pipeline
=======================

The Data Analytics Pipeline provides comprehensive analytics capabilities including utilization analysis, distance calculations, route analysis, and schedule classification.

.. automodule:: pipelines.data_analytics_pipeline
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
-----------

- **Utilization Analysis**: Calculates vehicle utilization and idleness rates
- **Distance Analysis**: Computes trip distances, deadhead distances, depot distances, and interlining distances
- **Route Analysis**: Analyzes route frequency and generates timetables
- **Schedule Classification**: Classifies schedules by route dedication using thresholds
- **Visualization**: Generates Gantt charts, box plots, histograms
- **Multi-Depot Analysis**: Aggregates statistics across multiple depots

Usage Example
-------------

.. code-block:: python

   from pipelines.data_analytics_pipeline import DataAnalyticsPipeline
   
   # Initialize analytics pipeline
   analytics = DataAnalyticsPipeline(trip_data=processed_data)
   
   # Run utilization analysis
   utilization_results = analytics.run_utilization_analysis()
   
   # Run distance analysis
   depot_coords = {"Depot-08": (12.9716, 77.5946)}
   distance_results = analytics.run_distance_analysis(depot_coordinates=depot_coords)
   
   # Run route analysis
   route_results = analytics.run_route_analysis(route_prefix="K-2")

Classes
-------

.. autoclass:: UtilizationAnalyzer
   :members:

.. autoclass:: DistanceAnalyzer
   :members:

.. autoclass:: RouteAnalyzer
   :members:

.. autoclass:: ScheduleClassifier
   :members:

.. autoclass:: DataAnalyticsPipeline
   :members:

