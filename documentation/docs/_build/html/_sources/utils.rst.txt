Utility Functions
==================

Utility functions for data preprocessing, validation, and reporting.

.. automodule:: pipelines.data_pipeline_utils
   :members:
   :undoc-members:
   :show-inheritance:

Key Functions
-------------

- **validate_data_quality**: Validates data quality and checks for issues
- **standardize_column_names**: Standardizes column names across DataFrames
- **clean_text_columns**: Cleans text columns (removes whitespace, standardizes)
- **print_data_statistics**: Prints comprehensive data statistics
- **get_schedule_trip_stats**: Gets statistics about schedules and trips
- **handle_missing_stops**: Handles missing stop information
- **convert_time_columns**: Converts time columns to datetime format
- **ensure_unique_trip_ids**: Ensures unique trip IDs are created

Usage Example
-------------

.. code-block:: python

   from pipelines.data_pipeline_utils import (
       validate_data_quality,
       print_data_statistics,
       get_schedule_trip_stats
   )
   
   # Validate data quality
   is_valid, issues = validate_data_quality(
       df=processed_data,
       required_columns=['Schedule Number', 'Trip Sequence'],
       check_duplicates=True,
       check_missing=True
   )
   
   # Print statistics
   print_data_statistics(processed_data, group_by="Depot Identifier")
   
   # Get schedule trip stats
   stats = get_schedule_trip_stats(processed_data)

Functions
---------

.. autofunction:: validate_data_quality

.. autofunction:: standardize_column_names

.. autofunction:: clean_text_columns

.. autofunction:: print_data_statistics

.. autofunction:: get_schedule_trip_stats

.. autofunction:: handle_missing_stops

.. autofunction:: convert_time_columns

.. autofunction:: ensure_unique_trip_ids

