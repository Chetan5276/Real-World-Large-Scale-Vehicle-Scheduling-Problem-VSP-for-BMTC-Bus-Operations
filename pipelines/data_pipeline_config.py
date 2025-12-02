"""
Data Pipeline Configuration.

Configuration file for data preprocessing and integration pipeline.
Uses relative paths from ts-vsp root directory.
"""

from pathlib import Path

# Get ts-vsp root directory (parent of pipelines directory)
TS_VSP_ROOT = Path(__file__).parent.parent

# Default data paths (relative to ts-vsp root)
DEFAULT_DATA_PATHS = {
    'active_form4': str(TS_VSP_ROOT / 'data' / 'Active Form IV (3).xlsx'),
    'gtfs_routes': str(TS_VSP_ROOT / 'data' / 'GTFS' / 'routes.txt'),
    'gtfs_trips': str(TS_VSP_ROOT / 'data' / 'GTFS' / 'trips.txt'),
    'gtfs_stop_times': str(TS_VSP_ROOT / 'data' / 'GTFS' / 'stop_times.txt'),
    'gtfs_stops': str(TS_VSP_ROOT / 'data' / 'GTFS' / 'stops.txt'),
    'actual_trips': str(TS_VSP_ROOT / 'data' / 'valid_routes_uv_25_09_2025.csv'),  # Optional: users can add their own
    'route_master': str(TS_VSP_ROOT / 'data' / 'Route Master.xlsx'),
    'depot_distance': str(TS_VSP_ROOT / 'data' / 'distance_matrices' / 'depot'),
    'route_distance': str(TS_VSP_ROOT / 'data' / 'distance_matrices' / 'route')
}

# Common depot lists
DEPOT_LISTS = {
    'example': ["Depot-08", "Depot-17", "Depot-26"],
    'all': [f"Depot-{i:02d}" for i in range(1, 53)]
}

# Common schedule types
SCHEDULE_TYPES = {
    'general': ['General Shift'],
    'day_out': ['Day Out'],
    'night_out': ['Night Out'],
    'all': ['General Shift', 'Day Out', 'Night Out', 'Late General Shift', 'Night Service']
}

# Common route prefixes
ROUTE_PREFIXES = {
    'k2': 'K-2',
    'all': None
}

# Data quality thresholds
DATA_QUALITY_THRESHOLDS = {
    'max_missing_percentage': 0.5,
    'min_trips_per_schedule': 1,
    'max_duplicate_percentage': 0.1
}

# Processing options
PROCESSING_OPTIONS = {
    'remove_missing_coords': True,
    'standardize_column_names': True,
    'clean_text_columns': True,
    'validate_data_quality': True,
    'create_trip_ids': True
}

# VSP (Vehicle Scheduling Problem) configuration
VSP_CONFIG = {
    'operating_cost_multiplier': 80.0,  # Cost per km for operating trips
    'fixed_cost_multiplier': 16000.0,   # Fixed cost per vehicle
    'avg_speed': 25.0,                   # Average speed for deadhead calculations (km/h)
    'max_dist_zero_time': 1.5,          # Maximum distance (km) allowed for zero-time deadhead
    'solver_output': False,             # Whether to show solver output
    'generate_plots': True,             # Whether to generate visualizations
    'version': 2,                       # VSP version: 1 (minimize cost, all trips served) or 2 (maximize trip km - minimize interlining, trips can be dropped)
    'min_vehicles': 0,                  # Minimum vehicles for Version 1 circulation constraint
    'max_vehicles': float('inf'),       # Maximum vehicles for Version 1 circulation constraint
    'additional_vehicles_multiplier': 1.0  # Additional vehicles multiplier for Version 2 (1.0 = no additional vehicles, 1.2 = 20% additional)
}

# Depots excluded from VSP optimization (will show message if attempted)
VSP_EXCLUDED_DEPOTS = [
    "Depot-19",
    "Depot-42"
]

# Depots that do not exist in the data (will show message if attempted)
VSP_NON_EXISTENT_DEPOTS = [
    "Depot-01",
    "Depot-05"
]

# Default fleet sizes (example - should be updated with actual fleet sizes)
DEFAULT_FLEET_SIZES = {
    'Depot-08': 5,
    'Depot-17': 2,
    'Depot-26': 4
}

# Road Network Distance configuration
ROAD_NETWORK_CONFIG = {
    'graphml_path': str(TS_VSP_ROOT / 'data' / 'road_networkcustom_with_stops_final.graphml'),
    'cache_dir': '/home/chetan/anaconda3/envs/TransportStack/ts-vsp/data/distance_cache',  # Absolute path for distance cache files
    'weight': 'length',  # Edge weight attribute for shortest path calculation
    'use_road_network': True  # Whether to use road network distances instead of Haversine
}

# User-tweakable parameters
BASE_INTER_DEPARTURE_TIME = 15 # in minutes
EXTRA_VEHICLES = 1
DEDICATION_THRESHOLD = 0.60

# TIME_PERIODS segmentation by label -> (start, end)
TIME_PERIODS = {
    "NonPeak1": ("00:00:00", "06:59:59"),
    "MorningPeak": ("07:00:00", "10:59:59"),
    "InterPeak": ("11:00:00", "16:29:59"),
    "EveningPeak": ("16:30:00", "20:59:59"),
    "NonPeak2": ("21:00:00", "23:59:59")
}

# percentage adjustments applied to the base interval per period
INTERVAL_ADJUSTMENTS = {
    "NonPeak1": 0,
    "MorningPeak": 0,
    "InterPeak": 0,
    "EveningPeak": 0,
    "NonPeak2": 0
}

# mandatory trips to insert
# (direction, departure time, trip duration in minute, Depot number)
MANDATORY_TRIPS = [
    ("UP", "09:15:00", 42, "Depot-08"),
    ("DOWN", "14:15:00", 41, "Depot-17"),
]

# Schedule Timings
SCHEDULE_TIMING = {
    "General Shift": {
        "start_time": "07:00:00",
        "end_time": "18:00:00",
    },
    "Day Out": {
        "start_time": "07:00:00",
        "end_time": "18:00:00",
    },
    "Night Out": {
        "start_time": "07:00:00",
        "end_time": "18:00:00",
    },
    "Late General Shift": {
        "start_time": "07:00:00",
        "end_time": "18:00:00",
    },
    "Night Service": {
        "start_time": "07:00:00",
        "end_time": "18:00:00",
    },
}
