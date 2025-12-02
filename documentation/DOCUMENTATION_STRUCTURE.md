# Documentation Structure

This document describes the documentation structure for the Transport Stack Vehicle Scheduling Pipeline (ts-vsp).

## Documentation Formats

The documentation is available in three formats:

1. **Markdown**: Human-readable documentation files
2. **Pydoc**: Python docstring-based HTML documentation
3. **Sphinx**: Comprehensive API reference documentation

## Documentation Files

### High-Level Documentation

- **README.md** (root): Quick start guide and overview
- **documentation/docs_high_level/index.rst**: High-level Sphinx overview

### Detailed Documentation

- **documentation/DOCUMENTATION.md**: Complete Markdown reference guide
- **documentation/docs/index.rst**: Detailed Sphinx documentation
- **documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html**: Pydoc HTML

## Documentation Organization

### Markdown Documentation

- **README.md**: Main entry point, quick start, key features
- **documentation/DOCUMENTATION.md**: Complete reference guide with:
  - Overview and architecture
  - Module descriptions
  - API reference
  - Configuration guide
  - Usage examples
  - Road network distance engine
  - Vehicle scheduling problem details
  - Data formats
  - Troubleshooting

### Sphinx Documentation

**High-Level** (`documentation/docs_high_level/`):
- Quick overview
- Key features
- Quick start examples
- Pipeline components

**Detailed** (`documentation/docs/`):
- Complete API reference
- Module documentation:
  - `overview.rst`: Architecture and data flow
  - `preprocessing.rst`: Data preprocessing pipeline
  - `integration.rst`: Data integration pipeline
  - `road_network.rst`: Road network distance engine
  - `main_pipeline.rst`: Main data pipeline
  - `vsp.rst`: Vehicle scheduling problem pipeline
  - `api_reference.rst`: Complete API reference

### Pydoc Documentation

- **documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html**: Combined HTML documentation generated from Python docstrings

## Building Documentation

### Sphinx Documentation

```bash
cd documentation

# Build detailed Sphinx docs
cd docs
make html

# Build high-level Sphinx docs
cd ../docs_high_level
make html
```

### Pydoc Documentation

```bash
cd documentation
python generate_pydoc_docs.py
```

## Documentation Consistency

All documentation follows consistent patterns:

- **Module docstrings**: Overview, key features, key classes
- **Class docstrings**: Purpose, features, usage examples
- **Method docstrings**: Purpose, parameters, returns, examples
- **Sphinx docs**: Auto-generated from docstrings with additional context
- **Markdown docs**: Human-readable with examples and explanations

## Key Documentation Points

### Road Network Distance Engine

- Lazy graph loading
- In-memory distance caching
- Parquet file storage
- Integration with VSP pipeline

### Vehicle Scheduling Problem

- Version 1: Minimize cost, all trips served
- Version 2: Maximize trip km - minimize interlining, trips can be dropped
- Network flow formulation
- Multi-depot support

### Data Pipeline

- GTFS data preprocessing
- Schedule Trip Master generation
- Road network distance integration
- VSP optimization

## Navigation Guide

1. **New Users**: Start with `README.md` for quick start
2. **Detailed Reference**: See `documentation/DOCUMENTATION.md`
3. **API Reference**: See `documentation/docs/_build/html/index.html` (Sphinx) or `documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html` (Pydoc)
4. **High-Level Overview**: See `documentation/docs_high_level/_build/html/index.html`

