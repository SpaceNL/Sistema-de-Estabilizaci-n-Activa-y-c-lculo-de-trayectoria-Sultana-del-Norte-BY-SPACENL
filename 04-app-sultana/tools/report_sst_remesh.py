"""Registered physical-anchor comparison for different CAD-conforming meshes."""
import argparse,json,math
from hashlib import sha256
from pathlib import Path
import numpy as np
import pyvista as pv
from report_sst_trial import _case_report,_hash
from app.services.su2_case import _history_data
from app.services.su2_diagnostics import _read_exported_mesh
from app.services.sst_observation import observation_run_identity
from app.services.su2_sufficiency import match_solver_nodes,parse_config
from app.services.sst_trial_protocol import (median_dual_volumes,residual_density_metrics,
    compare_cad_remesh,trial_history_comparability)


def main(argv=None):
    parser=argparse.ArgumentParser()
    for name in ('baseline','trial','registration','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--equivalence',type=Path,action='append',required=True)
    args=parser.parse_args(argv);args.output.mkdir(parents=True,exist_ok=False)
    report=dict(comparison_kind='cad-remesh-density-v1',physical_validation=False,
        numerical_acceptance_modified=False,classification=dict(status='inconclusive',accepted=False))
    try:
        registration=json.loads(args.registration.read_text(encoding='utf-8'))
        anchor=np.asarray(registration['anchor_body_m'],dtype=float)
        bounds=np.asarray(registration['region_bounds_body_m'],dtype=float)
        samples=np.asarray(registration['region_sample_points_body_m'],dtype=float)
        if (anchor.shape!=(3,) or bounds.shape!=(6,) or not np.isfinite(anchor).all()
            or not np.isfinite(bounds).all() or np.any(bounds[3:]<=bounds[:3])):
            raise ValueError('Finite physical anchor and nonempty registered region required')
        if (samples.ndim!=2 or samples.shape[1]!=3 or len(samples)<4 or not np.isfinite(samples).all()
            or np.linalg.matrix_rank(samples-samples[0])<3 or len(np.unique(samples,axis=0))!=len(samples)
            or np.any(samples<bounds[:3]) or np.any(samples>bounds[3:])):
            raise ValueError('At least four unique noncoplanar fixed region samples inside the bounds required')
        cases=[args.baseline,args.trial];histories=[_history_data(c)[0] for c in cases]
        comparable=trial_history_comparability(*histories,stage='diagnostic')
        if not comparable['comparable']:raise ValueError(comparable['reason'])
        proofs=[json.loads(p.read_text(encoding='utf-8')) for p in args.equivalence]
        reports=[]
        for index,(case,rows) in enumerate(zip(cases,histories)):
            config=parse_config((case/'config.cfg').read_text(encoding='utf-8'))
            if config.get('RESTART_SOL','NO')!='NO':
                raise ValueError('A uniform start requires RESTART_SOL=NO in the actual configuration')
            points,cells,triangles,labels,_=_read_exported_mesh(case/'mesh.su2')
            if _hash(case/'mesh.su2')!=registration[('control' if index==0 else 'trial')+'_mesh_sha256']:
                raise ValueError('Mesh does not match physical-region registration')
            selected=np.flatnonzero(np.all(np.abs(points-anchor)<=1e-14,axis=1))
            if len(selected)!=1:raise ValueError('Physical anchor must match exactly one mesh node')
            primary=int(selected[0])
            if primary in np.unique(triangles[labels!='farfield']):raise ValueError('Anchor is a wall node, not interior air')
            region=np.flatnonzero(np.all(points>=bounds[:3],axis=1)&np.all(points<=bounds[3:],axis=1))
            if primary not in region:raise ValueError('Registered region excludes the anchor')
            item=_case_report(case,points,rows,region.tolist(),primary,250)
            execution=item['execution']
            for key in ('solver_sha256','config_sha256','step_sha256'):
                if execution.get(key)!=registration[key]:raise ValueError('Run provenance differs from registration')
            if (_hash(case/'config.cfg')!=execution['config_sha256'] or
                _hash(case/'geometry/source.step')!=execution['step_sha256'] or
                execution['mesh_sha256']!=_hash(case/'mesh.su2')):
                raise ValueError('Current input files differ from recorded execution')
            identity=observation_run_identity(case,execution,250)
            equivalent=any(isinstance(p,dict) and p.get('schema_version')==2 and p.get('observation_equivalence_passed') is True
                and p.get('local_causal_interpretation_enabled') is True and p.get('on')==identity
                and isinstance(p.get('off'),dict) and all(p['off'].get(k)==identity[k] for k in
                    ('solver_sha256','mesh_sha256','config_sha256','step_sha256')) for p in proofs)
            volume=median_dual_volumes(points,cells)
            context=item['primary_equation'].get('source_context')
            if (context is None or len(context)!=4 or not np.isfinite(context[3]) or
                not math.isclose(context[3],volume[primary],rel_tol=1e-10,abs_tol=0)):
                raise ValueError('Reconstructed dual volume differs from native observation')
            field=pv.read(case/'flow_000250.vtu');mapping=match_solver_nodes(points,field.points)
            metrics=residual_density_metrics(np.asarray(field['Residual_Omega'])[mapping],volume,region)
            if set(field.cells_dict)!={pv.CellType.TETRA}:
                raise ValueError('Region interpolation requires the actual linear tetrahedral volume')
            inverse=np.empty(len(mapping),dtype=int);inverse[mapping]=np.arange(len(mapping))
            actual=np.sort(inverse[field.cells_dict[pv.CellType.TETRA]],axis=1)
            expected=np.sort(cells,axis=1)
            if len(actual)!=len(expected) or {tuple(row) for row in actual}!={tuple(row) for row in expected}:
                raise ValueError('VTK connectivity differs from the input mesh')
            density=np.empty(len(points));density[mapping]=np.asarray(field['Residual_Omega'])[mapping]/volume
            field.point_data.clear();field.cell_data.clear();field['registered_density']=density
            sampled=pv.PolyData(samples).sample(field,tolerance=0.)
            if not np.all(sampled['vtkValidPointMask']==1):
                raise ValueError('Fixed physical region samples are not covered by both meshes')
            values=np.asarray(sampled['registered_density'])
            if not np.isfinite(values).all():raise ValueError('Nonfinite interpolated residual density')
            metrics['nodal_region_density_l2']=metrics['region_density_l2']
            scale=float(np.abs(values).max())
            metrics['region_density_l2']=scale*math.sqrt(float(np.mean((values/scale)**2))) if scale else 0.
            reports.append(dict(metrics=metrics,anchor_node_id=primary,anchor_m=points[primary].tolist(),
                anchor_diffusive=item['primary_equation']['terms']['diffusive'],anchor_dual_volume=float(volume[primary]),
                first_iteration=0,last_iteration=250,cold_start=execution.get('cold_start'),threads=execution.get('threads'),
                evidence_complete=bool(equivalent and item['mesh_gate'] and item['local_balances_verified']
                    and item['all_exported_fields_finite'] and execution.get('status')=='completed'),
                **{k:execution[k] for k in ('solver_sha256','config_sha256','step_sha256','mesh_sha256')},
                native_omega_rms=item['omega_rms'],region_nodes=len(region),region_samples=len(samples),
                region_metric='RMS density interpolated at the same fixed physical sample positions'))
        report.update(control=reports[0],trial=reports[1],anchor_body_m=anchor.tolist(),
            region_bounds_body_m=bounds.tolist(),registration_sha256=_hash(args.registration),
            region_samples_sha256=sha256(samples.astype('<f8').tobytes()).hexdigest(),
            classification=compare_cad_remesh(*reports,anchor_m=anchor))
    except (KeyError,TypeError,ValueError,OSError,OverflowError,IndexError) as exc:
        report['classification']=dict(status='inconclusive',accepted=False,reason=str(exc))
    with (args.output/'comparison.json').open('x',encoding='utf-8') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
    print(json.dumps(report['classification']))
    return 0


if __name__=='__main__':raise SystemExit(main())
