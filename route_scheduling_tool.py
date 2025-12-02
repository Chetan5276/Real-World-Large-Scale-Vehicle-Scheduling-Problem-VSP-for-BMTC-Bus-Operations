import sys
import traceback
from pathlib import Path
import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Any
import logging
from datetime import datetime
import os
import chardet

# Determine current directory safely (works in Jupyter also)
if "__file__" in globals():
    current_dir = Path(__file__).parent
else:
    current_dir = Path(os.getcwd())

# ✅ Add project root directory (ts-vsp) to PYTHONPATH
project_root = current_dir.parent
sys.path.insert(0, str(project_root))

# Now imports will work
from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
from pipelines.data_integration_pipeline import ScheduleTripIntegrator
from pipelines.data_analytics_pipeline import (
    UtilizationAnalyzer,
    DistanceAnalyzer,
    RouteAnalyzer,
    ScheduleClassifier,
    VisualizationEngine,
    MultiDepotAnalyzer,
    DataAnalyticsPipeline
)
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_utils import (
    validate_data_quality,
    standardize_column_names,
    clean_text_columns,
    remove_depot_trips,
    print_data_statistics,
    get_schedule_trip_stats,
    handle_missing_stops,
    convert_time_columns,
    ensure_unique_trip_ids
)
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS


# Start Data Preprocessing Pipeline
preprocessor = ScheduleDataPreprocessor(DEFAULT_DATA_PATHS['active_form4'], DEFAULT_DATA_PATHS['gtfs_routes'], DEFAULT_DATA_PATHS['gtfs_trips'], DEFAULT_DATA_PATHS['gtfs_stop_times'], DEFAULT_DATA_PATHS['gtfs_stops'])

# Load Data
preprocessor.load_data()

# Generate Schedule Trip Master
schedule_trip_master = preprocessor.generate_schedule_trip_master_from_gtfs()

# Extract all route numbers
route_numbers = schedule_trip_master['Route Number'].unique()

# Filter by Depot and Schedule Type
filtered_df = preprocessor.filter_by_depot_and_schedule_type(
    depot_list='All',
    schedule_types='All'
)

# Get Unique Schedules
unique_schedules = preprocessor.get_unique_schedule_numbers(filtered_df)

# Get Common Schedules
common_schedules = preprocessor.get_common_schedules(unique_schedules)

# Filter Trip Data
trip_df = preprocessor.filter_trip_data(common_schedules)

# Add Depot and Schedule Type Information
schedule_trip_master = preprocessor.add_depot_schedule_info(trip_df)

# Remove columns 'start_lat', 'start_lon', 'end_lat', 'end_lon'
schedule_trip_master = schedule_trip_master.drop(columns=['start_lat', 'start_lon', 'end_lat', 'end_lon'])

# Filter by Route Number
k2_trips = preprocessor.filter_by_route_number(schedule_trip_master, route_prefix="K-2")

# Classify Schedules by Dedication
schedule_classifier = ScheduleClassifier(k2_trips)

# Get Dedicated and Non-Dedicated Schedules
dedicated_df, non_dedicated_df, summary_df = schedule_classifier.classify_by_dedication('K-2')

print("Summary: ", summary_df)