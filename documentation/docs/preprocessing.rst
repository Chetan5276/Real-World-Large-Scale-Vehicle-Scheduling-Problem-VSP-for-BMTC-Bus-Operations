Data Preprocessing Pipeline
============================

The data preprocessing pipeline loads, cleans, and filters schedule data from GTFS and Active Form IV.

ScheduleDataPreprocessor
-------------------------

.. autoclass:: pipelines.data_preprocessing_pipeline.ScheduleDataPreprocessor
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
------------

- Load Active Form IV Excel file
- Load GTFS files (routes, trips, stop_times, stops)
- Generate Schedule Trip Master from GTFS
- Filter by depot, schedule type, and route
- Add location information (latitude/longitude) from GTFS stops
- Handle missing coordinates

Usage Example
-------------

.. code-block:: python

   from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor

   preprocessor = ScheduleDataPreprocessor(
       active_form4_path="data/Active Form IV (3).xlsx",
       gtfs_routes_path="data/GTFS/routes.txt",
       gtfs_trips_path="data/GTFS/trips.txt",
       gtfs_stop_times_path="data/GTFS/stop_times.txt",
       gtfs_stops_path="data/GTFS/stops.txt"
   )

   processed_data = preprocessor.process_complete(
       depot_list=["Depot-52"],
       schedule_types=["General Shift"],
       route_prefix=None,
       remove_missing_coords=True
   )
