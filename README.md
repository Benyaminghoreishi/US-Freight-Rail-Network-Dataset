# U.S. Freight Rail Network and Flow Dataset

**Repository:** `US-Freight-Rail-Network-Dataset`  
**Related manuscript:** *A Nationwide Dataset of Freight Flows on the U.S. Railroad Network* (intended for *Scientific Data*)  
**Current status:** Code and documentation under preparation; the full dataset has not yet been deposited as a public archival release.

## Overview

This repository contains the Python processing workflow for constructing a nationwide, flow-assigned freight-rail network for the contiguous United States. It combines Freight Analysis Framework (FAF) rail-mode demand, experimental county-level allocation factors, and the North American Rail Network (NARN) to produce county-level freight movements, a simplified railroad graph, rail-node origin–destination (OD) assignments, shortest-distance routes, and freight flows assigned to network links and nodes.

The accompanying research manuscript describes the **2024 baseline**. Source FAF demand fields for **2050** are also retained in the processing workflow. Some existing scripts calculate 2050 quantities along the **same selected baseline network paths**; these columns are not results from a separate 2050 network, future rail-service model, or independently rerouted 2050 scenario. The manuscript's reported route and link-flow results focus on 2024.

## Principal dataset characteristics

| Dataset element | Reported value | Interpretation |
|---|---:|---|
| FAF rail-mode source records | 365,030 | Source rail-mode extract |
| County OD records separated by commodity group | 13,005,757 | Before aggregation/preparation for assignment |
| Assignment-ready county OD records | 4,698,768 | County pairs used for rail-access allocation |
| Classified rail-node records | 16,263 | Records in processed node layer; not necessarily unique node IDs |
| Simplified railroad links | 20,463 | Processed link records |
| Geometric railroad length | 142,287.54 miles | Sum of processed link geometry lengths |
| Retained routed freight records | 10,583,744 | Movement records, including repeated node-pair IDs |
| Distinct rail-node OD pairs | 10,074,017 | Unique origin–destination node pairs |
| Assigned 2024 freight tonnage | Approximately 4.190 million tons/day | Modeled baseline movements |
| Assigned 2024 shipment value | Approximately 1,594.89 million constant-2017 USD/day | Commodity value, not transportation revenue |

These figures describe the reported processing outputs, not an independently observed railroad traffic dataset.

## Data sources and scope

1. **FAF5.7.1**: Preliminary 2024 freight demand, domestic mode 2 (rail), including origin and destination FAF zones, commodity classes, trade types, tonnage, and shipment value; retained 2050 projections provide forecast-demand context.
2. **BTS experimental FAF county allocation factors**: Rail-specific county origin and destination factors based on the FAF5.6.1 county-factor release, used with five aggregated SCTG commodity groups.
3. **North American Rail Network (NARN)**: Railroad line and node spatial data and related attributes, including `NET`, `FRANODEID`, and source-segment references.
4. **U.S. county geography**: County boundaries and identifiers (five-character county FIPS/GEOID codes) used for spatial allocation and access-node selection.

The analytical geography is the **48 contiguous states**. Input-data versions, acquisition dates, licenses, processing filters, and original source URLs should be recorded before archival release. Third-party raw data should be obtained from their original publishers unless redistribution is explicitly permitted.

## Repository contents (as currently uploaded)

