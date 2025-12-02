"""
Road Network Distance Pipeline.

This module provides road network-based distance calculations using NetworkX graphs:
- Maps bus stops to nearest road network nodes using KD-tree
- Computes shortest-path distances using Dijkstra's algorithm
- Builds distance cache in memory (not saved to disk) for temporary computations
- Saves trip distances and interlining distance matrices as parquet files
- Loads existing distance files to avoid recomputation

Replaces Haversine distance calculations with actual road network distances.

Key Class:
    RoadNetworkDistanceEngine: Engine for road network distance calculations.
        Supports lazy graph loading and efficient distance caching.
"""

import os
import pickle
import logging
import numpy as np
import pandas as pd
import networkx as nx
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from tqdm import tqdm
from scipy.spatial import cKDTree

from .data_pipeline_config import TS_VSP_ROOT, ROAD_NETWORK_CONFIG

logger = logging.getLogger(__name__)


class RoadNetworkDistanceEngine:
    """
    Road Network Distance Engine.
    
    Computes accurate road network distances using NetworkX graphs:
    - Maps bus stops to nearest road network nodes using KD-tree
    - Cached Dijkstra distances per start stop (in-memory only)
    - Trip distances computation
    - Interlining distance matrix computation
    
    Features:
    - Lazy graph loading (load_graph parameter)
    - Efficient distance caching
    - Parquet file support for saving/loading distances
    - Fast nearest-node search using scipy.spatial.cKDTree
    
    Uses KD-Tree for fast nearest-node search and caching to avoid recomputation.
    """

    def __init__(self, 
                 graphml_path: Optional[str] = None,
                 weight: str = "length",
                 cache_dir: Optional[str] = None,
                 load_graph: bool = True):
        """
        Initialize Road Network Distance Engine.
        
        Args:
            graphml_path: Path to GraphML file. If None, uses config default.
            weight: Edge weight attribute for shortest path calculation. Default: "length"
            cache_dir: Directory for distance caches. If None, uses config default.
            load_graph: Whether to load the graph immediately. If False, graph will be loaded lazily when needed.
        """
        # Use config defaults if not provided
        if graphml_path is None:
            graphml_path = ROAD_NETWORK_CONFIG['graphml_path']
        if cache_dir is None:
            cache_dir = ROAD_NETWORK_CONFIG['cache_dir']
        
        self.graphml_path = Path(graphml_path)
        self.weight = weight
        self.cache_dir = Path(cache_dir)
        
        # Create cache directory if it doesn't exist (for temporary cache only)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        
        # Set up directories for trip and interlining distances
        self.trip_distances_dir = TS_VSP_ROOT / 'data' / 'trip_distances'
        self.interlining_distances_dir = TS_VSP_ROOT / 'data' / 'interlining_distances'
        self.distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'depot'
        self.route_distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route'
        self.trip_distances_dir.mkdir(parents=True, exist_ok=True)
        self.interlining_distances_dir.mkdir(parents=True, exist_ok=True)
        self.distance_matrix_dir.mkdir(parents=True, exist_ok=True)

        # Initialize graph-related attributes (will be loaded lazily if needed)
        self.G = None
        self.node_ids = None
        self.node_coords = None
        self.kdtree = None
        
        # Load graph if requested
        if load_graph:
            self._load_graph()
    
    def _load_graph(self):
        """Load graph and build KD-tree (lazy loading)."""
        if self.G is not None:
            return  # Already loaded
        
        # Determine gpickle path (same directory as GraphML)
        gpickle_path = self.graphml_path.parent / (self.graphml_path.stem + ".gpickle")
        
        # Try loading .gpickle first (faster)
        if gpickle_path.exists():
            logger.info(f"Fast-loading graph from {gpickle_path} ...")
            with open(gpickle_path, "rb") as f:
                self.G = pickle.load(f)
        else:
            # Load GraphML (slow first time only)
            logger.info(f"Loading graph from GraphML (slow): {self.graphml_path} ...")
            self.G = nx.read_graphml(str(self.graphml_path))
            
            # Convert to undirected
            self.G = self.G.to_undirected()
            
            # Save as gpickle for future fast loads
            logger.info(f"Saving graph as gpickle for future fast load: {gpickle_path}")
            with open(gpickle_path, "wb") as f:
                pickle.dump(self.G, f, protocol=pickle.HIGHEST_PROTOCOL)
        
        logger.info(f"Graph loaded: {self.G.number_of_nodes():,} nodes, "
                    f"{self.G.number_of_edges():,} edges.")
        
        # Build KD-tree for nearest node search
        logger.info("Building KD-tree for nearest node search...")
        self.node_ids = list(self.G.nodes())
        self.node_coords = np.array([
            [float(self.G.nodes[n].get("y", self.G.nodes[n].get("lat", 0))),
             float(self.G.nodes[n].get("x", self.G.nodes[n].get("lon", 0)))]
            for n in self.node_ids
        ])
        self.kdtree = cKDTree(self.node_coords)
        logger.info("KD-tree ready.")
    
    @staticmethod
    def check_route_distance_files_exist(route_number: Optional[str] = None) -> Tuple[bool, bool]:
        """
        Check if trip and interlining distance files exist without loading graph.
        
        Args:
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            Boolean indicating whether distance matrix file exists
        """
        distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route'

        # Call the static method directly (not through class name to avoid confusion)
        route_distance_matrix_path = RoadNetworkDistanceEngine._get_route_distance_file_paths_static(
            route_number=route_number,
            distance_matrix_dir=distance_matrix_dir
        )
        
        route_distance_matrix_exists = route_distance_matrix_path.exists() if route_distance_matrix_path else False
        
        return route_distance_matrix_exists

    @staticmethod
    def check_distance_files_exist(depot_number: Optional[str] = None) -> Tuple[bool, bool]:
        """
        Check if trip and interlining distance files exist without loading graph.
        
        Args:
            depot_number: Depot number (e.g., "52" or "08")
        
        Returns:
            Boolean indicating whether distance matrix file exists
        """
        distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'depot'

        # Call the static method directly (not through class name to avoid confusion)
        distance_matrix_path = RoadNetworkDistanceEngine._get_distance_file_paths_static(
            depot_number=depot_number,
            distance_matrix_dir=distance_matrix_dir
        )
        
        distance_matrix_exists = distance_matrix_path.exists() if distance_matrix_path else False
        
        return distance_matrix_exists
    
    @staticmethod
    def _get_route_distance_file_paths_static(route_number: Optional[str] = None,
                                       distance_matrix_dir: Optional[Path] = None) -> Path:
        """
        Get route distance matrix file path (static method).
        
        Args:
            route_number: Route number (e.g., "K-2" or "2")
        """
        if distance_matrix_dir is None:
            distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route'
        route_clean = str(route_number)
        distance_matrix_path = Path(distance_matrix_dir) / f"Route-{route_clean}-Distance-Matrix.csv"
        return distance_matrix_path

    @staticmethod
    def _get_distance_file_paths_static(depot_number: Optional[str] = None,
                                       route_number: Optional[str] = None,
                                       distance_matrix_dir: Optional[Path] = None) -> Tuple[Path, Path, Path]:
        """
        Get trip distances and interlining distances file paths for depot or route (static method).
        
        Args:
            depot_number: Depot number (e.g., "52" or "08")
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            Tuple of (trip_distances_path, interlining_distances_path)
        """
        if distance_matrix_dir is None:
            distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'depot'
        if depot_number:
            depot_num = str(depot_number).lstrip("0") or "0"
            depot_formatted = depot_num.zfill(2)
            distance_matrix_path = Path(distance_matrix_dir) / f"Depot-{depot_formatted}-Distance-Matrix.parquet"
        elif route_number:
            distance_matrix_dir = TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route'
            route_clean = str(route_number)#.replace("-", "").replace("_", "").replace(" ", "")
            distance_matrix_path = Path(distance_matrix_dir) / f"Route-{route_clean}-Distance-Matrix.csv"
        else:
            distance_matrix_path = Path(distance_matrix_dir) / "Distance-Matrix.parquet"
        return distance_matrix_path
    
    def get_distance_file_paths(self, depot_number: Optional[str] = None, 
                                route_number: Optional[str] = None) -> Path:
        """
        Get distance matrix file path for depot or route (instance method).
        
        Args:
            depot_number: Depot number (e.g., "52" or "08")
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            Path of distance matrix file
        """
        return RoadNetworkDistanceEngine._get_distance_file_paths_static(
            depot_number=depot_number,
            route_number=route_number,
            distance_matrix_dir=self.distance_matrix_dir
        )

    def map_stops_to_nodes(self, trips_df: pd.DataFrame) -> Dict[str, str]:
        """
        Map each Start/End Bus Stop ID to nearest graph node using KD-tree.
        
        Args:
            trips_df: DataFrame with columns:
                - Start Bus Stop ID, End Bus Stop ID
                - start_lat, start_lon, end_lat, end_lon
        
        Returns:
            Dictionary mapping stop_id to graph node_id
        """
        # Ensure graph is loaded
        if self.G is None:
            self._load_graph()
        
        trips_df = trips_df.copy()
        
        # Ensure coordinate columns are float
        for col in ["start_lat", "start_lon", "end_lat", "end_lon"]:
            if col in trips_df.columns:
                trips_df.loc[:, col] = trips_df[col].astype(float)
        
        logger.info("Extracting stop coordinates...")
        
        stop_coords = {}
        for _, row in trips_df.iterrows():
            start_id = str(row.get("Start Bus Stop ID", ""))
            end_id = str(row.get("End Bus Stop ID", ""))
            
            if start_id and pd.notna(row.get("start_lat")):
                stop_coords[start_id] = (row["start_lat"], row["start_lon"])
            if end_id and pd.notna(row.get("end_lat")):
                stop_coords[end_id] = (row["end_lat"], row["end_lon"])
        
        if not stop_coords:
            logger.warning("No stop coordinates found in trips_df")
            return {}
        
        stop_points = np.array([[lat, lon] for lat, lon in stop_coords.values()])
        
        logger.info("KD-tree nearest-node search (vectorized)...")
        _, idxs = self.kdtree.query(stop_points, k=1)
        
        stop_to_node = {
            stop_id: self.node_ids[i] for stop_id, i in zip(stop_coords.keys(), idxs)
        }
        
        logger.info(f"Mapped {len(stop_to_node)} stops to graph nodes")
        return stop_to_node

    def build_distance_cache_in_memory(self, 
                                      trips_df: pd.DataFrame,
                                      stop_to_node: Dict[str, str]) -> Dict:
        """
        Build Dijkstra cache in memory only (not saved to disk).
        Used temporarily for distance computations.
        
        Args:
            trips_df: DataFrame with trip data
            stop_to_node: Dictionary mapping stop_id to node_id
        
        Returns:
            Distance cache dictionary (in memory only)
        """
        distance_cache = {}
        
        # Find unique start stops that need computation
        unique_stops = sorted(
            set(trips_df["Start Bus Stop ID"].unique()) |
            set(trips_df["End Bus Stop ID"].unique())
        )

        logger.info(f"Computing distances for {len(unique_stops)} unique stops...")
        
        # Compute distances for each start stop
        for stop in tqdm(unique_stops, desc="Building Dijkstra trees"):
            stop_node = stop_to_node.get(stop)
            if stop_node is None or stop_node not in self.G.nodes:
                logger.warning(f"Stop {stop} not mapped to valid graph node")
                continue
            
            # Compute shortest-path tree using Dijkstra
            try:
                dist_dict = nx.single_source_dijkstra_path_length(
                    self.G, stop_node, weight=self.weight
                )
                distance_cache[stop] = dist_dict
            except Exception as e:
                logger.error(f"Error computing distances for stop {stop}: {e}")
                continue
        
        logger.info(f"Distance cache built with {len(distance_cache)} stops (in memory only)")
        return distance_cache

    def compute_trip_distances(self, 
                               trips_df: pd.DataFrame,
                               stop_to_node: Dict[str, str],
                               distance_cache: Dict) -> pd.DataFrame:
        """
        Look up trip distances using distance_cache.
        Converts distances from meters to kilometers.
        
        Args:
            trips_df: DataFrame with trip data
            stop_to_node: Dictionary mapping stop_id to node_id
            distance_cache: Dictionary of cached distances
        
        Returns:
            DataFrame with "Trip Distance (km)" column added
        """
        trips_df = trips_df.copy()
        dists = []
        
        for _, row in trips_df.iterrows():
            s = row["Start Bus Stop ID"]
            e = row["End Bus Stop ID"]
            end_node = stop_to_node.get(e)
            
            if s in distance_cache and end_node is not None:
                # Get distance in meters, convert to km
                dist_m = distance_cache[s].get(end_node, np.nan)
                dist_km = dist_m / 1000.0 if not np.isnan(dist_m) else np.nan
            else:
                dist_km = np.nan
            
            dists.append(dist_km)
        
        trips_df["Trip Distance (km)"] = dists
        logger.info(f"Computed trip distances for {len(trips_df)} trips")
        return trips_df

    def compute_interlining_matrix(self, 
                                   trips_df: pd.DataFrame,
                                   stop_to_node: Dict[str, str],
                                   distance_cache: Dict,
                                   start_col: str = "Start Bus Stop ID",
                                   end_col: str = "End Bus Stop ID") -> pd.DataFrame:
        """
        Build interlining distance matrix between all (End Stop, Start Stop).
        Converts distances from meters to kilometers.
        
        Args:
            trips_df: DataFrame with trip data
            stop_to_node: Dictionary mapping stop_id to node_id
            distance_cache: Dictionary of cached distances
            start_col: Column name for start stops
            end_col: Column name for end stops
        
        Returns:
            DataFrame with interlining distances (km) indexed by end stops, columns are start stops
        """
        trips_df = trips_df.copy()
        
        start_stops = list(trips_df[start_col].unique())
        end_stops = list(trips_df[end_col].unique())
        
        logger.info(f"{len(start_stops)} start stops, {len(end_stops)} end stops.")
        
        end_stop_to_node = {s: stop_to_node.get(s) for s in end_stops}
        col_dict = {}
        
        for start in tqdm(start_stops, desc="Building interlining columns"):
            if start not in distance_cache:
                col_dict[start] = {end: np.nan for end in end_stops}
                continue
            
            dist_map = distance_cache[start]
            
            # Convert distances from meters to kilometers
            col_dict[start] = {
                end: (dist_map.get(end_stop_to_node[end], np.nan) / 1000.0 
                      if not np.isnan(dist_map.get(end_stop_to_node[end], np.nan)) 
                      else np.nan)
                for end in end_stops
            }
        
        inter_df = pd.DataFrame.from_dict(col_dict, orient="columns", dtype=float)
        inter_df.index = end_stops
        
        logger.info(f"Computed interlining matrix: {inter_df.shape[0]} x {inter_df.shape[1]}")
        return inter_df

    def compute_distance_matrix(self, trip_data: pd.DataFrame, stop_to_node: Dict[str, str], distance_cache: Dict) -> pd.DataFrame:
        """
        Compute distance matrix between all unique stops from trip data and distance cache.
        
        Args:
            trip_data: DataFrame with trip data
            stop_to_node: Dictionary mapping stop_id to node_id
            distance_cache: Dictionary of cached distances (keyed by stop_id, values are dicts of node_id -> distance_m)
        
        Returns:
            DataFrame with distance matrix (distances in km)
        """
        
        # Collect all stops
        all_stops = sorted(
            set(trip_data['Start Bus Stop ID'].unique()) |
            set(trip_data['End Bus Stop ID'].unique())
        )

        # Initialize matrix with +inf
        n = len(all_stops)
        distance_matrix = np.full((n, n), np.inf)

        # Fill diagonal with zero
        np.fill_diagonal(distance_matrix, 0.0)

        # Fill distances from cache
        for i, stop1 in enumerate(all_stops):
            stop1_node = stop_to_node.get(stop1)
            if stop1_node is None or stop1 not in distance_cache:
                continue
            
            cache_dict = distance_cache[stop1]  # This is node_id -> distance_m
            
            for j, stop2 in enumerate(all_stops):
                if i == j:
                    continue
                
                stop2_node = stop_to_node.get(stop2)
                if stop2_node is None:
                    continue
                
                # Get distance in meters from cache, convert to km
                dist_m = cache_dict.get(stop2_node, np.inf)
                if dist_m is None or np.isnan(dist_m):
                    dist_km = np.inf
                else:
                    dist_km = dist_m / 1000.0  # Convert meters to km
                
                distance_matrix[i, j] = dist_km

        return pd.DataFrame(distance_matrix, index=all_stops, columns=all_stops)

    def get_distance_file_paths(self, depot_number: Optional[str] = None, 
                                route_number: Optional[str] = None) -> Path:
        """
        Get trip distances and interlining distances file paths for depot or route.
        
        Args:
            depot_number: Depot number (e.g., "52" or "08")
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            Path of distance matrix file
        """
        if depot_number:
            depot_num = str(depot_number).lstrip("0") or "0"
            depot_formatted = depot_num.zfill(2)
            distance_matrix_path = self.distance_matrix_dir / f"Depot-{depot_formatted}-Distance-Matrix.parquet"
        elif route_number:
            route_clean = str(route_number)#.replace("-", "").replace("_", "").replace(" ", "")
            distance_matrix_path = self.route_distance_matrix_dir / f"Route-{route_clean}-Distance-Matrix.csv"
        else:
            distance_matrix_path = self.distance_matrix_dir / "Distance-Matrix.parquet"
        return distance_matrix_path

    def load_distance_files(self, depot_number: Optional[str] = None,
                            route_number: Optional[str] = None) -> Optional[pd.DataFrame]:
        """
        Load distance matrix from parquet file.
        
        Args:
            depot_number: Depot number (e.g., "52" or "08")
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            DataFrame with distance matrix (index and columns are stop IDs) or None if file doesn't exist
        """
        
        distance_matrix_path = self.get_distance_file_paths(depot_number, route_number)
        logger.debug(f"Loading distance matrix from: {distance_matrix_path}")
        
        distance_matrix = None
        if distance_matrix_path.exists():
            try:
                distance_matrix = pd.read_parquet(distance_matrix_path)
                # When saved with index=True, parquet preserves the index
                # Ensure the index contains stop IDs (should be the case if saved correctly)
                logger.info(f"Loaded distance matrix from {distance_matrix_path}: {distance_matrix.shape[0]} x {distance_matrix.shape[1]} stops")
            except Exception as e:
                logger.error(f"Error loading distance matrix from {distance_matrix_path}: {e}")
        
        return distance_matrix

    def save_distance_matrix(self, distance_matrix: pd.DataFrame,
                           depot_number: Optional[str] = None,
                           route_number: Optional[str] = None) -> Path:
        """
        Save distance matrix to parquet file.
        
        Args:
            distance_matrix: DataFrame with distance matrix (index and columns are stop IDs)
            depot_number: Depot number (e.g., "52" or "08")
            route_number: Route number (e.g., "K-2" or "2")
        
        Returns:
            Path of distance matrix file
        """
        distance_matrix_path = self.get_distance_file_paths(depot_number, route_number)
        if depot_number:
            try:
                # Save with index=True to preserve stop IDs as index and columns
                distance_matrix.to_parquet(distance_matrix_path, index=True, engine='pyarrow')
                logger.info(f"Saved distance matrix to {distance_matrix_path}")
            except ImportError:
                # Fallback to fastparquet if pyarrow not available
                try:
                    distance_matrix.to_parquet(str(distance_matrix_path), index=True, engine='fastparquet')
                    logger.info(f"Saved distance matrix to {distance_matrix_path} (using fastparquet)")
                except ImportError:
                    logger.error("Neither pyarrow nor fastparquet available. Cannot save parquet files.")
                    raise
        elif route_number:
            try:
                distance_matrix.to_csv(distance_matrix_path, index=False)
                logger.info(f"Saved distance matrix to {distance_matrix_path}")
            except Exception as e:
                logger.error(f"Error saving distance matrix to {distance_matrix_path}: {e}")
                raise
        else:
            distance_matrix.to_parquet(distance_matrix_path, index=True, engine='pyarrow')
            logger.info(f"Saved distance matrix to {distance_matrix_path}")
        
        
        return distance_matrix_path

    def compute_distances_for_depot(self, 
                                    trips_df: pd.DataFrame,
                                    depot_number: str,
                                    use_existing_files: bool = True,
                                    save_files: bool = True) -> pd.DataFrame:
        """
        Compute distance matrix for a depot.
        Checks for existing distance files first, otherwise computes and saves them.
        
        Args:
            trips_df: DataFrame with trip data
            depot_number: Depot number (e.g., "52" or "08")
            use_existing_files: Whether to load existing distance files if available
            save_files: Whether to save computed distance matrix to parquet file
        
        Returns:
            DataFrame with distance matrix
        """
        # Check for existing distance files
        if use_existing_files:
            distance_matrix = self.load_distance_files(depot_number=depot_number)
            if distance_matrix is not None:
                logger.info(f"Using existing distance matrix for Depot-{depot_number}")
                return distance_matrix
        
        # Need to compute distance matrix
        logger.info(f"Computing distance matrix for Depot-{depot_number}...")
        
        # Map stops to nodes
        stop_to_node = self.map_stops_to_nodes(trips_df)
        
        # Build distance cache in memory (not saved)
        distance_cache = self.build_distance_cache_in_memory(trips_df, stop_to_node)
        # Compute distance matrix
        distance_matrix = self.compute_distance_matrix(trips_df, stop_to_node, distance_cache)
        
        # Save distance matrix if requested
        if save_files:
            self.save_distance_matrix(distance_matrix, depot_number=depot_number)
        
        return distance_matrix

    def compute_distances_for_route(self, 
                                    trips_df: pd.DataFrame,
                                    route_number: str,
                                    use_existing_files: bool = True,
                                    save_files: bool = True) -> pd.DataFrame:
        """
        Compute distance matrix for a route.
        Checks for existing distance files first, otherwise computes and saves them.
        
        Args:
            trips_df: DataFrame with trip data
            route_number: Route number (e.g., "K-2" or "2")
            use_existing_files: Whether to load existing distance files if available
            
            save_files: Whether to save computed distance matrix to parquet file
        
        Returns:
            DataFrame with distance matrix
        """
        # Check for existing distance files
        if use_existing_files:
            distance_matrix = self.load_distance_files(route_number=route_number)
            if distance_matrix is not None:
                logger.info(f"Using existing distance matrix for Route-{route_number}")
                return distance_matrix
        
        # Need to compute distance matrix
        logger.info(f"Computing distance matrix for Route-{route_number}...")
        
        # Map stops to nodes
        stop_to_node = self.map_stops_to_nodes(trips_df)
        
        # Build distance cache in memory (not saved)
        distance_cache = self.build_distance_cache_in_memory(trips_df, stop_to_node)
        
        # Compute distance matrix
        distance_matrix = self.compute_distance_matrix(trips_df, stop_to_node, distance_cache)
        
        # Save distance matrix if requested
        if save_files:
            self.save_distance_matrix(distance_matrix, route_number=route_number)
        
        return distance_matrix

