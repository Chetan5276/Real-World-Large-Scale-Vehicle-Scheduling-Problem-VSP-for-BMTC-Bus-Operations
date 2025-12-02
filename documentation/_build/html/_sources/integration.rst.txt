Data Integration Pipeline
==========================

The Data Integration Pipeline merges schedule data with actual trip performance data and provides schedule classification capabilities.

.. automodule:: data_integration_pipeline
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
-----------

- **Data Integration**: Merges schedule trip master with actual trip data
- **Flexible Merging**: Supports multiple merge strategies (left, right, inner, outer)
- **Schedule Classification**: Classifies schedules by route dedication
- **Route Tagging**: Tags routes as full or cut routes
- **Validation**: Validates integration results

Usage Example
-------------

.. code-block:: python

   from data_integration_pipeline import ScheduleTripIntegrator
   
   # Initialize integrator
   integrator = ScheduleTripIntegrator(
       schedule_trip_master=processed_data,
       actual_trips_path="Data/actual_trips.csv"
   )
   
   # Load actual trips
   integrator.load_actual_trips()
   
   # Integrate data
   integrated_data = integrator.integrate_with_actual_trips(
       on_columns=['Schedule Number', 'Trip Sequence'],
       merge_strategy='left'
   )
   
   # Validate integration
   is_valid, issues = integrator.validate_integration()

Class: ScheduleTripIntegrator
------------------------------

.. autoclass:: ScheduleTripIntegrator
   :members:
   :special-members: __init__

Methods
-------

.. automethod:: ScheduleTripIntegrator.load_actual_trips

.. automethod:: ScheduleTripIntegrator.integrate_with_actual_trips

.. automethod:: ScheduleTripIntegrator.validate_integration

.. automethod:: ScheduleTripIntegrator.classify_schedules_by_dedication

