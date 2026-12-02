# Paper 1 validation scripts

These scripts independently assess the existing processed dataset. They are not a replacement for the five-stage data-production workflow.

## Required input data

The analysis assumes a local directory with:

- `county_od_all_sctg_aggregated.csv`
- `rail_od_pairs_from_nodes.csv`
- `rail_od_paths_daily_COMBINED.csv`
- `Rail_Graph/Rail_Graph_Nodes_Edges.gpkg`
- `rail_link_flows_daily_ALL_LINKS.gpkg`

## Setup and run

From the repository root, install packages using `python -m pip install -r requirements.txt` in an appropriate Python environment.

```bash
python validation/Paper1_Validation_Run.py --data-dir "/path/to/County_Level" --mode quick
python validation/Paper1_Network_Join_Diagnostics.py --data-dir "/path/to/County_Level"
```

To perform extended validation, including link-flow reconstruction, run:

```bash
python validation/Paper1_Validation_Run.py --data-dir "/path/to/County_Level" --mode full
```

## Interpretation and limitations

- The quick validation performs stage-level quantity reconciliation, network checks, and sampled county-allocation and shortest-route verification.
- The full run additionally attempts independent reconstruction of link-assigned flows; successful execution does not guarantee that an exported-link comparison is uniquely resolvable.
- Routing-time link indices and feature identifiers in later exported GeoPackages must not be assumed interchangeable; use the network join diagnostics to examine possible stable crosswalks.
- These scripts do not validate assignment against observed carrier routes or measured track traffic.
- Preserve the unedited validation outputs (including any warnings) with the final research archive.

The processing scripts use the original project directory structure. Input datasets should be organized according to the paths defined in those scripts. Fully tested dependency versions for the end-to-end workflow remain to be documented.
