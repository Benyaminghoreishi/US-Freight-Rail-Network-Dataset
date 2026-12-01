#!/usr/bin/env python3
"""Read-only inventory of saved Paper 1 freight-rail dataset files.

Usage:
    python tools/inventory_release_files.py --county-dir "C:\...\County_Level"
    python tools/inventory_release_files.py --county-dir "/path/to/County_Level" --count-rows
The script reads file metadata only (unless --count-rows is requested).
It never changes the original data or the five processing scripts.
Requires only the Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

EXPECTED = [
    ("Required", "Commodity-resolved county demand", "county_level_all_categories.csv"),
    ("Required", "Assignment-ready county OD demand", "county_od_all_sctg_aggregated.csv"),
    ("Required", "Routable railroad network", "Rail_Graph/Rail_Graph_Nodes_Edges.gpkg"),
    ("Required", "County-to-rail access assignments", "rail_od_pairs_from_nodes.csv"),
    ("Required", "Routed OD path records", "rail_od_paths_daily_COMBINED.csv"),
    ("Required", "Baseline assigned rail-link flows", "rail_link_flows_daily_ALL_LINKS.gpkg"),
    ("Optional", "County-to-rail access spatial layer", "rail_od_pairs_from_nodes.gpkg"),
    ("Optional", "National baseline summary", "Baseline_Metrics/baseline_summary_statistics.csv"),
    ("Optional", "Stage 5 node flow CSV", "Disruption_Scenario_Inputs/nodes_with_flows.csv"),
    ("Optional", "Stage 5 node flow GeoPackage", "Disruption_Scenario_Inputs/nodes_with_flows.gpkg"),
    ("Optional", "Stage 5 link flow CSV", "Disruption_Scenario_Inputs/links_with_flows.csv"),
    ("Optional", "Stage 5 link flow GeoPackage", "Disruption_Scenario_Inputs/links_with_flows.gpkg"),
]

def inspect_csv(path: Path, count_rows: bool) -> dict:
    """Read CSV header only by default, without loading data into memory."""
    result = {"format": "CSV"}
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f)
        result["columns"] = next(reader, [])
        if count_rows:
            result["record_count"] = sum(1 for _ in reader)
    return result

def inspect_gpkg(path: Path, count_rows: bool) -> dict:
    """Read GeoPackage layers, their fields and coordinate system from SQLite."""
    layers = []
    # SQLite is opened read-only. No original file is modified.
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.execute("PRAGMA query_only = ON")
        entries = conn.execute(
            "SELECT table_name, data_type, identifier, srs_id "
            "FROM gpkg_contents ORDER BY table_name"
        ).fetchall()
        for name, data_type, identifier, srs_id in entries:
            safe_name = '"' + name.replace('"', '""') + '"'
            cols = conn.execute(f"PRAGMA table_info({safe_name})").fetchall()
            layer = {
                "layer": name,
                "type": data_type,
                "identifier": identifier,
                "srs_id": srs_id,
                "columns": [c[1] for c in cols],
            }
            if count_rows:
                layer["record_count"] = conn.execute(
                    f"SELECT COUNT(*) FROM {safe_name}"
                ).fetchone()[0]
            layers.append(layer)
    return {"format": "GeoPackage", "layers": layers}

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--county-dir", type=Path, required=True,
        help="Your existing .../13_Resiliency/FAF/Processed_Data/County_Level folder",
    )
    parser.add_argument(
        "--output", type=Path, default=Path("dataset_inventory.json"),
        help="Where to save the SMALL metadata report (default: ./dataset_inventory.json)",
    )
    parser.add_argument(
        "--count-rows", action="store_true",
        help="Optional: count CSV and GeoPackage rows. Slower for multi-million-row files.",
    )
    args = parser.parse_args()

    root = args.county_dir.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"County_Level folder not found: {root}")

    # Do not write the report inside the source data folder.
    output = args.output.expanduser().resolve()
    if output == root or root in output.parents:
        parser.error("Choose --output outside your source County_Level directory.")

    report = {
        "purpose": "Paper 1 local dataset release inventory",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_folder_name": root.name,
        "note": (
            "Read-only metadata inventory; no file contents or geographic records copied. "
            "File existence and schema do not establish data accuracy or release readiness."
        ),
        "row_counts_requested": args.count_rows,
        "files": [],
    }
    for priority, description, relative_path in EXPECTED:
        path = root.joinpath(*relative_path.split("/"))
        entry = {"priority": priority, "description": description, "relative_path": relative_path}
        if not path.is_file():
            entry["status"] = "MISSING"
        else:
            entry["status"] = "FOUND"
            entry["size_bytes"] = path.stat().st_size
            entry["size_gib"] = round(path.stat().st_size / (1024**3), 4)
            try:
                if path.suffix.lower() == ".csv":
                    entry.update(inspect_csv(path, args.count_rows))
                elif path.suffix.lower() == ".gpkg":
                    entry.update(inspect_gpkg(path, args.count_rows))
            except (OSError, UnicodeError, csv.Error, sqlite3.DatabaseError) as exc:
                entry["inspection_error"] = str(exc)
        report["files"].append(entry)
        print(f"{entry['status']:7}  {relative_path}")

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")
    required = [x for x in report["files"] if x["priority"] == "Required"]
    print(f"\nFound {sum(x['status']=='FOUND' for x in required)}/{len(required)} required files.")
    print(f"Metadata report saved: {output}")
    print("Share the small JSON report to review publication readiness; do not upload the large data files yet.")

if __name__ == "__main__":
    main()
