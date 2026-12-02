"""Neutral, supervised mesh-only experiments. Reject bad coordinates before SU2."""
from dataclasses import fields
from hashlib import sha256
import argparse
import json
from pathlib import Path
import shutil
import sys
import threading
import time

import numpy as np

from app.services.cfd_contract import CfdCaseRequest
from app.services.su2_case import prepare_case
from app.services import su2_runtime
from app.services.su2_sufficiency import compress_wall_normal,diagnostic_mesher_context
from app.services.su2_diagnostics import _read_exported_mesh,_tetra_sicn,audit_exported_mesh

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'data/models/cohete_cfd_cerrado.step'
SOURCE_HASH='47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'
ORIGIN=ROOT/'out/cfd/repro-sst2-relocated-cold-controls-1-20261011'


def dump(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')


def replace_interior_coordinates(source,target,points,boundary):
    lines=source.read_text(encoding='utf-8').splitlines(); start=next(i+1 for i,l in enumerate(lines) if l.startswith('NPOIN='))
    count=int(lines[start-1].split('=')[1].split()[0]); fixed=set(map(int,boundary))
    for i in range(start,start+count):
        node=int(lines[i].split()[3])
        if node not in fixed: lines[i]=' '.join(f'{v:.17g}' for v in points[node])+f' {node}'
    target.write_text('\n'.join(lines)+'\n',encoding='utf-8')


def child(case):
    import pyvista as pv
    from app.services.su2_step import build_step_mesh,verify_volume_frontier,mesh_fingerprint
    audit=json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    options=audit['mesh_diagnostics']
    if 'normal_compression_factor' not in options:
        with diagnostic_mesher_context(options.get('spacing_scale',1.)):
            build_step_mesh(case,audit)
        mesh=json.loads((case/'mesh_audit.json').read_text())
        mesh['diagnostic_policy']=options; dump(case/'mesh_audit.json',mesh)
        return
    points,cells,triangles,labels,names=_read_exported_mesh(ORIGIN/'mesh.su2')
    moved=compress_wall_normal(points,triangles,labels,factor=options['normal_compression_factor'],
                               band_m=options['normal_compression_band_m'])
    boundary=np.unique(triangles); assert np.array_equal(points[boundary],moved[boundary])
    grid=pv.UnstructuredGrid(np.column_stack((np.full(len(cells),4),cells)).ravel(),
        np.full(len(cells),pv.CellType.TETRA,dtype=np.uint8),moved)
    quality=np.asarray(_tetra_sicn(grid)); grid.cell_data['minSICN']=quality
    grid.save(case/'normal_compression_preview.vtu')
    bad=(~np.isfinite(quality))|(quality<1e-6)
    report=dict(valid=not bool(bad.any()),cells=len(cells),nodes=len(points),min_sicn=float(quality.min()),
        invalid_tetrahedra=int(bad.sum()),bad_tetrahedron_ids=np.flatnonzero(bad)[:100].tolist(),
        boundary_exactly_unchanged=True,moved_interior_nodes=int(np.any(moved!=points,axis=1).sum()),
        max_displacement_m=float(np.linalg.norm(moved-points,axis=1).max()),diagnostic_policy=options,
        diagnostic_only=True,physical_validation=False)
    dump(case/'normal_compression_audit.json',report)
    dump(case/'mesh_audit.json',{**report,'valid':False})
    if bad.any(): raise ValueError('Compresión normal invalida tetraedros; no se exporta malla SU2 ni se ejecuta solver')
    for name in ('surface_frontier.npz','surface_frontier_audit.json','surface_frontier_extraction.json'):
        shutil.copy2(ORIGIN/name,case/name)
    shutil.copy2(ORIGIN/'geometry/rocket.stl',case/'geometry/rocket.stl')
    replace_interior_coordinates(ORIGIN/'mesh.su2',case/'mesh.su2',moved,boundary)
    exported=audit_exported_mesh(case/'mesh.su2',retained_path=case/'surface_frontier.npz',
        z_mid=audit['geometry']['longitudinal_origin_step_m'])
    exported.update(retained_frontier_sha256=sha256((case/'surface_frontier.npz').read_bytes()).hexdigest(),
        source_step_sha256=sha256((case/'geometry/source.step').read_bytes()).hexdigest())
    dump(case/'reused_mesh_audit.json',exported)
    if not exported['valid']: raise ValueError('Compresión normal rechazada en auditoría independiente')
    grid.save(case/'mesh_preview.vtu')
    marker_ids=np.array([names.index(str(name)) for name in labels])
    report.update(valid=True,wall_markers=[n for n in names if n!='farfield'],
        post_volume_frontier=verify_volume_frontier(cells,triangles),
        reproducibility=dict(mesh_fingerprint=mesh_fingerprint(moved,cells,triangles,marker_ids)))
    dump(case/'mesh_audit.json',report)


def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='backslashreplace')
    parser=argparse.ArgumentParser(); parser.add_argument('action',choices=('meshes','wall','child'))
    parser.add_argument('--case',type=Path); parser.add_argument('--scales',type=float,nargs='+',default=[1.,.8,.64])
    parser.add_argument('--domain-lengths',type=float,default=3.); parser.add_argument('--factor',type=float,default=.04)
    parser.add_argument('--band',type=float,default=.03); parser.add_argument('--prefix',default='sufficiency-mesh')
    args=parser.parse_args()
    if args.action=='child': child(args.case); return
    if sha256(SOURCE.read_bytes()).hexdigest()!=SOURCE_HASH: raise ValueError('Cambió el STEP aprobado')
    original=json.loads((ORIGIN/'laboratory.json').read_text(encoding='utf-8'))
    if original['canard_deg']!=[0.,0.,0.,0.]: raise ValueError('Sólo neutro')
    scales=args.scales if args.action=='meshes' else [1.]
    if any(not 0<s<=2 for s in scales): parser.error('spacing scale fuera de (0,2]')
    results=[]
    target=ROOT/'out/cfd'/f'{args.prefix}-meshes-20261012.json'; index=2
    while target.exists(): target=ROOT/'out/cfd'/f'{args.prefix}-meshes-20261012-{index}.json'; index+=1
    for index,scale in enumerate(scales,1):
        if sha256(SOURCE.read_bytes()).hexdigest()!=SOURCE_HASH: raise ValueError('Cambió el STEP aprobado')
        started=time.monotonic(); deadline=started+1800
        values={f.name:original[f.name] for f in fields(CfdCaseRequest) if f.name in original}
        values.update(case_name=f'{args.prefix}-{index}-20261012',cores=2,memory_gb=6,
            rocket_stl_path=str(SOURCE),mesh_size_m=.02*scale,farfield_size_m=.3*scale,
            solver_iterations=6000,flow_order=2,sst_warmup_iterations=0,wall_time_limit_s=1800)
        case=prepare_case(ROOT,CfdCaseRequest(**values))
        audit=json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
        options=dict(spacing_scale=scale,domain_padding_lengths=args.domain_lengths,
            original_cad_unchanged=True,diagnostic_only=True,
            refinement_regions=[{**r,'size_m':r['size_m']*scale}
                for r in original.get('mesh_diagnostics',{}).get('refinement_regions',[])])
        if args.action=='wall':
            options.update(normal_compression_factor=args.factor,normal_compression_band_m=args.band,
                hypothesis='Measure normal-spacing sensitivity without offsetting or extruding the fixed CAD surface')
            audit['geometry']=original['geometry']
        audit['mesh_diagnostics']=options; dump(case/'laboratory.json',audit)
        # The numerical solver comparator stays fixed if this mesh becomes usable.
        (case/'config.cfg').write_text((ORIGIN/'config.cfg').read_text(encoding='utf-8'),encoding='utf-8')
        result=dict(case=str(case),diagnostic_only=True,physical_validation=False,solver_started=False)
        cancelled=False
        print('MESH_START '+str(case),flush=True)
        try:
            last=0.
            def progress(line):
                nonlocal last
                if line.startswith('CFD_STATUS') and time.monotonic()-last>=30:
                    print(line,flush=True); last=time.monotonic()
            with (case/'run.log').open('w',encoding='utf-8') as log:
                su2_runtime.supervise([sys.executable,'-u',str(Path(__file__).resolve()),'child','--case',str(case)],
                    case,'diagnostic mesh',log,progress,threading.Event(),deadline,6)
            result.update(status='completed',mesh=json.loads((case/'mesh_audit.json').read_text()))
        except KeyboardInterrupt:
            cancelled=True
            result.update(status='cancelled',error='operator interruption')
        except Exception as exc:
            result.update(status=getattr(exc,'status','failed'),error=str(exc))
        result.update(wall_time_s=time.monotonic()-started,
            source_unchanged=sha256(SOURCE.read_bytes()).hexdigest()==SOURCE_HASH)
        result['mesh_only_elapsed_s']=result['wall_time_s']
        dump(case/'execution.json',result); results.append(result)
        dump(target,results)
        print('MESH_DONE '+json.dumps(result,ensure_ascii=False),flush=True)
        if cancelled: raise SystemExit(130)


if __name__=='__main__': main()