| Script | Function | Main output examples |
|---|---|---|
| `1_faf_county_flow_disaggregation.py` | Extract rail-mode FAF demand, group SCTG commodities, apply county allocation factors, and create county freight data. | `county_level_all_categories.csv`, `county_level_with_faf_flows.gpkg`, commodity summaries |
| `2_county_to_rail_access_assignment.py` | Prepare NARN rail line/node geometry, retain relevant network components, classify operational nodes, and simplify the connected graph. | `Rail_Graph_Nodes_Edges.gpkg` (`nodes`, `edges` layers) |
| `3_od_flow_assignment.py` | Aggregate county demand, select county rail-access nodes, distribute demand to node pairs, and route OD movements on the simplified graph. | `county_od_all_sctg_aggregated.csv`, `rail_od_pairs_from_nodes.csv`, `rail_od_paths_daily_COMBINED.csv`, `rail_link_flows_daily_ALL_LINKS.gpkg` |
| `4_baseline_system_performance.py` | Compute route-level summary statistics, performance measures, and feasibility summaries for the retained OD population. | `baseline_summary_statistics.csv`, `baseline_feasibility_report.csv`, related summaries/figures |
| `5_export_nodes_links_with_flows.py` | Aggregate routed freight quantities to node and link layers using recorded route-link membership. | `nodes_with_flows.csv`, `nodes_with_flows.gpkg`, `links_with_flows.csv`, `links_with_flows.gpkg` |

Each of the first three files contains **multiple numbered, notebook-style processing sections** (`# %%` blocks), not one parameterized command-line pipeline. The scripts also currently expect the original local research directory structure; the repository is **not yet a one-command, independently reproducible package**.

## Processing workflow

```text
FAF rail demand + BTS county factors
    ↓
[1] FAF extraction, five SCTG groups, county OD disaggregation
    ↓
[2] NARN preparation, connected graph, operational nodes, simplified links
    ↓
[3] County OD aggregation, rail-access allocation, shortest-path assignment
    ↓
[4] Baseline performance and route feasibility summaries
    ↓
[5] Daily assigned tonnage/value on railroad links and nodes
    ↓
[Validation and documentation — additional release work]
```

### Rail access and routing assumptions

- Access-node priority within each county: **`YARD` → `END` → `O_JUNCTION` → nearest graph node**. The final fallback can be outside the county boundary.
- If more than one node is available in the highest eligible category, origin and destination county freight are divided equally among all selected node combinations. This is an allocation assumption, **not measured yard-level demand**.
- Railroad routing is modeled as an **undirected, length-weighted graph**; Dijkstra's algorithm selects minimum-distance paths.
- Travel time is estimated from selected path length using **49 mph as a uniform reference speed**; this is not measured train operating speed.
- Annual FAF tonnage (`thousand tons/year`) is converted to `tons/day` using `1,000/365`. FAF shipment value (`million constant-2017 USD/year`) is converted to `million constant-2017 USD/day` using `/365`.
- Routing does not explicitly model capacity, congestion, schedules, railroad ownership/interchanges, or carrier-specific operating restrictions.

## Important output definitions

- **Commodity-specific county OD:** Separate records may exist for different commodity groups between the same counties.
- **Assignment-ready county OD:** Demand aggregated/prepared for county-to-node assignment.
- **Routed records versus distinct node pairs:** Multiple original county OD movements can map to the same rail-node OD pair and remain separate movement records.
- **`path_link_fids`:** Ordered **zero-based edge-row indices from the routing graph at assignment time**. These must **not** be assumed to equal feature IDs in a subsequently reordered or separately exported GeoPackage. A stable link identifier/crosswalk is required for robust joins across releases.
- **Shipment value:** Value of commodities transported; not railroad revenue, freight charges, or disruption loss.
- **2050 fields:** Retained/derived forecast-demand columns may be present in code outputs, but the publication's validated and reported network-flow baseline is 2024. Existing 2050 fields use baseline routes, not an independently constructed future network scenario.

## Validation reported for the 2024 baseline

A project validation run dated **November 2, 2026** reported the following checks:

| Check | Reported result |
|---|---|
| Assignment-ready county-to-node demand conservation | National daily tonnage and value reconciled to numerical precision |
| Sampled county OD allocation consistency | 752 of 752 sampled county OD pairs passed |
| Simplified-link source-segment count consistency | 20,463 of 20,463 links matched their recorded source-segment counts |
| Sampled shortest-path, continuity, distance, and reference-time checks | 400 of 400 sampled routes passed |
| Source demand represented by assignment-ready county demand | Approximately 99.776% of tonnage and 99.709% of shipment value |

