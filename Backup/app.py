"""
Route Scheduling Tool - Streamlit App

Interactive web application for analyzing route schedules, dedicated/non-dedicated schedules,
and depots serving specific routes.
"""

import sys
from pathlib import Path
import pandas as pd
import streamlit as st
import logging
import time
import re
from typing import List, Dict, Tuple, Optional
from difflib import SequenceMatcher

# Add parent directory to path for imports
current_dir = Path(__file__).parent
project_root = current_dir.parent
sys.path.insert(0, str(project_root))

from pipelines.data_preprocessing_pipeline import ScheduleDataPreprocessor
from pipelines.data_analytics_pipeline import ScheduleClassifier
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS, SCHEDULE_TIMING, TIME_PERIODS, INTERVAL_ADJUSTMENTS

# Import DEDICATION_THRESHOLD with fallback
try:
    from pipelines.data_pipeline_config import DEDICATION_THRESHOLD
except ImportError:
    # Fallback if import fails
    DEDICATION_THRESHOLD = 0.60

from pipelines.data_pipeline_utils import generate_time_blocks_from_csv, generate_combined_trips, apply_mandatory_trips, parse_datetime
from datetime import date, datetime, timedelta
import json
import os
import plotly.express as px
import plotly.graph_objects as go

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

# Import VSPRouteOptimizer - handle file name with hyphen
try:
    import importlib.util
    vsp_route_path = project_root / 'vsp-route.py'
    if vsp_route_path.exists():
        spec = importlib.util.spec_from_file_location("vsp_route", vsp_route_path)
        vsp_route_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vsp_route_module)
        VSPRouteOptimizer = vsp_route_module.VSPRouteOptimizer
    else:
        VSPRouteOptimizer = None
except Exception as e:
    logger.warning(f"Could not import VSPRouteOptimizer: {e}")
    VSPRouteOptimizer = None


class RouteIdMatcher:
    """
    Route ID Matcher to find matching route IDs based on stop name similarity.
    """
    def __init__(self, route_ids: list):
        """Initialize with a list of available route IDs."""
        self.route_ids = route_ids
        self.tokens = self._extract_tokens(route_ids)

    @staticmethod
    def _normalize(text: str) -> str:
        """Remove extra text (like parentheses) and normalize."""
        text = re.sub(r"\(.*?\)", "", text)   # remove "(Towards ...)"
        text = text.lower()
        return re.sub(r"[^a-z0-9 ]", "", text).strip()

    @staticmethod
    def _acronym(text: str) -> list:
        """Generate acronym variations: initials, collapsed form."""
        parts = text.split()
        initials = "".join(p[0] for p in parts)
        collapsed = "".join(parts)
        return [initials.lower(), collapsed.lower()]

    @staticmethod
    def _score_similarity(token: str, words: list) -> float:
        """Return max similarity score between the token and words."""
        return max(SequenceMatcher(None, token, w).ratio() for w in words)

    @staticmethod
    def _extract_tokens(route_ids: list) -> set:
        """Extract all unique tokens from route_ids."""
        tokens = set()
        for rid in route_ids:
            tokens.update(str(rid).lower().split("_"))
        return tokens

    def _find_best_token(self, stop_name: str) -> str:
        """Find the best matching token for a stop name."""
        clean = self._normalize(str(stop_name))
        acronyms = self._acronym(clean)

        words = clean.split() + acronyms

        scored = [
            (token, self._score_similarity(token, words))
            for token in self.tokens
        ]

        if not scored:
            return ""
        
        best_token = max(scored, key=lambda x: x[1])[0]
        return best_token

    def find_route(self, start_name: str, end_name: str):
        """Return matching route_id(s) based on stop name similarity."""
        start_token = self._find_best_token(str(start_name))
        end_token = self._find_best_token(str(end_name))

        if not start_token or not end_token:
            return None

        matches = [
            rid for rid in self.route_ids
            if f"_{start_token}_" in str(rid).lower() and f"_{end_token}_" in str(rid).lower()
        ]

        return matches if matches else None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Page configuration
