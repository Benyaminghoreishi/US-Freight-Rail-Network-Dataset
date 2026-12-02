"""
PAPER 1 | Validation of the existing 2024 US freight-rail baseline.

Does NOT rerun assignment, edit data, or change any original files.

Requirements (in the Python environment used for the freight-rail workflow):
    pip install pandas numpy geopandas networkx

Run (Windows example):
    python Paper1_Validation_Run.py --data-dir "C:\\...\\FAF\\Processed_Data\\County_Level" --mode quick
    python Paper1_Validation_Run.py --data-dir "C:\\...\\FAF\\Processed_Data\\County_Level" --mode full

For IDE execution (e.g., Spyder/Jupyter), set DATA_DIR to the processed-data directory.

QUICK: full national accounting, network integrity, OD uniqueness, sampled
       county-allocation checks and sampled shortest-path checks.
FULL:  everything in QUICK plus independent reconstruction of EVERY link's
       assigned 2024 tonnage/value and contributing OD-record count.

Source graph row-index convention: the original assignment code created
`path_link_fids` from the 0-based GeoPandas DataFrame index of the `edges`
layer in Rail_Graph_Nodes_Edges.gpkg. This script uses that convention.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import traceback
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx

# ------------------ SET THIS IF RUNNING IN AN IDE ------------------
DATA_DIR = r""  # e.g. r"C:\Users\...\FAF\Processed_Data\County_Level"
MODE = "quick"  # "quick" runs sampled checks; "full" adds link-flow reconstruction
CHUNK_SIZE = 25000
SAMPLE_COUNTY_PER_CHUNK = 4
SAMPLE_ROUTE_PER_CHUNK = 3
MAX_DIJKSTRA_CHECKS = 400
RANDOM_SEED = 2026
DAYS_PER_YEAR = 365.0
# Approximate source FAF 2024 values as reported in the manuscript;
# source totals are reference estimates, not an independent FAF-file audit.
PAPER_FAF_TONS_ANNUAL = 1_532_843_000.0
PAPER_FAF_VALUE_MILLION_ANNUAL = 583_837.04
# -------------------------------------------------------------------

FILES = {
    "county": "county_od_all_sctg_aggregated.csv",
    "node_od": "rail_od_pairs_from_nodes.csv",
    "paths": "rail_od_paths_daily_COMBINED.csv",
    "network": "Rail_Graph/Rail_Graph_Nodes_Edges.gpkg",
    "link_flows": "rail_link_flows_daily_ALL_LINKS.gpkg",
}


def scalar(x):
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        x = float(x)
        return x if math.isfinite(x) else None
    if isinstance(x, Path):
        return str(x)
    if isinstance(x, dict):
        return {str(k): scalar(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [scalar(v) for v in x]
    return x


def fmt_num(x):
    if x is None:
        return "N/A"
    if isinstance(x, (int, np.integer)):
        return f"{int(x):,}"
    if isinstance(x, (float, np.floating)):
        return f"{float(x):,.8f}".rstrip('0').rstrip('.')
    return str(x)


def norm_id(x):
    """Normalize FRANODEID consistently across GPKG/CSV numeric types."""
    if pd.isna(x):
        return ""
    s = str(x).strip()
    if s.endswith('.0') and s[:-2].isdigit():
        s = s[:-2]
    return s


def fips_series(s):
    return s.astype('string').str.replace(r'\.0$', '', regex=True).str.zfill(5)


def path_exists(root, name):
    return (root / FILES[name]).is_file()


def file_columns(path):
    return list(pd.read_csv(path, nrows=0).columns)


def read_csv_chunks(path, cols):
    existing = file_columns(path)
    missing = [c for c in cols if c not in existing]
    if missing:
        raise ValueError(f"Missing columns in {path.name}: {missing}\nAvailable columns: {existing}")
    return pd.read_csv(path, usecols=cols, chunksize=CHUNK_SIZE, low_memory=False)


def numeric(s):
    return pd.to_numeric(s, errors='coerce').fillna(0.0).to_numpy(dtype='float64')


def percent_diff(source, actual):
    return 100.0 * (source - actual) / source if source else None


def col_summaries(path, ton_col, val_col, units_ton):
    n = 0
    total_t = 0.0
    total_v = 0.0
    for chunk in read_csv_chunks(path, [ton_col, val_col]):
        n += len(chunk)
        total_t += float(np.sum(numeric(chunk[ton_col]), dtype='float64'))
        total_v += float(np.sum(numeric(chunk[val_col]), dtype='float64'))
    return {
        'rows': n,
        'tons_day': total_t * units_ton,
        'value_million_day': total_v / DAYS_PER_YEAR,
    }


def county_to_node_check(root, out):
    """National FULL check plus reproducible county-pair sample check."""
    county_path = root / FILES['county']
    node_path = root / FILES['node_od']
    rng = np.random.default_rng(RANDOM_SEED)
    source = {'rows': 0, 'tons_day': 0.0, 'value_million_day': 0.0}
    samples = {}  # (origin_fips,dest_fips) -> (annual_thousand_tons, annual_million_USD)
    for chunk in read_csv_chunks(county_path, ['dms_orig_cnty', 'dms_dest_cnty', 'tons_2024', 'value_2024']):
        source['rows'] += len(chunk)
        t = numeric(chunk['tons_2024']); v = numeric(chunk['value_2024'])
        source['tons_day'] += float(t.sum()) * 1000.0 / DAYS_PER_YEAR
        source['value_million_day'] += float(v.sum()) / DAYS_PER_YEAR
        ix = rng.choice(len(chunk), size=min(SAMPLE_COUNTY_PER_CHUNK, len(chunk)), replace=False)
        c_orig = fips_series(chunk['dms_orig_cnty'])
        c_dest = fips_series(chunk['dms_dest_cnty'])
        for i in ix:
            key = (str(c_orig.iloc[i]), str(c_dest.iloc[i]))
            if key in samples:
                # Aggregated county OD file should be unique; flag duplicates separately.
                continue
            samples[key] = (float(t[i]), float(v[i]))

    assigned = {'rows': 0, 'tons_day': 0.0, 'value_million_day': 0.0}
    found = defaultdict(lambda: [0.0, 0.0, 0])
    for chunk in read_csv_chunks(node_path, ['original_origin_county', 'original_dest_county', 'tons_2024', 'value_2024']):
        assigned['rows'] += len(chunk)
        t = numeric(chunk['tons_2024']); v = numeric(chunk['value_2024'])
        assigned['tons_day'] += float(t.sum()) * 1000.0 / DAYS_PER_YEAR
        assigned['value_million_day'] += float(v.sum()) / DAYS_PER_YEAR
        co = fips_series(chunk['original_origin_county'])
        cd = fips_series(chunk['original_dest_county'])
        # A set lookup avoids a 5-million-group, multi-gigabyte in-memory operation.
        for i, (orig, dest) in enumerate(zip(co, cd)):
            key = (str(orig), str(dest))
            if key in samples:
                entry = found[key]
                entry[0] += float(t[i]); entry[1] += float(v[i]); entry[2] += 1

    results = []
    t_tol = 1e-5  # thousand tons/year; float summation tolerance
    v_tol = 1e-6  # million USD/year
    for key, (src_t, src_v) in samples.items():
        dst_t, dst_v, count = found[key]
        t_error = dst_t - src_t
        v_error = dst_v - src_v
        results.append({
            'origin_county': key[0], 'destination_county': key[1],
            'source_tons_thousands_per_year': src_t,
            'assigned_tons_thousands_per_year': dst_t,
            'source_value_million_per_year': src_v,
            'assigned_value_million_per_year': dst_v,
            'num_node_OD_rows': count,
            'tons_residual_thousand_per_year': t_error,
            'value_residual_million_per_year': v_error,
            'passes_sample_tolerances': abs(t_error) <= t_tol + abs(src_t) * 1e-9
                and abs(v_error) <= v_tol + abs(src_v) * 1e-9,
        })
    df = pd.DataFrame(results)
    if len(df):
        df.to_csv(out / 'county_to_node_sample.csv', index=False)
    return {
        'source_county': source,
        'node_OD_before_routing': assigned,
        'national_tons_difference_per_day': assigned['tons_day'] - source['tons_day'],
        'national_value_difference_million_per_day': assigned['value_million_day'] - source['value_million_day'],
        'national_tons_relative_error_percent': percent_diff(source['tons_day'], assigned['tons_day']),
        'national_value_relative_error_percent': percent_diff(source['value_million_day'], assigned['value_million_day']),
        'sample_county_OD_pairs': len(df),
        'sample_pairs_passing': int(df['passes_sample_tolerances'].sum()) if len(df) else 0,
        'sample_pairs_failing': int((~df['passes_sample_tolerances']).sum()) if len(df) else 0,
        'sample_max_abs_tons_residual_thousand_per_year': float(df['tons_residual_thousand_per_year'].abs().max()) if len(df) else None,
        'sample_max_abs_value_residual_million_per_year': float(df['value_residual_million_per_year'].abs().max()) if len(df) else None,
        'scope_note': 'FULL national conservation; county-pair conservation is a sampled check (sample CSV attached).',
    }




def commodity_county_summary(root, county_stats):
    """Optional context for the 13-million-row county commodity table.

    The aggregate county table may exclude Alaska / all-zero movements; a
    difference between these totals is NOT automatically a conservation failure.
    """
    path = root/'county_level_all_categories.csv'
    if not path.is_file():
        return {'status':'NOT_AVAILABLE','note':'No county_level_all_categories.csv in the directory.'}
    totals = col_summaries(path,'tons_2024','value_2024',1000.0/DAYS_PER_YEAR)
    c=county_stats['source_county']
    totals.update({'aggregated_filtered_county_tons_day':c['tons_day'],
        'aggregated_filtered_county_value_million_day':c['value_million_day'],
        'difference_commodity_minus_filtered_county_tons_day':totals['tons_day']-c['tons_day'],
        'difference_commodity_minus_filtered_county_value_million_day':totals['value_million_day']-c['value_million_day'],
        'note':'The filtered aggregated county file may omit Alaska and zero-only records; this comparison is a stage-accounting diagnostic, not an original-FAF reconciliation.'})
    return totals

def build_graph(root):
    graph_file = root / FILES['network']
    nodes = gpd.read_file(graph_file, layer='nodes')
    edges = gpd.read_file(graph_file, layer='edges')
    required_n = ['FRANODEID']
    required_e = ['FRFRANODE','TOFRANODE','LENGTH']
    for cols,df,name in [(required_n,nodes,'nodes'),(required_e,edges,'edges')]:
        missing = set(cols)-set(df.columns)
        if missing:
            raise ValueError(f"Missing {name} GPKG columns: {sorted(missing)}")
    node_ids = [norm_id(x) for x in nodes['FRANODEID']]
    s_nodes = set(node_ids)
    uu = [norm_id(x) for x in edges['FRFRANODE']]
    vv = [norm_id(x) for x in edges['TOFRANODE']]
    lengths_mi = pd.to_numeric(edges['LENGTH'], errors='coerce').to_numpy(dtype=float)/1609.344
    graph = nx.Graph()
    graph.add_nodes_from(x for x in node_ids if x)
    for i, (u,v,length) in enumerate(zip(uu,vv,lengths_mi)):
        if u and v and np.isfinite(length) and length > 0:
            # Matches the original stage03 code: a simple undirected graph.
            # Parallel links overwrite the edge and are flagged in report.
            graph.add_edge(u,v,weight=float(length),source_row=i)
    edge_keys = [tuple(sorted((u,v))) for u,v in zip(uu,vv)]
    parallel = Counter(edge_keys)
    components = sorted((len(c) for c in nx.connected_components(graph)), reverse=True)
    mismatch_pairs = sum(c-1 for c in parallel.values() if c>1)
    validation = {
        'node_rows': len(nodes),
        'unique_node_FRANODEIDs': len(s_nodes),
        'missing_node_IDs': int(sum(not x for x in node_ids)),
        'edge_rows': len(edges),
        'edge_endpoints_missing_from_nodes': sum(u not in s_nodes or v not in s_nodes for u,v in zip(uu,vv)),
        'invalid_or_nonpositive_lengths': int(np.sum(~np.isfinite(lengths_mi) | (lengths_mi <= 0))),
        'self_loop_links': sum(u==v for u,v in zip(uu,vv)),
        'repeated_endpoint_pairs': mismatch_pairs,
        'graph_nodes_including_recorded_nodes': graph.number_of_nodes(),
        'graph_edges_in_simple_graph': graph.number_of_edges(),
        'connected_components': len(components),
        'largest_component_nodes': components[0] if components else 0,
        'sum_source_link_length_miles': float(np.nansum(lengths_mi)),
        'nodes_CRS': str(nodes.crs),
        'edges_CRS': str(edges.crs),
    }
    if 'NODE_TYPE' in nodes:
        validation['node_class_counts'] = {str(k): int(v) for k,v in nodes['NODE_TYPE'].value_counts().items()}
    if 'NUM_MERGED' in edges:
        counts = pd.to_numeric(edges['NUM_MERGED'], errors='coerce')
        validation['NUM_MERGED_total_source_segments'] = float(counts.sum())
        validation['links_with_NUM_MERGED_gt_1'] = int((counts > 1).sum())
    if 'MERGED_OBJECTIDS' in edges and 'NUM_MERGED' in edges:
        # Count IDs for a basic independent crosswalk-count check.
        counts = pd.to_numeric(edges['NUM_MERGED'], errors='coerce')
        parsed = edges['MERGED_OBJECTIDS'].fillna('').astype(str).map(lambda s: len(re.findall(r'\d+', s)))
        validation['crosswalk_rows_with_id_count_mismatch'] = int((parsed != counts).sum())
        validation['crosswalk_parsed_source_segment_references'] = int(parsed.sum())
    return graph, edges, uu, vv, lengths_mi, validation


def route_and_link_check(root, out, mode, graph, uu, vv, lengths_mi):
    path_file = root / FILES['paths']
    path_cols = ['origin_franodeid','destination_franodeid',
                 'original_origin_county','original_dest_county',
                 'path_length_miles','travel_time_hours',
                 'tons_2024_day','value_2024_day','path_link_fids']
    rng = np.random.default_rng(RANDOM_SEED + 99)
    n_edges = len(uu)
    # Four arrays of one scalar per source edge; no giant edge-path matrix in RAM.
    link_t = np.zeros(n_edges, dtype='float64')
    link_v = np.zeros(n_edges, dtype='float64')
    link_n = np.zeros(n_edges, dtype='int64')
    samples = []
    packed_parts = []
    row_count = 0
    tons_day = 0.0
    value_day = 0.0
    bad_link_rows = 0
    empty_path_rows = 0
    parsed_edge_uses = 0
    invalid_node_ID_rows = 0

    for chunk_idx, chunk in enumerate(read_csv_chunks(path_file, path_cols), start=1):
        n = len(chunk)
        row_count += n
        ton = numeric(chunk['tons_2024_day'])
        val = numeric(chunk['value_2024_day'])
        tons_day += float(ton.sum())
        value_day += float(val.sum())
        origin = pd.to_numeric(chunk['origin_franodeid'], errors='coerce')
        dest = pd.to_numeric(chunk['destination_franodeid'], errors='coerce')
        good = origin.notna() & dest.notna() & origin.between(0,2**32-1) & dest.between(0,2**32-1)
        invalid_node_ID_rows += int((~good).sum())
        if bool(good.any()):
            oi = origin[good].astype('int64').to_numpy()
            di = dest[good].astype('int64').to_numpy()
            # Unique reversible packing of two unsigned 32-bit integers.
            packed_parts.append((oi << 32) | di)
        sample_idx = rng.choice(n, size=min(SAMPLE_ROUTE_PER_CHUNK,n), replace=False)
        for i in sample_idx:
            samples.append({
                'origin': norm_id(chunk['origin_franodeid'].iloc[i]),
                'destination': norm_id(chunk['destination_franodeid'].iloc[i]),
                'distance_stored_miles': float(chunk['path_length_miles'].iloc[i]),
                'time_stored_hours': float(chunk['travel_time_hours'].iloc[i]),
                'path_link_fids': '' if pd.isna(chunk['path_link_fids'].iloc[i]) else str(chunk['path_link_fids'].iloc[i]),
                'source_csv_row_0based': row_count - n + int(i),
            })

        if mode == 'full':
            all_ids = []
            counts = np.zeros(n,dtype=np.int32)
            for i, p in enumerate(chunk['path_link_fids'].fillna('').astype(str)):
                s = p.strip()
                if not s:
                    empty_path_rows += 1
                    continue
                if not re.fullmatch(r'\d+(,\d+)*',s):
                    bad_link_rows += 1
                    continue
                ids = np.fromstring(s, sep=',', dtype=np.int32)
                if not len(ids) or np.any(ids < 0) or np.any(ids >= n_edges):
                    bad_link_rows += 1
                    continue
                all_ids.append(ids)
                counts[i] = len(ids)
            if all_ids:
                flat = np.concatenate(all_ids)
                t_weights = np.repeat(ton, counts)
                v_weights = np.repeat(val, counts)
                link_t += np.bincount(flat, weights=t_weights, minlength=n_edges)
                link_v += np.bincount(flat, weights=v_weights, minlength=n_edges)
                link_n += np.bincount(flat, minlength=n_edges).astype(np.int64)
                parsed_edge_uses += len(flat)
        if chunk_idx % 100 == 0:
            print(f'  Routes processed: {row_count:,} rows')

    if packed_parts:
        packed = np.concatenate(packed_parts)
        unique_ids, counts = np.unique(packed, return_counts=True)
        unique_node_pairs = int(len(unique_ids))
        duplicate_excess = int(np.maximum(counts-1,0).sum())
        repeated_groups = int((counts > 1).sum())
        repeated_keys = unique_ids[counts > 1]
        repeated_key_sample = rng.choice(repeated_keys, size=min(40, len(repeated_keys)), replace=False) if len(repeated_keys) else []
        del packed, unique_ids, counts, packed_parts
    else:
        unique_node_pairs = 0; duplicate_excess = 0; repeated_groups = 0; repeated_key_sample=[]

    # Diagnose why some routed rows share one node OD pair. This is NOT
    # automatically evidence of cross-county access; compare county IDs.
    repeat_case_rows=[]
    if len(repeated_key_sample):
        wanted={int(x) for x in repeated_key_sample}
        cols=['origin_franodeid','destination_franodeid','original_origin_county','original_dest_county']
        for chunk in read_csv_chunks(path_file, cols):
            oi=pd.to_numeric(chunk['origin_franodeid'],errors='coerce').fillna(-1).to_numpy(dtype='int64')
            di=pd.to_numeric(chunk['destination_franodeid'],errors='coerce').fillna(-1).to_numpy(dtype='int64')
            packed_chunk=(oi << 32) | di
            selected=np.isin(packed_chunk, list(wanted))
            if bool(np.any(selected)):
                origin_counties = fips_series(chunk['original_origin_county'])
                dest_counties = fips_series(chunk['original_dest_county'])
                for idx in np.flatnonzero(selected):
                    repeat_case_rows.append({
                        'origin_franodeid':str(oi[idx]),
                        'destination_franodeid':str(di[idx]),
                        'origin_county':str(origin_counties.iloc[idx]),
                        'dest_county':str(dest_counties.iloc[idx]),
                    })
        repeat_df=pd.DataFrame(repeat_case_rows)
        repeat_df.to_csv(out/'repeated_node_od_examples.csv',index=False)
        if len(repeat_df):
            repeat_df['county_pair']=repeat_df['origin_county']+'-'+repeat_df['dest_county']
            county_counts=repeat_df.groupby(['origin_franodeid','destination_franodeid'])['county_pair'].nunique()
            n_distinct_counties=int((county_counts > 1).sum())
            n_same_counties=int((county_counts == 1).sum())
        else:
            n_distinct_counties=n_same_counties=0
    else:
        n_distinct_counties=n_same_counties=0

    # Sample shortest-path checks with independent NetworkX calls.
    if len(samples) > MAX_DIJKSTRA_CHECKS:
        choose = rng.choice(len(samples),MAX_DIJKSTRA_CHECKS,replace=False)
        samples = [samples[i] for i in sorted(choose)]
    results = []
    for record in samples:
        o = record['origin']; d = record['destination']
        stored_dist = record['distance_stored_miles']
        raw = record['path_link_fids'].strip()
        try:
            ids = [int(t) for t in raw.split(',')] if raw else []
            if any(i < 0 or i >= n_edges for i in ids):
                raise ValueError('path_link_fids outside 0-based original edge indices')
            node = o
            for edge_id in ids:
                u=uu[edge_id]; v=vv[edge_id]
                if node == u:
                    node=v
                elif node == v:
                    node=u
                else:
                    raise ValueError(f'non-contiguous path at source edge row {edge_id}')
            contiguous = node == d
            edge_dist = float(sum(lengths_mi[edge_id] for edge_id in ids))
            shortest_dist = float(nx.shortest_path_length(graph, source=o, target=d, weight='weight'))
            tol = max(1e-5, 1e-8 * max(stored_dist,shortest_dist,1.0))
            length_ok = abs(edge_dist-stored_dist) <= tol
            optimal_ok = abs(shortest_dist-stored_dist) <= tol
            speed_ok = abs(float(record['time_stored_hours']) - stored_dist/49.0) <= 1e-5
            error = ''
        except Exception as e:
            contiguous=length_ok=optimal_ok=speed_ok=False
            edge_dist=shortest_dist=None
            error = str(e)
        results.append({
            'source_csv_row_0based': record['source_csv_row_0based'],
            'origin':o, 'destination':d,
            'stored_distance_miles':stored_dist,
            'sum_path_link_length_miles':edge_dist,
            'rerun_Dijkstra_distance_miles':shortest_dist,
            'link_continuity_pass':contiguous,
            'stored_length_pass':length_ok,
            'shortest_distance_pass':optimal_ok,
            'reference_time_pass':speed_ok,
            'all_pass': contiguous and length_ok and optimal_ok and speed_ok,
            'error':error,
        })
    df = pd.DataFrame(results)
    df.to_csv(out/'route_sample_checks.csv', index=False)
    report = {
        'retained_routed_rows':row_count,
        'unique_origin_destination_FRANODEID_pairs':unique_node_pairs,
        'extra_rows_beyond_unique_pairs':duplicate_excess,
        'node_pairs_occuring_more_than_once':repeated_groups,
        'invalid_FRANODEID_rows_for_pair_packing':invalid_node_ID_rows,
        'routed_tons_day':tons_day,
        'routed_value_million_day':value_day,
        'shortest_path_sample_size':len(df),
        'shortest_path_sample_all_checks_pass':int(df['all_pass'].sum()) if len(df) else 0,
        'shortest_path_sample_failures':int((~df['all_pass']).sum()) if len(df) else 0,
        'sample_repeated_node_pairs_with_multiple_original_county_pairs':n_distinct_counties,
        'sample_repeated_node_pairs_with_one_original_county_pair':n_same_counties,
        'repeated_pair_diagnostic_note': 'See repeated_node_od_examples.csv. Repetition is NOT automatically explained by nearest-node fallback; original county IDs test that hypothesis.',
        'scope_note': 'Full route row count and distinct OD-pair count; independent Dijkstra, path-continuity and distance checks are sampled.',
    }
    if mode == 'full':
        report.update({
            'path_rows_with_empty_link_lists':empty_path_rows,
            'path_rows_with_invalid_link_lists':bad_link_rows,
            'total_link_uses_reconstructed':parsed_edge_uses,
        })
        report['all_link_flows'] = compare_link_flows(root,out,link_t,link_v,link_n,uu,vv)
    return report


def compare_link_flows(root, out, link_t, link_v, link_n, uu, vv):
    """Compare reaccumulated path flows to exported GPKG by unique endpoints.

    Crucially, the output GPKG was SORTED by tons in the original code, so its
    row order/FID must NOT be assumed to match original edges-layer row indices.
    """
    exported=gpd.read_file(root/FILES['link_flows'],layer='rail_link_flows')
    for c in ['FRFRANODE','TOFRANODE','tons_2024_day','value_2024_day','num_od_pairs']:
        if c not in exported.columns:
            raise ValueError(f'Exported link GPKG lacks {c}; fields: {list(exported.columns)}')
    orig_keys=[tuple(sorted((u,v))) for u,v in zip(uu,vv)]
    exp_keys=[tuple(sorted((norm_id(u),norm_id(v)))) for u,v in zip(exported['FRFRANODE'],exported['TOFRANODE'])]
    n_orig_repeated=sum(v-1 for v in Counter(orig_keys).values() if v>1)
    n_exp_repeated=sum(v-1 for v in Counter(exp_keys).values() if v>1)
    if n_orig_repeated or n_exp_repeated:
        # Even if duplicate endpoints exist, do NOT arbitrarily map or claim agreement.
        return {
            'status':'AMBIGUOUS_DUPLICATE_ENDPOINT_PAIRS',
            'source_duplicate_endpoint_rows':n_orig_repeated,
            'export_duplicate_endpoint_rows':n_exp_repeated,
            'note':'Cannot safely compare link flows by endpoints if multiple links share endpoints. Preserve a stable source-edge ID and rerun this check.'
        }
    source_by_key={k:i for i,k in enumerate(orig_keys)}
    exported_by_key={k:i for i,k in enumerate(exp_keys)}
    missing_export_keys=set(source_by_key)-set(exported_by_key)
    extra_export_keys=set(exported_by_key)-set(source_by_key)
    if missing_export_keys or extra_export_keys:
        return {'status':'LINK_SET_MISMATCH', 'source_links_absent_from_export':len(missing_export_keys),
            'exported_links_absent_from_source':len(extra_export_keys)}

    results=[]
    for key,source_i in source_by_key.items():
        export_i=exported_by_key[key]
        row=exported.iloc[export_i]
        obs_t=float(row['tons_2024_day'])
        obs_v=float(row['value_2024_day'])
        obs_n=int(row['num_od_pairs'])
        residual_t=float(link_t[source_i]-obs_t)
        residual_v=float(link_v[source_i]-obs_v)
        residual_n=int(link_n[source_i]-obs_n)
        t_ok=abs(residual_t)<=max(1e-4,1e-8*max(1,abs(obs_t)))
        v_ok=abs(residual_v)<=max(1e-7,1e-8*max(1,abs(obs_v)))
        n_ok=residual_n==0
        results.append({'FRFRANODE':key[0],'TOFRANODE':key[1],
            'reconstructed_tons_day':float(link_t[source_i]),'exported_tons_day':obs_t,'tons_difference':residual_t,
            'reconstructed_value_million_day':float(link_v[source_i]),'exported_value_million_day':obs_v,'value_difference':residual_v,
            'reconstructed_routed_record_count':int(link_n[source_i]),'exported_num_od_pairs_field':obs_n,
            'record_count_difference':residual_n,'all_pass':t_ok and v_ok and n_ok})
    df=pd.DataFrame(results)
    df.to_csv(out/'link_flow_comparison_ALL.csv',index=False)
    summary={
        'status':'COMPLETED',
        'links_compared':len(df),
        'links_passing_tons_value_and_count':int(df['all_pass'].sum()),
        'links_failing':int((~df['all_pass']).sum()),
        'max_absolute_tons_day_discrepancy':float(df['tons_difference'].abs().max()),
        'max_absolute_value_million_day_discrepancy':float(df['value_difference'].abs().max()),
        'max_absolute_routed_record_count_discrepancy':int(df['record_count_difference'].abs().max()),
        'note':'ALL routed records independently reaccumulated; exported link layer compared by UNIQUE undirected endpoint pairs, NOT by sorted GeoPackage row order.',
    }
    return summary


def print_and_save(root, out, mode, results, problems):
    results=scalar(results)
    json_path=out/'validation_results.json'
    json_path.write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['PAPER 1 | RAIL-FREIGHT DATASET VALIDATION',
           'Data directory: '+str(root),'Mode: '+mode,'',
           'THIS REPORT DESCRIBES ONLY TESTS EXECUTED BY THE SCRIPT.','']
    for section,vals in results.items():
        lines.append('=== '+section.upper()+' ===')
        if isinstance(vals,dict):
            for k,v in vals.items():
                if isinstance(v,dict):
                    lines.append(f'  {k}:')
                    for kk,vv in v.items(): lines.append(f'    {kk}: {fmt_num(vv)}')
                else:
                    lines.append(f'  {k}: {fmt_num(v)}')
        else:
            lines.append(str(vals))
        lines.append('')
    if problems:
        lines.append('=== MISSING INPUTS / CHECK ERRORS ===')
        lines.extend(problems)
    txt_path=out/'validation_results.txt'
    txt_path.write_text('\n'.join(lines),encoding='utf-8')
    print('\n'+'='*65)
    print('Finished. Report:',txt_path)
    print('JSON results:',json_path)
    print('Additional sample/detail CSVs in:',out)
    if problems:
        print('WARNINGS: '+str(len(problems))+'; see report.')
    print('='*65)


def main():
    parser=argparse.ArgumentParser(description='Validate existing railroad freight baseline; does not modify source files.')
    parser.add_argument('--data-dir',default=DATA_DIR,help='Full path to .../FAF/Processed_Data/County_Level')
    parser.add_argument('--mode',choices=['quick','full'],default=MODE)
    args=parser.parse_args()
    if not args.data_dir:
        print('ERROR: Provide --data-dir or set DATA_DIR near the top of this script.')
        return 2
    root=Path(args.data_dir).expanduser().resolve()
    if not root.is_dir():
        print('ERROR: County_Level directory not found:',root)
        return 2
    out=root/'Paper1_Validation_Results'
    out.mkdir(exist_ok=True)
    report={
        'run_metadata':{'when': datetime.now().isoformat(timespec='seconds'), 'data_dir':str(root), 'mode':args.mode,
            'python':sys.version.split()[0], 'pandas':pd.__version__, 'geopandas':gpd.__version__, 'networkx':nx.__version__}
    }
    problems=[]
    for name,relative in FILES.items():
        p=root/relative
        if not p.is_file():
            problems.append(f'MISSING file: {p}')
    report['input_file_inventory']={name:str(root/path) if (root/path).exists() else 'MISSING'
                                    for name,path in FILES.items()}
    print('Input:',root,'\nMode:',args.mode)
    print('Original output files are READ-ONLY; results go to:',out)

    try:
        if path_exists(root,'county') and path_exists(root,'node_od'):
            print('\n1) County-to-node national and sampled-pair freight conservation...')
            report['county_to_node_conservation']=county_to_node_check(root,out)
            if (root/'county_level_all_categories.csv').is_file():
                report['commodity_county_input_summary']=commodity_county_summary(root,report['county_to_node_conservation'])
        else:
            problems.append('County-to-node check SKIPPED (missing county or node OD CSV)')
    except Exception as exc:
        problems.append('County-to-node check ERROR: '+str(exc)); traceback.print_exc()

    try:
        if path_exists(root,'network'):
            print('\n2) Network integrity and source-segment crosswalk...')
            graph, edges, uu, vv, lengths_mi, stats=build_graph(root)
            report['network_integrity']=stats
        else:
            graph=None
            problems.append('Graph integrity check SKIPPED (missing source graph GPKG)')
    except Exception as exc:
        graph=None
        problems.append('Graph integrity check ERROR: '+str(exc)); traceback.print_exc()

    try:
        if graph is not None and path_exists(root,'paths'):
            print('\n3) All routed OD counts / sample shortest paths'+(' / ALL link-flow reconstruction' if args.mode=='full' else '')+'...')
            report['route_validation']=route_and_link_check(root,out,args.mode,graph,uu,vv,lengths_mi)
            route=report['route_validation']
            src_t=PAPER_FAF_TONS_ANNUAL/DAYS_PER_YEAR
            src_v=PAPER_FAF_VALUE_MILLION_ANNUAL/DAYS_PER_YEAR
            route_t=route['routed_tons_day']; route_v=route['routed_value_million_day']
            coverage={'faF_reference_source':'Manuscript rounded national FAF figures; replace with an independently computed original FAF extract if available',
                'source_tons_day_approximate':src_t, 'source_value_million_day_approximate':src_v,
                'routed_tons_day':route_t,'routed_value_million_day':route_v,
                'tons_day_source_minus_routed':src_t-route_t,'value_million_day_source_minus_routed':src_v-route_v,
                'tons_coverage_percent_approximate':100*route_t/src_t,
                'value_coverage_percent_approximate':100*route_v/src_v}
            if 'county_to_node_conservation' in report:
                county=report['county_to_node_conservation']
                src=county['source_county']; node=county['node_OD_before_routing']
                coverage.update({
                    'county_tons_day':src['tons_day'],'county_value_million_day':src['value_million_day'],
                    'node_OD_tons_day':node['tons_day'],'node_OD_value_million_day':node['value_million_day'],
                    'county_to_node_tons_gap_day':src['tons_day']-node['tons_day'],
                    'county_to_node_value_gap_million_day':src['value_million_day']-node['value_million_day'],
                    'node_to_routed_tons_gap_day':node['tons_day']-route_t,
                    'node_to_routed_value_gap_million_day':node['value_million_day']-route_v,
                })
            report['flow_coverage_by_stage']=coverage
        else:
            problems.append('Path check SKIPPED (missing path CSV or cannot load graph)')
    except Exception as exc:
        problems.append('Routing check ERROR: '+str(exc)); traceback.print_exc()

    print_and_save(root,out,args.mode,report,problems)
    return 0 if not problems else 1


if __name__ == '__main__':
    raise SystemExit(main())
