"""Serial cold controls and three exact STEP rebuilds; never alter source CAD."""
from dataclasses import asdict
from hashlib import sha256
import argparse
import json
from pathlib import Path
import shutil
import sys
import threading
import time
from app.services.cfd_contract import CfdCaseRequest
from app.services.su2_case import prepare_case, parse_result, prepare_sst_restart
from app.services import su2_runtime

sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
root = Path(__file__).resolve().parents[1]
source = root / 'data/models/cohete_cfd_cerrado.step'
parser = argparse.ArgumentParser(); parser.add_argument('action', choices=['controls', 'meshes'])
parser.add_argument('--size', type=float, default=.02)
parser.add_argument('--count', type=int, default=3)
parser.add_argument('--prefix', default='repro')
parser.add_argument('--mesh-source', help='Cold solver diagnostic on one explicitly selected audited mesh')
parser.add_argument('--order', type=int, choices=(1,2))
parser.add_argument('--warmup', type=int)
parser.add_argument('--refine-report',type=Path)
parser.add_argument('--refine-size',type=float,default=.0025)
parser.add_argument('--refine-radius',type=float,default=.02)
args = parser.parse_args()
assert args.count > 0 and args.size > 0
expected_hash = '47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'
assert sha256(source.read_bytes()).hexdigest() == expected_hash
request = CfdCaseRequest('repro', 'steady', 20, 0, 0, 0, (0,0,0,0), False,
    cores=2, memory_gb=6, rocket_stl_path=str(source), inlet_velocity_schedule=((0.,-20.,0.,0.),),
    execution_scope='steady', solver_iterations=3000, wall_time_limit_s=1800,
    mesh_size_m=args.size,
    flow_order=args.order if args.order is not None else (1 if args.action == 'controls' else 2),
    sst_warmup_iterations=args.warmup if args.warmup is not None else (1500 if args.action == 'controls' else 0))
runtime = su2_runtime.find_runtime(root); assert runtime
reports = []
sources = ['neutral-0deg-SST-warm-control-20261011', 'configurable-neutral-first-20261011'] if args.action == 'controls' else [None]*args.count
if args.mesh_source:
    assert args.action == 'controls'
    sources=[args.mesh_source]
