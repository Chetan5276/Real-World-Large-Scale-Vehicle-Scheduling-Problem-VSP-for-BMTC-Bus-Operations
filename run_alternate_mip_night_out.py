#!/usr/bin/env python3
"""
Script to run alternate MIP formulation for Night Out shift.

Usage:
    python run_alternate_mip_night_out.py Depot-08
    python run_alternate_mip_night_out.py Depot-17 --trip-data path/to/data.csv
"""

import sys
import argparse
import logging
from pathlib import Path

# Add ts-vsp to path
current_file = Path(__file__)
ts_vsp_root = current_file.parent
sys.path.insert(0, str(ts_vsp_root))

from vsp_night_out_alternate_mip import run_alternate_mip_night_out

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description='Run alternate MIP formulation for Night Out shift'
    )
    parser.add_argument(
        'depot_number',
        type=str,
        help='Depot number (e.g., Depot-08)'
    )
    parser.add_argument(
        '--trip-data',
        type=str,
        default=None,
        help='Path to trip data CSV file (optional, only used if --no-gtfs is set)'
    )
    parser.add_argument(
        '--no-gtfs',
        action='store_true',
        help='Do not use GTFS data, load from CSV file instead'
    )
    parser.add_argument(
        '--distance-matrix',
        type=str,
        default=None,
        help='Path to distance matrix file (optional)'
    )
    parser.add_argument(
        '--output-dir',
        type=str,
        default='output',
        help='Output directory for results (default: output)'
    )
    parser.add_argument(
        '--max-rotation-hours',
        type=float,
        default=12.0,
        help='Maximum rotation duration in hours (default: 12.0)'
    )
    parser.add_argument(
        '--max-vehicles',
        type=int,
        default=None,
        help='Maximum number of vehicles (default: unlimited)'
    )
    parser.add_argument(
        '--time-limit',
        type=float,
        default=None,
        help='Time limit for solver in seconds (default: unlimited)'
    )
    parser.add_argument(
        '--max-compatible',
        type=int,
        default=50,
        help='Maximum compatible trips per trip to consider (default: 50, reduces model size)'
    )
    
    args = parser.parse_args()
    
    print(f"\n{'='*60}")
    print(f"Alternate MIP Formulation - Night Out Shift")
    print(f"Depot: {args.depot_number}")
    print(f"{'='*60}\n")
    
    try:
        results = run_alternate_mip_night_out(
            depot_number=args.depot_number,
            trip_data_path=args.trip_data,
            distance_matrix_path=args.distance_matrix,
            output_dir=args.output_dir,
            time_limit=args.time_limit,
            use_gtfs=not args.no_gtfs,
            max_rotation_hours=args.max_rotation_hours,
            max_vehicles=args.max_vehicles,
            max_compatible_per_trip=args.max_compatible if args.max_compatible > 0 else None,
            operating_cost_per_km=80.0,
            deadhead_cost_per_km=80.0,
            fixed_cost_per_vehicle=16000.0,
            avg_speed_kmh=60.0
        )
        
        print("\n✓ Optimization completed successfully!")
        print(f"  Status: {results['solution']['status']}")
        print(f"  Vehicles used: {results['solution']['num_vehicles']}")
        print(f"  Objective value: {results['solution']['objective']:.2f}")
        print(f"\nResults saved to: {results['output_dir']}")
        
    except Exception as e:
        logger.error(f"Error running optimization: {e}", exc_info=True)
        print(f"\n✗ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
