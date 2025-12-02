# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import sys
from pathlib import Path

# Add ts-vsp root directory to path to import pipelines modules
# conf.py is at: ts-vsp/documentation/docs/conf.py
# Need to go up 2 levels to reach ts-vsp root
ts_vsp_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ts_vsp_root))

# -- Project information -----------------------------------------------------

project = 'Transport Stack Data Pipelines'
copyright = '2025, Transport Stack'
author = 'Transport Stack Team'

# The full version, including alpha/beta/rc tags
release = '1.0.0'

# -- General configuration ---------------------------------------------------

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.viewcode',
    'sphinx.ext.napoleon',
    'sphinx.ext.intersphinx',
    'sphinx.ext.todo',
]

# Napoleon settings for NumPy/Google style docstrings
napoleon_google_docstring = True
napoleon_numpy_docstring = True
napoleon_include_init_with_doc = True
napoleon_include_private_with_doc = False
napoleon_include_special_with_doc = True
napoleon_use_admonition_for_examples = False
napoleon_use_admonition_for_notes = False
napoleon_use_admonition_for_references = False
napoleon_use_ivar = False
napoleon_use_param = True
napoleon_use_rtype = True

templates_path = ['_templates']

exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

# -- Options for HTML output -------------------------------------------------

# Use default theme if sphinx_rtd_theme not available
try:
    import sphinx_rtd_theme
    html_theme = 'sphinx_rtd_theme'
    html_theme_path = [sphinx_rtd_theme.get_html_theme_path()]
except ImportError:
    html_theme = 'default'

# Create _static directory if it doesn't exist
import os
static_dir = Path(__file__).parent / '_static'
if not static_dir.exists():
    static_dir.mkdir(exist_ok=True)
    # Create empty .gitkeep file
    (static_dir / '.gitkeep').touch()

html_static_path = ['_static'] if static_dir.exists() else []

html_theme_options = {
    'display_version': True,
    'prev_next_buttons_location': 'bottom',
    'style_external_links': False,
    'collapse_navigation': False,
    'sticky_navigation': True,
    'navigation_depth': 4,
    'includehidden': True,
    'titles_only': False
} if html_theme == 'sphinx_rtd_theme' else {}

# -- Extension configuration -------------------------------------------------

# Mock imports to avoid NumPy/pandas compatibility issues
autodoc_mock_imports = [
    'pandas',
    'numpy',
    'matplotlib',
    'matplotlib.pyplot',
    'matplotlib.dates',
    'matplotlib.colors',
    'seaborn',
    'plotly',
    'plotly.express',
    'webbrowser',
    'pyscipopt',
]

intersphinx_mapping = {
    'python': ('https://docs.python.org/3', None),
    'pandas': ('https://pandas.pydata.org/docs/', None),
    'numpy': ('https://numpy.org/doc/stable/', None),
}

# Suppress warnings for mock imports
suppress_warnings = ['autodoc.import_object']

