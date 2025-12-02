# Path Resolution Summary

All path and import issues have been resolved in the ts-vsp repository.

## Fixed Issues

### 1. Sphinx Configuration Files - **`documentation/docs/conf.py`**: Updated to add `ts-vsp` root directory to `sys.path` (2 levels up)
- **`documentation/docs_high_level/conf.py`**: Updated to add `ts-vsp` root directory to `sys.path` (2 levels up)

### 2. RST Documentation Files All RST files updated to use `pipelines.module_name` instead of `module_name`:
- `documentation/docs/preprocessing.rst`
- `documentation/docs/integration.rst`
- `documentation/docs/analytics.rst`
- `documentation/docs/vsp.rst` - VSP pipeline documentation
- `documentation/docs/main_pipeline.rst`
- `documentation/docs/utils.rst`
- `documentation/docs/examples.rst`
- `documentation/docs/overview.rst`

### 3. Pydoc Generation Script - **`documentation/generate_pydoc_docs.py`**: Updated to look for pipelines in `../pipelines/` directory

### 4. Pipeline Imports - **`pipelines/main_data_pipeline.py`**: Updated to use relative imports (`from .module import`)
- **`pipelines/__init__.py`**: Created to make pipelines a proper Python package

### 5. Test Files - **`tests/test_pipelines.py`**: Updated imports to use `pipelines.module_name`
- **`tests/example_pipeline_usage.py`**: Updated imports to use `pipelines.module_name`
- **`tests/update_test_docs.py`**: Updated path to point to ts-vsp root

### 6. Example Files - **`pipelines/example_pipeline_usage.py`**: Updated imports to use `pipelines.module_name`

## Directory Structure

```
ts-vsp/
├── pipelines/              # Python package (has __init__.py)
│   ├── __init__.py
│   ├── data_preprocessing_pipeline.py
│   ├── data_integration_pipeline.py
│   ├── data_analytics_pipeline.py
│   ├── vehicle_scheduling_pipeline.py  # VSP optimization pipeline
│   ├── main_data_pipeline.py
│   ├── data_pipeline_utils.py
│   ├── data_pipeline_config.py
│   ├── example_pipeline_usage.py
│   └── example_vsp_usage.py
├── tests/
│   ├── test_pipelines.py
│   ├── example_pipeline_usage.py
│   └── update_test_docs.py
└── documentation/
    ├── docs/
    │   └── conf.py         # Points to ts-vsp root
    ├── docs_high_level/
    │   └── conf.py         # Points to ts-vsp root
    └── generate_pydoc_docs.py  # Looks in ../pipelines/
```

## Import Paths

### For Sphinx Documentation
- Sphinx `conf.py` adds `ts-vsp` root to `sys.path`
- RST files use `pipelines.module_name` for autodoc
- Modules are imported as `from pipelines.module import Class`

### For Python Scripts
- Scripts add `ts-vsp` root to `sys.path`
- Import using: `from pipelines.module import Class`
- Or use relative imports within the package: `from .module import Class`

## Testing

All documentation builds successfully:
-  Pydoc HTML generation works
-  Sphinx detailed documentation builds
-  Sphinx high-level documentation builds
-  Module imports resolve correctly

## Usage

### Building Documentation
```bash
cd documentation
make all
```

### Using Pipelines
```python
# Add ts-vsp root to path
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

# Import pipelines
from pipelines.main_data_pipeline import ScheduleTripDataPipeline
from pipelines.data_pipeline_config import DEFAULT_DATA_PATHS
```

### Running Tests
```bash
cd ts-vsp
python tests/test_pipelines.py
```

