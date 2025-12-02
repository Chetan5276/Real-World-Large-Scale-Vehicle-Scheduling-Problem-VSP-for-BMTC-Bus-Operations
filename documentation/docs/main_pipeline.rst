Main Data Pipeline
===================

The main data pipeline provides a unified interface for end-to-end workflows.

ScheduleTripDataPipeline
-------------------------

.. autoclass:: pipelines.main_data_pipeline.ScheduleTripDataPipeline
   :members:
   :undoc-members:
   :show-inheritance:

Usage Example
-------------

.. code-block:: python

   from pipelines.main_data_pipeline import ScheduleTripDataPipeline
   from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS

   # Initialize pipeline
   pipeline = ScheduleTripDataPipeline(**DEFAULT_DATA_PATHS)

   # Preprocess schedule data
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

Complete Workflow
-----------------

.. code-block:: python

   # Run complete pipeline
   result = pipeline.run_complete_pipeline(
       depot_list=["Depot-52"],
       schedule_types=["General Shift"],
       integrate_actual_trips=False
   )
