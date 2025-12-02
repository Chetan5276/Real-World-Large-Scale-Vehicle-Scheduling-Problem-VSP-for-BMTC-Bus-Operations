# GitHub Push Guide for ts-vsp Repository

## Quick Start

### Option 1: Use the automated script (Recommended)

```bash
cd ts-vsp
./push_to_github.sh
```

The script will:
1. Check git status
2. Add all files
3. Commit with a message
4. Guide you through adding remote (if needed)
5. Push to GitHub

### Option 2: Manual Steps

```bash
cd ts-vsp

# 1. Initialize git (if not done)
git init

# 2. Add all files
git add .

# 3. Commit
git commit -m "Initial commit: Transport Stack Data Pipelines with GTFS support"

# 4. Add remote repository (replace with your GitHub repo URL)
git remote add origin https://github.com/YOUR_USERNAME/ts-vsp.git

# 5. Push to GitHub
git push -u origin main
# or if your default branch is master:
git push -u origin master
```

## Repository Contents

The repository includes:

### Core Pipelines
- `pipelines/data_preprocessing_pipeline.py` - GTFS data preprocessing
- `pipelines/data_integration_pipeline.py` - Data integration
- `pipelines/data_analytics_pipeline.py` - Analytics pipeline
- `pipelines/main_data_pipeline.py` - Unified pipeline
- `pipelines/data_pipeline_utils.py` - Utility functions
- `pipelines/data_pipeline_config.py` - Configuration
- `pipelines/example_pipeline_usage.py` - Usage examples

### Tests
- `tests/test_pipelines.py` - Comprehensive test suite
- `tests/update_test_docs.py` - Test documentation generator

### Documentation
- `documentation/PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html` - Pydoc HTML
- `documentation/PIPELINE_DOCUMENTATION.md` - Markdown docs
- `documentation/docs/` - Sphinx detailed documentation
- `documentation/docs_high_level/` - Sphinx high-level documentation
- All documentation source files (.rst, conf.py, etc.)

### Configuration Files
- `.gitignore` - Git ignore rules
- `requirements.txt` - Python dependencies
- `README.md` - Repository README
- `Makefile` - Documentation build commands
- `build_docs.sh` - Documentation build script

## Important Notes

1. **Large Files**: Data files (CSV, Excel, PKL) are excluded by `.gitignore` to keep repository size manageable
2. **Documentation Builds**: Sphinx `_build` directories are excluded, but source files (.rst) are included
3. **GitHub Pages**: Consider enabling GitHub Pages for documentation if desired

## After Pushing

1. **Enable GitHub Pages** (optional):
   - Go to repository Settings > Pages
   - Select `documentation/docs/_build/html` as source
   - Documentation will be available at `https://YOUR_USERNAME.github.io/ts-vsp/`

2. **Add Repository Description**:
   - "Transport Stack Data Pipelines - GTFS-based transit schedule and trip data processing"

3. **Add Topics** (optional):
   - python
   - gtfs
   - transit
   - data-pipeline
   - transportation

## Troubleshooting

### Remote already exists
```bash
# Remove existing remote
git remote remove origin

# Add new remote
git remote add origin https://github.com/YOUR_USERNAME/ts-vsp.git
```

### Branch name mismatch
```bash
# Check current branch
git branch

# If on master, rename to main
git branch -M main

# Or push to existing branch
git push -u origin master
```

### Large file warnings
If GitHub warns about large files:
```bash
# Check file sizes
find . -type f -size +50M

# Remove from git if needed
git rm --cached <large-file>
```

## Next Steps After Push

1.  Verify all files are on GitHub
2.  Check documentation is accessible
3.  Add LICENSE file (if needed)
4.  Set up GitHub Actions for CI/CD (optional)
5.  Add CONTRIBUTING.md (optional)