These results **do not establish observed link-level traffic accuracy** or verify carrier-selected routing. The small difference between original commodity-resolved demand and assignment-ready demand occurs **before** rail-access assignment and routing; detailed exclusion accounting remains to be documented.

### Limitations and issues to resolve before final data release

The same validation run identified dataset-structure issues requiring investigation or clear documentation: 16,263 node records but 16,252 unique `FRANODEID` values; 159 link endpoints absent from the exported node layer; 60 self-loop links; and 159 repeated unordered link endpoint pairs. These structural diagnostics were not all failures of sampled route verification, but they affect how exported topology and link identifiers can be interpreted.

Because repeated endpoint pairs can refer to different link records, **joining link flows solely by endpoint-node pairs is ambiguous**. The full exported link-flow reconciliation has not been established from the available checks. A stable original-edge-to-exported-link crosswalk and a repeatable validation test should be added before claiming full link-flow verification. Additionally, 3,834 routed records have empty `path_link_fids` lists; their circumstances should be documented.

The header comment in the first processing script mentions 365,031 FAF rows, whereas the manuscript reports 365,030; confirm the definitive filtered row count and update the comment before release. Independent comparisons with observed rail traffic, and access-node/routing sensitivity experiments, are additional validation opportunities rather than completed tests.

## How to use the current code

1. **Obtain the input datasets** from the original data providers and verify versions and permitted reuse.
2. **Review the file paths** at the start of the numbered sections in each script. Most currently use a path derived from the working directory and expect a local `13_Resiliency/FAF/...` folder structure, which is **not included** in this repository.
3. **Create the expected input/output directories** or update the path definitions consistently for your local environment. Check the stage dependencies and GeoPackage layer names before execution.
4. **Run the numbered sections in sequence** in a Python environment that supports `# %%` cells, or refactor the scripts into a reproducible command-line pipeline first. Ensure adequate memory/disk space for the multi-million-record OD data.
5. **Reconcile stage totals and verify outputs** before analyzing mapped flows. Do not assume the presence of a file implies that all validation tests passed.

### Software environment

The committed scripts import `pandas`, `numpy`, `geopandas`, `networkx`, `shapely`, `scipy`, `scikit-learn`, `matplotlib`, and `seaborn`, as well as standard-library modules. The verification run recorded Python 3.14.6, pandas 3.0.3, GeoPandas 1.2.0, and NetworkX 3.6.1 for the validation environment; the **complete tested dependency lockfile for the end-to-end processing pipeline has not yet been established**. Add a verified `requirements.txt` or environment file before public release.

## Data availability, citation, and reuse

The **complete processed dataset, data dictionary, verified reproducibility instructions, versioned input manifest, and permanent archival DOI are in preparation**. This repository currently hosts processing code rather than the full large geospatial and OD output files. A suitable archival data repository (for example, Zenodo) should hold the final dataset release, subject to institutional and source-data licensing requirements.

**Citation:** Publication metadata and a permanent DOI will be added following manuscript acceptance or dataset deposition. Until then, refer to this repository by its title and a specific commit/release identifier when needed.

**Licensing:** The code license and any data reuse license will be specified after confirmation with the authors and relevant institutional/source-data requirements. Do not infer a license for third-party data from this repository.

## Planned release documentation

- `docs/data_dictionary.md`: Actual file/layer names, columns, units, identifiers, missing-value conventions, and relational keys.
- `docs/data_sources.md`: Versioned source identifiers, dates, download details, and usage rights.
- `docs/validation_results.md`: Executable checks, test results, tolerances, and unresolved diagnostics.
- `docs/reproducibility.md`: Tested environment and exact input/output paths with full execution commands.
- Stable link-ID crosswalk connecting routing-time edges to exported geospatial links.
- Public archival dataset DOI and software release identifier.

## Relationship to the companion study

The intended second paper will build on this 2024 freight-rail baseline to analyze network disruptions and resilience. Disruption scenarios and climate-risk modeling are **outside the scope of this dataset repository** and should be documented in a separate, linked analysis repository.
