# Transport Stack Vehicle Scheduling Pipeline (ts-vsp)

Python pipeline for transit schedule processing and Vehicle Scheduling Problem (VSP) optimization using GTFS data and road network distances.

## Overview

- **Data preprocessing**: GTFS and Active Form IV schedule loading and cleaning  
- **Data integration**: Schedule data merged with actual trip performance  
- **Analytics**: Utilization, distances, route analysis  
- **VSP optimization**: Network-flow and MIP-based vehicle assignment  
- **Road network distances**: Distances via road graph and pre-computed matrices  

## Quick start

### Install

```bash
pip install -r requirements.txt
```

### Run VSP for a depot

```bash
python vsp-depot.py --depots 52 --schedule-types "General Shift" --version ver2
```

### Pre-compute distance caches

```bash
python precompute_distance_caches.py
```

## Main scripts

| Script | Purpose |
|--------|---------|
| `vsp-depot.py` | Depot + schedule-type VSP (minimize deadheading/interlining). See [VSP.md](VSP.md). |
| `night-out-vsp.py` | Night Out VSP: compare total distance before vs after optimization. See [NIGHT_OUT_VSP.md](NIGHT_OUT_VSP.md). |
| `run_alternate_mip_night_out.py` | Alternate MIP formulation for Night Out (vehicle minimization, GTFS/schedule trip master). See [ALTERNATE_MIP_README.md](ALTERNATE_MIP_README.md). |
| `precompute_distance_caches.py` | Build trip and interlining distance caches (parquet). |

## Repository structure

```
ts-vsp/
├── pipelines/                    # Core pipeline modules
│   ├── data_preprocessing_pipeline.py
│   ├── data_integration_pipeline.py
│   ├── data_analytics_pipeline.py
│   ├── vehicle_scheduling_pipeline.py
│   ├── road_network_distance_pipeline.py
│   ├── main_data_pipeline.py
│   └── data_pipeline_config.py
├── vsp-depot.py                  # CLI: depot VSP
├── night-out-vsp.py              # Night Out VSP (before/after distance)
├── run_alternate_mip_night_out.py
├── vsp_night_out_alternate_mip.py
├── precompute_distance_caches.py
├── vsp-route.py                  # Route-level VSP
├── route_scheduling_tool/        # Streamlit app (route analysis + multi-depot VSP)
├── data/
│   ├── GTFS/
│   ├── trip_distances/
│   ├── interlining_distances/
│   └── distance_matrices/       # Pre-computed depot/route matrices
├── vsp-output/
└── documentation/
```

## VSP variants

- **Depot VSP** (`vsp-depot.py`): Multi-depot, all trips served; minimize deadheading and/or interlining.  
- **Night Out VSP** (`night-out-vsp.py`): Night Out only; compares naive (one vehicle per schedule) vs optimized total distance.  
- **Alternate MIP Night Out** (`run_alternate_mip_night_out.py`): Vehicle minimization; uses schedule trip master from GTFS and optional pre-computed distance matrix; no pull-out/pull-in limits.  

## Documentation

- [VSP.md](VSP.md) – Depot VSP usage  
- [NIGHT_OUT_VSP.md](NIGHT_OUT_VSP.md) – Night Out before/after script  
- [ALTERNATE_MIP_README.md](ALTERNATE_MIP_README.md) – Alternate MIP formulation  
- [documentation/DOCUMENTATION.md](documentation/DOCUMENTATION.md) – Full reference  
- [route_scheduling_tool/README.md](route_scheduling_tool/README.md) – Route scheduling Streamlit app  
- [CONTRIBUTING.md](CONTRIBUTING.md) – Contribution guidelines  

Build Sphinx API docs:

```bash
cd documentation && make all
```

## Configuration

Paths and VSP/road-network settings: `pipelines/data_pipeline_config.py`.

## Requirements

- Python 3.8+  
- pandas, numpy, networkx, scipy, pyscipopt, plotly, pyarrow or fastparquet  

## License

MIT. See [LICENSE](LICENSE).
