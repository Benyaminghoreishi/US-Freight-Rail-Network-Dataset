# 🚆 U.S. Freight Rail Network and Flow Dataset

Python code and documentation for a **2024 freight-rail network and flow dataset covering the contiguous United States**, developed for the manuscript *A nationwide dataset of freight flows on the U.S. railroad network* (*Scientific Data*).

**📦 [Dataset on Zenodo](https://zenodo.org/records/24705631)** · **🧪 [Validation instructions](validation/README.md)**

## 📊 Dataset at a glance

| Network and freight data | Reported size |
|---|---:|
| Classified railroad node records | 16,263 |
| Simplified railroad links | 20,463 |
| Modeled network length | ~142,288 rail-miles |
| Routed freight records | 10,583,744 |
| Distinct rail-node origin–destination pairs | 10,074,017 |
| Assigned 2024 freight | ~4.19 million tons/day |

The dataset combines **FAF5.7.1 rail freight demand**, **BTS county-level allocation factors**, and the **North American Rail Network (NARN)**. Outputs include county freight demand, railroad topology, OD paths, and modeled daily tonnage and shipment value.

## 🛠️ Processing scripts

| Script | Purpose |
|---|---|
| [`1_faf_county_flow_disaggregation.py`](1_faf_county_flow_disaggregation.py) | Prepare FAF demand and allocate it to counties |
| [`2_county_to_rail_access_assignment.py`](2_county_to_rail_access_assignment.py) | Prepare and simplify the railroad network |
| [`3_od_flow_assignment.py`](3_od_flow_assignment.py) | Link county demand to railroad nodes and assign shortest-distance routes |
| [`4_baseline_system_performance.py`](4_baseline_system_performance.py) | Summarize route and network performance |
| [`5_export_nodes_links_with_flows.py`](5_export_nodes_links_with_flows.py) | Export node- and link-level freight flows |

## 💻 Using the code

Install the listed Python dependencies:

```bash
python -m pip install -r requirements.txt
```

Obtain the original FAF, county-factor, NARN, and county-boundary data from their publishers. Run the numbered processing sections in order using the **existing directory paths defined in the scripts**, including `13_Resiliency/FAF/`. This repository does **not** include the original source files or provide a one-command pipeline.

For data-quality checks, see [`validation/`](validation/) and its [README](validation/README.md).

## ⚠️ Important notes

- **2024** is the reported network-flow baseline. Some scripts also retain 2050 FAF demand fields assigned along the **same baseline routes**; these are not independently modeled 2050 routes.
- Routes use **shortest-distance assignment** and a **49-mph reference speed** for travel-time estimation. Flows are **modeled estimates, not observed railroad traffic**.
- The `path_link_fids` field uses routing-time edge indices, which may differ from exported GeoPackage feature IDs. Check link mappings before joining files.
- Technical validation and unresolved structural limitations are described in the [validation documentation](validation/README.md).

## 📖 Citation

For reuse of the data, cite the [Zenodo dataset record](https://zenodo.org/records/24705631) and its published citation metadata. Cite the related manuscript when available.
