"""One cold diagnostic on an unchanged, independently audited SU2 input mesh.

Only output instrumentation changes. This tool never promotes a CFD result.
"""
from dataclasses import asdict
from hashlib import sha256
import argparse
import csv
import json
from pathlib import Path
import shutil
import sys
import threading
import time

import numpy as np

from app.services import su2_runtime
from app.services.su2_diagnostics import (audit_exported_mesh, local_residual_capture_config,
    local_residual_report, _read_exported_mesh, _tetra_sicn, refine_interior_tetra_stars,
    omega_rejection_readout, _serialized_frontier_signature, fluid_stencil_report,
    connect_interior_fluid_stencils)
from app.services.su2_sufficiency import parse_config, require_retained_frontier

ROOT = Path(__file__).resolve().parents[1]
SOURCE_HASH = '47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'
SOLVER_HASH = '3cb60646b31c08e468441be9f3497601960d4bb31349e6329982bcdeed599248'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def audit(case):
    meta = json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    if digest(case/'geometry/source.step') != SOURCE_HASH or meta['geometry']['source_sha256'] != SOURCE_HASH:
        raise ValueError('STEP differs from the approved source')
    proof = audit_exported_mesh(case/'mesh.su2', retained_path=case/'surface_frontier.npz',
                               z_mid=meta['geometry']['longitudinal_origin_step_m'])
    proof.update(retained_frontier_sha256=digest(case/'surface_frontier.npz'), source_step_sha256=SOURCE_HASH)
    write_json(case/'reused_mesh_audit.json', proof)
    require_retained_frontier(proof, case/'surface_frontier.npz')
    print('AUDIT_COMPLETE valid=true', flush=True)


def report(case):
    import pyvista as pv
    result = local_residual_report(case/'flow.vtu',case/'geometry/rocket.stl',
                                   mesh_path=case/'mesh_preview.vtu', count=30)
    with (case/'history.csv').open(encoding='utf-8-sig') as stream:
        rows = [{k.strip().strip('"'):float(v) for k,v in row.items()}
                for row in csv.DictReader(stream,skipinitialspace=True)]
    last = rows[-1]
    result['native_history_final'] = last
    result['native_omega_rms'] = 10.**last['rms[w]']
    result['native_omega_max'] = 10.**last['max[w]']
    result['exported_rms_over_native_rms'] = result['omega']['exported_node_rms']/result['native_omega_rms']
    result['residual_interpretation'] = ('SU2 v8.5.0 exports turbulence LinSysRes, not the Omega solution. '
        'Native RMS/MAX and exported nodes must agree before attributing the rejection to a local node.')
    points,cells,triangles,labels,names = _read_exported_mesh(case/'mesh.su2')
    field = pv.read(case/'flow.vtu')
    wall_ids = np.unique(triangles[labels!='farfield'])
    wall_set = set(wall_ids.tolist())
    # SU2 preserves node numbering here; verify the mapping at export precision.
    if len(points)!=field.n_points or not np.allclose(points,field.points,rtol=1.2e-7,atol=1e-12):
        raise ValueError('Exported solver node numbering differs; attribution refused')
    nodes = result['omega']['dominant_nodes']
    nodes.append(result['omega_field_maximum'])
    for node in nodes:
        index = node['point_id']
        node['wall_markers'] = sorted(set(labels[np.any(triangles==index,axis=1)])-{'farfield'})
        node['is_wall_node'] = index in wall_set
        incident = cells[np.any(cells==index,axis=1)]
        neighbors = np.setdiff1d(np.unique(incident),[index])
        near = neighbors[np.argsort(np.linalg.norm(points[neighbors]-points[index],axis=1))[:12]]
        node['nearest_edge_neighbors'] = [dict(point_id=int(i),distance_m=float(np.linalg.norm(points[i]-points[index])),
            wall=bool(i in wall_set),omega=float(field['Omega'][i]),
            residual_omega=float(field['Residual_Omega'][i])) for i in near]
    nodes.pop()
    result['fluid_stencils']=fluid_stencil_report(cells,triangles[labels!='farfield'],
        [n['point_id'] for n in nodes if not n['is_wall_node']])
    result['rejection_readout'] = omega_rejection_readout(result,
        native_rms=result['native_omega_rms'],native_max=result['native_omega_max'])
    result['diagnostic_only'] = True
    result['physical_validation'] = False
    write_json(case/'local_residuals.json',result)
    print('LOCAL_RESIDUAL_REPORT '+json.dumps(dict(case=str(case),native_omega_rms=result['native_omega_rms'],
        exported_rms_over_native_rms=result['exported_rms_over_native_rms'],
        dominant=result['omega']['dominant_nodes'][:2],field_max=result['omega_field_maximum'])),flush=True)
    return result


