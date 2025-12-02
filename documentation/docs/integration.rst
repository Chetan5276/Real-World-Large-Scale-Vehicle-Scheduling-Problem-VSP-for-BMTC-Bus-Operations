Data Integration Pipeline
==========================

The data integration pipeline integrates schedule data with actual trip performance data.

ScheduleTripIntegrator
-----------------------

.. autoclass:: pipelines.data_integration_pipeline.ScheduleTripIntegrator
   :members:
   :undoc-members:
   :show-inheritance:

Key Features
------------

- Integrate schedule data with actual trip data
- Merge performance metrics with schedule information
- Classify schedules by route dedication
- Validate integration quality

Usage Example
-------------

.. code-block:: python

   from pipelines.data_integration_pipeline import ScheduleTripIntegrator

   integrator = ScheduleTripIntegrator(
       schedule_trip_master=processed_data,
       actual_trips_path="data/actual_trips.csv"
   )

   integrator.load_actual_trips()
   integrated_data = integrator.integrate_with_actual_trips(
       merge_on=['Schedule Number', 'Trip Sequence'],
       merge_strategy='left'
   )
