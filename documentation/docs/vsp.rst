Vehicle Scheduling Problem (VSP) Pipeline
==========================================

The Vehicle Scheduling Problem (VSP) pipeline optimizes vehicle assignments to trips using network flow formulation.

Overview
--------

The VSP pipeline consists of two main classes:

- **VSPSolver**: Core VSP solver using pyscipopt
- **VehicleSchedulingPipeline**: Complete VSP pipeline with multi-depot support

VSPSolver
---------

.. autoclass:: pipelines.vehicle_scheduling_pipeline.VSPSolver
   :members:
   :undoc-members:
   :show-inheritance:

VehicleSchedulingPipeline
--------------------------

.. autoclass:: pipelines.vehicle_scheduling_pipeline.VehicleSchedulingPipeline
   :members:
   :undoc-members:
   :show-inheritance:

VSP Versions
------------

Version 1: Minimize Cost
~~~~~~~~~~~~~~~~~~~~~~~~

- **Objective**: Minimize total cost (operating cost + fixed cost)
- **Constraints**: All trips must be served, circulation constraints
- **Fleet Size**: Fixed

Version 2: Maximize Trip Kilometers - Minimize Interlining
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- **Objective**: Maximize trip kilometers minus interlining distance
- **Constraints**: Fleet size constraint, trips can be dropped
- **Fleet Size**: Configurable multiplier (default: 1.0 = no additional vehicles)

Network Arc Generation
-----------------------

The VSP solver generates the following types of arcs:

1. **Trip Arcs**: Connect trip start to trip end (must be covered in Version 1)
2. **Deadhead Arcs**: Connect trip end to next trip start
3. **Pull-out Arcs**: Connect depot to first trip start
4. **Pull-in Arcs**: Connect last trip end to depot
5. **Circulation Arcs**: Connect depot source to depot sink (Version 1)

Distance Calculations
----------------------

The VSP pipeline uses the Road Network Distance Engine for accurate distance calculations:

- Checks for pre-computed distance files first
- Loads graph only if distances need to be computed
- Uses in-memory cache for distance computations
- Saves computed distances as parquet files

Usage Example
-------------

.. code-block:: python

   from pipelines.vehicle_scheduling_pipeline import VehicleSchedulingPipeline

   vsp_pipeline = VehicleSchedulingPipeline(
       trip_data=processed_data,
       depot_coordinates={"Depot-52": (13.15723, 77.65873)},
       fleet_sizes={"Depot-52": 8},
       version=2
   )

   results = vsp_pipeline.solve_for_depot("Depot-52")

Output Files
------------

The VSP pipeline generates the following output files:

- ``vehicle_schedules_*.csv``: Vehicle schedules with trip assignments
- ``vehicle_paths_details_*.csv``: Detailed vehicle paths
- ``vsp_summary_*.csv``: Optimization summary (trips served, distances, etc.)
- ``depot_results_*.csv``: Depot-level results
- ``vehicle_gantt_*.html``: Interactive Gantt chart visualization
