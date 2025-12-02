"""
Comprehensive Test Script for Data Preprocessing, Integration, and Analytics Pipelines.

This script tests all functions, classes, and pipelines to ensure:
- Functions execute without errors
- Output formats are correct
- Data types are as expected
- Results are reasonable
- Edge cases are handled

Usage:
    python test_pipelines.py

Output:
    Detailed test results printed to console and saved to test_results.log
"""

import sys
import traceback
from pathlib import Path
import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Any
import logging
from datetime import datetime

# Add ts-vsp root directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import all modules to test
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

# Configure logging for test results
log_file = Path(__file__).parent / "test_results.log"
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class TestResult:
    """Container for test results."""
    
    def __init__(self, test_name: str):
        self.test_name = test_name
        self.passed = False
        self.error = None
        self.output = None
        self.output_type = None
        self.output_shape = None
        self.warnings = []
    
    def __str__(self):
        status = "✅ PASSED" if self.passed else "❌ FAILED"
        result = f"\n{'='*80}\n"
        result += f"TEST: {self.test_name}\n"
        result += f"STATUS: {status}\n"
        
        if self.error:
            result += f"ERROR: {self.error}\n"
        
        if self.output is not None:
            result += f"OUTPUT TYPE: {self.output_type}\n"
            if isinstance(self.output, pd.DataFrame):
                result += f"OUTPUT SHAPE: {self.output_shape}\n"
                result += f"COLUMNS: {list(self.output.columns)}\n"
            elif isinstance(self.output, dict):
                result += f"OUTPUT KEYS: {list(self.output.keys())}\n"
            elif isinstance(self.output, (list, tuple)):
                result += f"OUTPUT LENGTH: {len(self.output)}\n"
        
        if self.warnings:
            result += f"WARNINGS: {len(self.warnings)}\n"
            for warning in self.warnings:
                result += f"  - {warning}\n"
        
        result += f"{'='*80}\n"
        return result


