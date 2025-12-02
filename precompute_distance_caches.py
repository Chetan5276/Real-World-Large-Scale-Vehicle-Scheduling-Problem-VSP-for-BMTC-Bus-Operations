"""
Pre-compute Trip Distances and Interlining Distances for All Depots.

This script pre-computes and saves trip distances and interlining distance matrices
for all depots (except non-existent depots) to speed up VSP optimization.

Output files are saved as parquet format:
- Trip distances: data/trip_distances/Depot-XX-Trip-Distances.parquet
- Interlining distances: data/interlining_distances/Depot-XX-Interlining-Distances.parquet
"""

import sys
import logging
from pathlib import Path
import pandas as pd
import networkx as nx
from tqdm import tqdm

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
from pipelines.road_network_distance_pipeline import RoadNetworkDistanceEngine
from pipelines.data_pipeline_config import (
    DEFAULT_DATA_PATHS,
    VSP_NON_EXISTENT_DEPOTS,
    ROAD_NETWORK_CONFIG
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def get_all_depots(exclude_non_existent=True):
    """
    Get list of all depot names, excluding non-existent depots.
    
    Args:
        exclude_non_existent: If True, exclude depots in VSP_NON_EXISTENT_DEPOTS
    
    Returns:
        List of depot names (e.g., ["Depot-08", "Depot-17", ...])
    """
    # Generate all possible depot numbers (1-52)
    all_depots = [f"Depot-{i:02d}" for i in range(1, 53)]
    
    if exclude_non_existent:
        # Remove non-existent depots
        non_existent = set(VSP_NON_EXISTENT_DEPOTS)
        all_depots = [d for d in all_depots if d not in non_existent]
    
    return all_depots


def precompute_depot_distances(depot_name, preprocessor, schedule_trip_master, road_engine, 
                                distance_matrix_dir):
    """
    Pre-compute trip distances and interlining distances for a single depot.
    
    Args:
        depot_name: Depot name (e.g., "Depot-08")
        preprocessor: ScheduleDataPreprocessor instance
        schedule_trip_master: DataFrame with schedule trip master data (includes location info)
        road_engine: RoadNetworkDistanceEngine instance
        trip_distances_dir: Path to trip distances output directory
        interlining_distances_dir: Path to interlining distances output directory
        distance_matrix_dir: Path to distance matrix output directory
    Returns:
        True if successful, False otherwise
    """
    try:
        logger.info(f"Processing {depot_name}...")
        
        # Step 1: Filter Form IV data by depot and schedule type to get schedules
        filtered_df = preprocessor.filter_by_depot_and_schedule_type(
            depot_list=[depot_name],
            schedule_types='All'
        )
        
        if filtered_df is None or filtered_df.empty:
            logger.warning(f"No Form IV data found for {depot_name}. Skipping.")
            return False
        
        # Step 2: Get unique schedules from filtered Form IV data
        unique_schedules = preprocessor.get_unique_schedule_numbers(filtered_df)
        
        if not unique_schedules:
            logger.warning(f"{depot_name}: No unique schedules found. Skipping.")
            return False
        
        # Step 3: Get common schedules (schedules that exist in both Form IV and schedule_trip_master)
        common_schedules = preprocessor.get_common_schedules(unique_schedules)
        
        if not common_schedules:
            logger.warning(f"{depot_name}: No common schedules found. Skipping.")
            return False
        
        # Step 4: Filter schedule_trip_master by common schedules (this has location info)
        depot_trip_data = preprocessor.filter_trip_data(common_schedules)
        
        if depot_trip_data is None or depot_trip_data.empty:
            logger.warning(f"{depot_name}: No trip data after filtering. Skipping.")
            return False
        
        # Step 5: Add depot and schedule info from Form IV data
        depot_trip_data = preprocessor.add_depot_schedule_info(depot_trip_data)
        
        # Check if coordinates are available
        required_coords = ['start_lat', 'start_lon', 'end_lat', 'end_lon']
        missing_coords = [c for c in required_coords if c not in depot_trip_data.columns]
        
        if missing_coords:
            logger.warning(f"{depot_name}: Missing coordinate columns {missing_coords}. Skipping.")
            return False
        
        # Extract depot number for file naming
        depot_number = depot_name.split("-")[-1].lstrip("0") or "0"
        depot_num_formatted = depot_number.zfill(2)
        
        # Map stops to nodes
        logger.info(f"{depot_name}: Mapping stops to road network nodes...")
        stop_to_node = road_engine.map_stops_to_nodes(depot_trip_data)
        
        if not stop_to_node:
            logger.warning(f"{depot_name}: No stops mapped to nodes. Skipping.")
            return False
        
        # Build distance cache in memory only (not saved to disk)
        logger.info(f"{depot_name}: Building distance cache in memory for computations...")

        distance_cache = road_engine.build_distance_cache_in_memory(
            depot_trip_data,
            stop_to_node
        )
        
        if not distance_cache:
            logger.warning(f"{depot_name}: Failed to build distance cache. Skipping.")
            return False
        
        """
        # Compute trip distances
        logger.info(f"{depot_name}: Computing trip distances...")
        trip_distances_df = road_engine.compute_trip_distances(
            depot_trip_data,
            stop_to_node,
            distance_cache
        )
        
        # Save trip distances as parquet
        trip_distances_filename = f"Depot-{depot_num_formatted}-Trip-Distances.parquet"
        trip_distances_path = trip_distances_dir / trip_distances_filename
        try:
            trip_distances_df.to_parquet(trip_distances_path, index=False, engine='pyarrow')
        except ImportError:
            # Fallback to fastparquet if pyarrow not available
            try:
                trip_distances_df.to_parquet(str(trip_distances_path), index=False, engine='fastparquet')
            except ImportError:
                logger.error(f"{depot_name}: Neither pyarrow nor fastparquet available. Cannot save parquet files.")
                return False
        logger.info(f"{depot_name}: Trip distances saved to {trip_distances_path}")
        logger.info(f"{depot_name}: Trip distances computed for {len(trip_distances_df)} trips")
        
        # Compute interlining distance matrix
        logger.info(f"{depot_name}: Computing interlining distance matrix...")
        interlining_matrix = road_engine.compute_interlining_matrix(
            depot_trip_data,
            stop_to_node,
            distance_cache
        )
        
        # Save interlining distances as parquet
        interlining_filename = f"Depot-{depot_num_formatted}-Interlining-Distances.parquet"
        interlining_path = interlining_distances_dir / interlining_filename
        try:
            interlining_matrix.to_parquet(interlining_path, engine='pyarrow')
        except ImportError:
            # Fallback to fastparquet if pyarrow not available
            try:
                interlining_matrix.to_parquet(str(interlining_path), engine='fastparquet')
            except ImportError:
                logger.error(f"{depot_name}: Neither pyarrow nor fastparquet available. Cannot save parquet files.")
                return False
        logger.info(f"{depot_name}: Interlining distances saved to {interlining_path}")
        logger.info(f"{depot_name}: Interlining matrix size: {interlining_matrix.shape[0]} x {interlining_matrix.shape[1]}")"""
        
        # Compute distance matrix
        logger.info(f"{depot_name}: Computing distance matrix...")
        distance_matrix = road_engine.compute_distance_matrix(
            depot_trip_data,
            stop_to_node,
            distance_cache
        )
        
        # Save distance matrix as parquet
        distance_matrix_filename = f"Depot-{depot_num_formatted}-Distance-Matrix.parquet"
        distance_matrix_path = distance_matrix_dir / distance_matrix_filename
        try:
            distance_matrix.to_parquet(distance_matrix_path, engine='pyarrow')
        except ImportError:
            # Fallback to fastparquet if pyarrow not available
            try:
                distance_matrix.to_parquet(str(distance_matrix_path), engine='fastparquet')
            except ImportError:
                logger.error(f"{depot_name}: Neither pyarrow nor fastparquet available. Cannot save parquet files.")
                return False
        logger.info(f"{depot_name}: Distance matrix saved to {distance_matrix_path}")
        logger.info(f"{depot_name}: Distance matrix size: {distance_matrix.shape[0]} x {distance_matrix.shape[1]}")
        
        return True
            
    except Exception as e:
        logger.error(f"{depot_name}: Error processing depot - {e}", exc_info=True)
        return False


def main():
    """
    Main function to pre-compute trip distances and interlining distances for all depots.
    """
    logger.info("=" * 70)
    logger.info("Pre-computing Trip Distances and Interlining Distances for All Depots")
    logger.info("=" * 70)
    
    # Get project root and create output directories
    project_root = Path(__file__).parent
    #trip_distances_dir = project_root / 'data' / 'trip_distances'
    #interlining_distances_dir = project_root / 'data' / 'interlining_distances'
    distance_matrix_dir = project_root / 'data' / 'distance_matrices'
    
    # Create directories if they don't exist
    #trip_distances_dir.mkdir(parents=True, exist_ok=True)
    #interlining_distances_dir.mkdir(parents=True, exist_ok=True)
    distance_matrix_dir.mkdir(parents=True, exist_ok=True)

    #logger.info(f"Trip distances directory: {trip_distances_dir}")
    #logger.info(f"Interlining distances directory: {interlining_distances_dir}")
    logger.info(f"Distance matrix directory: {distance_matrix_dir}")

    # Initialize preprocessor
    logger.info("Initializing data preprocessor...")
    preprocessor = ScheduleDataPreprocessor(
        DEFAULT_DATA_PATHS['active_form4'],
        DEFAULT_DATA_PATHS['gtfs_routes'],
        DEFAULT_DATA_PATHS['gtfs_trips'],
        DEFAULT_DATA_PATHS['gtfs_stop_times'],
        DEFAULT_DATA_PATHS['gtfs_stops']
    )
    
    # Load data
    logger.info("Loading schedule data...")
    preprocessor.load_data()

    # Generate schedule trip master
    logger.info("Generating schedule trip master...")
    schedule_trip_master = preprocessor.generate_schedule_trip_master_from_gtfs()
    
    # Initialize road network distance engine
    logger.info("Initializing road network distance engine...")
    try:
        road_engine = RoadNetworkDistanceEngine()
    except Exception as e:
        logger.error(f"Failed to initialize road network engine: {e}", exc_info=True)
        return 1
    
    # Get all depots (excluding non-existent)
    all_depots = get_all_depots(exclude_non_existent=True)
    logger.info(f"Found {len(all_depots)} depots to process (excluding non-existent depots)")
    logger.info(f"Non-existent depots excluded: {VSP_NON_EXISTENT_DEPOTS}")
    
    # Process each depot
    successful = 0
    failed = 0
    skipped = 0
    
    for depot_name in all_depots:
        result = precompute_depot_distances(
            depot_name,
            preprocessor,
            schedule_trip_master,
            road_engine,
            #trip_distances_dir,
            #interlining_distances_dir,
            distance_matrix_dir
        )
        
        if result:
            successful += 1
        else:
            # Check if it was skipped (no data) or failed (error)
            # We'll count as skipped if no data, failed if error occurred
            skipped += 1
    
    # Summary
    logger.info("=" * 70)
    logger.info("Pre-computation Summary")
    logger.info("=" * 70)
    logger.info(f"Total depots processed: {len(all_depots)}")
    logger.info(f"Successfully computed: {successful}")
    logger.info(f"Skipped (no data): {skipped}")
    logger.info(f"Failed: {failed}")
    #logger.info(f"Trip distances directory: {trip_distances_dir}")
    #logger.info(f"Interlining distances directory: {interlining_distances_dir}")
    logger.info(f"Distance matrix directory: {distance_matrix_dir}")
    logger.info("=" * 70)
    
    return 0 if successful > 0 else 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)