def refine_child(case, point_ids, *, connect=False):
    import pyvista as pv
    from app.services.su2_step import verify_volume_frontier, mesh_fingerprint
    path=case/'mesh.su2'
    points,cells,triangles,labels,names=_read_exported_mesh(path)
    boundary_signature=_serialized_frontier_signature(points,triangles,labels)
    if connect:
        new_points,new_cells,proof=connect_interior_fluid_stencils(
            points,cells,triangles,triangles[labels!='farfield'],point_ids)
    else:
        new_points,new_cells,proof=refine_interior_tetra_stars(points,cells,triangles,point_ids)
    topology=verify_volume_frontier(new_cells,triangles)
    if not topology['valid']: raise ValueError('Centroid control has a nonconforming frontier')
    grid=pv.UnstructuredGrid(np.column_stack((np.full(len(new_cells),4),new_cells)).ravel(),
        np.full(len(new_cells),pv.CellType.TETRA,dtype=np.uint8),new_points)
    quality=np.asarray(_tetra_sicn(grid))
    if not np.isfinite(quality).all() or quality.min()<1e-6:
        raise ValueError('Centroid control rejected: minSICN below 1e-6 or non-finite')
    old_tetra=points[cells]; new_tetra=new_points[new_cells]
    old_volume=float(np.linalg.det(old_tetra[:,1:]-old_tetra[:,:1]).sum()/6.)
    new_volume=float(np.linalg.det(new_tetra[:,1:]-new_tetra[:,:1]).sum()/6.)
    if not np.isclose(old_volume,new_volume,rtol=1e-13,atol=1e-15):
        raise ValueError('Centroid control did not conserve volume')
    # Keep original serialized coordinates and all marker sections verbatim.
    lines=path.read_text(encoding='utf-8').splitlines()
    start=next(i+1 for i,line in enumerate(lines) if line.startswith('NPOIN='))
    markers=next(i for i,line in enumerate(lines) if line.startswith('NMARK='))
    original_point_lines=lines[start:markers]
    generated=['NDIME= 3',f'NELEM= {len(new_cells)}']
    generated.extend('10 '+' '.join(str(int(v)) for v in cell)+f' {i}' for i,cell in enumerate(new_cells))
    generated.append(f'NPOIN= {len(new_points)}')
    generated.extend(original_point_lines)
    generated.extend(' '.join(format(float(v),'.17g') for v in point)+f' {i}'
        for i,point in enumerate(new_points[len(points):],len(points)))
    generated.extend(lines[markers:])
    path.write_text('\n'.join(generated)+'\n',encoding='utf-8')
    actual,actual_cells,actual_triangles,actual_labels,_=_read_exported_mesh(path)
    if (not np.array_equal(actual[:len(points)],points)
            or not np.array_equal(actual_triangles,triangles) or not np.array_equal(actual_labels,labels)
            or _serialized_frontier_signature(actual,actual_triangles,actual_labels)!=boundary_signature):
        raise ValueError('Centroid control modified the fixed frontier or original coordinates')
    grid.cell_data['minSICN']=quality
    grid.save(case/'mesh_preview.vtu')
    marker_ids=np.array([names.index(str(label)) for label in labels])
    metadata=json.loads((case/'mesh_audit.json').read_text())
    metadata.update(cells=len(new_cells),nodes=len(new_points),min_sicn=float(quality.min()),
        post_volume_frontier=topology,
        reproducibility={'mesh_fingerprint':mesh_fingerprint(actual,actual_cells,triangles,marker_ids)})
    proof.update(boundary_signature_before=boundary_signature,boundary_signature_after=boundary_signature,
        markers_exactly_retained=True,topology=topology,volume_before_m3=old_volume,volume_after_m3=new_volume,
        min_sicn=float(quality.min()),quality_floor=1e-6,valid=True)
    metadata['centroid_control']=proof
    write_json(case/'mesh_audit.json',metadata)
    write_json(case/'centroid_control.json',proof)
    write_json(case/'volume_control.json',proof)
    print('CENTROID_CONTROL_READY '+json.dumps(proof),flush=True)


