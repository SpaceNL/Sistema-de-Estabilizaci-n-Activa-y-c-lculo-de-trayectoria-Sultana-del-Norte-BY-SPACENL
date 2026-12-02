"""Export local evidence without changing acceptance, geometry or solutions."""
import argparse
import json
from pathlib import Path
import numpy as np
from app.services.su2_diagnostics import local_residual_report, audit_exported_mesh
from app.services.su2_surface_audit import audit_surface

parser=argparse.ArgumentParser()
parser.add_argument('cases',nargs='+',type=Path)
mode=parser.add_mutually_exclusive_group()
mode.add_argument('--audit-mesh',action='store_true')
mode.add_argument('--audit-frontier',action='store_true')
args=parser.parse_args()
for case in args.cases:
    if args.audit_frontier:
        with np.load(case/'surface_frontier.npz',allow_pickle=False) as retained:
            report=audit_surface(retained['points_m'],retained['triangles'],retained['face_ids'])
            report['coordinate_frame']='original CAD frame, SI'
            report['open_edge_gmsh_node_tags']=retained['node_tags'][np.asarray(report['open_edge_nodes'],dtype=np.int64).reshape(-1,2)].tolist()
            owners=report['open_edge_triangle_ids']
            report['open_edge_gmsh_element_tags']=([[int(retained['element_tags'][i]) for i in row] for row in owners]
                                                   if 'element_tags' in retained.files else None)
            report['open_edge_markers']=[[str(retained['marker_names'][retained['marker_ids'][i]]) for i in row] for row in owners]
        (case/'surface_frontier_diagnostic.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(dict(case=str(case),surface_valid=report['valid'],open_edges=report['open_edges'],
                             nonmanifold_vertices=report['nonmanifold_vertices'])),flush=True)
        continue
    if args.audit_mesh:
        geometry=json.loads((case/'laboratory.json').read_text())['geometry']
        exported=audit_exported_mesh(case/'mesh.su2',retained_path=case/'surface_frontier.npz',
                                    z_mid=geometry.get('longitudinal_origin_step_m'))
        (case/'reused_mesh_audit.json').write_text(json.dumps(exported,indent=2),encoding='utf-8')
        print(json.dumps(dict(case=str(case),exported_valid=exported['valid'],
                             retained_match=exported['retained_frontier_match'])),flush=True)
        if not exported['valid']: raise SystemExit(1)
        continue
    surface=case/'geometry/rocket.stl'
    report=local_residual_report(case/'flow.vtu',surface,mesh_path=case/'mesh_preview.vtu')
    (case/'local_residuals.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'case':str(case),'minima':report['field_minima'],
                     'dominant':report['omega']['dominant_nodes'][:3] if report['omega'] else None}))
