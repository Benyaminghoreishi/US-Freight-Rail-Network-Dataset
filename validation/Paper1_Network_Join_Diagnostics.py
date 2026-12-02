"""Paper 1: investigate topology warnings and identify a reliable key for joining
source network links to sorted exported link flows. Source files are not modified.

Run:
    python Paper1_Network_Join_Diagnostics.py --data-dir "C:\\...\\FAF\\Processed_Data\\County_Level"

Requires: pandas, geopandas
Results are written to ~/Paper1_Validation_Results_Diagnostics.
By default, only the network and link-flow GeoPackages are read; the routed CSV is scanned only with --scan-empty.
"""
from __future__ import annotations
import argparse
import json
import re
from collections import Counter
from pathlib import Path
import geopandas as gpd
import pandas as pd


def norm_id(v):
    if pd.isna(v): return ''
    s = str(v).strip()
    return s[:-2] if s.endswith('.0') and s[:-2].isdigit() else s


def norm_source_ids(v):
    if pd.isna(v): return ()
    return tuple(sorted(int(x) for x in re.findall(r'\d+', str(v))))


def endpoint_key(df):
    return [tuple(sorted((norm_id(u), norm_id(v)))) for u,v in zip(df['FRFRANODE'],df['TOFRANODE'])]


def inspect_join(source, exported):
    results=[]
    src_ep=endpoint_key(source); exp_ep=endpoint_key(exported)
    candidates=[]
    if 'MERGED_OBJECTIDS' in source.columns and 'MERGED_OBJECTIDS' in exported.columns:
        src_ids=[norm_source_ids(x) for x in source['MERGED_OBJECTIDS']]
        exp_ids=[norm_source_ids(x) for x in exported['MERGED_OBJECTIDS']]
        candidates.extend([
            ('source_segment_ids_and_endpoints',[(ep,ids) for ep,ids in zip(src_ep,src_ids)],[(ep,ids) for ep,ids in zip(exp_ep,exp_ids)],any(not x for x in src_ids+exp_ids)),
            ('source_segment_ids',src_ids,exp_ids,any(not x for x in src_ids+exp_ids)),
        ])
    if source.geometry.notna().all() and exported.geometry.notna().all():
        src_geo=[g.wkb_hex for g in source.geometry]
        exp_geo=[g.wkb_hex for g in exported.geometry]
        candidates.extend([
            ('geometry_and_endpoints',[(ep,g) for ep,g in zip(src_ep,src_geo)],[(ep,g) for ep,g in zip(exp_ep,exp_geo)],False),
            ('geometry_exact_WKB',src_geo,exp_geo,False),
        ])
    candidates.append(('endpoints_only_UNSAFE_for_parallel_links',src_ep,exp_ep,False))
    chosen=None
    for name, a, b, missing in candidates:
        ac=Counter(a); bc=Counter(b)
        viable=not missing and len(a)==len(b) and all(n==1 for n in ac.values()) and all(n==1 for n in bc.values()) and set(ac)==set(bc)
        results.append({'key':name,'unique_in_source':len(ac),'unique_in_export':len(bc),
                        'duplicate_source_rows':sum(v-1 for v in ac.values() if v>1),
                        'duplicate_export_rows':sum(v-1 for v in bc.values() if v>1),
                        'source_keys_missing_in_export':len(set(ac)-set(bc)),
                        'export_keys_missing_in_source':len(set(bc)-set(ac)),
                        'blank_source_segment_ids':bool(missing), 'safe_exact_one_to_one_join':viable})
        if chosen is None and viable:
            chosen=name
    return results,chosen


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',required=True,help='Path to County_Level containing Rail_Graph folder')
    parser.add_argument('--scan-empty',action='store_true',help='Also scan routed CSV to determine whether empty link lists are valid same-node trips')
    args=parser.parse_args()
    root=Path(args.data_dir)
    out=Path.home()/'Paper1_Validation_Results_Diagnostics'
    out.mkdir(parents=True,exist_ok=True)
    network=root/'Rail_Graph'/'Rail_Graph_Nodes_Edges.gpkg'
    flows=root/'rail_link_flows_daily_ALL_LINKS.gpkg'
    for path in [network,flows]:
        if not path.is_file(): raise FileNotFoundError(path)
    print('Reading small GeoPackage layers...')
    nodes=gpd.read_file(network,layer='nodes')
    edges=gpd.read_file(network,layer='edges')
    exported=gpd.read_file(flows,layer='rail_link_flows')
    for tag,df,cols in [('node',nodes,['FRANODEID']),('edge',edges,['FRFRANODE','TOFRANODE']),('export',exported,['FRFRANODE','TOFRANODE'])]:
        missing=set(cols)-set(df.columns)
        if missing: raise ValueError(f'{tag} layer missing fields: {missing}')
    node_ids=[norm_id(x) for x in nodes['FRANODEID']]
    node_set=set(node_ids)
    node_counts=Counter(node_ids)
    node_dupes=[{'FRANODEID':k,'node_layer_rows':n} for k,n in node_counts.items() if n>1]
    pd.DataFrame(node_dupes,columns=['FRANODEID','node_layer_rows']).to_csv(out/'duplicate_node_FRANODEIDs.csv',index=False)

    edge_u=[norm_id(x) for x in edges['FRFRANODE']]
    edge_v=[norm_id(x) for x in edges['TOFRANODE']]
    edge_pairs=endpoint_key(edges)
    edge_pair_counts=Counter(edge_pairs)
    missing=[]; loops=[]; parallel=[]
    for i,(u,v,pair) in enumerate(zip(edge_u,edge_v,edge_pairs)):
        info={'source_edge_index_0based':i,'FRFRANODE':u,'TOFRANODE':v,'length':edges.iloc[i].get('LENGTH',None)}
        if u not in node_set or v not in node_set:
            missing.append({**info,'source_missing':u not in node_set,'target_missing':v not in node_set})
        if u==v: loops.append(info)
        if edge_pair_counts[pair]>1: parallel.append({**info,'same_endpoint_group_size':edge_pair_counts[pair]})
    pd.DataFrame(missing,columns=['source_edge_index_0based','FRFRANODE','TOFRANODE','length','source_missing','target_missing']).to_csv(out/'edges_with_missing_endpoint_nodes.csv',index=False)
    pd.DataFrame(loops,columns=['source_edge_index_0based','FRFRANODE','TOFRANODE','length']).to_csv(out/'self_loop_edges.csv',index=False)
    pd.DataFrame(parallel,columns=['source_edge_index_0based','FRFRANODE','TOFRANODE','length','same_endpoint_group_size']).to_csv(out/'parallel_endpoint_edge_rows.csv',index=False)

    attempts, chosen=inspect_join(edges,exported)
    report={
        'node_layer_rows':len(nodes), 'distinct_node_identifiers':len(node_set),
        'duplicate_node_identifiers':len(node_dupes),
        'edge_rows':len(edges), 'edges_with_endpoint_absent_from_nodes':len(missing),
        'unique_absent_endpoint_identifiers':len((set(edge_u)|set(edge_v))-node_set),
        'self_loop_edges':len(loops), 'edge_rows_in_parallel_endpoint_groups':len(parallel),
        'extra_rows_due_to_repeated_endpoint_pairs':sum(v-1 for v in edge_pair_counts.values() if v>1),
        'exported_link_rows':len(exported),'source_fields':list(edges.columns),
        'export_fields':list(exported.columns), 'join_key_assessments':attempts,
        'selected_SAFE_key_for_full_link_comparison':chosen,
        'scope':'Diagnostics of network identifiers and exact correspondence of source-vs-export link records; does NOT reconstruct OD-to-link flows.'
    }
    if args.scan_empty:
        path=root/'rail_od_paths_daily_COMBINED.csv'
        if not path.is_file(): raise FileNotFoundError(path)
        empties=0; self_trips=0; nonself=0; ton=0.0; val=0.0; sample=[]; rows=0
        cols=['origin_franodeid','destination_franodeid','path_link_fids','tons_2024_day','value_2024_day']
        for chunk in pd.read_csv(path,usecols=cols,chunksize=100000,low_memory=False):
            rows+=len(chunk)
            mask=chunk['path_link_fids'].fillna('').astype(str).str.strip().eq('')
            if not mask.any(): continue
            bad=chunk.loc[mask,cols].copy()
            eq=bad.apply(lambda r: norm_id(r['origin_franodeid']) == norm_id(r['destination_franodeid']),axis=1)
            empties+=len(bad); self_trips+=int(eq.sum()); nonself+=int((~eq).sum())
            ton+=pd.to_numeric(bad['tons_2024_day'],errors='coerce').sum()
            val+=pd.to_numeric(bad['value_2024_day'],errors='coerce').sum()
            if len(sample)<250: sample.extend(bad.head(250-len(sample)).to_dict('records'))
        pd.DataFrame(sample).to_csv(out/'sample_empty_path_rows.csv',index=False)
        report['empty_path_scan']={'total_routed_rows':rows,'empty_link_path_rows':empties,
            'empty_same_origin_and_destination':self_trips,'empty_different_origin_and_destination':nonself,
            'empty_path_freight_tons_day':float(ton),'empty_path_value_million_day':float(val),
            'note':'An origin=destination zero-edge path can be a legitimate same-node OD; a nonzero amount still does not load any physical link.'}
    (out/'network_join_diagnostic.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
    print('\nNODES: ',report['node_layer_rows'],'rows,',report['duplicate_node_identifiers'],'duplicate FRANODEIDs')
    print('EDGES: ',report['edge_rows'],'rows,',len(missing),'with missing node endpoint,',len(loops),'self-loops,',len(parallel),'rows in parallel groups')
    print('SAFE JOIN KEY:',chosen or 'NONE — link-flow comparison needs an explicit persistent link ID')
    for x in attempts: print('  ',x['key'], ' -> ', 'SAFE' if x['safe_exact_one_to_one_join'] else 'NOT SAFE')
    if 'empty_path_scan' in report: print('EMPTY PATHS:',report['empty_path_scan'])
    print('Reports in:',out)

if __name__=='__main__': main()