def run(origin, output, refine_ids=None, connect_ids=None):
    output.mkdir(parents=True, exist_ok=True)
    case = output/('connected-face-control' if connect_ids else
                   'centroid-local-control' if refine_ids else 'cold-native-residuals')
    if case.exists():
        raise FileExistsError(f'Append-only evidence directory already exists: {case}')
    case.mkdir()
    (case/'geometry').mkdir()
    files = ('mesh.su2','mesh_preview.vtu','mesh_audit.json','surface_frontier_audit.json',
             'surface_frontier.npz','surface_frontier_extraction.json','volume_frontier_audit.json',
             'laboratory.json','geometry/source.step','geometry/source.hinges.json','geometry/rocket.stl')
    before = {name:digest(origin/name) for name in files}
    for name in files:
        shutil.copy2(origin/name,case/name)
    mesh = json.loads((case/'mesh_audit.json').read_text())
    frontier = json.loads((case/'surface_frontier_audit.json').read_text())
    if not (mesh['valid'] and mesh['min_sicn']>=1e-6 and frontier['valid'] and frontier['intersection_scan_complete']):
        raise ValueError('Original mesh/frontier gate did not pass')
    text = (origin/'config.cfg').read_text(encoding='utf-8')
    captured = local_residual_capture_config(text)
    old, new = parse_config(text), parse_config(captured)
    changed = {key for key in set(old)|set(new) if old.get(key)!=new.get(key)}
    if changed-{'HISTORY_OUTPUT','VOLUME_OUTPUT','RESTART_SOL'}:
        raise ValueError('Diagnostic changed a numerical option')
    (case/'config.cfg').write_text(captured,encoding='utf-8')
    binary = ROOT/'third_party/su2-native/SU2_CFD.exe'
    if digest(binary)!=SOLVER_HASH:
        raise ValueError('Pinned native solver hash mismatch')
    runtime = su2_runtime.Su2Runtime('native',str(binary),parallelism='openmp')
    started = time.monotonic()
    deadline = started+1800.
    execution = dict(diagnostic_only=True, origin=str(origin.resolve()), case=str(case.resolve()),
        changed_options=sorted(changed), original_mesh_fingerprint=mesh['reproducibility']['mesh_fingerprint'],
        mesh_sha256=digest(case/'mesh.su2'), original_config_sha256=digest(origin/'config.cfg'),
        config_sha256=digest(case/'config.cfg'), runtime=asdict(runtime),solver_sha256=SOLVER_HASH,
        cores=2,memory_gb=6,wall_time_limit_s=1800,external_restart_used=False,solver_started=False)
    last_update = 0.
    def progress(line):
        nonlocal last_update
        if line.startswith('CFD_STATUS') and time.monotonic()-last_update>=30:
            print(line,flush=True)
            last_update=time.monotonic()
    try:
        with (case/'run.log').open('w',encoding='utf-8') as log:
            if refine_ids or connect_ids:
                action='connect-child' if connect_ids else 'refine-child'
                su2_runtime.supervise([sys.executable,'-u',str(Path(__file__).resolve()),action,str(case),
                    *map(str,connect_ids or refine_ids)],case,'fixed frontier volume refinement',log,progress,
                    threading.Event(),deadline,6)
                execution.update(mesh_sha256=digest(case/'mesh.su2'),
                    centroid_control=json.loads((case/'centroid_control.json').read_text()))
            su2_runtime.supervise([sys.executable,'-u',str(Path(__file__).resolve()),'audit',str(case)],
                case,'input audit',log,progress,threading.Event(),deadline,6)
            execution['solver_started']=True
            write_json(case/'execution.json',execution)
            su2_runtime.supervise(su2_runtime.solver_command(runtime,case,2,6),case,'cold local residual capture',
                log,progress,threading.Event(),deadline,6,runtime)
        execution.update(status='completed',solver_returncode=0)
    except Exception as exc:
        execution.update(status='failed',error=str(exc))
        raise
    finally:
        execution.update(wall_time_s=time.monotonic()-started,
                         original_inputs_unchanged=all(digest(origin/n)==v for n,v in before.items()))
        write_json(case/'execution.json',execution)
    return report(case)


def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='backslashreplace')
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('run'); p.add_argument('origin',type=Path)
    p.add_argument('--output',type=Path,default=ROOT/'out/cfd-visual-20261018/omega')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--refine-interior-nodes',type=int,nargs='+')
    mode.add_argument('--connect-interior-nodes',type=int,nargs='+')
    for action in ('refine-child','connect-child'):
        p=sub.add_parser(action); p.add_argument('case',type=Path); p.add_argument('nodes',type=int,nargs='+')
    for action in ('audit','report'):
        sub.add_parser(action).add_argument('case',type=Path)
    args=parser.parse_args()
    if args.action=='run': run(args.origin,args.output,args.refine_interior_nodes,args.connect_interior_nodes)
    elif args.action=='refine-child': refine_child(args.case,args.nodes)
    elif args.action=='connect-child': refine_child(args.case,args.nodes,connect=True)
    elif args.action=='audit': audit(args.case)
    else: report(args.case)


if __name__=='__main__':
    main()
