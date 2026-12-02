"""Cold SU2 laboratory control on an immutable audited mesh.

The laboratory solver is never installed in the application. Evidence directories
are append-only. The default deadline is 1800 s; only a spatially registered
campaign may explicitly disable it. Application configuration is untouched.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import threading
import time

import numpy as np

from app.services.su2_runtime import Su2Runtime,solver_command,supervise
from app.services.su2_sufficiency import parse_config,require_retained_frontier
from app.services.su2_diagnostics import audit_exported_mesh,_read_exported_mesh,local_residual_capture_config
from app.services.sst_trial_protocol import preregister_trial

ROOT=Path(__file__).resolve().parents[1]
SOURCE_HASH='47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'


def digest(path): return sha256(path.read_bytes()).hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')


def observation_audit_identity(case,z_mid):
    import platform
    import pyvista as pv
    import vtk
    return dict(mesh_sha256=digest(case/'mesh.su2'),retained_frontier_sha256=digest(case/'surface_frontier.npz'),
        z_mid=float(z_mid),sources={name:digest(ROOT/name) for name in ('tools/run_sst_observation.py',
            'python/app/services/su2_diagnostics.py','python/app/services/su2_step.py','python/app/services/su2_surface_audit.py')},
        versions=dict(python=platform.python_version(),numpy=np.__version__,pyvista=pv.__version__,vtk=vtk.vtkVersion.GetVTKVersion()))


def audit_observation_input(case,origin,z_mid):
    identity=observation_audit_identity(case,z_mid);path=origin/'export_audit.json';cached=None
    if path.is_file():
        try:cached=json.loads(path.read_text(encoding='utf-8'))
        except (ValueError,OSError):pass
    if isinstance(cached,dict):
        surface=cached.get('surface',{});volume=cached.get('volume_frontier',{});quality=cached.get('min_sicn')
        if (isinstance(surface,dict) and isinstance(volume,dict)
            and cached.get('observation_audit_identity')==identity and cached.get('valid') is True
            and cached.get('retained_frontier_match') is True and cached.get('quality_valid') is True
            and type(quality) in (int,float) and math.isfinite(quality) and quality>=1e-6
            and surface.get('valid') is True and surface.get('intersection_scan_complete') is True
            and volume.get('valid') is True):
            return dict(cached,reused=True,reused_from=str(path),reused_proof_sha256=digest(path),
                reuse_basis='Identical complete SU2 input, retained frontier, CAD transform, auditor sources and numerical-library versions')
    proof=audit_exported_mesh(case/'mesh.su2',retained_path=case/'surface_frontier.npz',z_mid=z_mid)
    return dict(proof,observation_audit_identity=identity,retained_frontier_sha256=identity['retained_frontier_sha256'])


def laboratory_resources(*,unlimited_time=False,memory_gb=6,time_limit_s=1800,started):
    if type(unlimited_time) is not bool or type(memory_gb) is not int or not 1<=memory_gb<=12:
        raise ValueError('Laboratory memory must be 1..12 GiB with an explicit time policy')
    if type(time_limit_s) is not int or not 1<=time_limit_s<=3600:
        raise ValueError('Laboratory deadline must be 1..3600 seconds')
    return dict(deadline=math.inf if unlimited_time else started+time_limit_s,
        time_limit_s=None if unlimited_time else time_limit_s,memory_gb=memory_gb)


def registered_nodes(registration,points,triangles,labels,*,step_hash,mesh_hash):
    if (not isinstance(registration,dict) or registration.get('step_sha256')!=step_hash
        or registration.get('mesh_sha256')!=mesh_hash):raise ValueError('Registration STEP/mesh hash mismatch')
    observations=registration.get('observations')
    if not isinstance(observations,list) or not observations:raise ValueError('Spatial observations required')
    wall=set(np.unique(triangles[labels!='farfield']).tolist());nodes=[]
    for observation in observations:
        if not isinstance(observation,dict):raise ValueError('Spatial observation must be an object')
        node=observation.get('node_id');point=np.asarray(observation.get('point_body_m'),dtype=float)
        kind=observation.get('kind')
        if (type(node) is not int or not 0<=node<len(points) or point.shape!=(3,)
            or not np.isfinite(point).all() or not np.allclose(points[node],point,rtol=0,atol=1e-14)
            or kind not in ('air','wall') or (node in wall)!=(kind=='wall')):
            raise ValueError('Registered observation coordinate or air/wall identity mismatch')
        nodes.append(node)
    if len(set(nodes))!=len(nodes):raise ValueError('Duplicate registered observation nodes')
    return nodes


def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--origin',type=Path,required=True)
    parser.add_argument('--solver',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--iterations',type=int,default=1500)
    parser.add_argument('--trace',action='store_true')
    parser.add_argument('--nodes',type=int,nargs='+')
    parser.add_argument('--registration',type=Path)
    parser.add_argument('--unlimited-time',action='store_true')
    parser.add_argument('--time-limit-s',type=int,default=1800)
    parser.add_argument('--memory-gb',type=int,default=6)
    parser.add_argument('--include-neighbors',action='store_true')
    parser.add_argument('--option',action='append',default=[])
    parser.add_argument('--trial-spec',type=Path)
    args=parser.parse_args(argv)
    if not 1<=args.iterations<=6000: raise ValueError('Iterations outside registered laboratory bounds')
    started=time.monotonic();policy=laboratory_resources(unlimited_time=args.unlimited_time,memory_gb=args.memory_gb,
        time_limit_s=args.time_limit_s,started=started)
    deadline=policy['deadline']
    if args.unlimited_time and args.registration is None:raise ValueError('Unlimited campaign requires spatial registration')
    registration=json.loads(args.registration.read_text(encoding='utf-8')) if args.registration else None
    if registration is not None and args.option:raise ValueError('Registered remesh campaign cannot change solver options')
    origin=args.origin.resolve(); case=args.output.resolve(); solver=args.solver.resolve()
    case.mkdir(parents=True,exist_ok=False); (case/'geometry').mkdir()
    files=('config.cfg','mesh.su2','mesh_preview.vtu','mesh_audit.json','surface_frontier_audit.json',
        'surface_frontier.npz','surface_frontier_extraction.json','volume_frontier_audit.json',
        'laboratory.json','geometry/source.step','geometry/source.hinges.json')
    if (origin/'geometry/rocket.stl').is_file():files=(*files,'geometry/rocket.stl')
    if (origin/'export_audit.json').is_file():files=(*files,'export_audit.json')
    before={name:digest(origin/name) for name in files}
    for name in files: shutil.copy2(origin/name,case/name)
    expected_step=registration.get('step_sha256') if isinstance(registration,dict) else SOURCE_HASH
    if digest(case/'geometry/source.step')!=expected_step: raise ValueError('Approved STEP hash mismatch')
    meta=json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    mesh=json.loads((case/'mesh_audit.json').read_text())
    frontier=json.loads((case/'surface_frontier_audit.json').read_text())
    if not (mesh['valid'] and mesh['min_sicn']>=1e-6 and frontier['valid'] and frontier['intersection_scan_complete']):
        raise ValueError('Mesh gates not satisfied')
    config=parse_config(local_residual_capture_config((origin/'config.cfg').read_text(encoding='utf-8')))
    history_fields=[v.strip() for v in config['HISTORY_OUTPUT'].strip('()').split(',')]
    history_fields=list(dict.fromkeys(v for v in history_fields if v!='MAX_RES'))
    config['HISTORY_OUTPUT']='('+', '.join(history_fields)+')'
    if config.get('RESTART_SOL','NO')!='NO': raise ValueError('Uniform cold initial state required')
    # Only observation output and iteration budget differ in this control.
    config.update(ITER=str(args.iterations),CONV_STARTITER=str(args.iterations+1),
        OUTPUT_FILES='(PARAVIEW, SURFACE_PARAVIEW)',OUTPUT_WRT_FREQ=str(min(250,args.iterations)),
        WRT_VOLUME_OVERWRITE='NO',WRT_SURFACE_OVERWRITE='NO')
    control=dict(config)
    for item in args.option:
        key,value=item.split('=',1)
        if key not in ('MAX_UPDATE_SST','CFL_NUMBER','CFL_REDUCTION_TURB','MUSCL_TURB','LINEAR_SOLVER_ERROR_TURB'):
            raise ValueError('Unregistered solver option; add a documented experiment before widening scope')
        config[key]=value
    if args.option:
        if args.trial_spec is None: raise ValueError('Numerical changes require a preregistered hypothesis')
        trial=preregister_trial(control,config,json.loads(args.trial_spec.read_text(encoding='utf-8')))
        write(case/'trial.json',trial)
    elif registration is None:
        trial=preregister_trial({'trace':False},{'trace':True},dict(
            hypothesis='Observation records preserve the computed solution',evidence=['approved native baseline and pinned v8.5.0 source'],
            expected_effect='History quantities identical at written precision; exported fields within 2 ULP',
            refutation='Any physical history mismatch or any exported field difference above 2 ULP',
            initial_state='uniform cold',metrics={'history':'written precision','fields':'2 ULP',
                'window':500,'missing_windows':'inconclusive'},resource_estimate={'seconds':1000,'solver_gb':3}))
        write(case/'trial.json',trial)
    else:
        write(case/'trial.json',dict(schema_version=2,hypothesis='Observation preserves the registered cold solution',
            evidence=['hash-bound spatial registration'],control=dict(trace=False),trial=dict(trace=True),
            changed_variable='trace',initial_state='uniform cold',state='registered-before-execution',
            expected_effect='History equality at written precision; exported fields within 2 ULP',
            refutation='Any history mismatch or exported difference above 2 ULP',
            resource_policy=dict(time_limit_s=policy['time_limit_s'],memory_gb=args.memory_gb),physical_validation=False))
    (case/'config.cfg').write_text(''.join(f'{k}= {v}\n' for k,v in config.items()),encoding='utf-8')
    points,cells,triangles,labels,_=_read_exported_mesh(case/'mesh.su2')
    seeds=registered_nodes(registration,points,triangles,labels,step_hash=expected_step,
        mesh_hash=digest(case/'mesh.su2')) if registration is not None else (args.nodes or [20247,20454,17768])
    if registration is not None and args.nodes is not None and set(args.nodes)!=set(seeds):
        raise ValueError('Explicit nodes differ from spatial registration')
    nodes=set(seeds)
    if args.include_neighbors:
        selected=cells[np.any(np.isin(cells,seeds),axis=1)]
        nodes.update(np.unique(selected).tolist())
    if min(nodes)<0 or max(nodes)>=len(points): raise ValueError('Node set outside immutable mesh')
    # This standalone supervisor owns its environment; application env is untouched.
    os.environ['SULTANA_SST_TRACE']='1' if args.trace else '0'
    os.environ['SULTANA_SST_TRACE_NODES']=','.join(map(str,sorted(nodes)))
    runtime=Su2Runtime('native',str(solver),parallelism='openmp')
    execution=dict(schema_version=1,diagnostic_only=True,physical_validation=False,
        case=str(case),origin=str(origin),trace=args.trace,trace_nodes=sorted(nodes),
        solver_sha256=digest(solver),config_sha256=digest(case/'config.cfg'),
        mesh_sha256=digest(case/'mesh.su2'),step_sha256=expected_step,
        runtime=asdict(runtime),threads=2,memory_gb=args.memory_gb,wall_time_limit_s=policy['time_limit_s'],
        time_limit_s=policy['time_limit_s'],registration_sha256=digest(args.registration) if args.registration else None,
        cold_start=True,iterations=args.iterations,status='preparing')
    source_root=ROOT/'out/sst-audit-20261019/source/SU2-8.5.0'
    execution['instrumentation_hashes']={name:digest(source_root/name) for name in (
        'SU2_CFD/include/SultanaSSTTrace.hpp','SU2_CFD/include/solvers/CScalarSolver.hpp',
        'SU2_CFD/include/solvers/CScalarSolver.inl','SU2_CFD/src/integration/CIntegration.cpp',
        'SU2_CFD/src/solvers/CTurbSSTSolver.cpp','SU2_CFD/src/solvers/CIncEulerSolver.cpp')}
    execution['runtime_library_hashes']={p.name:digest(p) for p in solver.parent.glob('*.dll')}
    write(case/'execution.json',execution)
    last_notice=0.
    def progress(line):
        nonlocal last_notice
        if line.startswith('CFD_STATUS') and time.monotonic()-last_notice>25:
            print(line,flush=True); last_notice=time.monotonic()
    try:
        proof=audit_observation_input(case,origin,meta['geometry']['longitudinal_origin_step_m'])
        proof['retained_frontier_sha256']=digest(case/'surface_frontier.npz')
        write(case/'reused_mesh_audit.json',proof)
        require_retained_frontier(proof,case/'surface_frontier.npz')
        execution['status']='calculating'; write(case/'execution.json',execution)
        with (case/'run.log').open('w',encoding='utf-8') as log:
            supervise(solver_command(runtime,case,2,args.memory_gb),case,'SST laboratory cold control',log,progress,
                threading.Event(),deadline,args.memory_gb,runtime)
        execution.update(status='completed',solver_returncode=0)
    except Exception as exc:
        execution.update(status='inconclusive',error=str(exc))
        raise
    finally:
        execution.update(wall_time_s=time.monotonic()-started,
            original_inputs_unchanged=all(digest(origin/name)==value for name,value in before.items()))
        write(case/'execution.json',execution)
    print(json.dumps(execution,ensure_ascii=True),flush=True)


if __name__=='__main__': main()
