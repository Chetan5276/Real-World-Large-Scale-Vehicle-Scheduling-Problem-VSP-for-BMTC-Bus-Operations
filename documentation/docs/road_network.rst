Road Network Distance Engine
=============================

The Road Network Distance Engine provides accurate distance calculations using road network graphs instead of Haversine distances.

RoadNetworkDistanceEngine
--------------------------

.. autoclass:: pipelines.road_network_distance_pipeline.RoadNetworkDistanceEngine
   :members:
   :undoc-members:
   :show-inheritance:

Overview
--------

The Road Network Distance Engine replaces Haversine distance calculations with accurate road network-based distances:

- **Graph Loading**: Loads GraphML or pre-saved gpickle files
- **KD-Tree Mapping**: Fast nearest-node search for bus stops using scipy.spatial.cKDTree
- **Dijkstra Caching**: In-memory cache of shortest paths per start stop
- **Parquet Storage**: Efficient storage of trip and interlining distances

Features
--------

Lazy Graph Loading
~~~~~~~~~~~~~~~~~~

The engine supports lazy graph loading to avoid unnecessary memory usage:

.. code-block:: python

   # Don't load graph if distances are pre-computed
   engine = RoadNetworkDistanceEngine(load_graph=False)
   
   # Load graph only when needed
   engine = RoadNetworkDistanceEngine(load_graph=True)

Distance File Format
~~~~~~~~~~~~~~~~~~~~

**Trip Distances**: ``data/trip_distances/Depot-XX-Trip-Distances.parquet``

- Columns: ``Trip ID``, ``Start Stop ID``, ``End Stop ID``, ``Distance (km)``

**Interlining Distances**: ``data/interlining_distances/Depot-XX-Interlining-Distances.parquet``

- Matrix format with start/end stop IDs as index/columns
- Values are distances in kilometers

Usage Example
-------------

.. code-block:: python

   from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine

   # Initialize engine
   engine = RoadNetworkDistanceEngine(load_graph=True)

   # Map stops to nodes
   stop_to_node = engine.map_stops_to_nodes(trip_data)

   # Build distance cache (in-memory only)
   distance_cache = engine.build_distance_cache_in_memory(trip_data, stop_to_node)

   # Compute trip distances
   trip_distances = engine.compute_trip_distances(trip_data, stop_to_node, distance_cache)

   # Compute interlining matrix
   interlining_matrix = engine.compute_interlining_matrix(trip_data, stop_to_node, distance_cache)

   # Save distances
   engine.save_distance_files(trip_distances, interlining_matrix, depot_number="52")

   # Load existing distances
   trip_distances, interlining_matrix = engine.load_distance_files(depot_number="52")

Pre-computing Distances
-----------------------

Use the pre-computation script to compute distances for all depots:

.. code-block:: bash

   python precompute_distance_caches.py

This script:
- Processes all depots (excluding non-existent ones)
- Builds distance cache in memory
- Computes trip and interlining distances
- Saves results as parquet files

Integration with VSP Pipeline
-----------------------------

The VSP pipeline automatically uses the Road Network Distance Engine:

1. Checks for existing distance files first
2. Loads graph only if distances need to be computed
3. Uses in-memory cache for distance computations
4. Saves computed distances for future use

