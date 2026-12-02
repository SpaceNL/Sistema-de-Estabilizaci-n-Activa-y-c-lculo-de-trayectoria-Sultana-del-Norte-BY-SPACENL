"""Serial, diagnostic-only cold runs; report existing cases without editing them."""
from dataclasses import asdict,fields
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
from app.services.su2_sufficiency import (checkpoint_config,read_case_diagnostics,
    require_neutral_configuration,require_retained_frontier,remaining_case_budget,set_diagnostic_configuration)
from app.services import su2_runtime

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'data/models/cohete_cfd_cerrado.step'
SOURCE_HASH='47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'
DEFAULT_CASE='repro-sst2-relocated-cold-controls-1-20261011'


def unique_path(parent,name):
    result=parent/name; index=2
    while result.exists(): result=parent/f'{name}-{index}'; index+=1
    return result


def write_json(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')


def resolve_case(name):
    path=Path(name)
    return path.resolve() if path.is_dir() else (ROOT/'out/cfd'/name).resolve()


def audit_child(case):
    from app.services.su2_diagnostics import audit_exported_mesh
    audit=json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    retained=case/'surface_frontier.npz'
    if not retained.is_file(): raise ValueError('Falta frontera retenida; no se inicia SU2')
    source_hash=sha256((case/'geometry/source.step').read_bytes()).hexdigest()
    if source_hash!=audit['geometry']['source_sha256']: raise ValueError('STEP del caso no coincide con metadatos')
    result=audit_exported_mesh(case/'mesh.su2',retained_path=case/'surface_frontier.npz',
        z_mid=audit['geometry']['longitudinal_origin_step_m'])
    result.update(retained_frontier_sha256=sha256(retained.read_bytes()).hexdigest(),source_step_sha256=source_hash)
    write_json(case/'reused_mesh_audit.json',result)
    require_retained_frontier(result,retained)
    print('AUDIT_COMPLETE valid=true',flush=True)


def controls(args):
    origin=resolve_case(args.mesh_source)
    config_origin=resolve_case(args.config_source) if args.config_source else origin
    if sha256(SOURCE.read_bytes()).hexdigest()!=SOURCE_HASH: raise ValueError('STEP aprobado cambió')
    original=json.loads((origin/'laboratory.json').read_text(encoding='utf-8'))
    if original['geometry']['source_sha256']!=SOURCE_HASH or original['canard_deg']!=[0.,0.,0.,0.]:
        raise ValueError('Control requiere la geometría aprobada y cuatro canards a cero')
    runtime=su2_runtime.find_runtime(ROOT)
    if not runtime: raise RuntimeError('SU2 no disponible')
    manifest=[]
    for index in range(1,args.count+1):
        if sha256(SOURCE.read_bytes()).hexdigest()!=SOURCE_HASH: raise ValueError('STEP aprobado cambió')
        cost_path=origin/'execution.json'
        mesh_cost=json.loads(cost_path.read_text()).get('mesh_only_elapsed_s',0.) if cost_path.is_file() else 0.
        started=time.monotonic(); deadline=started+remaining_case_budget(mesh_cost)
        request_values={f.name:original[f.name] for f in fields(CfdCaseRequest) if f.name in original}
        request_values.update(case_name=f'{args.prefix}-{index}-20261012',rocket_stl_path=str(SOURCE),
            solver_iterations=args.iterations,sst_warmup_iterations=0,flow_order=2,
            wall_time_limit_s=1800,cores=2,memory_gb=6,
            live_preview=getattr(args,'live',False),live_write_interval=getattr(args,'write_interval',250))
        request=CfdCaseRequest(**request_values)
        case=prepare_case(ROOT,request)
        print(f'CASE_START {case}',flush=True)
        evidence=dict(case=str(case),diagnostic_only=True,physical_validation=False,
            source_sha256=SOURCE_HASH,external_restart_used=False,initial_state='uniform flow',
            origin=str(origin),requested_iterations=args.iterations,wall_time_limit_s=1800,
            mesh_elapsed_charged_s=mesh_cost,solver_started=False)
        monitor=None
        try:
            for name in ('mesh.su2','mesh_preview.vtu','mesh_audit.json','surface_frontier_audit.json',
                         'surface_frontier.npz','volume_frontier_audit.json','surface_frontier_extraction.json'):
                if (origin/name).is_file(): shutil.copy2(origin/name,case/name)
            shutil.copy2(origin/'geometry/rocket.stl',case/'geometry/rocket.stl')
            audit=json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
            audit['geometry']=original['geometry']
            for name in ('mesh_diagnostics','solver_diagnostics'):
                if name in original: audit[name]=original[name]
            audit['sufficiency_control']=evidence
            write_json(case/'laboratory.json',audit)
            config=checkpoint_config((config_origin/'config.cfg').read_text(encoding='utf-8'),iterations=args.iterations)
            evidence['configuration_origin']=str(config_origin)
            config=set_diagnostic_configuration(config,muscl_turb=args.muscl_turb,turbulence=args.turbulence)
            if getattr(args,'live',False):
                import re
                config=re.sub(r'^OUTPUT_WRT_FREQ\s*=.*$',f'OUTPUT_WRT_FREQ= {args.write_interval}',config,flags=re.M)
            if args.turbulence is not None:
                audit['turbulence_intensity_mps']=args.turbulence*float(np.linalg.norm(audit['inlet_velocity_body_mps']))
                evidence['single_changed_variable']={'turbulence_intensity_fraction':args.turbulence}
            if args.muscl_turb:
                evidence['single_changed_variable']={'MUSCL_TURB':'YES'}
            require_neutral_configuration(config,audit)
            write_json(case/'laboratory.json',audit)
            (case/'config.cfg').write_text(config,encoding='utf-8')
            evidence['config_sha256']=sha256((case/'config.cfg').read_bytes()).hexdigest()
            evidence['mesh_sha256']=sha256((case/'mesh.su2').read_bytes()).hexdigest()
            last_update=0.
            def progress(line):
                nonlocal last_update
                if line.startswith('CFD_STATUS phase=cold'): evidence['solver_started']=True
                if line.startswith('CFD_STATUS') and time.monotonic()-last_update>=30:
                    print(line,flush=True); last_update=time.monotonic()
            with (case/'run.log').open('w',encoding='utf-8') as log:
                su2_runtime.supervise([sys.executable,'-u',str(Path(__file__).resolve()),'audit',str(case)],
                    case,'input audit',log,progress,threading.Event(),deadline,6)
                if getattr(args,'live',False):
                    from app.services.su2_live import LiveSnapshotMonitor
                    def snapshot_ready(snapshot):
                        print('LIVE_SNAPSHOT '+json.dumps(dict(iteration=snapshot.iteration,
                            elapsed_s=snapshot.elapsed_s,fields=snapshot.available_fields)),flush=True)
                    monitor=LiveSnapshotMonitor(case,stage='main',started=started-mesh_cost,
                        deadline=deadline,callback=snapshot_ready)
                    monitor.start()
                su2_runtime.supervise(su2_runtime.solver_command(runtime,case,2,6),case,'cold SST sensitivity',
                    log,progress,threading.Event(),deadline,6,runtime)
                if monitor:
                    snapshot=monitor.poll(final=True)
                    if snapshot is not None: snapshot_ready(snapshot)
            evidence.update(status='completed',solver_returncode=0)
        except KeyboardInterrupt:
            evidence.update(status='cancelled',error='operator interruption')
            write_json(case/'execution.json',evidence)
            raise
        except Exception as exc:
            evidence.update(status=getattr(exc,'status','failed'),error=str(exc))
        finally:
            if monitor: monitor.stop()
        evidence['wall_time_s']=time.monotonic()-started+mesh_cost
        evidence['source_unchanged']=sha256(SOURCE.read_bytes()).hexdigest()==SOURCE_HASH
        write_json(case/'execution.json',evidence)
        try:
            report=read_case_diagnostics(case)
            report['legacy_converged']=False
            report['legacy_acceptance_note']='Diagnostic controls are not promoted or exported; product gates unchanged.'
            write_json(case/'numerical_diagnostics.json',report)
            evidence['iterations_written']=report['iterations_written']
            evidence['omega_rms_final']=report['residuals']['rms[w]']['absolute_final']
            evidence['final_physical_quantities']=report['final_physical_quantities']
        except Exception as exc:
            evidence['report_error']=str(exc)
        write_json(case/'sufficiency_control.json',evidence)
        manifest.append(evidence)
        summary=unique_path(ROOT/'out/cfd',f'{args.prefix}-summary-20261012.json') if index==1 else summary
        write_json(summary,manifest)
        print('CASE_DONE '+json.dumps(evidence,ensure_ascii=False),flush=True)


def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='backslashreplace')
    parser=argparse.ArgumentParser(); sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('controls'); p.add_argument('--mesh-source',default=DEFAULT_CASE)
    p.add_argument('--config-source',help='Hold the comparator numerical profile fixed while changing only mesh')
    p.add_argument('--prefix',default='sufficiency-cold'); p.add_argument('--count',type=int,default=2)
    p.add_argument('--iterations',type=int,default=6000)
    p.add_argument('--live',action='store_true',help='Diagnostic provisional snapshots; never promote results')
    p.add_argument('--write-interval',type=int,default=250)
    changed=p.add_mutually_exclusive_group(); changed.add_argument('--turbulence',type=float)
    changed.add_argument('--muscl-turb',action='store_true')
    p=sub.add_parser('audit'); p.add_argument('case',type=Path)
    p=sub.add_parser('report'); p.add_argument('cases',nargs='+'); p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.action=='audit': audit_child(args.case)
    elif args.action=='controls':
        if not 1<=args.count<=10 or not 1000<=args.iterations<=100000: parser.error('count/iterations inválidos')
        if not 1<=args.write_interval<=100000: parser.error('write interval inválido')
        if args.turbulence is not None and not 0<args.turbulence<=1: parser.error('turbulence fuera de (0,1]')
        controls(args)
    else:
        # Never overwrite a case or earlier report: evidence is append-only.
        target=unique_path(args.output.parent,args.output.name); target.parent.mkdir(parents=True,exist_ok=True)
        reports=[read_case_diagnostics(resolve_case(case)) for case in args.cases]
        write_json(target,dict(schema_version=1,physical_validation=False,cases=reports))
        print(f'REPORT {target}',flush=True)


if __name__=='__main__': main()
