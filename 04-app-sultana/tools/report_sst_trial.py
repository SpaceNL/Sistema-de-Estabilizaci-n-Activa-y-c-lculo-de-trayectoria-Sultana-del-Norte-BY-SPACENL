"""Compare registered trials; diagnostics never modify acceptance or source cases."""
import argparse
from hashlib import sha256
import json
import re
import math
from pathlib import Path
import numpy as np
import pyvista as pv
from app.services.sst_observation import read_case_observation,observation_run_identity
from app.services.sst_trial_protocol import (classify_trial, trial_history_comparability,
    retained_node_identity, trial_residual_metrics, classify_mesh_diagnostic)
from app.services.su2_sufficiency import match_solver_nodes, history_diagnostics
from app.services.su2_case import _history_data
from app.services.su2_diagnostics import _read_exported_mesh


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def _case_report(case, points, rows, region, primary, iteration):
    execution=json.loads((case/'execution.json').read_text())
    field=pv.read(case/f'flow_{iteration:06d}.vtu')
    mapping=match_solver_nodes(points,field.points)
    finite=bool(np.isfinite(field.points).all() and all(
        np.isfinite(np.asarray(values)).all() for values in field.point_data.values()
        if np.issubdtype(np.asarray(values).dtype,np.number)))
    residual=np.asarray(field['Residual_Omega'])[mapping]
    local=read_case_observation(case,execution,points,iteration,equivalent=True)
    equation=local['nodes'].get(str(primary),{}).get('omega',{})
    closed=local['local_causal_interpretation_enabled'] and primary in execution['trace_nodes']
    for variable in ('k','omega'):
        record=local['nodes'].get(str(primary),{}).get(variable,{})
        scale=max(1.,abs(record.get('balance_sum') or 0.))
        closed=closed and record.get('instrumentation_complete') is True and record.get('iteration')==iteration
        for key in ('balance_closure_abs','native_rhs_sign_closure_abs'):
            value=record.get(key)
            closed=closed and value is not None and np.isfinite(value) and value<=1e-10*scale
    mesh=json.loads((case/'mesh_audit.json').read_text())
    frontier=json.loads((case/'surface_frontier_audit.json').read_text())
    metrics=trial_residual_metrics(residual,region)
    log_rms=rows[-1]['rms[w]']
    if log_rms>math.log10(np.finfo(float).max):
        raise ValueError('Omega RMS log overflows a finite linear residual')
    return dict(case=str(case),execution=execution,omega_rms=10.**log_rms,
        mesh_gate=bool(mesh.get('valid') is True and mesh.get('min_sicn',0)>=1e-6
                      and frontier.get('valid') is True and frontier.get('intersection_scan_complete') is True),
        all_exported_fields_finite=finite,dominant_global_node=int(np.argmax(abs(residual))),
        residual_metrics=metrics,primary_equation=equation,local_balances_verified=bool(closed),
        observation_coverage={key:local[key] for key in ('node_mapping_verified','terminal_balances_verified')},
        windows=history_diagnostics(rows))


