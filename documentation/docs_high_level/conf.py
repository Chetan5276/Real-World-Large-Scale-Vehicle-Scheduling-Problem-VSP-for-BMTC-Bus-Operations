# Configuration file for high-level Sphinx documentation

import sys
from pathlib import Path

# Add ts-vsp root directory to path to import pipelines modules
# conf.py is at: ts-vsp/documentation/docs_high_level/conf.py
# Need to go up 2 levels to reach ts-vsp root
ts_vsp_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ts_vsp_root))

project = 'Transport Stack Data Pipelines - High-Level'
copyright = '2025, Transport Stack'
author = 'Transport Stack Team'
release = '1.0.0'

extensions = []

templates_path = ['_templates']
exclude_patterns = ['_build']

# Use default theme if sphinx_rtd_theme not available
try:
    import sphinx_rtd_theme
    html_theme = 'sphinx_rtd_theme'
    html_theme_path = [sphinx_rtd_theme.get_html_theme_path()]
except ImportError:
    html_theme = 'default'

# Create _static directory if it doesn't exist
static_dir = Path(__file__).parent / '_static'
if not static_dir.exists():
    static_dir.mkdir(exist_ok=True)
    (static_dir / '.gitkeep').touch()

html_static_path = ['_static'] if static_dir.exists() else []

html_theme_options = {
    'display_version': True,
    'collapse_navigation': False,
    'navigation_depth': 2,
} if html_theme == 'sphinx_rtd_theme' else {}