for i, mesh_source in enumerate(sources, 1):
    started = time.monotonic(); deadline = started + 1800
    name = f'{args.prefix}-{args.action}-{i}-20261011'
    req = CfdCaseRequest(**{**asdict(request), 'case_name':name})
    case = prepare_case(root, req)
    if args.refine_report:
        assert args.action == 'meshes'
        residuals=json.loads(args.refine_report.read_text())
        dominant=residuals['omega']['dominant_nodes'][0]
        audit=json.loads((case/'laboratory.json').read_text())
        audit['mesh_diagnostics']=dict(source_report=str(args.refine_report.resolve()),
            source_report_sha256=sha256(args.refine_report.read_bytes()).hexdigest(),
            refinement_regions=[dict(center_body_m=dominant['coordinates_body_m'],
                                     size_m=args.refine_size,radius_m=args.refine_radius)])
        (case/'laboratory.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    print(f'REPRO_CASE {case}', flush=True)
    cfg = (case/'config.cfg').read_text()
    cfg = cfg.replace('VORTEX_IDENTIFICATION)', 'VORTEX_IDENTIFICATION, RESIDUAL)')
    cfg += '\nRESTART_SOL= NO\n' if args.action == 'controls' else ''
    (case/'config.cfg').write_text(cfg, encoding='utf-8')
    report = dict(case=str(case), action=args.action, source_sha256=expected_hash)
    try:
        with (case/'run.log').open('w',encoding='utf-8') as log:
            if mesh_source:
                origin = root/'out/cfd'/mesh_source
                original_audit = json.loads((origin/'laboratory.json').read_text())
                assert original_audit['geometry']['source_sha256'] == expected_hash
                assert original_audit['canard_deg'] == [0.,0.,0.,0.]
                mesh = json.loads((origin/'mesh_audit.json').read_text())
                frontier = json.loads((origin/'surface_frontier_audit.json').read_text())
                assert mesh['valid'] and mesh['min_sicn'] >= 1e-6 and frontier['valid'] and frontier['intersection_scan_complete']
                for filename in ('mesh.su2','mesh_preview.vtu','mesh_audit.json','surface_frontier_audit.json','surface_frontier.npz'):
                    if (origin/filename).is_file(): shutil.copy2(origin/filename, case/filename)
                for filename in ('volume_frontier_audit.json','surface_frontier_extraction.json'):
                    if (origin/filename).is_file(): shutil.copy2(origin/filename,case/filename)
                shutil.copy2(origin/'geometry/rocket.stl', case/'geometry/rocket.stl')
                audit = json.loads((case/'laboratory.json').read_text())
                audit['geometry'] = original_audit['geometry']
                if 'mesh_diagnostics' in original_audit: audit['mesh_diagnostics']=original_audit['mesh_diagnostics']
                from app.services.su2_diagnostics import audit_exported_mesh
                exported=audit_exported_mesh(case/'mesh.su2',retained_path=case/'surface_frontier.npz',
                    z_mid=audit['geometry'].get('longitudinal_origin_step_m'))
                (case/'reused_mesh_audit.json').write_text(json.dumps(exported,indent=2),encoding='utf-8')
                if not exported['valid']: raise ValueError('Auditoría independiente de malla reutilizada rechazada')
                audit['cold_control'] = {'reused_mesh':str(origin), 'mesh_sha256':sha256((case/'mesh.su2').read_bytes()).hexdigest(),
                    'external_restart_used':False,'flow_order':req.flow_order,
                    'warmup_iterations':req.sst_warmup_iterations,'initial_state':'uniform flow'}
                (case/'laboratory.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
                assert not (case/'input_restart.dat').exists()
                command = su2_runtime.solver_command(runtime,case,2,6)
                su2_runtime.supervise(command,case,'cold SST warmup' if req.sst_warmup_iterations else 'cold SST',log,lambda s:print(s,flush=True),threading.Event(),deadline,6,runtime)
                if req.sst_warmup_iterations:
                    prepare_sst_restart(case,req)
                    # Replace NO instead of leaving a conflicting duplicate.
                    path=case/'config.cfg'; path.write_text(path.read_text().replace('RESTART_SOL= NO\n',''),encoding='utf-8')
                    su2_runtime.supervise(command,case,'cold SST continuation',log,lambda s:print(s,flush=True),threading.Event(),deadline,6,runtime)
                (case/'execution.json').write_text(json.dumps(dict(status='completed',solver_returncode=0,wall_time_s=time.monotonic()-started,runtime=asdict(runtime))))
                result = parse_result(case)
                report.update(converged=result.converged,residual_ratio=result.residual_ratio,
                    force_stability_ratio=result.force_stability_ratio,reason=result.convergence_reason)
            else:
                su2_runtime.supervise(su2_runtime.mesh_command(case),case,'reproducible STEP mesh',log,lambda s:print(s,flush=True),threading.Event(),deadline,6)
                report.update(mesh=json.loads((case/'mesh_audit.json').read_text()))
    except Exception as exc:
        report.update(error=str(exc),converged=False)
    report['source_unchanged'] = sha256(source.read_bytes()).hexdigest() == expected_hash
    report['wall_time_s'] = time.monotonic()-started
    (case/'repro_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    reports.append(report); print('REPRO_RESULT '+json.dumps(report),flush=True)
output=root/'out/cfd'/f'{args.prefix}-{args.action}-summary-20261011.json'
output.write_text(json.dumps(reports,indent=2),encoding='utf-8')
if args.action == 'meshes':
    fingerprints=[r.get('mesh',{}).get('reproducibility',{}).get('mesh_fingerprint') for r in reports]
    assert None not in fingerprints and len(set(fingerprints)) == 1, fingerprints