def main(argv=None):
    parser=argparse.ArgumentParser()
    for name in ('baseline','trial','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--equivalence',type=Path,action='append',required=True,
        help='Repeat for on/off equivalence evidence of each instrumented mesh/run')
    parser.add_argument('--registration',type=Path)
    parser.add_argument('--stage',choices=('diagnostic','acceptance'),default='acceptance')
    args=parser.parse_args(argv)
    args.output.mkdir(parents=True,exist_ok=False)
    report=dict(physical_validation=False,numerical_acceptance_modified=False,
        stage=args.stage,fixed_node_mapping_compatible=False,
        classification=dict(status='inconclusive',accepted=False,reason='Incomplete registered evidence'))
    try:
        cases=(args.baseline,args.trial)
        data=[_history_data(case) for case in cases]
        histories=[item[0] for item in data]
        report['history_log_zero_diagnostics']=[item[1] for item in data]
        comparable=trial_history_comparability(*histories,stage=args.stage)
        report['history_comparability']=comparable
        mesh_paths=[case/'mesh.su2' for case in cases]
        same_mesh=all(path.is_file() for path in mesh_paths) and _hash(mesh_paths[0])==_hash(mesh_paths[1])
        report['fixed_node_mapping_compatible']=bool(same_mesh)
        if not comparable['comparable']:
            raise ValueError('Non-comparable terminal histories')
        if args.registration is None:
            raise ValueError('Mesh-bound node/region registration required; no legacy node IDs are assumed')
        registration=json.loads(args.registration.read_text())
        if not isinstance(registration,dict):raise ValueError('Registration must be an object')
        if not isinstance(registration.get('solver_sha256'),str) or not re.fullmatch('[0-9a-f]{64}',registration['solver_sha256']):
            raise ValueError('A pinned SHA256 solver identity is required')
        for key,path in zip(('control_mesh_sha256','trial_mesh_sha256'),mesh_paths):
            if registration[key]!=_hash(path):
                raise ValueError('Registered mesh hash mismatch')
        try:
            points=[_read_exported_mesh(path)[0] for path in mesh_paths]
        except (StopIteration,IndexError) as exc:
            raise ValueError('Truncated SU2 mesh input') from exc
        identity=retained_node_identity(*points)
        report['fixed_node_mapping_compatible']=identity
        if not identity:
            raise ValueError('Original node identity/prefix changed; remap physical regions explicitly')
        primary=registration['primary_node_id']
        if type(primary) is not int or not 0<=primary<len(points[0]):
            raise ValueError('Primary node is not an original registered node')
        regions=[registration['region_original_node_ids'],registration['region_trial_node_ids']]
        for region,p in zip(regions,points):
            if (not isinstance(region,list) or not region or any(type(i) is not int or not 0<=i<len(p) for i in region)
                    or len(set(region))!=len(region)):
                raise ValueError('Invalid registered region node list')
        if (not set(regions[0]).issubset(set(regions[1])) or
                not set(range(len(points[0]),len(points[1]))).issubset(set(regions[1]))):
            raise ValueError('Registered region must retain originals and cover every added node')
        iteration=comparable['last_iteration']
        reports=[_case_report(case,p,rows,region,primary,iteration)
                 for case,p,rows,region in zip(cases,points,histories,regions)]
        for case,item in zip(cases,reports):
            execution=item['execution']
            if (execution.get('solver_sha256')!=registration['solver_sha256']
                    or execution.get('mesh_sha256')!=_hash(case/'mesh.su2')
                    or execution.get('config_sha256')!=_hash(case/'config.cfg')
                    or execution.get('cold_start') is not True or execution.get('threads')!=2):
                raise ValueError('Solver/mesh/configuration/cold-start/parallelism provenance mismatch')
        if _hash(cases[0]/'config.cfg')!=_hash(cases[1]/'config.cfg'):
            raise ValueError('Numerical configurations differ')
        proofs=[json.loads(path.read_text()) for path in args.equivalence]
        identities=[observation_run_identity(case,item['execution'],iteration) for case,item in zip(cases,reports)]
        equivalent=all(any(isinstance(proof,dict) and proof.get('schema_version')==2
            and proof.get('observation_equivalence_passed') is True
            and proof.get('local_causal_interpretation_enabled') is True
            and proof.get('on')==identity and isinstance(proof.get('off'),dict)
            and all(proof['off'].get(key)==identity[key] for key in
                ('solver_sha256','mesh_sha256','config_sha256','step_sha256'))
            for proof in proofs) for identity in identities)
        complete=bool(equivalent and all(item['mesh_gate'] and item['all_exported_fields_finite']
            and item['local_balances_verified'] and item['execution'].get('status')=='completed'
            for item in reports))
        control,trial=reports
        if args.stage=='diagnostic':
            classification=classify_mesh_diagnostic(control['residual_metrics'],trial['residual_metrics'],
                control_rms=control['omega_rms'],trial_rms=trial['omega_rms'],
                control_diffusive=control['primary_equation'].get('terms',{}).get('diffusive',float('nan')),
                trial_diffusive=trial['primary_equation'].get('terms',{}).get('diffusive',float('nan')),
                evidence_complete=complete)
        else:
            classification=classify_trial(completed=all(r['execution'].get('status')=='completed' for r in reports),
                mesh_valid=all(r['mesh_gate'] for r in reports),baseline_rms=control['omega_rms'],
                trial_rms=trial['omega_rms'],dominant_moved=control['dominant_global_node']!=trial['dominant_global_node'],
                regional_improved=trial['residual_metrics']['region_squared_sum']<control['residual_metrics']['region_squared_sum'],
                instrumentation_valid=complete)
        report.update(control=control,trial=trial,primary_node_id=primary,classification=classification,
            limitation='Registered comparison only; a diagnostic cannot establish convergence or physical fidelity.')
    except (ValueError,KeyError,OSError) as exc:
        report['classification']=dict(status='inconclusive',accepted=False,reason=str(exc))
    (args.output/'comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(dict(classification=report['classification'],
        fixed_node_mapping_compatible=report['fixed_node_mapping_compatible'])))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