st.set_page_config(
    page_title="Route Scheduling Tool",
    page_icon="",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Professional CSS styling for government-grade interface
st.markdown("""
    <style>
    /* Sidebar Width - Increase by 25% - Only when expanded */
    [data-testid="stSidebar"] {
        width: 26.25rem !important;
        min-width: 26.25rem !important;
        transition: transform 0.3s ease, width 0.3s ease, min-width 0.3s ease !important;
    }
    
    /* When sidebar is collapsed, allow it to fully slide out - multiple selectors for compatibility */
    [data-testid="stSidebar"][aria-expanded="false"],
    [data-testid="stSidebar"].css-1d391kg[aria-expanded="false"],
    section[data-testid="stSidebar"][aria-expanded="false"] {
        transform: translateX(-100%) !important;
        width: 0 !important;
        min-width: 0 !important;
        max-width: 0 !important;
        overflow: hidden !important;
        visibility: hidden !important;
        position: absolute !important;
        left: -26.25rem !important;
    }
    
    /* Sidebar inner content - only set width when expanded */
    [data-testid="stSidebar"] > div:first-child {
        width: 26.25rem !important;
        transition: transform 0.3s ease, width 0.3s ease !important;
    }
    
    /* When sidebar is collapsed, hide the inner content completely */
    [data-testid="stSidebar"][aria-expanded="false"] > div:first-child,
    [data-testid="stSidebar"][aria-expanded="false"] > div,
    section[data-testid="stSidebar"][aria-expanded="false"] > div {
        width: 0 !important;
        min-width: 0 !important;
        overflow: hidden !important;
        transform: translateX(-100%) !important;
        visibility: hidden !important;
    }
    
    /* Main content area - adjust based on sidebar state */
    section[data-testid="stSidebar"] ~ .main,
    .main {
        transition: margin-left 0.3s ease, width 0.3s ease, max-width 0.3s ease !important;
    }
    
    /* When sidebar is collapsed, main content should expand fully */
    section[data-testid="stSidebar"][aria-expanded="false"] ~ .main,
    [data-testid="stSidebar"][aria-expanded="false"] ~ .main {
        margin-left: 0 !important;
        width: 100% !important;
        max-width: 100% !important;
        padding-left: 0 !important;
    }
    
    /* Block container adjustments - expand when sidebar collapsed */
    .main .block-container {
        transition: padding-left 0.3s ease, max-width 0.3s ease !important;
    }
    
    /* When sidebar is collapsed, expand block container to full width */
    section[data-testid="stSidebar"][aria-expanded="false"] ~ .main .block-container,
    [data-testid="stSidebar"][aria-expanded="false"] ~ .main .block-container {
        padding-left: 2rem !important;
        padding-right: 2rem !important;
        max-width: 100% !important;
        width: 100% !important;
    }
    
    /* Ensure app view container and main element expand */
    .appview-container .main,
    .appview-container {
        transition: width 0.3s ease, max-width 0.3s ease !important;
    }
    
    [data-testid="stSidebar"][aria-expanded="false"] ~ .main .appview-container,
    section[data-testid="stSidebar"][aria-expanded="false"] ~ .main {
        width: 100% !important;
        max-width: 100% !important;
    }
    
    /* Fix for Streamlit's layout system */
    .appview-container > section[data-testid="stSidebar"][aria-expanded="false"] ~ .main {
        margin-left: 0 !important;
        width: calc(100% - 0rem) !important;
    }
    
    .appview-container > section[data-testid="stSidebar"]:not([aria-expanded="false"]) ~ .main {
        width: calc(100% - 26.25rem) !important;
    }
    
    /* Main Header Styling */
    .main-header {
        font-size: 3.2rem;
        font-weight: 700;
        color: #003366;
        margin-top: 2rem !important;
        margin-bottom: 0.5rem;
        padding-top: 1rem !important;
        letter-spacing: -0.5px;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        position: relative;
        z-index: 1;
    }

    .sub-header {
        font-size: 1.2rem;
        color: #0066cc;
        margin-bottom: 1.5rem;
        font-weight: 400;
    }

    /* Metric Cards - Professional Transportation Theme */
    [data-testid="stMetricValue"] {
        font-size: 2.2rem;
        font-weight: 700;
        color: #003366;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    }

    [data-testid="stMetricLabel"] {
        font-size: 0.95rem;
        font-weight: 600;
        color: #555555;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }

    /* Sidebar Styling */
    .css-1d391kg {
        background-color: #f8f9fa;
    }

    /* Button Styling */
    .stButton > button {
        background-color: #0066cc;
        color: white;
        font-weight: 600;
        border-radius: 6px;
        padding: 0.5rem 1.5rem;
        border: none;
        transition: all 0.3s ease;
    }

    .stButton > button:hover {
        background-color: #0052a3;
        box-shadow: 0 4px 8px rgba(0, 102, 204, 0.3);
    }

    /* Input Fields */
    .stTextInput > div > div > input {
        border: 2px solid #e0e0e0;
        border-radius: 6px;
        padding: 0.5rem;
        font-size: 1rem;
    }

    .stTextInput > div > div > input:focus {
        border-color: #0066cc;
        box-shadow: 0 0 0 3px rgba(0, 102, 204, 0.1);
    }

    /* Selectbox Styling */
    .stSelectbox > div > div > select {
        border: 2px solid #e0e0e0;
        border-radius: 6px;
        padding: 0.5rem;
    }

    /* Info Boxes */
    .stInfo {
        background-color: #e8f4f8;
        border-left: 4px solid #0066cc;
        padding: 1rem;
        border-radius: 4px;
    }

    .stWarning {
        background-color: #fff3cd;
        border-left: 4px solid #ffc107;
        padding: 1rem;
        border-radius: 4px;
    }

    .stError {
        background-color: #f8d7da;
        border-left: 4px solid #dc3545;
        padding: 1rem;
        border-radius: 4px;
    }

    .stSuccess {
        background-color: #d4edda;
        border-left: 4px solid #28a745;
        padding: 1rem;
        border-radius: 4px;
    }

    /* Dataframe Styling */
    .dataframe {
        border-collapse: collapse;
        width: 100%;
        font-size: 0.9rem;
    }

    .dataframe thead {
        background-color: #003366;
        color: white;
        font-weight: 600;
    }

    .dataframe tbody tr:nth-child(even) {
        background-color: #f8f9fa;
    }

    .dataframe tbody tr:hover {
        background-color: #e8f4f8;
    }
    
    /* Left align all table cells */
    .dataframe th,
    .dataframe td {
        text-align: left !important;
    }

    /* Section Dividers */
    hr {
        border: none;
        height: 2px;
        background: linear-gradient(to right, #0066cc, #00a3e0);
        margin: 2rem 0;
    }

    /* Card-like containers */
    .metric-container {
        background: linear-gradient(135deg, #ffffff 0%, #f8f9fa 100%);
        padding: 1.5rem;
        border-radius: 8px;
        border: 1px solid #e0e0e0;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
        margin-bottom: 1rem;
    }

    /* Professional Typography */
    h1, h2, h3 {
        color: #003366;
        font-weight: 700;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    }

    h2 {
        border-bottom: 3px solid #0066cc;
        padding-bottom: 0.5rem;
        margin-top: 2rem;
    }

    /* Spinner Styling */
    .stSpinner > div {
        border-color: #0066cc transparent transparent transparent;
    }

    /* Download Button Enhancement */
    .stDownloadButton > button {
        background-color: #28a745;
        color: white;
        font-weight: 600;
        border-radius: 6px;
        padding: 0.5rem 1.5rem;
        border: none;
    }

    .stDownloadButton > button:hover {
        background-color: #218838;
        box-shadow: 0 4px 8px rgba(40, 167, 69, 0.3);
    }

    /* Sidebar Header */
    [data-testid="stSidebar"] [data-testid="stHeader"] {
        background-color: #003366;
        color: white;
    }

    /* Remove Streamlit branding for professional look - but keep settings menu */
    footer {visibility: hidden;}
    
    /* Keep header and menu visible */
    header {visibility: visible !important;}
    #MainMenu {visibility: visible !important;}
    
    /* Ensure sidebar toggle button is always visible */
    button[data-testid="baseButton-header"] {
        visibility: visible !important;
        display: block !important;
    }
    
    /* Make sure sidebar collapse button is visible */
    [data-testid="stSidebar"] button,
    [data-testid="stSidebar"] [data-testid="collapsedControl"],
    button[kind="header"] {
        visibility: visible !important;
        display: block !important;
    }
    
    /* Ensure toolbar and settings menu are visible */
    [data-testid="stToolbar"] {
        visibility: visible !important;
    }
    
    /* Fix header padding to ensure title is fully visible */
    header .css-1d391kg {
        padding-top: 1rem !important;
        padding-bottom: 1rem !important;
    }
    
    /* Professional spacing - adjust to account for visible header */
    .block-container {
        padding-top: 3rem !important;
        padding-bottom: 2rem;
    }
    
    /* Ensure main content area has proper top margin */
    .main .block-container {
        padding-top: 3rem !important;
    }
    
    /* Ensure main header is visible and properly spaced */
    .main-header {
        margin-top: 1.5rem !important;
        padding-top: 0 !important;
        display: block !important;
        visibility: visible !important;
    }
    
    /* Add extra spacing for header section */
    div[data-testid="stHeader"] {
        margin-bottom: 0 !important;
    }
    
    /* Ensure header doesn't overlap content */
    header {
        position: relative;
        z-index: 100;
    }
    
    /* Main content should be below header */
    .main {
        margin-top: 0 !important;
    }

    /* Route badge styling */
    .route-badge {
        display: inline-block;
        background-color: #0066cc;
        color: white;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.9rem;
        margin: 0.2rem;
    }

    /* Stats card */
    .stats-card {
        background: white;
        padding: 1.5rem;
        border-radius: 8px;
        border-left: 4px solid #0066cc;
        box-shadow: 0 2px 4px rgba(0,0,0,0.08);
        margin-bottom: 1rem;
    }
    </style>
    
    <script>
    // Ensure sidebar fully collapses and main content expands
    function fixSidebarCollapse() {
        const sidebar = document.querySelector('[data-testid="stSidebar"]');
        const mainContent = document.querySelector('.main');
        const blockContainer = document.querySelector('.main .block-container');
        
        if (sidebar) {
            const observer = new MutationObserver(function(mutations) {
                const isCollapsed = sidebar.getAttribute('aria-expanded') === 'false';
                
                if (isCollapsed) {
                    // Force sidebar to fully collapse
                    sidebar.style.transform = 'translateX(-100%)';
                    sidebar.style.width = '0';
                    sidebar.style.minWidth = '0';
                    sidebar.style.maxWidth = '0';
                    sidebar.style.overflow = 'hidden';
                    
                    // Expand main content
                    if (mainContent) {
                        mainContent.style.marginLeft = '0';
                        mainContent.style.width = '100%';
                        mainContent.style.maxWidth = '100%';
                    }
                    
                    if (blockContainer) {
                        blockContainer.style.maxWidth = '100%';
                        blockContainer.style.width = '100%';
                    }
                } else {
                    // Reset sidebar when expanded
                    sidebar.style.transform = '';
                    sidebar.style.width = '26.25rem';
                    sidebar.style.minWidth = '26.25rem';
                    sidebar.style.maxWidth = '';
                    sidebar.style.overflow = '';
                }
            });
            
            observer.observe(sidebar, {
                attributes: true,
                attributeFilter: ['aria-expanded', 'class']
            });
            
            // Initial check
            const isCollapsed = sidebar.getAttribute('aria-expanded') === 'false';
            if (isCollapsed) {
                sidebar.style.transform = 'translateX(-100%)';
                sidebar.style.width = '0';
                sidebar.style.minWidth = '0';
                if (mainContent) {
                    mainContent.style.marginLeft = '0';
                    mainContent.style.width = '100%';
                }
                if (blockContainer) {
                    blockContainer.style.maxWidth = '100%';
                }
            }
        }
    }
    
    // Run on page load and after a short delay
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', fixSidebarCollapse);
    } else {
        fixSidebarCollapse();
    }
    
    setTimeout(fixSidebarCollapse, 100);
    setTimeout(fixSidebarCollapse, 500);
    </script>
""", unsafe_allow_html=True)


def check_data_files():
    """
    Check if all required data files exist and provide specific error messages.
    
    Returns:
        Tuple of (all_files_exist: bool, missing_files: List[str], error_message: str)
    """
    missing_files = []
    file_descriptions = {
        'active_form4': 'Active Form IV Excel file',
        'gtfs_routes': 'GTFS routes.txt file',
        'gtfs_trips': 'GTFS trips.txt file',
        'gtfs_stop_times': 'GTFS stop_times.txt file',
        'gtfs_stops': 'GTFS stops.txt file'
    }
    
    for key, path in DEFAULT_DATA_PATHS.items():
        if key in file_descriptions:
            file_path = Path(path)
            if not file_path.exists():
                missing_files.append((file_descriptions[key], str(file_path)))
    
    if missing_files:
        error_msg = "**Missing Required Data Files:**\n\n"
        error_msg += "The following data files are required but not found:\n\n"
        for desc, path in missing_files:
            error_msg += f"- **{desc}**: `{path}`\n"
        error_msg += "\n**Please ensure all data files are present in the correct locations.**"
        return False, missing_files, error_msg
    
    return True, [], ""


@st.cache_data(show_spinner="Loading data...")
def load_and_preprocess_data():
    """
    Load and preprocess schedule data.
    Cached to avoid reloading on every interaction.
    
    Note: This function does not create UI elements (progress bars, status text)
    as they won't work correctly in cached functions. Use the wrapper function
    or show_spinner parameter for loading indication.
    """
    try:
        # Check if data files exist first
        files_exist, missing_files, error_msg = check_data_files()
        if not files_exist:
            logger.error(f"Missing data files: {missing_files}")
            return None, None, [], None, None
        
        # Initialize preprocessor (no UI elements here - they don't work in cached functions)
        preprocessor = ScheduleDataPreprocessor(
            DEFAULT_DATA_PATHS['active_form4'],
            DEFAULT_DATA_PATHS['gtfs_routes'],
            DEFAULT_DATA_PATHS['gtfs_trips'],
            DEFAULT_DATA_PATHS['gtfs_stop_times'],
            DEFAULT_DATA_PATHS['gtfs_stops']
        )

        # Complete Data preprocessing
        schedule_trip_master = preprocessor.process_complete(depot_list='All',
            schedule_types='All',
            #route_prefix=route_prefix,
            remove_missing_coords=True
        )

        # Extract all route numbers
        route_numbers = sorted(schedule_trip_master['Route Number'].dropna().unique().tolist())
        
        # Load route master for route selection filter
        route_master = None
        try:
            route_master_path = DEFAULT_DATA_PATHS.get('route_master')
            if route_master_path and Path(route_master_path).exists():
                route_master = pd.read_excel(route_master_path, skiprows=7, skipfooter=2)
                # Change the second column name to 'Route Number' in Route Master
                cols = route_master.columns.tolist()
                if len(cols) > 1:
                    cols[1] = "Route Number"
                    route_master.columns = cols
                logger.info(f"Route Master loaded: {len(route_master)} rows, columns: {list(route_master.columns)}")
                # Log sample route numbers for debugging
                if 'Route Number' in route_master.columns:
                    sample_routes = route_master['Route Number'].dropna().unique()[:5].tolist()
                    logger.info(f"Sample routes in Route Master: {sample_routes}")
            else:
                logger.warning(f"Route Master file not found at: {route_master_path}")
                route_master = None
        except Exception as e:
            logger.error(f"Could not load route master: {e}", exc_info=True)
            route_master = None
        
        # Load actual trips for RouteIdMatcher
        actual_trips = None
        try:
            actual_trips_path = DEFAULT_DATA_PATHS.get('actual_trips')
            if actual_trips_path and Path(actual_trips_path).exists():
                actual_trips = pd.read_csv(actual_trips_path)
                logger.info(f"Actual trips loaded: {len(actual_trips)} rows")
            else:
                logger.warning(f"Actual trips file not found at: {actual_trips_path}")
                actual_trips = None
        except Exception as e:
            logger.error(f"Could not load actual trips: {e}", exc_info=True)
            actual_trips = None

        return preprocessor, schedule_trip_master, route_numbers, route_master, actual_trips

    except FileNotFoundError as e:
        logger.error(f"File not found error: {e}")
        return None, None, [], None, None
    except pd.errors.EmptyDataError as e:
        logger.error(f"Empty data error: {e}")
        return None, None, [], None, None
    except Exception as e:
        logger.error(f"Error loading data: {e}", exc_info=True)
        return None, None, [], None, None


def validate_route_query(query: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate and sanitize route query input.
    
    Args:
        query: User input string for route query
        
    Returns:
        Tuple of (is_valid: bool, sanitized_query: str, error_message: Optional[str])
        - is_valid: True if query is valid
        - sanitized_query: Cleaned and sanitized query string
        - error_message: Error message if validation fails, None otherwise
    """
    if not query:
        return True, "", None
    
    # Remove leading/trailing whitespace
    sanitized = query.strip()
    
    # Check length (reasonable limit for route queries)
    MAX_QUERY_LENGTH = 50
    if len(sanitized) > MAX_QUERY_LENGTH:
        sanitized = sanitized[:MAX_QUERY_LENGTH]
        return False, sanitized, f"Query too long. Maximum {MAX_QUERY_LENGTH} characters allowed. Query truncated."
    
    # Remove potentially dangerous characters (prevent injection-like patterns)
    # Allow alphanumeric, spaces, hyphens, underscores, and common route separators
    dangerous_patterns = [
        r'[<>"\']',  # HTML/script injection
        r'[;{}]',    # Code injection
        r'[\\\/]',   # Path traversal
    ]
    
    original_sanitized = sanitized
    for pattern in dangerous_patterns:
        sanitized = re.sub(pattern, '', sanitized)
    
    # Log if dangerous characters were removed
    if sanitized != original_sanitized:
        logger.warning(f"Removed dangerous characters from route query: '{query}' -> '{sanitized}'")
    
    # Check minimum length (at least 1 character after sanitization)
    if len(sanitized) == 0:
        return False, "", "Route query cannot be empty after sanitization."
    
    # Check if query contains only valid characters (alphanumeric, spaces, hyphens, underscores)
    if not re.match(r'^[a-zA-Z0-9\s\-_]+$', sanitized):
        # If still invalid after sanitization, return error
        return False, sanitized, "Route query contains invalid characters. Only letters, numbers, spaces, hyphens, and underscores are allowed."
    
    return True, sanitized, None


def filter_route_suggestions(route_numbers: List[str], query: str) -> List[str]:
    """
    Filter route numbers based on user input for autocomplete suggestions.

    Args:
        route_numbers: List of all available route numbers
        query: User input string

    Returns:
        Filtered list of route numbers matching the query
    """
    if not query:
        return route_numbers[:20]  # Show first 20 if no query

    query_lower = query.lower().strip()
    filtered = [
        route for route in route_numbers
        if query_lower in str(route).lower()
    ]
    return filtered[:20]  # Limit to 20 suggestions


def analyze_route(preprocessor: ScheduleDataPreprocessor,
                  schedule_trip_master: pd.DataFrame,
                  route_prefix: str,
                  schedule_types: List[str] = None,
                  progress_bar=None,
                  status_text=None) -> Dict:
    """
    Analyze a specific route and return metrics.

    Args:
        preprocessor: ScheduleDataPreprocessor instance
        schedule_trip_master: DataFrame with schedule trip master data
        route_prefix: Route prefix to analyze
        schedule_types: Optional list of schedule types to filter by
        progress_bar: Optional Streamlit progress bar
        status_text: Optional Streamlit status text element

    Returns:
        Dictionary with analysis results
    """
    try:
        if status_text:
            status_text.text(f"Filtering trips for route {route_prefix}...")
        if progress_bar:
            progress_bar.progress(20)
        
        # Filter by Route Number
        route_trips = preprocessor.filter_by_route_number(
            schedule_trip_master,
            route_prefix=route_prefix
        )

        if route_trips.empty:
            return {
                'total_trips': 0,
                'dedicated_schedules': 0,
                'non_dedicated_schedules': 0,
                'depots': [],
                'dedicated_df': pd.DataFrame(),
                'non_dedicated_df': pd.DataFrame(),
                'summary_df': pd.DataFrame(),
                'route_trips': pd.DataFrame(),
                'available_schedule_types': []
            }

        # Filter by schedule types if provided
        if schedule_types and len(schedule_types) > 0:
            if status_text:
                status_text.text(f"Filtering by schedule types: {', '.join(schedule_types)}...")
            if progress_bar:
                progress_bar.progress(40)
            
            if 'Schedule Type Identifier' in route_trips.columns:
                route_trips = route_trips[route_trips['Schedule Type Identifier'].isin(schedule_types)].copy()
            else:
                st.warning("Schedule Type Identifier column not found. Showing all schedule types.")

        if route_trips.empty:
            return {
                'total_trips': 0,
                'dedicated_schedules': 0,
                'non_dedicated_schedules': 0,
                'depots': [],
                'dedicated_df': pd.DataFrame(),
                'non_dedicated_df': pd.DataFrame(),
                'summary_df': pd.DataFrame(),
                'route_trips': pd.DataFrame(),
                'available_schedule_types': []
            }

        # Get available schedule types
        if 'Schedule Type Identifier' in route_trips.columns:
            available_schedule_types = sorted(route_trips['Schedule Type Identifier'].dropna().unique().tolist())
        else:
            available_schedule_types = []

        if status_text:
            status_text.text("Classifying schedules by dedication...")
        if progress_bar:
            progress_bar.progress(60)

        # Classify Schedules by Dedication
        # Get threshold from session state or use default from config
        dedication_threshold = st.session_state.get('dedication_threshold', DEDICATION_THRESHOLD)
        
        schedule_classifier = ScheduleClassifier(route_trips)
        dedicated_df, non_dedicated_df, summary_df = schedule_classifier.classify_by_dedication(
            route_prefix,
            threshold=dedication_threshold
        )

        if status_text:
            status_text.text("Calculating metrics...")
        if progress_bar:
            progress_bar.progress(80)

        # Calculate metrics
        total_trips = len(route_trips)
        dedicated_schedules = len(dedicated_df['Schedule Number'].unique()) if not dedicated_df.empty else 0
        non_dedicated_schedules = len(non_dedicated_df['Schedule Number'].unique()) if not non_dedicated_df.empty else 0

        # Get unique depots serving this route
        if 'Depot Identifier' in route_trips.columns:
            depots = sorted(route_trips['Depot Identifier'].dropna().unique().tolist())
        elif 'Depot' in route_trips.columns:
            depots = sorted(route_trips['Depot'].dropna().unique().tolist())
        else:
            depots = []

        if progress_bar:
            progress_bar.progress(100)
        if status_text:
            status_text.text("Analysis complete!")

        return {
            'total_trips': total_trips,
            'dedicated_schedules': dedicated_schedules,
            'non_dedicated_schedules': non_dedicated_schedules,
            'depots': depots,
            'dedicated_df': dedicated_df,
            'non_dedicated_df': non_dedicated_df,
            'summary_df': summary_df,
            'route_trips': route_trips,
            'available_schedule_types': available_schedule_types
        }

    except Exception as e:
        logger.error(f"Error analyzing route {route_prefix}: {e}", exc_info=True)
        st.error(f"**Error Analyzing Route:**\n\n{str(e)}\n\nPlease try again or contact system administrator.")
        return None


def calculate_table_height(num_rows: int, min_height: int = 200, max_rows: int = 10, row_height: int = 35) -> int:
    """
    Calculate appropriate table height based on number of rows.
    Limits display to maximum of 10 rows.
    
    Args:
        num_rows: Number of rows in the DataFrame
        min_height: Minimum table height in pixels
        max_rows: Maximum number of rows to display (default: 10)
        row_height: Height per row in pixels
    
    Returns:
        Calculated height in pixels
    """
    if num_rows == 0:
        return min_height
    
    # Limit to max_rows
    display_rows = min(num_rows, max_rows)
    
    # Calculate height based on rows (header + rows)
    # Header is approximately 50px, each row is row_height pixels
    calculated_height = 50 + (display_rows * row_height)
    
    return calculated_height


def get_depot_wise_dataframes(dedicated_df: pd.DataFrame, non_dedicated_df: pd.DataFrame) -> Dict[str, Dict]:
    """
    Group dedicated and non-dedicated DataFrames by depot.
    
    Args:
        dedicated_df: DataFrame with dedicated trips
        non_dedicated_df: DataFrame with non-dedicated trips
    
    Returns:
        Dictionary mapping depot names to their dedicated and non-dedicated DataFrames
    """
    depot_data = {}
    
    # Get all unique depots from both DataFrames
    all_depots = set()
    if not dedicated_df.empty and 'Depot Identifier' in dedicated_df.columns:
        all_depots.update(dedicated_df['Depot Identifier'].dropna().unique())
    if not non_dedicated_df.empty and 'Depot Identifier' in non_dedicated_df.columns:
        all_depots.update(non_dedicated_df['Depot Identifier'].dropna().unique())
    
    # Group by depot
    for depot in sorted(all_depots):
        depot_dedicated = pd.DataFrame()
        depot_non_dedicated = pd.DataFrame()
        
        if not dedicated_df.empty and 'Depot Identifier' in dedicated_df.columns:
            depot_dedicated = dedicated_df[dedicated_df['Depot Identifier'] == depot].copy()
        
        if not non_dedicated_df.empty and 'Depot Identifier' in non_dedicated_df.columns:
            depot_non_dedicated = non_dedicated_df[non_dedicated_df['Depot Identifier'] == depot].copy()
        
        depot_data[depot] = {
            'dedicated': depot_dedicated,
            'non_dedicated': depot_non_dedicated
        }
    
    return depot_data


def run_vsp_optimization(selected_route, matched_route_id_up, matched_route_id_down, 
                        base_inter_departure_time, extra_vehicles, mandatory_trips_list,
                        schedule_types=None, interval_adjustments=None):
    """
    Run Route-Level Multi-Depot Schedule optimization with given parameters.
    
    Args:
        selected_route: Route number to optimize
        matched_route_id_up: UP direction route ID
        matched_route_id_down: DOWN direction route ID
        base_inter_departure_time: Base inter-departure time in minutes
        extra_vehicles: Number of extra vehicles to add
        mandatory_trips_list: List of mandatory trips
        schedule_types: List of schedule types to filter by (default: ["General Shift"])
    
    Returns:
        dict with optimization results or None if error
    """
    if VSPRouteOptimizer is None:
        return None
    
    try:
        with st.spinner("Running Route-Level Multi-Depot Schedule optimization... This may take a few minutes."):
            # Initialize optimizer
            optimizer = VSPRouteOptimizer(fleet_sizes={})
            
            # Load route master and actual trips
            route_master = pd.read_excel(DEFAULT_DATA_PATHS['route_master'], skiprows=7, skipfooter=2)
            cols = route_master.columns.tolist()
            if len(cols) > 1:
                cols[1] = "Route Number"
                route_master.columns = cols
            
            actual_trips = pd.read_csv(DEFAULT_DATA_PATHS['actual_trips'])
            
            # Get route info
            route_info = route_master[route_master['Route Number'] == selected_route]
            if route_info.empty:
                st.error(f"Route {selected_route} not found in Route Master")
                return None
            
            # Handle schedule types - use provided list or default to General Shift
            if schedule_types is None or len(schedule_types) == 0:
                schedule_types = ["General Shift"]
            
            # Get schedule timing - use first schedule type for timing
            primary_schedule_type = schedule_types[0] if schedule_types else "General Shift"
            if primary_schedule_type in SCHEDULE_TIMING:
                start_time_str = SCHEDULE_TIMING[primary_schedule_type]["start_time"]
                end_time_str = SCHEDULE_TIMING[primary_schedule_type]["end_time"]
            else:
                start_time_str = "07:00:00"
                end_time_str = "18:00:00"
            
            # Load and preprocess data FIRST (needed for stop IDs and fleet size)
            processed_data = optimizer.load_and_preprocess(
                depot_numbers='all',
                schedule_types=schedule_types,
                route_prefix=selected_route
            )
            
            # Calculate fleet sizes - preserve in session state to prevent recalculation
            # Use sorted schedule types for consistent key
            # schedule_types_key_str = "_".join(sorted(schedule_types))
            # fleet_sizes_key = f'fleet_sizes_{selected_route}_{schedule_types_key_str}'
            # if fleet_sizes_key not in st.session_state:
            #     fleet_sizes = optimizer.calculate_fleet_size()
            #     st.session_state[fleet_sizes_key] = fleet_sizes
            # else:
            #     fleet_sizes = st.session_state[fleet_sizes_key]

            # ALWAYS recompute fresh fleet sizes to avoid extra vehicle accumulatio
            fleet_sizes = optimizer.calculate_fleet_size()
            
            # Get trip data for matched routes from actual_trips
            up_dict = json.loads(actual_trips.loc[actual_trips['route_id'] == matched_route_id_up, 'hourly_stats'].iloc[0])['0']
            down_dict = json.loads(actual_trips.loc[actual_trips['route_id'] == matched_route_id_down, 'hourly_stats'].iloc[0])['0']
            
            up_distance = up_dict['distance_m'] / 1000  # in km
            down_distance = down_dict['distance_m'] / 1000  # in km
            
            # Make Direction uppercase in processed_data (like vsp-route.py does)
            processed_data['Direction'] = processed_data['Direction'].str.upper()
            
            # Filter UP trips from processed_data and get the matching trip
            processed_up_trips = processed_data[(processed_data['Route Number'] == selected_route) & (processed_data['Direction'] == 'UP')].copy()
            processed_up_trips['Route_Start_End_Direction'] = processed_up_trips['Route Number'] + '_' + processed_up_trips['Start Bus Stop ID'] + '_' + processed_up_trips['End Bus Stop ID'] + '_' + processed_up_trips['Direction']
            processed_up_trip = processed_up_trips[processed_up_trips['Route_Start_End_Direction'] == matched_route_id_up].drop_duplicates()
            
            if processed_up_trip.empty:
                st.error(f"Could not find matching UP trip in processed data for route ID: {matched_route_id_up}")
                return None
            
            # Extract Start and End Bus Stop IDs from processed_up_trip (WITH numbers, like vsp-route.py)
            start_bus_stop = processed_up_trip['Start Bus Stop ID'].values[0]
            end_bus_stop = processed_up_trip['End Bus Stop ID'].values[0]
            
            # Remove any numbers from start_bus_stop_id and end_bus_stop_id (like vsp-route.py)
            start_bus_stop_id = re.sub(r'\d+', '', str(start_bus_stop))
            end_bus_stop_id = re.sub(r'\d+', '', str(end_bus_stop))
            
            # Generate time blocks
            time_blocks_raw = generate_time_blocks_from_csv(DEFAULT_DATA_PATHS['actual_trips'], matched_route_id_up)
            
            base_date = date.today()
            
            # Use provided interval_adjustments or fall back to default
            if interval_adjustments is None:
                interval_adjustments = INTERVAL_ADJUSTMENTS
            
            # Generate combined trips
            combined_df = generate_combined_trips(
                time_blocks_raw,
                start_bus_stop_id,
                end_bus_stop_id,
                start_time_str,
                end_time_str,
                base_inter_departure_time,
                up_distance,
                down_distance,
                base_date,
                TIME_PERIODS=TIME_PERIODS,
                interval_adjustments=interval_adjustments,
            )
            
            # Set default depot
            combined_df["Depot"] = "NA"
            
            # Convert mandatory trips list to tuple format
            mandatory_trips_tuples = [
                (trip['direction'], trip['departure_time'], trip['duration'], trip['depot'])
                for trip in mandatory_trips_list
            ]
            
            # Apply mandatory trips
            combined_df = apply_mandatory_trips(
                combined_df,
                mandatory_trips_tuples,
                up_distance,
                down_distance,
                base_date
            )
            
            # Load route distance matrix
            route_matrix_file_path = str(Path(DEFAULT_DATA_PATHS['route_distance']) / f'Route-{selected_route}-Distance-Matrix.csv')
            if os.path.exists(route_matrix_file_path):
                route_distance_matrix_df = pd.read_csv(route_matrix_file_path)
                
                # CRITICAL: Fix column names and first column BEFORE converting to dict (like vsp-route.py does)
                # Replace stop IDs WITH numbers to WITHOUT numbers in the distance matrix
                route_distance_matrix_df.columns = (
                    route_distance_matrix_df.columns
                    .astype(str)
                    .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                    .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                )
                
                # Fix the StopID column (first column)
                if len(route_distance_matrix_df.columns) > 0:
                    first_col_name = route_distance_matrix_df.columns[0]
                    route_distance_matrix_df[first_col_name] = (
                        route_distance_matrix_df[first_col_name]
                        .astype(str)
                        .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                        .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                    )
                
                # Now convert to nested dict format
                route_distance_matrix = optimizer.load_distance_matrix(route_distance_matrix_df)
            else:
                # Build distance matrix if not exists
                route_distance_matrix_result = optimizer.build_route_distance_matrix(selected_route, processed_data)
                
                # build_route_distance_matrix might return DataFrame or dict depending on whether file was created
                if isinstance(route_distance_matrix_result, pd.DataFrame):
                    route_distance_matrix_df = route_distance_matrix_result
                else:
                    # If it's already a dict, we need to reload the file to fix stop IDs
                    # Reload the file that was just created
                    route_matrix_file_path = str(Path(DEFAULT_DATA_PATHS['route_distance']) / f'Route-{selected_route}-Distance-Matrix.csv')
                    if os.path.exists(route_matrix_file_path):
                        route_distance_matrix_df = pd.read_csv(route_matrix_file_path)
                    else:
                        st.error("Route distance matrix was computed but file not found")
                        return None
                
                # Fix column names and first column BEFORE converting to dict (like vsp-route.py does)
                route_distance_matrix_df.columns = (
                    route_distance_matrix_df.columns
                    .astype(str)
                    .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                    .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                )
                
                # Fix the StopID column (first column)
                if len(route_distance_matrix_df.columns) > 0:
                    first_col_name = route_distance_matrix_df.columns[0]
                    route_distance_matrix_df[first_col_name] = (
                        route_distance_matrix_df[first_col_name]
                        .astype(str)
                        .str.replace(str(start_bus_stop), start_bus_stop_id, regex=False)
                        .str.replace(str(end_bus_stop), end_bus_stop_id, regex=False)
                    )
                
                # Convert to nested dict format
                route_distance_matrix = optimizer.load_distance_matrix(route_distance_matrix_df)
            
            # Run optimization
            results = optimizer.run_optimization(
                df=combined_df,
                vsp_type='route',
                fleet_sizes=fleet_sizes,
                all_distances=route_distance_matrix,
                minimize_option='both',
                version=3,
                solver_output=False,
                generate_plots=False,  # We'll generate plot separately
                extra_vehicles=extra_vehicles
            )
            
            return {
                'results': results,
                'optimizer': optimizer,
                'combined_df': combined_df,
                'route_distance_matrix': route_distance_matrix
            }
            
    except Exception as e:
        logger.error(f"Error running Route-Level Multi-Depot Schedule optimization: {e}", exc_info=True)
        st.error(f"Error running Route-Level Multi-Depot Schedule optimization: {str(e)}")
        return None


def main():
    """Main Streamlit app."""

    # Professional Header with Transportation Theme
    # Add spacing to push content down below header
    st.markdown("<div style='margin-top: 1.5rem; padding-top: 1rem;'></div>", unsafe_allow_html=True)
    
    col_header1, col_header2 = st.columns([3, 1])
    with col_header1:
        st.markdown('<p class="main-header">Multi-Depot Route Scheduling System</p>', unsafe_allow_html=True)
        st.markdown('<p class="sub-header">Comprehensive Route Performance & Schedule Classification Dashboard</p>', unsafe_allow_html=True)
    with col_header2:
        st.markdown("""
        <div style="text-align: right; padding-top: 1rem;">
            <svg width="80" height="80" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg">
                <circle cx="50" cy="50" r="45" fill="#0066cc" opacity="0.1"/>
                <path d="M30 60 L50 40 L70 60 L65 60 L65 70 L35 70 L35 60 Z" fill="#0066cc"/>
                <circle cx="35" cy="75" r="5" fill="#003366"/>
                <circle cx="65" cy="75" r="5" fill="#003366"/>
            </svg>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("---")

    # Load data (cached) - show error if files are missing
    preprocessor, schedule_trip_master, route_numbers, route_master, actual_trips = load_and_preprocess_data()

    if preprocessor is None:
        # Check if it's a file missing error
        files_exist, missing_files, error_msg = check_data_files()
        if not files_exist:
            st.error(error_msg)
        else:
            st.error("Failed to load data. Please check your data files and logs for details.")
        return

    # Professional Sidebar for route selection
    with st.sidebar:
        st.markdown("""
        <div style="background: linear-gradient(135deg, #003366 0%, #0066cc 100%);
                    padding: 1.5rem; border-radius: 8px; margin-bottom: 1.5rem;">
            <h2 style="color: white; margin: 0; font-size: 1.5rem;">Route Selection</h2>
            <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.9rem;">
                Search and analyze route schedules
            </p>
        </div>
        """, unsafe_allow_html=True)

        # Route number input with autocomplete
        st.markdown("### Search Route")
        route_query_raw = st.text_input(
            "Enter route number:",
            placeholder="e.g., K-2, 221, HSS",
            key="route_search",
            help="Type to filter available routes from Route Master"
        )
        
        # Validate and sanitize route query
        route_query = None
        if route_query_raw:
            is_valid, sanitized_query, error_msg = validate_route_query(route_query_raw)
            if is_valid:
                route_query = sanitized_query
            else:
                st.error(f"**Invalid route query:** {error_msg}")
                if sanitized_query:
                    st.info(f"Using sanitized query: '{sanitized_query}'")
                    route_query = sanitized_query
                else:
                    route_query = None

        # Route Master Selection Filter (replaces the old route selectbox)
        selected_route = None
        if route_query:
            if route_master is not None and not route_master.empty:
                try:
                    if 'Route Number' in route_master.columns:
                        # Filter route master for routes starting with entered route (case-insensitive)
                        route_query_upper = route_query.strip().upper()
                        
                        # Convert Route Number column to string and handle NaN values
                        route_master_clean = route_master.copy()
                        route_master_clean['Route Number'] = route_master_clean['Route Number'].astype(str)
                        
                        # Try case-insensitive matching - routes starting with query
                        all_route_ids = route_master_clean[
                            route_master_clean['Route Number'].str.upper().str.startswith(route_query_upper, na=False)
                        ]['Route Number'].dropna().unique().tolist()
                        
                        # Remove 'nan' strings if any
                        all_route_ids = [r for r in all_route_ids if r.lower() != 'nan']
                        
                        if all_route_ids:
                            # Sort routes for better display
                            all_route_ids = sorted(all_route_ids)
                            
                            st.markdown(f"""
                            <div style="background-color: #e8f4f8; padding: 0.8rem; border-radius: 6px; margin: 1rem 0;">
                                <strong style="color: #0066cc;">Found {len(all_route_ids)} route(s) in Route Master</strong>
                                <p style="color: #555; font-size: 0.85rem; margin: 0.3rem 0 0 0;">
                                    Routes starting with "{route_query}"
                                </p>
                            </div>
                            """, unsafe_allow_html=True)
                            
                            # Create selectbox for route master selection
                            selected_route = st.selectbox(
                                "Select route from Route Master:",
                                options=all_route_ids,
                                index=0 if all_route_ids else None,
                                key="route_master_selectbox",
                                help="Select a specific route from Route Master for analysis"
                            )
                        else:
                            # If no exact match, try case-insensitive contains search
                            all_route_ids = route_master_clean[
                                route_master_clean['Route Number'].str.upper().str.contains(route_query_upper, na=False, regex=False)
                            ]['Route Number'].dropna().unique().tolist()
                            
                            # Remove 'nan' strings if any
                            all_route_ids = [r for r in all_route_ids if r.lower() != 'nan']
                            
                            if all_route_ids:
                                all_route_ids = sorted(all_route_ids)
                                st.markdown(f"""
                                <div style="background-color: #fff3cd; padding: 0.8rem; border-radius: 6px; margin: 1rem 0;">
                                    <strong style="color: #856404;">Found {len(all_route_ids)} route(s) containing "{route_query}"</strong>
                                    <p style="color: #555; font-size: 0.85rem; margin: 0.3rem 0 0 0;">
                                        Showing routes that contain your search term
                                    </p>
                                </div>
                                """, unsafe_allow_html=True)
                                
                                selected_route = st.selectbox(
                                    "Select route from Route Master:",
                                    options=all_route_ids,
                                    index=0 if all_route_ids else None,
                                    key="route_master_selectbox",
                                    help="Select a specific route from Route Master for analysis"
                                )
                            else:
                                # Show sample routes for debugging
                                sample_routes = route_master_clean['Route Number'].dropna().unique()[:10].tolist()
                                sample_routes = [str(r) for r in sample_routes if str(r).lower() != 'nan' and str(r).strip()]
                                
                                # Also check total unique routes
                                total_routes = len(route_master_clean['Route Number'].dropna().unique())
                                
                                st.warning(f"""
                                **No routes found in Route Master matching '{route_query}'**
                                
                                **Debug Info:**
                                - Route Master loaded: {len(route_master)} rows
                                - Total unique routes: {total_routes}
                                - Search query (uppercase): '{route_query_upper}'
                                
                                **Troubleshooting:**
                                - Try uppercase: 'K-2' instead of 'k-2'
                                - Check spelling
                                - Sample routes in Route Master: {', '.join(sample_routes[:5]) if sample_routes else 'None'}
                                """)
                                selected_route = None
                    else:
                        st.warning(f"Route Master file does not have 'Route Number' column. Available columns: {list(route_master.columns)}")
                        selected_route = None
                except Exception as e:
                    logger.error(f"Error filtering route master: {e}", exc_info=True)
                    st.error(f"**Error filtering Route Master:**\n\n{str(e)}\n\nPlease check the logs for details.")
                    selected_route = None
            elif route_master is None:
                st.warning("**Route Master data not loaded.**\n\nPlease ensure Route Master file exists at the configured path.")
                # Fallback: use route_query directly if Route Master not available
                if route_query:
                    selected_route = route_query
                    st.info(f"Using entered route '{route_query}' directly (Route Master not available)")
                else:
                    selected_route = None
            else:
                st.warning("**Route Master is empty.**\n\nPlease check the Route Master file.")
                # Fallback: use route_query directly if Route Master is empty
                if route_query:
                    selected_route = route_query
                    st.info(f"Using entered route '{route_query}' directly (Route Master is empty)")
                else:
                    selected_route = None

        st.markdown("---")
        
        # Dedicated Schedule Threshold Slider (before VSP container)
        st.markdown("### Schedule Classification Parameters")
        if 'dedication_threshold' not in st.session_state:
            st.session_state.dedication_threshold = DEDICATION_THRESHOLD
        
        dedication_threshold = st.slider(
            "Dedicated Schedule Threshold",
            min_value=0.0,
            max_value=1.0,
            value=st.session_state.dedication_threshold,
            step=0.01,
            help="Minimum percentage of trips on a route required for a schedule to be classified as 'Dedicated'. Default: 0.60 (60%)",
            key="dedication_threshold_slider"
        )
        st.session_state.dedication_threshold = dedication_threshold
        
        st.markdown(f"""
        <div style="background-color: #e8f4f8; padding: 0.8rem; border-radius: 6px; margin-bottom: 1rem;">
            <p style="margin: 0; color: #0066cc; font-size: 0.85rem;">
                <strong>Current Threshold:</strong> {dedication_threshold:.0%} - Schedules with ≥{dedication_threshold:.0%} trips on the selected route are classified as Dedicated.
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("---")
        
        # Vehicle Scheduling Problem card
        st.markdown("""
        <div style="background: linear-gradient(135deg, #28a745 0%, #20c997 100%);
                    padding: 1.5rem; border-radius: 8px; margin-bottom: 1.5rem;">
            <h2 style="color: white; margin: 0; font-size: 1.5rem;">Route-Level Multi-Depot Schedule Optimization</h2>
            <p style="color: rgba(255,255,255,0.95); margin: 0.5rem 0 0 0; font-size: 0.9rem; line-height: 1.4;">
                Custom timetable generation with variable frequency optimization. 
                Maximizes trip coverage while minimizing vehicle interlining distance 
                through network flow optimization.
            </p>
        </div>
        """, unsafe_allow_html=True)

        # Matched Route IDs Filter (after VSP container) - Split into UP and DOWN
        matched_route_id_up = None
        matched_route_id_down = None
        
        if selected_route and route_master is not None and actual_trips is not None:
            try:
                # Get route info (Source and Destination) from route_master
                route_info = route_master[route_master['Route Number'] == selected_route]
                
                if not route_info.empty and 'Source' in route_info.columns and 'Destination' in route_info.columns:
                    source = route_info['Source'].values[0]
                    destination = route_info['Destination'].values[0]
                    
                    if pd.notna(source) and pd.notna(destination):
                        # Filter actual_trips for UP and DOWN directions based on selected route
                        up_route_trips = actual_trips[
                            (actual_trips['route_id'].str.startswith(str(selected_route))) &
                            (actual_trips['route_id'].str.split('_').str[0] == str(selected_route)) &
                            (actual_trips['route_id'].str.split('_').str[-1] == 'UP')
                        ]
                        
                        down_route_trips = actual_trips[
                            (actual_trips['route_id'].str.startswith(str(selected_route))) &
                            (actual_trips['route_id'].str.split('_').str[0] == str(selected_route)) &
                            (actual_trips['route_id'].str.split('_').str[-1] == 'DOWN')
                        ]
                        
                        # Helper function to format route ID for display
                        def format_route_id_display(route_id_str, direction):
                            """Format route_id as 'route_number start_bus_stop_id end_bus_stop_id' for UP
                            or 'route_number end_bus_stop_id start_bus_stop_id' for DOWN"""
                            parts = str(route_id_str).split('_')
                            if len(parts) >= 4:
                                route_number = parts[0]
                                start_bus_stop_id = parts[1]
                                end_bus_stop_id = parts[2]
                                if direction == 'UP':
                                    return f"{route_number} {start_bus_stop_id} {end_bus_stop_id}"
                                else:  # DOWN
                                    return f"{route_number} {end_bus_stop_id} {start_bus_stop_id}"
                            return route_id_str
                        
                        # Create route ID matchers and find matches
                        matched_route_ids_up = None
                        matched_route_ids_down = None
                        
                        if not up_route_trips.empty and 'route_id' in up_route_trips.columns:
                            route_id_matcher_up = RouteIdMatcher(up_route_trips['route_id'].unique().tolist())
                            matched_route_ids_up = route_id_matcher_up.find_route(source, destination)
                        
                        if not down_route_trips.empty and 'route_id' in down_route_trips.columns:
                            route_id_matcher_down = RouteIdMatcher(down_route_trips['route_id'].unique().tolist())
                            matched_route_ids_down = route_id_matcher_down.find_route(source, destination)
                        
                        # Display UP direction filter
                        st.markdown("### Matched Route IDs - UP Direction")
                        if matched_route_ids_up:
                            # Create formatted display options and mapping
                            formatted_up_options = []
                            route_id_to_formatted_up = {}
                            for route_id in sorted(matched_route_ids_up):
                                formatted = format_route_id_display(route_id, 'UP')
                                formatted_up_options.append(formatted)
                                route_id_to_formatted_up[formatted] = route_id
                            
                            st.markdown(f"""
                            <div style="background-color: #e8f5e9; padding: 0.8rem; border-radius: 6px; margin: 1rem 0;">
                                <p style="color: #555; font-size: 0.85rem; margin: 0;">
                                    Found {len(formatted_up_options)} matched route ID(s) for UP direction
                                    <br>Source: <strong>{source}</strong> → Destination: <strong>{destination}</strong>
                                </p>
                            </div>
                            """, unsafe_allow_html=True)
                            
                            selected_formatted_up = st.selectbox(
                                "Select matched route ID (UP):",
                                options=formatted_up_options,
                                index=0 if formatted_up_options else None,
                                key="matched_route_id_up_selectbox",
                                help="Select a matched route ID for UP direction (format: route_number start_bus_stop_id end_bus_stop_id)"
                            )
                            
                            # Map back to actual route_id
                            if selected_formatted_up:
                                matched_route_id_up = route_id_to_formatted_up[selected_formatted_up]
                                st.session_state.matched_route_id_up = matched_route_id_up
                            else:
                                st.session_state.matched_route_id_up = None
                        else:
                            st.info(f"No matched route IDs found for UP direction (Source: {source} → Destination: {destination})")
                        
                        # Display DOWN direction filter
                        st.markdown("### Matched Route IDs - DOWN Direction")
                        if matched_route_ids_down:
                            # Create formatted display options and mapping
                            formatted_down_options = []
                            route_id_to_formatted_down = {}
                            for route_id in sorted(matched_route_ids_down):
                                formatted = format_route_id_display(route_id, 'DOWN')
                                formatted_down_options.append(formatted)
                                route_id_to_formatted_down[formatted] = route_id
                            
                            st.markdown(f"""
                            <div style="background-color: #fff3e0; padding: 0.8rem; border-radius: 6px; margin: 1rem 0;">
                                <p style="color: #555; font-size: 0.85rem; margin: 0;">
                                    Found {len(formatted_down_options)} matched route ID(s) for DOWN direction
                                    <br>Source: <strong>{source}</strong> → Destination: <strong>{destination}</strong>
                                </p>
                            </div>
                            """, unsafe_allow_html=True)
                            
                            selected_formatted_down = st.selectbox(
                                "Select matched route ID (DOWN):",
                                options=formatted_down_options,
                                index=0 if formatted_down_options else None,
                                key="matched_route_id_down_selectbox",
                                help="Select a matched route ID for DOWN direction (format: route_number end_bus_stop_id start_bus_stop_id)"
                            )
                            
                            # Map back to actual route_id
                            if selected_formatted_down:
                                matched_route_id_down = route_id_to_formatted_down[selected_formatted_down]
                                st.session_state.matched_route_id_down = matched_route_id_down
                            else:
                                st.session_state.matched_route_id_down = None
                        else:
                            st.info(f"No matched route IDs found for DOWN direction (Source: {source} → Destination: {destination})")
                    else:
                        st.warning(f"Source or Destination not available for route {selected_route}")
                else:
                    st.warning(f"Route info not found or missing Source/Destination columns for route {selected_route}")
            except Exception as e:
                logger.error(f"Error finding matched route IDs: {e}", exc_info=True)
                st.error(f"Error finding matched route IDs: {str(e)}")

        st.markdown("---")
        
        # VSP Parameters Section
        st.markdown("""
        <div style="background: linear-gradient(135deg, #6c757d 0%, #495057 100%);
                    padding: 1.2rem; border-radius: 8px; margin-bottom: 1.5rem;">
            <h3 style="color: white; margin: 0; font-size: 1.2rem;">Route-Level Multi-Depot Schedule Optimization Parameters</h3>
            <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.85rem;">
                Configure Route-Level Multi-Depot Schedule Optimization parameters
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        # Initialize session state for VSP parameters
        if 'base_inter_departure_time' not in st.session_state:
            st.session_state.base_inter_departure_time = 15
        if 'extra_vehicles' not in st.session_state:
            st.session_state.extra_vehicles = 0
        
        # Display selected schedule timing information
        if selected_route:
            # Try to get schedule types from multiselect widget key first (most reliable)
            multiselect_key = f'schedule_types_multiselect_{selected_route}'
            schedule_types_key = f'selected_schedule_types_{selected_route}'
            
            # Get from multiselect widget key (if widget has been rendered)
            # Check if widget key exists in session state (means widget has been rendered)
            widget_value = None
            if multiselect_key in st.session_state:
                widget_value = st.session_state[multiselect_key]
            
            # Get from manual session state key
            manual_value = st.session_state.get(schedule_types_key, None)
            
            # Use widget value if available (most reliable), otherwise use manual value
            if widget_value is not None:
                selected_schedule_types_for_display = widget_value if isinstance(widget_value, list) else []
            elif manual_value is not None:
                selected_schedule_types_for_display = manual_value if isinstance(manual_value, list) else []
            else:
                # Neither key exists - widget hasn't been rendered yet
                # Try to get available schedule types from a quick analysis to show defaults
                try:
                    # Quick analysis to get available schedule types (cached, so should be fast)
                    temp_analysis = analyze_route(preprocessor, schedule_trip_master, selected_route)
                    if temp_analysis and temp_analysis.get('available_schedule_types'):
                        # Use all available schedule types as default (matching widget behavior)
                        selected_schedule_types_for_display = temp_analysis['available_schedule_types']
                    else:
                        # Fallback: use all schedule types from SCHEDULE_TIMING config
                        selected_schedule_types_for_display = list(SCHEDULE_TIMING.keys())
                except:
                    # If analysis fails, use all schedule types from SCHEDULE_TIMING config as default
                    selected_schedule_types_for_display = list(SCHEDULE_TIMING.keys())
            
            # Filter out empty strings, None values, and ensure we have valid schedule types
            selected_schedule_types_for_display = [st for st in selected_schedule_types_for_display if st and isinstance(st, str) and st.strip()]
            
            if selected_schedule_types_for_display:
                st.markdown("### Selected Schedule Timing")
                schedule_timing_info = []
                
                for schedule_type in selected_schedule_types_for_display:
                    if schedule_type in SCHEDULE_TIMING:
                        start_time = SCHEDULE_TIMING[schedule_type]["start_time"]
                        end_time = SCHEDULE_TIMING[schedule_type]["end_time"]
                        schedule_timing_info.append({
                            "Schedule Type": schedule_type,
                            "Start Time": start_time,
                            "End Time": end_time
                        })
                
                if schedule_timing_info:
                    # Display in a nice card format
                    for info in schedule_timing_info:
                        st.markdown(f"""
                        <div style="background-color: #e8f4f8; padding: 0.8rem; border-radius: 6px; border-left: 4px solid #0066cc; margin-bottom: 0.5rem;">
                            <p style="margin: 0; color: #0066cc; font-size: 0.95rem;">
                                <strong>{info['Schedule Type']}:</strong> {info['Start Time']} - {info['End Time']}
                            </p>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    st.info("Schedule timing information not available for selected schedule types.")
            else:
                st.info("Please select schedule types in the main dashboard to see timing information.")
        
        st.markdown("---")
        
        # Slider for BASE_INTER_DEPARTURE_TIME
        base_inter_departure_time = st.slider(
            "Base Inter-Departure Time (minutes):",
            min_value=5,
            max_value=60,
            value=st.session_state.base_inter_departure_time,
            step=1,
            key="base_inter_departure_time_slider",
            help="Base interval between departures in minutes"
        )
        st.session_state.base_inter_departure_time = base_inter_departure_time
        
        # Slider for EXTRA_VEHICLES
        extra_vehicles = st.slider(
            "Extra Vehicles:",
            min_value=0,
            max_value=20,
            value=st.session_state.extra_vehicles,
            step=1,
            key="extra_vehicles_slider",
            help="Additional vehicles to add to the fleet"
        )
        st.session_state.extra_vehicles = extra_vehicles
        
        st.markdown("---")
        
        # Interval Adjustments Section
        st.markdown("""
        <div style="background: linear-gradient(135deg, #6f42c1 0%, #5a32a3 100%);
                    padding: 1.2rem; border-radius: 8px; margin-bottom: 1rem;">
            <h3 style="color: white; margin: 0; font-size: 1.2rem;">Frequency Adjustments by Time Period</h3>
            <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.85rem;">
                Adjust departure frequency for different time periods (percentage change from base interval)
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        # User-friendly period names and descriptions (matching TIME_PERIODS from config)
        PERIOD_INFO = {
            "NonPeak1": {
                "display_name": "Early Morning (Midnight - 7:00 AM)",
                "time_range": "00:00 - 06:59",
                "description": "Low demand period"
            },
            "MorningPeak": {
                "display_name": "Morning Peak (7:00 AM - 11:00 AM)",
                "time_range": "07:00 - 10:59",
                "description": "High demand - commuter rush"
            },
            "InterPeak": {
                "display_name": "Midday (11:00 AM - 4:30 PM)",
                "time_range": "11:00 - 16:29",
                "description": "Moderate demand period"
            },
            "EveningPeak": {
                "display_name": "Evening Peak (4:30 PM - 9:00 PM)",
                "time_range": "16:30 - 20:59",
                "description": "High demand - evening rush"
            },
            "NonPeak2": {
                "display_name": "Late Night (9:00 PM - Midnight)",
                "time_range": "21:00 - 23:59",
                "description": "Low demand period"
            }
        }
        
        # Initialize session state for interval adjustments
        if 'interval_adjustments' not in st.session_state:
            st.session_state.interval_adjustments = {
                "NonPeak1": 0,
                "MorningPeak": 0,
                "InterPeak": 0,
                "EveningPeak": 0,
                "NonPeak2": 0
            }
        
        # Display help text
        st.info("""
        **How it works:**
        - **Positive values** (e.g., +20%): Increase interval = fewer trips = lower frequency
        - **Negative values** (e.g., -20%): Decrease interval = more trips = higher frequency
        - **Zero (0%)**: Use base interval without adjustment
        
        **Example:** If base interval is 15 minutes and you set Morning Peak to -20%, 
        the interval becomes 12 minutes (more frequent trips during peak hours).
        """)
        
        # Create sliders for each period in a clean layout
        for period_key in ["NonPeak1", "MorningPeak", "InterPeak", "EveningPeak", "NonPeak2"]:
            period_info = PERIOD_INFO[period_key]
            
            # Create a container for each period with visual separation
            with st.container():
                col_label, col_slider, col_value = st.columns([2, 3, 1])
                
                with col_label:
                    st.markdown(f"""
                    <div style="padding-top: 0.5rem;">
                        <strong style="color: #333; font-size: 0.95rem;">{period_info['display_name']}</strong><br>
                        <span style="color: #666; font-size: 0.8rem;">{period_info['time_range']}</span><br>
                        <span style="color: #888; font-size: 0.75rem; font-style: italic;">{period_info['description']}</span>
                    </div>
                    """, unsafe_allow_html=True)
                
                with col_slider:
                    adjustment_value = st.slider(
                        "",
                        min_value=-50,
                        max_value=100,
                        value=st.session_state.interval_adjustments[period_key],
                        step=5,
                        key=f"interval_adj_{period_key}",
                        help=f"Adjustment percentage for {period_info['display_name']}"
                    )
                    st.session_state.interval_adjustments[period_key] = adjustment_value
                
                with col_value:
                    # Display current value with color coding
                    if adjustment_value > 0:
                        color = "#dc3545"  # Red for increased interval (fewer trips)
                        symbol = "+"
                    elif adjustment_value < 0:
                        color = "#28a745"  # Green for decreased interval (more trips)
                        symbol = ""
                    else:
                        color = "#6c757d"  # Gray for no change
                        symbol = ""
                    
                    st.markdown(f"""
                    <div style="padding-top: 0.5rem; text-align: center;">
                        <span style="color: {color}; font-weight: bold; font-size: 1.1rem;">
                            {symbol}{adjustment_value}%
                        </span>
                    </div>
                    """, unsafe_allow_html=True)
                
                # Add subtle separator
                st.markdown("<div style='margin-bottom: 0.8rem; border-bottom: 1px solid #e0e0e0;'></div>", unsafe_allow_html=True)
        
        # Summary box showing current settings
        st.markdown("""
        <div style="background-color: #f8f9fa; padding: 0.8rem; border-radius: 6px; border-left: 4px solid #6f42c1; margin-top: 0.5rem;">
            <p style="margin: 0; color: #555; font-size: 0.85rem;">
                <strong>Current Settings:</strong> Base interval ({base_inter_departure_time} min) with period-specific adjustments applied.
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("---")
        
        # Mandatory Trips Section
        st.markdown("""
        <div style="background: linear-gradient(135deg, #dc3545 0%, #c82333 100%);
                    padding: 1.2rem; border-radius: 8px; margin-bottom: 1.5rem;">
            <h3 style="color: white; margin: 0; font-size: 1.2rem;">Mandatory Trips</h3>
            <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.85rem;">
                Add mandatory trips to insert into the schedule
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        # Initialize session state for mandatory trips
        if 'mandatory_trips' not in st.session_state:
            st.session_state.mandatory_trips = []
        
        # Display existing mandatory trips
        if st.session_state.mandatory_trips:
            st.markdown("**Current Mandatory Trips:**")
            for idx, trip in enumerate(st.session_state.mandatory_trips):
                # Trip info box
                st.markdown(f"""
                <div style="background-color: #f8f9fa; padding: 0.6rem 0.8rem; border-radius: 4px; margin: 0.3rem 0 0.2rem 0;">
                    <span style="font-size: 0.9rem;">
                        <strong>Direction:</strong> {trip['direction']} | 
                        <strong>Time:</strong> {trip['departure_time']} | 
                        <strong>Duration:</strong> {trip['duration']} min | 
                        <strong>Depot:</strong> {trip['depot']}
                    </span>
                </div>
                """, unsafe_allow_html=True)
                
                # Remove button below the trip
                if st.button("Remove", key=f"remove_trip_{idx}", type="secondary", use_container_width=True):
                    st.session_state.mandatory_trips.pop(idx)
                    st.rerun()
                
                # Add spacing between trips
                st.markdown("<div style='margin-bottom: 0.5rem;'></div>", unsafe_allow_html=True)
        
        # Form to add new mandatory trip
        with st.form("add_mandatory_trip_form", clear_on_submit=True):
            st.markdown("**Add New Mandatory Trip:**")
            
            # Get available depots for the selected route and schedule types
            available_depots = []
            if selected_route:
                # Get selected schedule types from session state
                schedule_types_key = f'selected_schedule_types_{selected_route}'
                selected_schedule_types_for_depots = st.session_state.get(schedule_types_key, [])
                
                # Quick analysis to get depots for this route and schedule types
                try:
                    temp_analysis = analyze_route(
                        preprocessor, 
                        schedule_trip_master, 
                        selected_route,
                        schedule_types=selected_schedule_types_for_depots if selected_schedule_types_for_depots else None
                    )
                    if temp_analysis and temp_analysis.get('depots'):
                        available_depots = temp_analysis['depots']
                except:
                    # If analysis fails, try to get depots from route_trips directly
                    try:
                        route_trips = preprocessor.filter_by_route_number(
                            schedule_trip_master,
                            route_prefix=selected_route
                        )
                        if not route_trips.empty and selected_schedule_types_for_depots:
                            route_trips = route_trips[route_trips['Schedule Type Identifier'].isin(selected_schedule_types_for_depots)]
                        
                        if 'Depot Identifier' in route_trips.columns:
                            available_depots = sorted(route_trips['Depot Identifier'].dropna().unique().tolist())
                        elif 'Depot' in route_trips.columns:
                            available_depots = sorted(route_trips['Depot'].dropna().unique().tolist())
                    except:
                        pass
            
            # If no depots found, provide a default list or empty
            if not available_depots:
                available_depots = ["Depot-08"]  # Fallback default
            
            # Prepend "Select" as the first option
            depot_options = ["Select"] + available_depots
            
            col1, col2 = st.columns(2)
            
            with col1:
                new_direction = st.selectbox(
                    "Direction:",
                    options=["UP", "DOWN"],
                    key="new_trip_direction"
                )
                new_departure_time = st.text_input(
                    "Departure Time (HH:MM:SS):",
                    value="00:00:00",
                    key="new_trip_time",
                    help="Format: HH:MM:SS (e.g., 09:15:00)"
                )
            
            with col2:
                new_duration = st.number_input(
                    "Duration (minutes):",
                    min_value=0,
                    max_value=300,
                    value=0,
                    step=1,
                    key="new_trip_duration"
                )
                new_depot = st.selectbox(
                    "Depot:",
                    options=depot_options,
                    index=0,
                    key="new_trip_depot",
                    help="Select depot for this route and schedule type"
                )
            
            submitted = st.form_submit_button("Add Trip", type="primary")
            
            if submitted:
                # Validate depot selection
                if new_depot == "Select":
                    st.error("Please select a depot from the dropdown menu.")
                else:
                    # Validate time format
                    try:
                        # Validate HH:MM:SS format
                        time_parts = new_departure_time.split(':')
                        if len(time_parts) != 3:
                            raise ValueError("Invalid format")
                        hour, minute, second = map(int, time_parts)
                        if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
                            raise ValueError("Invalid time range")
                        
                        # Validate departure time is within schedule time range
                        departure_time_valid = True
                        schedule_time_error = None
                        
                        # Get selected schedule types for this route
                        schedule_types_key = f'selected_schedule_types_{selected_route}'
                        selected_schedule_types_for_validation = st.session_state.get(schedule_types_key, [])
                        
                        # If no schedule types selected, use all available schedule types from SCHEDULE_TIMING
                        if not selected_schedule_types_for_validation:
                            selected_schedule_types_for_validation = list(SCHEDULE_TIMING.keys())
                        
                        # Check if departure time is within any of the selected schedule type ranges
                        departure_time_obj = datetime.strptime(new_departure_time, "%H:%M:%S").time()
                        time_within_range = False
                        schedule_ranges = []
                        
                        for schedule_type in selected_schedule_types_for_validation:
                            if schedule_type in SCHEDULE_TIMING:
                                start_time_str = SCHEDULE_TIMING[schedule_type]["start_time"]
                                end_time_str = SCHEDULE_TIMING[schedule_type]["end_time"]
                                
                                start_time_obj = datetime.strptime(start_time_str, "%H:%M:%S").time()
                                end_time_obj = datetime.strptime(end_time_str, "%H:%M:%S").time()
                                
                                schedule_ranges.append(f"{schedule_type} ({start_time_str} - {end_time_str})")
                                
                                # Check if departure time is within this schedule's time range
                                if start_time_obj <= departure_time_obj <= end_time_obj:
                                    time_within_range = True
                                    break
                        
                        if not time_within_range and selected_schedule_types_for_validation:
                            departure_time_valid = False
                            schedule_list = ", ".join(selected_schedule_types_for_validation)
                            ranges_list = " | ".join(schedule_ranges)
                            schedule_time_error = f"Departure time '{new_departure_time}' is out of the specified time range for schedule type(s): {schedule_list}. Valid time ranges: {ranges_list}"
                        
                        if not departure_time_valid:
                            st.error(f"**Out of specified time range:** {schedule_time_error}")
                        else:
                            # Add new trip
                            new_trip = {
                                "direction": new_direction,
                                "departure_time": new_departure_time,
                                "duration": int(new_duration),
                                "depot": new_depot
                            }
                            st.session_state.mandatory_trips.append(new_trip)
                            st.success(f"Added mandatory trip: {new_direction} at {new_departure_time}")
                            st.rerun()
                    except ValueError as e:
                        if "Invalid time format" in str(e) or "Invalid format" in str(e) or "Invalid time range" in str(e):
                            st.error("Invalid time format. Please use HH:MM:SS (e.g., 09:15:00)")
                        else:
                            st.error(f"Error validating time: {str(e)}")
                    except Exception as e:
                        logger.error(f"Error adding mandatory trip: {e}", exc_info=True)
                        st.error(f"Error adding mandatory trip: {str(e)}")
        
        st.markdown("---")
        
        # Run VSP Optimization Button
        if selected_route:
            st.markdown("""
            <div style="background: linear-gradient(135deg, #28a745 0%, #20c997 100%);
                        padding: 1.2rem; border-radius: 8px; margin-bottom: 1.5rem;">
                <h3 style="color: white; margin: 0; font-size: 1.2rem;">Run Route-Level Multi-Depot Schedule Optimization</h3>
                <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.85rem;">
                    Execute Route-Level Multi-Depot Schedule Optimization
                </p>
            </div>
            """, unsafe_allow_html=True)
            
            if st.button("🚀 Run Route-Level Multi-Depot Schedule Optimization", type="primary", use_container_width=True, key="run_vsp_button"):
                st.session_state.run_vsp = True
                st.rerun()

        st.markdown("---")

        # Statistics card in sidebar
        st.markdown("""
        <div style="background: linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%);
                    padding: 1rem; border-radius: 8px; border-left: 4px solid #0066cc;">
            <h4 style="color: #003366; margin: 0 0 0.5rem 0;">System Statistics</h4>
            <p style="color: #555; margin: 0; font-size: 1.1rem;">
                <strong style="color: #0066cc;">{}</strong> routes available
            </p>
        </div>
        """.format(len(route_numbers)), unsafe_allow_html=True)

    # Main content area
    if selected_route:
        # Use selected route from Route Master for analysis
        analysis_route = selected_route  # This is already from Route Master
        
        # Professional route header
        st.markdown(f"""
        <div style="background: linear-gradient(135deg, #003366 0%, #0066cc 100%);
                    padding: 2rem; border-radius: 10px; margin-bottom: 2rem; color: white;">
            <h1 style="color: white; margin: 0; font-size: 2.2rem; font-weight: 700;">
                Route Analysis: <span style="background: rgba(255,255,255,0.2); padding: 0.3rem 1rem; border-radius: 6px;">{analysis_route}</span>
            </h1>
            <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 1rem;">
                Comprehensive schedule classification and performance metrics
            </p>
        </div>
        """, unsafe_allow_html=True)

        # First, get initial analysis to see available schedule types
        with st.spinner(f"Loading route data for {analysis_route}..."):
            initial_analysis = analyze_route(preprocessor, schedule_trip_master, analysis_route)
        
        if initial_analysis is None:
            st.error("Failed to load route data. Please try again or contact system administrator.")
            return
        
        # Schedule Type Filter Section
        st.markdown("### Filters")
        col_filter1, col_filter2 = st.columns([2, 1])
        
        with col_filter1:
            # Get available schedule types from the route data
            available_schedule_types = []
            if initial_analysis['route_trips'] is not None and not initial_analysis['route_trips'].empty:
                if 'Schedule Type Identifier' in initial_analysis['route_trips'].columns:
                    available_schedule_types = sorted(initial_analysis['route_trips']['Schedule Type Identifier'].dropna().unique().tolist())
            
            # Initialize session state for selected schedule types (preserve across reruns)
            schedule_types_key = f'selected_schedule_types_{analysis_route}'
            if schedule_types_key not in st.session_state:
                st.session_state[schedule_types_key] = available_schedule_types.copy() if available_schedule_types else []
            
            if available_schedule_types:
                # Use session state value as default if it's valid, otherwise use all available
                default_selection = st.session_state[schedule_types_key] if set(st.session_state[schedule_types_key]).issubset(set(available_schedule_types)) else available_schedule_types
                
                multiselect_widget_key = f"schedule_types_multiselect_{analysis_route}"
                
                # Ensure widget key is initialized with default selection if it doesn't exist
                # This ensures the sidebar can read the value even before first interaction
                # Only set if the key doesn't exist (before widget is instantiated)
                if multiselect_widget_key not in st.session_state:
                    st.session_state[multiselect_widget_key] = default_selection
                
                selected_schedule_types = st.multiselect(
                    "Filter by Schedule Types:",
                    options=available_schedule_types,
                    default=default_selection,
                    help="Select one or more schedule types to filter the analysis. Leave all selected to show all schedule types.",
                    key=multiselect_widget_key
                )
                
                # Sync manual key with widget value (widget manages its own state automatically)
                # Do NOT modify the widget key after widget is instantiated - Streamlit manages it
                st.session_state[schedule_types_key] = selected_schedule_types
            else:
                st.info("No schedule type information available in the data.")
                selected_schedule_types = []
                st.session_state[schedule_types_key] = []
        
        with col_filter2:
            st.markdown("<br>", unsafe_allow_html=True)  # Spacing
            if available_schedule_types:
                st.caption(f"{len(available_schedule_types)} schedule type(s) available")
        
        st.markdown("---")

        # Analyze route with filters
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        analysis = analyze_route(
            preprocessor, 
            schedule_trip_master, 
            analysis_route,
            schedule_types=selected_schedule_types if selected_schedule_types else None,
            progress_bar=progress_bar,
            status_text=status_text
        )
        
        # Clear progress indicators
        import time
        time.sleep(0.3)
        progress_bar.empty()
        status_text.empty()

        if analysis is None:
            st.error("Failed to analyze route. Please try again or contact system administrator.")
            return
        
        # Show filter summary
        if selected_schedule_types and len(selected_schedule_types) < len(available_schedule_types):
            st.info(f"**Filtered View:** Showing data for schedule types: {', '.join(selected_schedule_types)}")

        # Display metrics in professional cards
        st.markdown("### Key Performance Indicators")
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.markdown("""
            <div style="background: linear-gradient(135deg, #ffffff 0%, #e8f4f8 100%);
                        padding: 1.5rem; border-radius: 8px; border-top: 4px solid #0066cc;
                        box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 1rem;">
            """, unsafe_allow_html=True)
            st.metric(
                label="Total Trips",
                value=f"{analysis['total_trips']:,}",
                help="Total number of trips served by this route"
            )

        with col2:
            st.markdown("""
            <div style="background: linear-gradient(135deg, #ffffff 0%, #e8f5e9 100%);
                        padding: 1.5rem; border-radius: 8px; border-top: 4px solid #28a745;
                        box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 1rem;">
            """, unsafe_allow_html=True)
            # Get current threshold for help text
            current_threshold = st.session_state.get('dedication_threshold', DEDICATION_THRESHOLD)
            st.metric(
                label="Dedicated Schedules",
                value=f"{analysis['dedicated_schedules']:,}",
                help=f"Number of schedules dedicated to this route (≥{current_threshold:.0%} trips)"
            )

        with col3:
            st.markdown("""
            <div style="background: linear-gradient(135deg, #ffffff 0%, #fff3cd 100%);
                        padding: 1.5rem; border-radius: 8px; border-top: 4px solid #ffc107;
                        box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 1rem;">
            """, unsafe_allow_html=True)
            st.metric(
                label="Non-Dedicated Schedules",
                value=f"{analysis['non_dedicated_schedules']:,}",
                help="Number of schedules serving this route and others"
            )

        with col4:
            st.markdown("""
            <div style="background: linear-gradient(135deg, #ffffff 0%, #f0e6ff 100%);
                        padding: 1.5rem; border-radius: 8px; border-top: 4px solid #6f42c1;
                        box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 1rem;">
            """, unsafe_allow_html=True)
            st.metric(
                label="Depots Serving Route",
                value=f"{len(analysis['depots']):,}",
                help="Number of depots serving this route"
            )

        st.markdown("---")

        # Display depots in professional card
        if analysis['depots']:
            st.markdown("### Depots Serving This Route")
            depots_html = " ".join([f'<span class="route-badge">{depot}</span>' for depot in analysis['depots']])
            st.markdown(f"""
            <div style="background: white; padding: 1.5rem; border-radius: 8px;
                        border-left: 4px solid #0066cc; box-shadow: 0 2px 4px rgba(0,0,0,0.05);">
                <p style="margin: 0; font-size: 1rem; color: #555;">
                    {depots_html}
                </p>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.warning("No depots found serving this route.")

        st.markdown("---")

        # Display detailed summary in professional format
        if not analysis['summary_df'].empty:
            st.markdown("### Schedule Classification Summary")
            st.markdown("""
            <div style="background: #f8f9fa; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                <p style="margin: 0; color: #555; font-size: 0.9rem;">
                    <strong>Classification Criteria:</strong> Schedules with ≥{threshold:.0%} trips on route {route} are classified as Dedicated.
                </p>
            </div>
            """.format(threshold=st.session_state.get('dedication_threshold', DEDICATION_THRESHOLD), route=analysis_route), unsafe_allow_html=True)

            # Create a copy of the dataframe for display
            display_summary_df = analysis['summary_df'].copy()
            
            # Rename column if it exists
            if 'Percent Target Routes' in display_summary_df.columns:
                display_summary_df = display_summary_df.rename(columns={'Percent Target Routes': 'Percentage of Target Routes'})
            
            # Convert Percentage of Target Routes to string for left alignment
            if 'Percentage of Target Routes' in display_summary_df.columns:
                display_summary_df['Percentage of Target Routes'] = display_summary_df['Percentage of Target Routes'].astype(str)
            
            st.dataframe(
                display_summary_df,
                use_container_width=True,
                hide_index=True,
                height=400
            )

            # Download button for summary (use display dataframe with renamed column)
            csv_summary = display_summary_df.to_csv(index=False)
            st.download_button(
                label="Download Summary CSV",
                data=csv_summary,
                file_name=f"route_{analysis_route}_summary.csv",
                mime="text/csv",
                use_container_width=False
            )

        st.markdown("---")

        # Depot-wise Detailed View Section
        st.markdown("### Depot-Wise Detailed View")
        st.markdown("""
        <div style="background: #f8f9fa; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
            <p style="margin: 0; color: #555; font-size: 0.9rem;">
                <strong>View:</strong> For each depot, dedicated trips and schedules are shown on the left, 
                and non-dedicated trips and schedules are shown on the right. Table heights adjust automatically based on data volume.
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        # Get depot-wise grouped data
        depot_data = get_depot_wise_dataframes(analysis['dedicated_df'], analysis['non_dedicated_df'])
        
        if not depot_data:
            st.info("No depot information available in the data.")
        else:
            # Display each depot separately
            for depot_idx, (depot, depot_dfs) in enumerate(depot_data.items()):
                dedicated_depot_df = depot_dfs['dedicated']
                non_dedicated_depot_df = depot_dfs['non_dedicated']
                
                # Skip depot if both DataFrames are empty
                if dedicated_depot_df.empty and non_dedicated_depot_df.empty:
                    continue
                
                # Depot header
                st.markdown(f"""
                <div style="background: linear-gradient(135deg, #003366 0%, #0066cc 100%);
                            padding: 1rem 1.5rem; border-radius: 8px; margin: 1.5rem 0 1rem 0; color: white;">
                    <h3 style="color: white; margin: 0; font-size: 1.4rem; font-weight: 700;">
                        {depot}
                    </h3>
                    <p style="color: rgba(255,255,255,0.9); margin: 0.5rem 0 0 0; font-size: 0.95rem;">
                        Dedicated: {len(dedicated_depot_df)} trips ({dedicated_depot_df['Schedule Number'].nunique() if not dedicated_depot_df.empty else 0} schedules) | 
                        Non-Dedicated: {len(non_dedicated_depot_df)} trips ({non_dedicated_depot_df['Schedule Number'].nunique() if not non_dedicated_depot_df.empty else 0} schedules)
                    </p>
                </div>
                """, unsafe_allow_html=True)
                
                # Two columns for dedicated (left) and non-dedicated (right)
                col_left, col_right = st.columns(2)
                
                # Left column: Dedicated trips
                with col_left:
                    st.markdown("""
                    <div style="background: linear-gradient(135deg, #d4edda 0%, #c3e6cb 100%);
                                padding: 0.8rem 1rem; border-radius: 6px; border-left: 4px solid #28a745;
                                margin-bottom: 0.5rem;">
                        <h4 style="color: #155724; margin: 0; font-size: 1.1rem;">
                            Dedicated Trips & Schedules
                        </h4>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    if not dedicated_depot_df.empty:
                        # Calculate appropriate height (max 10 rows)
                        table_height = calculate_table_height(len(dedicated_depot_df))
                        
                        # Show only first 10 rows
                        display_df = dedicated_depot_df.head(10).copy()
                        
                        # Convert Trip Sequence column to string for left alignment
                        if 'Trip Sequence' in display_df.columns:
                            display_df['Trip Sequence'] = display_df['Trip Sequence'].astype(str)
                        
                        st.dataframe(
                            display_df,
                            use_container_width=True,
                            hide_index=True,
                            height=table_height
                        )
                        
                        # Show row count info if more than 10 rows
                        if len(dedicated_depot_df) > 10:
                            st.caption(f"Showing first 10 rows. Total: {len(dedicated_depot_df):,} rows")
                        
                        # Download button for this depot's dedicated trips
                        csv_dedicated = dedicated_depot_df.to_csv(index=False)
                        st.download_button(
                            label=f"Download {depot} Dedicated CSV",
                            data=csv_dedicated,
                            file_name=f"route_{analysis_route}_{depot}_dedicated.csv",
                            mime="text/csv",
                            use_container_width=True,
                            key=f"download_{depot}_dedicated_{depot_idx}"
                        )
                    else:
                        st.info("No dedicated trips for this depot.")
                
                # Right column: Non-dedicated trips
                with col_right:
                    st.markdown("""
                    <div style="background: linear-gradient(135deg, #fff3cd 0%, #ffeaa7 100%);
                                padding: 0.8rem 1rem; border-radius: 6px; border-left: 4px solid #ffc107;
                                margin-bottom: 0.5rem;">
                        <h4 style="color: #856404; margin: 0; font-size: 1.1rem;">
                            Non-Dedicated Trips & Schedules
                        </h4>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    if not non_dedicated_depot_df.empty:
                        # Calculate appropriate height (max 10 rows)
                        table_height = calculate_table_height(len(non_dedicated_depot_df))
                        
                        # Show only first 10 rows
                        display_df = non_dedicated_depot_df.head(10).copy()
                        
                        # Convert Trip Sequence column to string for left alignment
                        if 'Trip Sequence' in display_df.columns:
                            display_df['Trip Sequence'] = display_df['Trip Sequence'].astype(str)
                        
                        st.dataframe(
                            display_df,
                            use_container_width=True,
                            hide_index=True,
                            height=table_height
                        )
                        
                        # Show row count info if more than 10 rows
                        if len(non_dedicated_depot_df) > 10:
                            st.caption(f"Showing first 10 rows. Total: {len(non_dedicated_depot_df):,} rows")
                        
                        # Download button for this depot's non-dedicated trips
                        csv_non_dedicated = non_dedicated_depot_df.to_csv(index=False)
                        st.download_button(
                            label=f"Download {depot} Non-Dedicated CSV",
                            data=csv_non_dedicated,
                            file_name=f"route_{analysis_route}_{depot}_non_dedicated.csv",
                            mime="text/csv",
                            use_container_width=True,
                            key=f"download_{depot}_non_dedicated_{depot_idx}"
                        )
                    else:
                        st.info("No non-dedicated trips for this depot.")
                
                # Add spacing between depots
                st.markdown("<br>", unsafe_allow_html=True)
        
        # VSP Optimization Results Section
        if st.session_state.get('run_vsp', False) and selected_route:
            st.markdown("---")
            st.markdown("## Route-Level Multi-Depot Schedule Optimization Results")
            
            # Get matched route IDs from session state
            matched_route_id_up = st.session_state.get('matched_route_id_up')
            matched_route_id_down = st.session_state.get('matched_route_id_down')
            
            # Check if we have required parameters
            if matched_route_id_up and matched_route_id_down:
                # Get selected schedule types from session state
                schedule_types_key = f'selected_schedule_types_{selected_route}'
                selected_schedule_types_for_vsp = st.session_state.get(schedule_types_key, ["General Shift"])
                
                # Get interval adjustments from session state
                interval_adjustments = st.session_state.get('interval_adjustments', INTERVAL_ADJUSTMENTS)
                
                # Run optimization with selected schedule types
                vsp_result = run_vsp_optimization(
                    selected_route,
                    matched_route_id_up,
                    matched_route_id_down,
                    st.session_state.base_inter_departure_time,
                    st.session_state.extra_vehicles,
                    st.session_state.mandatory_trips,
                    schedule_types=selected_schedule_types_for_vsp if selected_schedule_types_for_vsp else ["General Shift"],
                    interval_adjustments=interval_adjustments
                )
                
                if vsp_result:
                    results = vsp_result['results']
                    optimizer = vsp_result['optimizer']
                    combined_df = vsp_result['combined_df']
                    route_distance_matrix = vsp_result['route_distance_matrix']
                    
                    # Display pre-optimization Gantt chart (all trips before vehicle assignment)
                    st.markdown("### Pre-Optimization Timetable Gantt Chart")
                    st.markdown("""
                    <div style="background-color: #e8f4f8; padding: 0.8rem; border-radius: 6px; margin-bottom: 1rem;">
                        <p style="margin: 0; color: #0066cc; font-size: 0.9rem;">
                            <strong>Note:</strong> This chart shows all generated trips (regular and mandatory) before vehicle assignment optimization.
                            Trips are sorted by departure time.
                        </p>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    try:
                        # Create Gantt chart for all trips before optimization
                        pre_opt_gantt_records = []
                        
                        # Sort trips by start time for better visualization
                        combined_df_sorted = combined_df.sort_values(by="Start Time")
                        
                        for idx, row in combined_df_sorted.iterrows():
                            # Create a display label for each trip (since no vehicle assignment yet)
                            trip_label = f"Trip-{row.get('Trip ID', idx)}"
                            if row.get("Trip Type") == "Mandatory":
                                trip_label = f"Mandatory-{row.get('Direction', '')}-{row.get('Trip ID', idx)}"
                            
                            pre_opt_gantt_records.append({
                                "Trip": trip_label,
                                "TripID": row.get("Trip ID", f"T{idx}"),
                                "Start": parse_datetime(row["Start Time"]) if isinstance(row["Start Time"], str) else row["Start Time"],
                                "End": parse_datetime(row["End Time"]) if isinstance(row["End Time"], str) else row["End Time"],
                                "Direction": row.get("Direction", ""),
                                "Trip Type": row.get("Trip Type", "Regular"),
                                "Depot": row.get("Depot", "NA"),
                                "ColorGroup": ("Mandatory-" + row.get("Direction", "")) if row.get("Trip Type") == "Mandatory" else ("Regular-" + row.get("Direction", ""))
                            })
                        
                        if pre_opt_gantt_records:
                            pre_opt_gantt_df = pd.DataFrame(pre_opt_gantt_records)
                            
                            # Color map
                            color_map = {
                                "Regular-UP": "steelblue",
                                "Regular-DOWN": "indianred",
                                "Mandatory-UP": "limegreen",
                                "Mandatory-DOWN": "gold"
                            }
                            
                            # Create timeline plot
                            fig_pre_opt = px.timeline(
                                pre_opt_gantt_df,
                                x_start="Start",
                                x_end="End",
                                y="Trip",
                                color="ColorGroup",
                                hover_data=["TripID", "Trip Type", "Direction", "Depot"],
                                title="Pre-Optimization Timetable: All Generated Trips",
                                color_discrete_map=color_map
                            )
                            
                            # Configure layout
                            trip_list = pre_opt_gantt_df["Trip"].unique().tolist()
                            fig_pre_opt.update_yaxes(
                                categoryorder="array",
                                categoryarray=trip_list,
                                autorange="reversed",
                                tickfont=dict(size=8)
                            )
                            
                            fig_pre_opt.update_layout(
                                height=max(600, min(len(trip_list) * 20, 2000)),  # Limit max height
                                title_x=0.5,
                                xaxis_title="Time",
                                yaxis_title="Trip",
                                showlegend=True
                            )
                            
                            st.plotly_chart(fig_pre_opt, use_container_width=True)
                            
                            # Show summary statistics
                            regular_trips = len(pre_opt_gantt_df[pre_opt_gantt_df["Trip Type"] == "Regular"])
                            mandatory_trips = len(pre_opt_gantt_df[pre_opt_gantt_df["Trip Type"] == "Mandatory"])
                            up_trips = len(pre_opt_gantt_df[pre_opt_gantt_df["Direction"] == "UP"])
                            down_trips = len(pre_opt_gantt_df[pre_opt_gantt_df["Direction"] == "DOWN"])
                            
                            col1, col2, col3, col4 = st.columns(4)
                            with col1:
                                st.metric("Total Trips", f"{len(pre_opt_gantt_df):,}")
                            with col2:
                                st.metric("Regular Trips", f"{regular_trips:,}")
                            with col3:
                                st.metric("Mandatory Trips", f"{mandatory_trips:,}")
                            with col4:
                                st.metric("UP / DOWN", f"{up_trips:,} / {down_trips:,}")
                        else:
                            st.warning("No trips to display in pre-optimization Gantt chart.")
                    
                    except Exception as e:
                        logger.error(f"Error generating pre-optimization Gantt chart: {e}", exc_info=True)
                        st.error(f"Error generating pre-optimization Gantt chart: {str(e)}")
                    
                    st.markdown("---")
                    
                    # Display Summary Statistics
                    st.markdown("### Optimization Summary")
                    
                    total_trips = len(combined_df)
                    assigned_trips = len(results.get('assigned_trip_ids', []))
                    unassigned_trips = len(results.get('remaining', []))
                    coverage_rate = (assigned_trips / total_trips * 100) if total_trips > 0 else 0
                    fleet_sizes = results.get('fleet_sizes', {})
                    original_fleet_sizes = results.get('original_fleet_sizes', fleet_sizes)
                    total_vehicles = sum(fleet_sizes.values())
                    original_total_vehicles = sum(original_fleet_sizes.values())
                    
                    # Calculate idleness ratio
                    avg_idle_ratio = 0.0
                    if results.get('depot_vehicle_assignments') and not results.get('infeasible_flag', False):
                        try:
                            avg_idle_ratio, vehicle_idle_ratios = optimizer.calculate_average_idleness_ratio(
                                combined_df,
                                results['depot_vehicle_assignments']
                            )
                        except Exception as e:
                            logger.warning(f"Error calculating idleness ratio: {e}")
                            avg_idle_ratio = 0.0
                    
                    # Metrics in columns
                    col1, col2, col3, col4, col5 = st.columns(5)
                    
                    with col1:
                        st.metric("TOTAL DESIRED TRIPS", f"{total_trips:,}")
                    with col2:
                        st.metric("Trips Served", f"{assigned_trips:,}", f"{coverage_rate:.1f}%")
                    with col3:
                        st.metric("Unassigned Trips", f"{unassigned_trips:,}")
                    with col4:
                        vehicle_change = total_vehicles - original_total_vehicles
                        change_str = f" ({vehicle_change:+d})" if vehicle_change != 0 else ""
                        st.metric("TOTAL VEHICLES USED", f"{total_vehicles:,}", change_str)
                    with col5:
                        st.metric("Idleness Ratio", f"{avg_idle_ratio * 100:.2f}%")
                    
                    # Display extra vehicles information if used
                    if original_fleet_sizes != fleet_sizes:
                        st.markdown("### Extra Vehicles Allocation")
                        st.markdown("""
                        <div style="background-color: #e8f5e9; padding: 1rem; border-radius: 6px; border-left: 4px solid #28a745; margin: 1rem 0;">
                            <p style="margin: 0; color: #155724; font-weight: 600;">
                                Extra vehicles were allocated using greedy optimization algorithm
                            </p>
                            <p style="margin: 0.5rem 0 0 0; color: #155724; font-size: 0.9rem;">
                                The algorithm iteratively assigns extra vehicles to depots that provide the best improvement in trip coverage.
                            </p>
                        </div>
                        """, unsafe_allow_html=True)
                        
                        extra_vehicles_data = []
                        total_extra = 0
                        for depot in sorted(fleet_sizes.keys()):
                            original_size = original_fleet_sizes.get(depot, fleet_sizes[depot])
                            current_size = fleet_sizes[depot]
                            change = current_size - original_size
                            if change != 0:
                                extra_vehicles_data.append({
                                    'Depot': depot,
                                    'Original Fleet Size': str(original_size),
                                    'New Fleet Size': str(current_size),
                                    'Extra Vehicles Added': str(change),
                                    'Change': f"+{change}" if change > 0 else str(change)
                                })
                                total_extra += change
                        
                        if extra_vehicles_data:
                            extra_vehicles_df = pd.DataFrame(extra_vehicles_data)
                            st.dataframe(extra_vehicles_df, use_container_width=True, hide_index=True)
                            
                            st.markdown(f"""
                            <div style="background-color: #fff3cd; padding: 0.8rem; border-radius: 4px; margin-top: 0.5rem;">
                                <p style="margin: 0; color: #856404;">
                                    <strong>Summary:</strong> {total_extra} extra vehicle(s) allocated across {len(extra_vehicles_data)} depot(s)
                                </p>
                                <p style="margin: 0.3rem 0 0 0; color: #856404; font-size: 0.9rem;">
                                    Original fleet: {original_total_vehicles} vehicles → Final fleet: {total_vehicles} vehicles
                                </p>
                            </div>
                            """, unsafe_allow_html=True)
                    
                    # Depot-level results
                    if results.get('depot_vehicle_assignments'):
                        st.markdown("### Depot-Level Results")
                        depot_results_data = []
                        depot_vehicle_assignments = results['depot_vehicle_assignments']
                        
                        total_unassigned_extra_vehicles = 0
                        
                        for depot, fleet_size in fleet_sizes.items():
                            depot_vehicles = [v for v in depot_vehicle_assignments.keys() if v.startswith(depot)]
                            depot_trips = []
                            for vehicle in depot_vehicles:
                                depot_trips.extend(depot_vehicle_assignments[vehicle])
                            
                            original_size = original_fleet_sizes.get(depot, fleet_size)
                            fleet_change = fleet_size - original_size
                            change_str = f" ({fleet_change:+d})" if fleet_change != 0 else ""
                            
                            vehicles_used = len(depot_vehicles)
                            unused_vehicles = fleet_size - vehicles_used
                            
                            # Calculate unassigned extra vehicles (only count extra vehicles that are unused)
                            if fleet_change > 0:
                                # Extra vehicles added to this depot
                                # Logic: 
                                # - Calculate how many extra vehicles are actually being used
                                # - extra_vehicles_used = max(0, vehicles_used - original_size)
                                # - unassigned_extra = fleet_change - extra_vehicles_used
                                
                                extra_vehicles_used = max(0, vehicles_used - original_size)
                                unassigned_extra = max(0, fleet_change - extra_vehicles_used)
                                
                                total_unassigned_extra_vehicles += unassigned_extra
                            
                            depot_results_data.append({
                                'Depot': depot,
                                'Fleet Size': f"{fleet_size}{change_str}",
                                'Vehicles Used': str(len(depot_vehicles)),
                                'Trips Served': str(len(set(depot_trips)))
                            })
                        
                        depot_results_df = pd.DataFrame(depot_results_data)
                        st.dataframe(depot_results_df, use_container_width=True, hide_index=True)
                        
                        # Calculate total allocated extra vehicles
                        total_allocated_extra = sum(fleet_sizes[d] - original_fleet_sizes.get(d, fleet_sizes[d]) for d in fleet_sizes.keys() if fleet_sizes[d] > original_fleet_sizes.get(d, fleet_sizes[d]))
                        
                        # Get requested extra vehicles from session state
                        requested_extra_vehicles = st.session_state.get('extra_vehicles', 0)
                        
                        # Display unassigned extra vehicles summary
                        if total_unassigned_extra_vehicles > 0:
                            st.markdown(f"""
                            <div style="background-color: #fff3cd; padding: 1rem; border-radius: 6px; border-left: 4px solid #ffc107; margin-top: 1rem;">
                                <p style="margin: 0; color: #856404; font-weight: 600;">
                                    Unassigned Extra Vehicles: {total_unassigned_extra_vehicles}
                                </p>
                                <p style="margin: 0.5rem 0 0 0; color: #856404; font-size: 0.9rem;">
                                    {total_unassigned_extra_vehicles} out of {total_allocated_extra} allocated extra vehicle(s) are not currently assigned to any trips.
                                    {f"({requested_extra_vehicles - total_allocated_extra} requested vehicle(s) were not allocated as all trips were already assigned.)" if requested_extra_vehicles > total_allocated_extra else ""}
                                </p>
                            </div>
                            """, unsafe_allow_html=True)
                        elif original_fleet_sizes != fleet_sizes:
                            # All allocated extra vehicles are assigned
                            if requested_extra_vehicles > total_allocated_extra:
                                # Fewer vehicles allocated than requested
                                st.markdown(f"""
                                <div style="background-color: #d1ecf1; padding: 1rem; border-radius: 6px; border-left: 4px solid #17a2b8; margin-top: 1rem;">
                                    <p style="margin: 0; color: #0c5460; font-weight: 600;">
                                        {total_allocated_extra} out of {requested_extra_vehicles} Extra Vehicles Assigned
                                    </p>
                                    <p style="margin: 0.5rem 0 0 0; color: #0c5460; font-size: 0.9rem;">
                                        {requested_extra_vehicles-total_allocated_extra} extra vehicle(s) were not assigned to any trips.
                                    </p>
                                    <p style="margin: 0.5rem 0 0 0; color: #0c5460; font-size: 0.9rem;">
                                        <strong>Note:</strong> {requested_extra_vehicles} extra vehicle(s) were requested, but only {total_allocated_extra} were allocated. 
                                        The optimization algorithm stopped early as all trips were successfully assigned with the allocated vehicles.
                                    </p>
                                </div>
                                """, unsafe_allow_html=True)
                            else:
                                # All requested vehicles were allocated and assigned
                                st.markdown(f"""
                                <div style="background-color: #d4edda; padding: 1rem; border-radius: 6px; border-left: 4px solid #28a745; margin-top: 1rem;">
                                    <p style="margin: 0; color: #155724; font-weight: 600;">
                                        All Extra Vehicles Assigned
                                    </p>
                                    <p style="margin: 0.5rem 0 0 0; color: #155724; font-size: 0.9rem;">
                                        All {total_allocated_extra} allocated extra vehicle(s) are currently assigned to trips.
                                    </p>
                                </div>
                                """, unsafe_allow_html=True)
                    
                    # Generate and display Gantt chart
                    st.markdown("### Vehicle Schedule Gantt Chart")
                    
                    try:
                        # Compute deadheads
                        deadheads_df = None
                        if route_distance_matrix and results.get('depot_vehicle_assignments'):
                            deadheads_df = optimizer.compute_first_last_deadheads(
                                combined_df,
                                results['depot_vehicle_assignments'],
                                route_distance_matrix,
                                optimizer.avg_speed
                            )
                        
                        # Create Gantt chart
                        gantt_records = []
                        for dv, trips in results.get('depot_vehicle_assignments', {}).items():
                            for tid in trips:
                                trip_row = combined_df[combined_df["Trip ID"] == tid]
                                if not trip_row.empty:
                                    row = trip_row.iloc[0]
                                    gantt_records.append({
                                        "Depot_Vehicle": dv,
                                        "TripID": tid,
                                        "Start": parse_datetime(row["Start Time"]) if isinstance(row["Start Time"], str) else row["Start Time"],
                                        "End": parse_datetime(row["End Time"]) if isinstance(row["End Time"], str) else row["End Time"],
                                        "Direction": row.get("Direction", ""),
                                        "Trip Type": row.get("Trip Type", "Regular"),
                                        "ColorGroup": ("Mandatory-" + row["Direction"]) if row.get("Trip Type") == "Mandatory" else ("Regular-" + row["Direction"])
                                    })
                        
                        # Add deadheads
                        if deadheads_df is not None and not deadheads_df.empty:
                            for _, r in deadheads_df.iterrows():
                                gantt_records.append({
                                    "Depot_Vehicle": r["Vehicle"],
                                    "TripID": f"{r['DeadheadType'].upper()}-{r['RelatedTripID']}",
                                    "Start": r["StartTime"],
                                    "End": r["EndTime"],
                                    "Direction": "DEADHEAD",
                                    "Trip Type": r["DeadheadType"],
                                    "ColorGroup": r["DeadheadType"]
                                })
                        
                        if gantt_records:
                            gantt_df = pd.DataFrame(gantt_records)
                            
                            # Color map
                            color_map = {
                                "Regular-UP": "steelblue",
                                "Regular-DOWN": "indianred",
                                "Mandatory-UP": "limegreen",
                                "Mandatory-DOWN": "gold",
                                "Pull-out": "darkgreen",
                                "Pull-in": "darkorange"
                            }
                            
                            # Create timeline plot
                            fig = px.timeline(
                                gantt_df,
                                x_start="Start",
                                x_end="End",
                                y="Depot_Vehicle",
                                color="ColorGroup",
                                hover_data=["TripID", "Trip Type", "Direction"],
                                title="Vehicle Schedule Gantt Chart",
                                color_discrete_map=color_map
                            )
                            
                            # Configure layout
                            vehicle_list = gantt_df["Depot_Vehicle"].unique().tolist()
                            fig.update_yaxes(
                                categoryorder="array",
                                categoryarray=vehicle_list,
                                autorange="reversed",
                                tickfont=dict(size=10)
                            )
                            
                            fig.update_layout(
                                height=max(500, len(vehicle_list) * 35),
                                title_x=0.5,
                                xaxis_title="Time",
                                yaxis_title="Depot / Vehicle"
                            )
                            
                            st.plotly_chart(fig, use_container_width=True)
                        else:
                            st.warning("No vehicle assignments to display in Gantt chart.")
                    
                    except Exception as e:
                        logger.error(f"Error generating Gantt chart: {e}", exc_info=True)
                        st.error(f"Error generating Gantt chart: {str(e)}")
                    
                    # Reset run flag
                    st.session_state.run_vsp = False
                else:
                    st.error("Route-Level Multi-Depot Schedule optimization failed. Please check the logs for details.")
                    st.session_state.run_vsp = False
            else:
                st.warning("Please select matched route IDs for both UP and DOWN directions to run Route-Level Multi-Depot Schedule optimization.")
                st.session_state.run_vsp = False

    else:
        # Professional welcome message
        st.markdown("""
        <div style="background: linear-gradient(135deg, #e8f4f8 0%, #d1e7dd 100%);
                    padding: 3rem; border-radius: 10px; text-align: center; margin: 2rem 0;">
            <h2 style="color: #003366; margin-bottom: 1rem;">Welcome to Multi-Depot Route Scheduling System</h2>
            <p style="color: #555; font-size: 1.1rem; margin-bottom: 2rem;">
                <strong>Please select a route from the sidebar to begin comprehensive analysis</strong>
            </p>
            <div style="display: flex; justify-content: center; gap: 2rem; flex-wrap: wrap;">
                <div style="background: white; padding: 1.5rem; border-radius: 8px; min-width: 200px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
                    <div style="font-size: 2.5rem; color: #0066cc; font-weight: 700;">{}</div>
                    <div style="color: #555; margin-top: 0.5rem;">Routes Available</div>
                </div>
        """.format(len(route_numbers)), unsafe_allow_html=True)

        if schedule_trip_master is not None:
            total_schedules = schedule_trip_master['Schedule Number'].nunique()
            st.markdown(f"""
                <div style="background: white; padding: 1.5rem; border-radius: 8px; min-width: 200px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
                    <div style="font-size: 2.5rem; color: #28a745; font-weight: 700;">{total_schedules:,}</div>
                    <div style="color: #555; margin-top: 0.5rem;">Total Schedules</div>
                </div>
            </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown("</div></div>", unsafe_allow_html=True)

        st.markdown("---")

        # Show sample routes in professional format
        if route_numbers:
            st.markdown("### Available Routes")
            st.markdown("""
            <div style="background: white; padding: 1.5rem; border-radius: 8px; border-left: 4px solid #0066cc;">
                <p style="color: #555; margin-bottom: 1rem;">
                    <strong>Sample routes:</strong> Type in the search box to filter
                </p>
            """, unsafe_allow_html=True)

            sample_routes = route_numbers[:30]
            route_badges = " ".join([f'<span class="route-badge">{route}</span>' for route in sample_routes])
            st.markdown(f"""
                <div style="line-height: 2.5;">
                    {route_badges}
                </div>
            """, unsafe_allow_html=True)

            if len(route_numbers) > 30:
                st.markdown(f"""
                <p style="color: #0066cc; margin-top: 1rem; font-weight: 600;">
                    ... and {len(route_numbers) - 30} more routes available
                </p>
            </div>
            """, unsafe_allow_html=True)
            else:
                st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
