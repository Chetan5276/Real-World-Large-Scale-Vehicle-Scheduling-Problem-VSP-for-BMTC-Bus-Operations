Data Preprocessing Pipeline
============================

The Data Preprocessing Pipeline handles loading, cleaning, and preparing schedule and trip data from GTFS files and Active Form IV.

.. automodule:: data_preprocessing_pipeline
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
-----------

- **GTFS Data Loading**: Loads routes, trips, stop_times, and stops from GTFS files
- **Schedule Trip Master Generation**: Extracts schedule trip information from GTFS data
- **Data Cleaning**: Removes invalid entries, handles missing data
- **Filtering**: Filter by depot, schedule type, and route prefix
- **Location Information**: Adds coordinates from GTFS stops
- **Time Preparation**: Converts and prepares time data for analysis

Usage Example
-------------

.. code-block:: python

   from data_preprocessing_pipeline import ScheduleDataPreprocessor
   
   # Initialize with GTFS paths
   preprocessor = ScheduleDataPreprocessor(
       active_form4_path="Data/BMTC/Active Form IV (3).xlsx",
       gtfs_routes_path="Data/GTFS/routes.txt",
       gtfs_trips_path="Data/GTFS/trips.txt",
       gtfs_stop_times_path="Data/GTFS/stop_times.txt",
       gtfs_stops_path="Data/GTFS/stops.txt"
   )
   
   # Load data
   preprocessor.load_data()
   
   # Process complete pipeline
   processed_data = preprocessor.process_complete(
       depot_list=["Depot-08", "Depot-17"],
       schedule_types=["Day Out"],
       route_prefix="K-2",
       remove_missing_coords=True
   )

Class: ScheduleDataPreprocessor
---------------------------------

.. autoclass:: ScheduleDataPreprocessor
   :members:
   :special-members: __init__

Methods
-------

.. automethod:: ScheduleDataPreprocessor.load_data

.. automethod:: ScheduleDataPreprocessor.generate_schedule_trip_master_from_gtfs

.. automethod:: ScheduleDataPreprocessor.process_complete

.. automethod:: ScheduleDataPreprocessor.filter_by_depot_and_schedule_type

.. automethod:: ScheduleDataPreprocessor.filter_trip_data

.. automethod:: ScheduleDataPreprocessor.add_location_info

