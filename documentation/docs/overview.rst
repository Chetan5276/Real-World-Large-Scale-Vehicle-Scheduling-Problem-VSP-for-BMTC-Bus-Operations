Overview
========

The Transport Stack Vehicle Scheduling Pipeline (ts-vsp) provides a comprehensive solution for processing transit schedule and trip data and optimizing vehicle assignments using network flow formulation.

Architecture
------------

The pipeline system consists of five main components:

1. **Data Preprocessing Pipeline** (`data_preprocessing_pipeline`)
   - Loads Active Form IV schedule data
   - Generates Schedule Trip Master from GTFS files
   - Cleans and filters data by depot, schedule type, and route
   - Adds location information from GTFS stops

2. **Data Integration Pipeline** (`data_integration_pipeline`)
   - Integrates schedule data with actual trip data
   - Merges performance metrics with schedule information
   - Classifies schedules by route dedication

3. **Road Network Distance Pipeline** (`road_network_distance_pipeline`)
   - Maps bus stops to nearest road network nodes using KD-tree
   - Computes shortest-path distances using Dijkstra's algorithm
   - Builds distance cache in memory (not saved to disk)
   - Saves trip and interlining distances as parquet files
   - Loads existing distance files to avoid recomputation

4. **Vehicle Scheduling Problem (VSP) Pipeline** (`vehicle_scheduling_pipeline`)
   - Optimizes vehicle assignments to trips using network flow formulation
   - Multi-depot vehicle scheduling support
   - Two optimization versions:
     - Version 1: Minimize total cost with all trips served
     - Version 2: Maximize trip kilometers minus interlining distance (trips can be dropped)
   - Vehicle schedule construction and visualization
   - Accurate vehicle tracking and unused vehicle reporting

5. **Main Data Pipeline** (`main_data_pipeline`)
   - Unified interface for all pipeline operations
   - End-to-end workflow management
   - Integration with VSP optimization

Data Flow
---------

::

   GTFS Files + Active Form IV
           ↓
   Data Preprocessing Pipeline
           ↓
   Schedule Trip Master
           ↓
   Road Network Distance Engine
           ↓
   Distance Matrices (Trip + Interlining)
           ↓
   VSP Solver
           ↓
   Vehicle Schedules

Key Concepts
------------

Road Network Distances
~~~~~~~~~~~~~~~~~~~~~~

The pipeline uses road network graphs (NetworkX) instead of Haversine distances for accurate distance calculations:

- **Graph Loading**: Loads GraphML or pre-saved gpickle files
- **KD-Tree Mapping**: Fast nearest-node search for bus stops
- **Dijkstra Caching**: In-memory cache of shortest paths per start stop
- **Parquet Storage**: Efficient storage of trip and interlining distances

VSP Optimization
~~~~~~~~~~~~~~~~

The Vehicle Scheduling Problem is formulated as a network flow problem:

- **Nodes**: Trips, depot source/sink, circulation nodes
- **Arcs**: Trip arcs, deadhead arcs, pull-out/in arcs, circulation arcs
- **Constraints**: Flow conservation, fleet size, trip coverage (Version 1)
- **Objective**: Minimize cost (Version 1) or maximize trip km - interlining km (Version 2)

Version Differences
~~~~~~~~~~~~~~~~~~~

+------------------+------------------+------------------+
| Feature          | Version 1        | Version 2        |
+==================+==================+==================+
| Objective        | Minimize cost    | Maximize trip km |
|                  |                  | - interlining km |
+------------------+------------------+------------------+
| Trip Coverage    | All trips served | Trips can be     |
|                  |                  | dropped          |
+------------------+------------------+------------------+
| Fleet Size       | Fixed            | Configurable     |
|                  |                  | multiplier       |
+------------------+------------------+------------------+
| Constraints      | Circulation      | Fleet size       |
|                  | constraints      | constraint       |
+------------------+------------------+------------------+