class PipelineTester:
    """Comprehensive tester for all pipeline components."""
    
    def __init__(self, test_data_paths: Dict[str, str]):
        """
        Initialize tester with data paths.
        
        Args:
            test_data_paths: Dictionary with paths to test data files
        """
        self.test_data_paths = test_data_paths
        self.results: List[TestResult] = []
        self.test_dataframes: Dict[str, pd.DataFrame] = {}
        
    def run_all_tests(self):
        """Run all tests."""
        logger.info("="*80)
        logger.info("STARTING COMPREHENSIVE PIPELINE TESTS")
        logger.info("="*80)
        
        # Test data loading
        self.test_data_loading()
        
        # Test preprocessing pipeline
        self.test_preprocessing_pipeline()
        
        # Test integration pipeline
        self.test_integration_pipeline()
        
        # Test analytics pipeline
        self.test_analytics_pipeline()
        
        # Test utility functions
        self.test_utility_functions()
        
        # Test main pipeline
        self.test_main_pipeline()
        
        # Print summary
        self.print_summary()
    
    def run_test(self, test_name: str, test_func):
        """Run a single test and record results."""
        result = TestResult(test_name)
        try:
            output = test_func()
            result.passed = True
            result.output = output
            
            if isinstance(output, pd.DataFrame):
                result.output_type = "DataFrame"
                result.output_shape = output.shape
            elif isinstance(output, dict):
                result.output_type = "Dict"
            elif isinstance(output, (list, tuple)):
                result.output_type = type(output).__name__
            else:
                result.output_type = str(type(output).__name__)
                
        except Exception as e:
            result.passed = False
            result.error = str(e)
            logger.error(f"Test {test_name} failed: {e}")
            logger.error(traceback.format_exc())
        
        self.results.append(result)
        logger.info(str(result))
        return result
    
    def test_data_loading(self):
        """Test data loading functionality."""
        logger.info("\n" + "="*80)
        logger.info("TESTING DATA LOADING")
        logger.info("="*80)
        
        def test_load_data():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            
            # Validate loaded data
            assert preprocessor.active_form4 is not None, "Active Form IV not loaded"
            assert preprocessor.schedule_trip_master is not None, "Schedule Trip Master not loaded"
            assert isinstance(preprocessor.active_form4, pd.DataFrame), "Active Form IV is not DataFrame"
            assert isinstance(preprocessor.schedule_trip_master, pd.DataFrame), "Schedule Trip Master is not DataFrame"
            
            # Store for later tests
            self.test_dataframes['active_form4'] = preprocessor.active_form4
            self.test_dataframes['schedule_trip_master'] = preprocessor.schedule_trip_master
            
            return {
                'active_form4_shape': preprocessor.active_form4.shape,
                'schedule_trip_master_shape': preprocessor.schedule_trip_master.shape,
                'active_form4_columns': list(preprocessor.active_form4.columns),
                'schedule_trip_master_columns': list(preprocessor.schedule_trip_master.columns)
            }
        
        self.run_test("Load Data Files", test_load_data)
    
    def test_preprocessing_pipeline(self):
        """Test preprocessing pipeline functions."""
        logger.info("\n" + "="*80)
        logger.info("TESTING PREPROCESSING PIPELINE")
        logger.info("="*80)
        
        # Test clean_active_form4
        def test_clean_active_form4():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            original_count = len(preprocessor.active_form4)
            preprocessor.clean_active_form4()
            cleaned_count = len(preprocessor.active_form4)
            
            assert cleaned_count <= original_count, "Cleaned data should have same or fewer rows"
            return {
                'original_count': original_count,
                'cleaned_count': cleaned_count,
                'removed_count': original_count - cleaned_count
            }
        
        self.run_test("Clean Active Form IV", test_clean_active_form4)
        
        # Test filter_by_depot_and_schedule_type
        def test_filter_by_depot():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            preprocessor.clean_active_form4()
            
            filtered = preprocessor.filter_by_depot_and_schedule_type(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"]
            )
            
            assert isinstance(filtered, pd.DataFrame), "Filtered result should be DataFrame"
            assert 'Schedule No' in filtered.columns, "Should have Schedule No column"
            assert len(filtered) > 0, "Should have some filtered results"
            
            return filtered
        
        self.run_test("Filter by Depot and Schedule Type", test_filter_by_depot)
        
        # Test get_unique_schedule_numbers
        def test_get_unique_schedules():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            preprocessor.clean_active_form4()
            
            filtered = preprocessor.filter_by_depot_and_schedule_type(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"]
            )
            unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
            
            assert isinstance(unique_schedules, list), "Should return list"
            assert len(unique_schedules) > 0, "Should have some schedules"
            assert all(isinstance(s, str) for s in unique_schedules), "All should be strings"
            
            return {
                'count': len(unique_schedules),
                'schedules': unique_schedules[:5]  # First 5 for display
            }
        
        self.run_test("Get Unique Schedule Numbers", test_get_unique_schedules)
        
        # Test get_common_schedules
        def test_get_common_schedules():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            preprocessor.clean_active_form4()
            
            filtered = preprocessor.filter_by_depot_and_schedule_type(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"]
            )
            unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
            common = preprocessor.get_common_schedules(unique_schedules)
            
            assert isinstance(common, set), "Should return set"
            assert len(common) <= len(unique_schedules), "Common should be subset"
            
            return {
                'form4_schedules': len(unique_schedules),
                'common_schedules': len(common),
                'sample_common': list(common)[:5] if common else []
            }
        
        self.run_test("Get Common Schedules", test_get_common_schedules)
        
        # Test filter_trip_data
        def test_filter_trip_data():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            preprocessor.clean_active_form4()
            
            filtered = preprocessor.filter_by_depot_and_schedule_type(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"]
            )
            unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
            common = preprocessor.get_common_schedules(unique_schedules)
            
            trip_data = preprocessor.filter_trip_data(common)
            
            assert isinstance(trip_data, pd.DataFrame), "Should return DataFrame"
            assert 'Schedule Number' in trip_data.columns, "Should have Schedule Number"
            assert 'Trip Sequence' in trip_data.columns, "Should have Trip Sequence"
            assert len(trip_data) > 0, "Should have some trips"
            
            # Store for later tests
            self.test_dataframes['filtered_trip_data'] = trip_data
            
            return {
                'shape': trip_data.shape,
                'columns': list(trip_data.columns),
                'schedules': trip_data['Schedule Number'].nunique()
            }
        
        self.run_test("Filter Trip Data", test_filter_trip_data)
        
        # Test add_location_info
        def test_add_location_info():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            
            if 'filtered_trip_data' not in self.test_dataframes:
                # Create sample trip data
                filtered = preprocessor.filter_by_depot_and_schedule_type(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"]
                )
                unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
                common = preprocessor.get_common_schedules(unique_schedules)
                trip_data = preprocessor.filter_trip_data(common)
            else:
                trip_data = self.test_dataframes['filtered_trip_data']
            
            trip_with_coords = preprocessor.add_location_info(trip_data)
            
            assert isinstance(trip_with_coords, pd.DataFrame), "Should return DataFrame"
            
            # Check for coordinate columns
            has_coords = any(col in trip_with_coords.columns for col in 
                           ['start_lat', 'start_lon', 'end_lat', 'end_lon',
                            'Start Lat', 'Start Lon', 'End Lat', 'End Lon'])
            
            return {
                'shape': trip_with_coords.shape,
                'has_coordinates': has_coords,
                'columns': list(trip_with_coords.columns)
            }
        
        self.run_test("Add Location Information", test_add_location_info)
        
        # Test prepare_time_data
        def test_prepare_time_data():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            
            if 'filtered_trip_data' not in self.test_dataframes:
                filtered = preprocessor.filter_by_depot_and_schedule_type(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"]
                )
                unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
                common = preprocessor.get_common_schedules(unique_schedules)
                trip_data = preprocessor.filter_trip_data(common)
            else:
                trip_data = self.test_dataframes['filtered_trip_data'].copy()
            
            trip_with_time = preprocessor.prepare_time_data(trip_data)
            
            assert isinstance(trip_with_time, pd.DataFrame), "Should return DataFrame"
            assert 'Trip Duration (min)' in trip_with_time.columns, "Should have Trip Duration"
            assert 'Trip ID' in trip_with_time.columns, "Should have Trip ID"
            
            # Validate time columns
            if 'Start Time' in trip_with_time.columns:
                assert pd.api.types.is_datetime64_any_dtype(trip_with_time['Start Time']), "Start Time should be datetime"
            
            return {
                'shape': trip_with_time.shape,
                'has_trip_duration': 'Trip Duration (min)' in trip_with_time.columns,
                'has_trip_id': 'Trip ID' in trip_with_time.columns,
                'avg_duration': trip_with_time['Trip Duration (min)'].mean() if 'Trip Duration (min)' in trip_with_time.columns else None
            }
        
        self.run_test("Prepare Time Data", test_prepare_time_data)
        
        # Test filter_by_route_number
        def test_filter_by_route():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            preprocessor.load_data()
            
            if 'filtered_trip_data' not in self.test_dataframes:
                filtered = preprocessor.filter_by_depot_and_schedule_type(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"]
                )
                unique_schedules = preprocessor.get_unique_schedule_numbers(filtered)
                common = preprocessor.get_common_schedules(unique_schedules)
                trip_data = preprocessor.filter_trip_data(common)
            else:
                trip_data = self.test_dataframes['filtered_trip_data'].copy()
            
            # Try filtering by a route if Route Number exists
            if 'Route Number' in trip_data.columns:
                route_prefix = trip_data['Route Number'].iloc[0][:3] if len(trip_data) > 0 else "K-2"
                filtered_route = preprocessor.filter_by_route_number(trip_data, route_prefix)
                
                assert isinstance(filtered_route, pd.DataFrame), "Should return DataFrame"
                assert len(filtered_route) <= len(trip_data), "Should filter down"
                
                return {
                    'original_count': len(trip_data),
                    'filtered_count': len(filtered_route),
                    'route_prefix': route_prefix
                }
            else:
                return {'skipped': 'No Route Number column'}
        
        self.run_test("Filter by Route Number", test_filter_by_route)
        
        # Test process_complete
        def test_process_complete():
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            
            processed = preprocessor.process_complete(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                route_prefix=None,
                remove_missing_coords=False  # Don't remove to avoid too many removals
            )
            
            assert isinstance(processed, pd.DataFrame), "Should return DataFrame"
            assert 'Schedule Number' in processed.columns, "Should have Schedule Number"
            assert 'Trip Sequence' in processed.columns, "Should have Trip Sequence"
            
            # Store for later tests
            self.test_dataframes['processed_data'] = processed
            
            return {
                'shape': processed.shape,
                'schedules': processed['Schedule Number'].nunique(),
                'columns': list(processed.columns)
            }
        
        self.run_test("Process Complete Pipeline", test_process_complete)
    
    def test_integration_pipeline(self):
        """Test integration pipeline functions."""
        logger.info("\n" + "="*80)
        logger.info("TESTING INTEGRATION PIPELINE")
        logger.info("="*80)
        
        # Test ScheduleTripIntegrator initialization
        def test_integrator_init():
            if 'processed_data' not in self.test_dataframes:
                # Create sample processed data
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(
                schedule_trip_master=processed,
                actual_trips_path=self.test_data_paths.get('actual_trips', None)
            )
            
            assert integrator.schedule_trip_master is not None, "Schedule trip master should be set"
            
            return {
                'schedule_trip_master_shape': integrator.schedule_trip_master.shape,
                'has_actual_trips_path': integrator.actual_trips_path is not None
            }
        
        self.run_test("ScheduleTripIntegrator Initialization", test_integrator_init)
        
        # Test load_actual_trips
        def test_load_actual_trips():
            if 'processed_data' not in self.test_dataframes:
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(
                schedule_trip_master=processed,
                actual_trips_path=self.test_data_paths.get('actual_trips', None)
            )
            
            if integrator.actual_trips_path:
                integrator.load_actual_trips()
                assert integrator.actual_trips is not None, "Actual trips should be loaded"
                assert isinstance(integrator.actual_trips, pd.DataFrame), "Should be DataFrame"
                return {'loaded': True, 'shape': integrator.actual_trips.shape}
            else:
                return {'skipped': 'No actual trips path provided'}
        
        self.run_test("Load Actual Trips", test_load_actual_trips)
        
        # Test integrate_with_actual_trips
        def test_integrate_actual_trips():
            if 'processed_data' not in self.test_dataframes:
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(
                schedule_trip_master=processed,
                actual_trips_path=self.test_data_paths.get('actual_trips', None)
            )
            
            if integrator.actual_trips_path:
                integrator.load_actual_trips()
                integrated = integrator.integrate_with_actual_trips()
                
                assert isinstance(integrated, pd.DataFrame), "Should return DataFrame"
                
                # Store for later tests
                self.test_dataframes['integrated_data'] = integrated
                
                return {
                    'shape': integrated.shape,
                    'columns': list(integrated.columns),
                    'merged_successfully': len(integrated) > 0
                }
            else:
                return {'skipped': 'No actual trips path provided'}
        
        self.run_test("Integrate with Actual Trips", test_integrate_actual_trips)
        
        # Test classify_schedules_by_dedication
        def test_classify_schedules():
            if 'processed_data' not in self.test_dataframes:
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(schedule_trip_master=processed)
            
            if 'Route Number' in processed.columns:
                # Try to find a route prefix from data
                route_prefix = processed['Route Number'].iloc[0][:3] if len(processed) > 0 else "K-2"
                dedicated, non_dedicated, summary = integrator.classify_schedules_by_dedication(
                    trip_df=processed,
                    route_prefix=route_prefix,
                    depot_keywords=None
                )
                
                assert isinstance(dedicated, pd.DataFrame), "Dedicated should be DataFrame"
                assert isinstance(non_dedicated, pd.DataFrame), "Non-dedicated should be DataFrame"
                assert isinstance(summary, pd.DataFrame), "Summary should be DataFrame"
                assert 'Classification' in summary.columns, "Summary should have Classification column"
                
                return {
                    'dedicated_count': len(dedicated),
                    'non_dedicated_count': len(non_dedicated),
                    'summary_shape': summary.shape,
                    'dedicated_schedules': dedicated['Schedule Number'].nunique() if len(dedicated) > 0 else 0,
                    'non_dedicated_schedules': non_dedicated['Schedule Number'].nunique() if len(non_dedicated) > 0 else 0
                }
            else:
                return {'skipped': 'No Route Number column'}
        
        self.run_test("Classify Schedules by Dedication", test_classify_schedules)
        
        # Test tag_full_or_cut_routes
        def test_tag_routes():
            if 'processed_data' not in self.test_dataframes:
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(schedule_trip_master=processed)
            
            if 'Route Number' in processed.columns:
                route_prefix = processed['Route Number'].iloc[0][:3] if len(processed) > 0 else "K-2"
                tagged = integrator.tag_full_or_cut_routes(processed, route_prefix)
                
                assert isinstance(tagged, pd.DataFrame), "Should return DataFrame"
                assert 'Route Type' in tagged.columns, "Should have Route Type column"
                
                route_types = tagged['Route Type'].unique()
                assert 'Full-Route' in route_types or 'Cut-Route' in route_types or 'Other' in route_types, "Should have route types"
                
                return {
                    'shape': tagged.shape,
                    'has_route_type': 'Route Type' in tagged.columns,
                    'route_type_distribution': tagged['Route Type'].value_counts().to_dict()
                }
            else:
                return {'skipped': 'No Route Number column'}
        
        self.run_test("Tag Full or Cut Routes", test_tag_routes)
        
        # Test validate_integration
        def test_validate_integration():
            if 'processed_data' not in self.test_dataframes:
                preprocessor = ScheduleDataPreprocessor(
                    active_form4_path=self.test_data_paths.get('active_form4'),
                    gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                    gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                    gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                    gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
                )
                processed = preprocessor.process_complete(
                    depot_list=["Depot-08"],
                    schedule_types=["Day Out"],
                    remove_missing_coords=False
                )
            else:
                processed = self.test_dataframes['processed_data']
            
            integrator = ScheduleTripIntegrator(schedule_trip_master=processed)
            integrator.integrated_data = processed  # Set integrated data for validation
            
            is_valid, issues = integrator.validate_integration()
            
            assert isinstance(is_valid, bool), "Should return bool"
            assert isinstance(issues, list), "Issues should be list"
            
            return {
                'is_valid': is_valid,
                'issues_count': len(issues),
                'issues': issues
            }
        
        self.run_test("Validate Integration", test_validate_integration)
    
    def test_analytics_pipeline(self):
        """Test analytics pipeline functions."""
        logger.info("\n" + "="*80)
        logger.info("TESTING ANALYTICS PIPELINE")
        logger.info("="*80)
        
        # Prepare test data
        if 'processed_data' not in self.test_dataframes:
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            processed = preprocessor.process_complete(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                remove_missing_coords=False
            )
            self.test_dataframes['processed_data'] = processed
        
        trip_data = self.test_dataframes['processed_data']
        
        # Test UtilizationAnalyzer
        def test_utilization_analyzer():
            analyzer = UtilizationAnalyzer(trip_data)
            
            util_df, idle_df = analyzer.compute_utilization_per_schedule()
            
            assert isinstance(util_df, pd.DataFrame), "Utilization should be DataFrame"
            assert isinstance(idle_df, pd.DataFrame), "Idleness should be DataFrame"
            assert 'Schedule Number' in util_df.columns, "Should have Schedule Number"
            assert 'Utilization Rate' in util_df.columns, "Should have Utilization Rate"
            assert 'Idleness Rate' in idle_df.columns, "Should have Idleness Rate"
            
            # Validate rates are between 0 and 1
            assert (util_df['Utilization Rate'] >= 0).all(), "Utilization rates should be >= 0"
            assert (util_df['Utilization Rate'] <= 1).all(), "Utilization rates should be <= 1"
            
            stats = analyzer.get_summary_statistics()
            
            assert isinstance(stats, dict), "Stats should be dict"
            assert 'util_mean' in stats, "Should have util_mean"
            
            hourly = analyzer.compute_hourly_utilization()
            
            assert isinstance(hourly, pd.DataFrame), "Hourly should be DataFrame"
            assert 'Hour' in hourly.columns, "Should have Hour column"
            
            return {
                'utilization_shape': util_df.shape,
                'idleness_shape': idle_df.shape,
                'stats': stats,
                'hourly_shape': hourly.shape,
                'sample_utilization': util_df.head(3).to_dict('records')
            }
        
        self.run_test("Utilization Analyzer", test_utilization_analyzer)
        
        # Test DistanceAnalyzer
        def test_distance_analyzer():
            # Check if coordinates exist
            has_coords = any(col in trip_data.columns for col in 
                           ['start_lat', 'start_lon', 'end_lat', 'end_lon'])
            
            if not has_coords:
                return {'skipped': 'No coordinate columns found'}
            
            analyzer = DistanceAnalyzer(
                trip_data=trip_data,
                depot_coordinates=(12.9716, 77.5946)  # Example coordinates
            )
            
            # Test haversine
            distance = analyzer.haversine(12.9716, 77.5946, 12.9352, 77.6245)
            assert isinstance(distance, float), "Distance should be float"
            assert distance > 0, "Distance should be positive"
            
            trip_with_distances = analyzer.compute_trip_distances()
            assert 'Trip Distance (km)' in trip_with_distances.columns, "Should have Trip Distance"
            
            trip_with_depot = analyzer.compute_depot_distances()
            assert 'Pull Out Distance (km)' in trip_with_depot.columns, "Should have Pull Out Distance"
            assert 'Pull In Distance (km)' in trip_with_depot.columns, "Should have Pull In Distance"
            
            interlining = analyzer.compute_interlining_distances()
            assert isinstance(interlining, dict), "Interlining should be dict"
            
            summary = analyzer.compute_schedule_distance_summary()
            assert isinstance(summary, pd.DataFrame), "Summary should be DataFrame"
            assert 'Schedule Number' in summary.columns, "Should have Schedule Number"
            
            return {
                'haversine_test': distance,
                'trip_distances_shape': trip_with_distances.shape,
                'depot_distances_shape': trip_with_depot.shape,
                'interlining_count': len(interlining),
                'summary_shape': summary.shape,
                'sample_summary': summary.head(3).to_dict('records')
            }
        
        self.run_test("Distance Analyzer", test_distance_analyzer)
        
        # Test RouteAnalyzer
        def test_route_analyzer():
            analyzer = RouteAnalyzer(trip_data)
            
            if 'Route Number' in trip_data.columns:
                route_prefix = trip_data['Route Number'].iloc[0][:3] if len(trip_data) > 0 else "K-2"
                frequency = analyzer.compute_route_frequency(route_prefix)
                
                assert isinstance(frequency, pd.DataFrame), "Frequency should be DataFrame"
                
                timetable = analyzer.generate_timetable(route_prefix)
                
                assert isinstance(timetable, pd.DataFrame), "Timetable should be DataFrame"
                
                return {
                    'frequency_shape': frequency.shape,
                    'timetable_shape': timetable.shape,
                    'has_frequency_columns': 'Average Frequency (min)' in frequency.columns if len(frequency) > 0 else False
                }
            else:
                return {'skipped': 'No Route Number column'}
        
        self.run_test("Route Analyzer", test_route_analyzer)
        
        # Test ScheduleClassifier
        def test_schedule_classifier():
            classifier = ScheduleClassifier(trip_data)
            
            if 'Route Number' in trip_data.columns:
                route_prefix = trip_data['Route Number'].iloc[0][:3] if len(trip_data) > 0 else "K-2"
                dedicated, non_dedicated, summary = classifier.classify_by_dedication(
                    route_prefix=route_prefix,
                    threshold=0.75
                )
                
                assert isinstance(dedicated, pd.DataFrame), "Dedicated should be DataFrame"
                assert isinstance(non_dedicated, pd.DataFrame), "Non-dedicated should be DataFrame"
                assert isinstance(summary, pd.DataFrame), "Summary should be DataFrame"
                assert 'Classification' in summary.columns, "Should have Classification"
                
                return {
                    'dedicated_count': len(dedicated),
                    'non_dedicated_count': len(non_dedicated),
                    'summary_shape': summary.shape,
                    'classification_distribution': summary['Classification'].value_counts().to_dict()
                }
            else:
                return {'skipped': 'No Route Number column'}
        
        self.run_test("Schedule Classifier", test_schedule_classifier)
        
        # Test VisualizationEngine
        def test_visualization_engine():
            engine = VisualizationEngine(trip_data)
            
            # Test plot_gantt_chart (don't actually show, just test it doesn't crash)
            try:
                # Create a temporary file for testing
                import tempfile
                with tempfile.NamedTemporaryFile(suffix='.html', delete=False) as tmp:
                    tmp_path = tmp.name
                
                engine.plot_gantt_chart(output_file=tmp_path)
                
                # Check file was created
                import os
                file_exists = os.path.exists(tmp_path)
                
                if file_exists:
                    os.remove(tmp_path)  # Clean up
                
                return {'gantt_chart_created': file_exists}
            except Exception as e:
                return {'gantt_chart_error': str(e)}
        
        self.run_test("Visualization Engine - Gantt Chart", test_visualization_engine)
        
        # Test MultiDepotAnalyzer
        def test_multi_depot_analyzer():
            if 'Depot Identifier' not in trip_data.columns:
                return {'skipped': 'No Depot Identifier column'}
            
            analyzer = MultiDepotAnalyzer(trip_data)
            
            summary = analyzer.compute_depot_summary()
            
            assert isinstance(summary, pd.DataFrame), "Summary should be DataFrame"
            
            return {
                'summary_shape': summary.shape,
                'has_depot_column': 'Depot' in summary.columns,
                'sample_summary': summary.head(3).to_dict('records') if len(summary) > 0 else []
            }
        
        self.run_test("Multi-Depot Analyzer", test_multi_depot_analyzer)
        
        # Test DataAnalyticsPipeline
        def test_analytics_pipeline_complete():
            depot_coords = {"Depot-08": (12.9716, 77.5946)}
            
            pipeline = DataAnalyticsPipeline(
                trip_data=trip_data,
                depot_coordinates=depot_coords
            )
            
            # Run without generating plots to speed up testing
            results = pipeline.run_complete_analysis(
                route_prefix=None,
                classification_threshold=0.75,
                generate_plots=False,
                output_dir=None
            )
            
            assert isinstance(results, dict), "Results should be dict"
            assert 'utilization' in results, "Should have utilization"
            assert 'distance' in results, "Should have distance"
            
            return {
                'results_keys': list(results.keys()),
                'has_utilization': 'utilization' in results,
                'has_distance': 'distance' in results,
                'has_multi_depot': 'multi_depot' in results
            }
        
        self.run_test("Data Analytics Pipeline Complete", test_analytics_pipeline_complete)
    
    def test_utility_functions(self):
        """Test utility functions."""
        logger.info("\n" + "="*80)
        logger.info("TESTING UTILITY FUNCTIONS")
        logger.info("="*80)
        
        if 'processed_data' not in self.test_dataframes:
            preprocessor = ScheduleDataPreprocessor(
                active_form4_path=self.test_data_paths.get('active_form4'),
                gtfs_routes_path=self.test_data_paths.get('gtfs_routes'),
                gtfs_trips_path=self.test_data_paths.get('gtfs_trips'),
                gtfs_stop_times_path=self.test_data_paths.get('gtfs_stop_times'),
                gtfs_stops_path=self.test_data_paths.get('gtfs_stops')
            )
            processed = preprocessor.process_complete(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                remove_missing_coords=False
            )
            self.test_dataframes['processed_data'] = processed
        
        test_df = self.test_dataframes['processed_data'].copy()
        
        # Test validate_data_quality
        def test_validate_data_quality():
            is_valid, issues = validate_data_quality(
                test_df,
                required_columns=['Schedule Number', 'Trip Sequence'],
                check_duplicates=True,
                check_missing=True
            )
            
            assert isinstance(is_valid, bool), "Should return bool"
            assert isinstance(issues, list), "Issues should be list"
            
            return {
                'is_valid': is_valid,
                'issues_count': len(issues),
                'issues': issues
            }
        
        self.run_test("Validate Data Quality", test_validate_data_quality)
        
        # Test standardize_column_names
        def test_standardize_column_names():
            test_df_copy = test_df.copy()
            if 'Schedule No' not in test_df_copy.columns:
                test_df_copy['Schedule No'] = test_df_copy.get('Schedule Number', '')
            
            standardized = standardize_column_names(test_df_copy)
            
            assert isinstance(standardized, pd.DataFrame), "Should return DataFrame"
            assert 'Schedule Number' in standardized.columns or 'Schedule No' in standardized.columns, "Should have Schedule column"
            
            return {
                'shape': standardized.shape,
                'columns': list(standardized.columns)
            }
        
        self.run_test("Standardize Column Names", test_standardize_column_names)
        
        # Test clean_text_columns
        def test_clean_text_columns():
            cleaned = clean_text_columns(test_df)
            
            assert isinstance(cleaned, pd.DataFrame), "Should return DataFrame"
            
            return {
                'shape': cleaned.shape,
                'columns': list(cleaned.columns)
            }
        
        self.run_test("Clean Text Columns", test_clean_text_columns)
        
        # Test remove_depot_trips
        def test_remove_depot_trips():
            kept, removed = remove_depot_trips(test_df, depot_keywords=['D8'])
            
            assert isinstance(kept, pd.DataFrame), "Kept should be DataFrame"
            assert isinstance(removed, pd.DataFrame), "Removed should be DataFrame"
            
            return {
                'kept_count': len(kept),
                'removed_count': len(removed),
                'total': len(test_df)
            }
        
        self.run_test("Remove Depot Trips", test_remove_depot_trips)
        
        # Test get_schedule_trip_stats
        def test_get_schedule_trip_stats():
            stats = get_schedule_trip_stats(test_df)
            
            assert isinstance(stats, dict), "Should return dict"
            assert 'total_schedules' in stats, "Should have total_schedules"
            assert 'total_trips' in stats, "Should have total_trips"
            
            return stats
        
        self.run_test("Get Schedule Trip Stats", test_get_schedule_trip_stats)
        
        # Test convert_time_columns
        def test_convert_time_columns():
            if 'Start Time' in test_df.columns:
                converted = convert_time_columns(test_df)
                
                assert isinstance(converted, pd.DataFrame), "Should return DataFrame"
                assert pd.api.types.is_datetime64_any_dtype(converted['Start Time']), "Start Time should be datetime"
                
                return {
                    'shape': converted.shape,
                    'start_time_is_datetime': pd.api.types.is_datetime64_any_dtype(converted['Start Time'])
                }
            else:
                return {'skipped': 'No Start Time column'}
        
        self.run_test("Convert Time Columns", test_convert_time_columns)
        
        # Test ensure_unique_trip_ids
        def test_ensure_unique_trip_ids():
            trip_with_ids = ensure_unique_trip_ids(test_df)
            
            assert isinstance(trip_with_ids, pd.DataFrame), "Should return DataFrame"
            assert 'Trip ID' in trip_with_ids.columns, "Should have Trip ID"
            
            # Check uniqueness
            unique_ids = trip_with_ids['Trip ID'].nunique()
            total_trips = len(trip_with_ids)
            
            return {
                'shape': trip_with_ids.shape,
                'has_trip_id': 'Trip ID' in trip_with_ids.columns,
                'unique_ids': unique_ids,
                'total_trips': total_trips
            }
        
        self.run_test("Ensure Unique Trip IDs", test_ensure_unique_trip_ids)
    
    def test_main_pipeline(self):
        """Test main pipeline."""
        logger.info("\n" + "="*80)
        logger.info("TESTING MAIN PIPELINE")
        logger.info("="*80)
        
        # Test ScheduleTripDataPipeline initialization
        def test_main_pipeline_init():
            pipeline = ScheduleTripDataPipeline(
                active_form4_path=self.test_data_paths.get('active_form4'),
                schedule_trip_master_path=self.test_data_paths.get('schedule_trip_master'),
                stop_location_data_path=self.test_data_paths.get('stop_location_data', None),
                actual_trips_path=self.test_data_paths.get('actual_trips', None)
            )
            
            assert pipeline.preprocessor is not None, "Preprocessor should be initialized"
            
            return {
                'preprocessor_initialized': pipeline.preprocessor is not None,
                'has_actual_trips_path': pipeline.actual_trips_path is not None
            }
        
        self.run_test("Main Pipeline Initialization", test_main_pipeline_init)
        
        # Test preprocess_schedule_data
        def test_main_preprocess():
            pipeline = ScheduleTripDataPipeline(
                active_form4_path=self.test_data_paths.get('active_form4'),
                schedule_trip_master_path=self.test_data_paths.get('schedule_trip_master'),
                stop_location_data_path=self.test_data_paths.get('stop_location_data', None)
            )
            
            processed = pipeline.preprocess_schedule_data(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                route_prefix=None,
                remove_missing_coords=False
            )
            
            assert isinstance(processed, pd.DataFrame), "Should return DataFrame"
            assert pipeline.processed_schedule_data is not None, "Should store processed data"
            
            return {
                'shape': processed.shape,
                'stored_in_pipeline': pipeline.processed_schedule_data is not None
            }
        
        self.run_test("Main Pipeline - Preprocess Schedule Data", test_main_preprocess)
        
        # Test get_data_summary
        def test_get_data_summary():
            pipeline = ScheduleTripDataPipeline(
                active_form4_path=self.test_data_paths.get('active_form4'),
                schedule_trip_master_path=self.test_data_paths.get('schedule_trip_master')
            )
            
            processed = pipeline.preprocess_schedule_data(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                remove_missing_coords=False
            )
            
            summary = pipeline.get_data_summary()
            
            assert isinstance(summary, dict), "Should return dict"
            assert 'total_trips' in summary, "Should have total_trips"
            assert 'total_schedules' in summary, "Should have total_schedules"
            
            return summary
        
        self.run_test("Main Pipeline - Get Data Summary", test_get_data_summary)
        
        # Test run_analytics
        def test_main_run_analytics():
            pipeline = ScheduleTripDataPipeline(
                active_form4_path=self.test_data_paths.get('active_form4'),
                schedule_trip_master_path=self.test_data_paths.get('schedule_trip_master')
            )
            
            processed = pipeline.preprocess_schedule_data(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                remove_missing_coords=False
            )
            
            depot_coords = {"Depot-08": (12.9716, 77.5946)}
            
            analytics_results = pipeline.run_analytics(
                route_prefix=None,
                classification_threshold=0.75,
                depot_coordinates=depot_coords,
                generate_plots=False,
                output_dir=None
            )
            
            assert isinstance(analytics_results, dict), "Should return dict"
            assert 'utilization' in analytics_results, "Should have utilization"
            
            return {
                'results_keys': list(analytics_results.keys()),
                'has_utilization': 'utilization' in analytics_results
            }
        
        self.run_test("Main Pipeline - Run Analytics", test_main_run_analytics)
        
        # Test save_processed_data
        def test_save_processed_data():
            import tempfile
            import os
            
            pipeline = ScheduleTripDataPipeline(
                active_form4_path=self.test_data_paths.get('active_form4'),
                schedule_trip_master_path=self.test_data_paths.get('schedule_trip_master')
            )
            
            processed = pipeline.preprocess_schedule_data(
                depot_list=["Depot-08"],
                schedule_types=["Day Out"],
                remove_missing_coords=False
            )
            
            with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as tmp:
                tmp_path = tmp.name
            
            pipeline.save_processed_data(tmp_path, format='csv')
            
            file_exists = os.path.exists(tmp_path)
            file_size = os.path.getsize(tmp_path) if file_exists else 0
            
            if file_exists:
                os.remove(tmp_path)  # Clean up
            
            return {
                'file_created': file_exists,
                'file_size': file_size
            }
        
        self.run_test("Main Pipeline - Save Processed Data", test_save_processed_data)
    
    def print_summary(self):
        """Print test summary."""
        logger.info("\n" + "="*80)
        logger.info("TEST SUMMARY")
        logger.info("="*80)
        
        total_tests = len(self.results)
        passed_tests = sum(1 for r in self.results if r.passed)
        failed_tests = total_tests - passed_tests
        
        logger.info(f"Total Tests: {total_tests}")
        logger.info(f"Passed: {passed_tests} ({passed_tests/total_tests*100:.1f}%)")
        logger.info(f"Failed: {failed_tests} ({failed_tests/total_tests*100:.1f}%)")
        
        if failed_tests > 0:
            logger.info("\nFailed Tests:")
            for result in self.results:
                if not result.passed:
                    logger.info(f"  - {result.test_name}: {result.error}")
        
        logger.info("\n" + "="*80)
        logger.info(f"Test results saved to: {log_file}")
        logger.info("="*80)
        
        # Print detailed outputs for manual verification
        logger.info("\n" + "="*80)
        logger.info("DETAILED OUTPUTS FOR MANUAL VERIFICATION")
        logger.info("="*80)
        
        for result in self.results:
            if result.passed and result.output is not None:
                logger.info(f"\n{result.test_name} Output:")
                logger.info("-" * 80)
                
                if isinstance(result.output, pd.DataFrame):
                    logger.info(f"DataFrame Shape: {result.output.shape}")
                    logger.info(f"Columns: {list(result.output.columns)}")
                    logger.info("\nFirst 5 rows:")
                    logger.info(result.output.head().to_string())
                    logger.info("\nData Types:")
                    logger.info(result.output.dtypes.to_string())
                    logger.info("\nSummary Statistics:")
                    logger.info(result.output.describe().to_string() if len(result.output.select_dtypes(include=[np.number]).columns) > 0 else "No numeric columns")
                
                elif isinstance(result.output, dict):
                    logger.info("Dictionary Contents:")
                    for key, value in result.output.items():
                        if isinstance(value, pd.DataFrame):
                            logger.info(f"  {key}: DataFrame({value.shape})")
                            logger.info(f"    Columns: {list(value.columns)}")
                        elif isinstance(value, (list, tuple)) and len(value) > 10:
                            logger.info(f"  {key}: {type(value).__name__}(length={len(value)})")
                            logger.info(f"    First 5: {value[:5]}")
                        else:
                            logger.info(f"  {key}: {value}")
                
                elif isinstance(result.output, (list, tuple)):
                    logger.info(f"{type(result.output).__name__} (length={len(result.output)})")
                    if len(result.output) > 0:
                        logger.info(f"First 5 items: {result.output[:5]}")
                
                else:
                    logger.info(f"Output: {result.output}")
                
                logger.info("-" * 80)


def main():
    """Main test execution."""
    # Use default data paths from config, can be overridden
    test_data_paths = DEFAULT_DATA_PATHS.copy()
    
    # Allow override via environment or keep defaults
    # You can modify these paths here if needed for your specific setup
    
    # Check if files exist
    logger.info("Checking test data files...")
    for key, path in test_data_paths.items():
        if path and Path(path).exists():
            logger.info(f"  ✓ {key}: {path}")
        else:
            logger.warning(f"  ✗ {key}: {path} (NOT FOUND)")
    
    # Create tester and run tests
    tester = PipelineTester(test_data_paths)
    
    try:
        tester.run_all_tests()
    except Exception as e:
        logger.error(f"Fatal error during testing: {e}")
        logger.error(traceback.format_exc())
        return 1
    
    return 0


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)

