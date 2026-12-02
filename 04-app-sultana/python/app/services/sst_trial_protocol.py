"""Falsifiable laboratory trials; no capability to promote CFD acceptance."""
from __future__ import annotations
import math
import re
import numpy as np


def trial_history_comparability(control_rows, trial_rows, *, window=500, stage='acceptance'):
    """Require the same two contiguous terminal windows, not just RMS values.

    This is a history gate only: it does not certify identical initial states,
    solver binaries, schemes, meshes, physical conditions or instrumentation.
    """
    if stage not in ('diagnostic','acceptance'):
        raise ValueError('Etapa de comparación inválida')
    if type(window) is not int or window < 1:
        raise ValueError('Ventana de comparación inválida')
    result = dict(comparable=False, window=window, stage=stage, scope='terminal histories only')
    intervals = []
    for rows in (control_rows,trial_rows):
        count=251 if stage=='diagnostic' else 2*window
        if (stage=='diagnostic' and len(rows)!=251) or len(rows)<count:
            return dict(result,reason='Two complete terminal windows required in each case')
        try:
            indices = np.asarray([float(row['Inner_Iter']) for row in rows[-count:]])
        except (KeyError,TypeError,ValueError):
            return dict(result,reason='Missing or invalid iteration identifiers')
        if (not np.isfinite(indices).all() or np.any(indices != np.floor(indices))
                or not np.all(np.diff(indices)==1)):
            return dict(result,reason='Sparse, reset or invalid terminal iteration sequence')
        intervals.append((int(indices[0]),int(indices[-1])))
        if stage=='diagnostic' and intervals[-1]!=(0,250):
            return dict(result,reason='Diagnostic requires exactly iterations0..250')
    if intervals[0] != intervals[1]:
        return dict(result,reason='Different terminal iteration intervals',intervals=intervals)
    return dict(result,comparable=True,first_iteration=intervals[0][0],
                last_iteration=intervals[0][1],reason='Matching contiguous terminal windows')


def retained_node_identity(control_points, trial_points):
    """Prove index identity for an unchanged original prefix, never weld by tolerance."""
    a,b=np.asarray(control_points),np.asarray(trial_points)
    return bool(a.ndim==b.ndim==2 and a.shape[1:]==b.shape[1:]==(3,) and len(a)>0
        and len(b)>=len(a) and np.isfinite(a).all() and np.isfinite(b).all()
        and np.array_equal(a,b[:len(a)]))


def median_dual_volumes(points,tetrahedra):
    """Linear tetra median dual: each vertex receives one quarter of each cell."""
    points=np.asarray(points,dtype=float);cells=np.asarray(tetrahedra)
    if (points.ndim!=2 or points.shape[1]!=3 or not len(points) or not np.isfinite(points).all()
        or cells.ndim!=2 or cells.shape[1]!=4 or not len(cells)
        or not np.issubdtype(cells.dtype,np.integer) or cells.min()<0 or cells.max()>=len(points)):
        raise ValueError('Finite tetrahedral coordinates and integer connectivity required')
    xyz=points[cells];shares=np.linalg.det(xyz[:,1:]-xyz[:,:1])/24
    if not np.isfinite(shares).all() or np.any(shares<=0):
        raise ValueError('Positive nondegenerate tetrahedra required')
    volume=np.zeros(len(points),dtype=float)
    for corner in range(4):np.add.at(volume,cells[:,corner],shares)
    if not np.isfinite(volume).all() or np.any(volume<=0):
        raise ValueError('Every solver node must have a positive finite dual volume')
    return volume


def residual_density_metrics(residual,dual_volume,region_ids):
    """Volume-weighted norm of the integrated native residual divided by volume."""
    residual=np.asarray(residual,dtype=float);volume=np.asarray(dual_volume,dtype=float)
    region=np.asarray(region_ids)
    if (residual.ndim!=1 or not len(residual) or volume.shape!=residual.shape
        or not np.isfinite(residual).all() or not np.isfinite(volume).all() or np.any(volume<=0)
        or region.ndim!=1 or not len(region) or not np.issubdtype(region.dtype,np.integer)
        or region.min()<0 or region.max()>=len(volume) or len(np.unique(region))!=len(region)):
        raise ValueError('Finite residuals, positive dual volumes and unique region nodes required')
    with np.errstate(over='raise',invalid='raise',divide='raise'):
        try:
            density=residual/volume
            def norm(values,weights):
                scale=float(np.abs(values).max());total=float(weights.sum())
                if not math.isfinite(total):raise ValueError('Volume sum overflow')
                return scale*math.sqrt(float(np.dot(weights/total,(values/scale)**2))) if scale else 0.
            result=dict(nodes=len(volume),volume_m3=float(volume.sum()),
                density_l2=norm(density,volume),density_max=float(np.abs(density).max()),
                region_density_l2=norm(density[region],volume[region]),
                region_volume_m3=float(volume[region].sum()),raw_rms=norm(residual,np.ones(len(residual))))
        except FloatingPointError as exc:raise ValueError('Residual density overflow') from exc
    if not all(math.isfinite(v) for v in result.values()):raise ValueError('Residual metrics overflow')
    return result


def compare_cad_remesh(control,trial,*,anchor_m):
    """New physical-anchor diagnostic; never weakens retained-node comparison."""
    result=dict(comparison_kind='cad-remesh-density-v1',accepted=False,status='inconclusive')
    try:
        anchor=np.asarray(anchor_m,dtype=float)
        if anchor.shape!=(3,) or not np.isfinite(anchor).all():raise ValueError('Invalid physical anchor')
        for case in (control,trial):
            point=np.asarray(case['anchor_m'],dtype=float)
            if point.shape!=(3,) or not np.isfinite(point).all() or not np.allclose(point,anchor,rtol=0,atol=1e-14):
                raise ValueError('Physical anchor correspondence not established')
            if (case['first_iteration']!=0 or case['last_iteration']!=250
                or case['cold_start'] is not True or case['threads']!=2 or case['evidence_complete'] is not True):
                raise ValueError('Complete equivalent cold diagnostic0..250 with two threads required')
            for key in ('solver_sha256','config_sha256','step_sha256','mesh_sha256'):
                if not isinstance(case[key],str) or not re.fullmatch('[0-9a-f]{64}',case[key]):
                    raise ValueError('Incomplete remesh provenance')
            if not math.isfinite(case['anchor_dual_volume']) or case['anchor_dual_volume']<=0:
                raise ValueError('Positive anchor dual volume required')
            if not math.isfinite(case['anchor_diffusive']):raise ValueError('Finite anchor diffusion required')
            for key in ('density_l2','density_max','region_density_l2','raw_rms'):
                if not math.isfinite(case['metrics'][key]) or case['metrics'][key]<0:
                    raise ValueError('Invalid residual density metrics')
        if any(control[k]!=trial[k] for k in ('solver_sha256','config_sha256','step_sha256')):
            raise ValueError('Physics, solver or STEP differ')
        original=abs(control['anchor_diffusive']/control['anchor_dual_volume'])
        observed=abs(trial['anchor_diffusive']/trial['anchor_dual_volume'])
        if original==0 or not all(map(math.isfinite,(original,observed))):
            raise ValueError('Finite nonzero baseline normalized diffusion required')
        a,b=control['metrics'],trial['metrics']
        checks=dict(diffusion_90percent=observed<=.1*original,density_l2_lower=b['density_l2']<a['density_l2'],
            density_max_not_higher=b['density_max']<=a['density_max'],regional_density_lower=b['region_density_l2']<a['region_density_l2'])
        return dict(result,status='requires-further-evidence' if all(checks.values()) else 'hypothesis-closed',
            checks=checks,normalized_diffusion=dict(control=original,trial=observed),
            raw_rms=dict(control=a['raw_rms'],trial=b['raw_rms']),
            limitation='Volume-normalized algebraic diagnostic; not discretization error or CFD acceptance.')
    except (KeyError,TypeError,ValueError,OverflowError) as exc:return dict(result,reason=str(exc))


def trial_residual_metrics(residual, region_ids):
    values=np.asarray(residual,dtype=float)
    region=np.asarray(region_ids)
    if (values.ndim!=1 or not len(values) or not np.isfinite(values).all() or
            region.ndim!=1 or not len(region) or not np.issubdtype(region.dtype,np.integer) or
            region.min()<0 or region.max()>=len(values) or len(np.unique(region))!=len(region)):
        raise ValueError('Invalid residual vector or registered region')
    squared=float(np.dot(values,values))
    regional=float(np.dot(values[region],values[region]))
    if not math.isfinite(squared) or not math.isfinite(regional):
        raise ValueError('Residual metric overflow')
    return dict(nodes=len(values),squared_sum=squared,maximum_abs=float(np.abs(values).max()),
                region_squared_sum=regional)


def classify_mesh_diagnostic(control,trial,*,control_rms,trial_rms,
                             control_diffusive,trial_diffusive,evidence_complete):
    values=(control_rms,trial_rms,control_diffusive,trial_diffusive,
            *control.values(),*trial.values())
    if not evidence_complete or not all(math.isfinite(v) for v in values) or control_diffusive==0:
        return dict(status='inconclusive',accepted=False,reason='Incomplete matched diagnostic evidence')
    checks=dict(diffusion_90percent=abs(trial_diffusive)<=.1*abs(control_diffusive),
        native_rms_lower=0<=trial_rms<control_rms,
        all_node_squared_sum_lower=trial['squared_sum']<control['squared_sum'],
        maximum_not_higher=trial['maximum_abs']<=control['maximum_abs'],
        registered_region_improved=trial['region_squared_sum']<control['region_squared_sum'])
    return dict(status='requires-further-evidence' if all(checks.values()) else 'hypothesis-closed',
        accepted=False,checks=checks,reason='251 iterations never establish numerical acceptance')


def preregister_trial(control,trial,spec):
    required=('hypothesis','evidence','expected_effect','refutation','metrics','resource_estimate','initial_state')
    if any(not spec.get(key) for key in required): raise ValueError('Ensayo sin hipótesis, refutación o evidencia completa')
    changes=[key for key in set(control)|set(trial) if control.get(key)!=trial.get(key)]
    if len(changes)!=1: raise ValueError('Cambiar exactamente una variable por ensayo')
    resources=spec['resource_estimate']
    for key,limit in (('seconds',1800),('solver_gb',6)):
        value=resources.get(key)
        if value is None or not math.isfinite(value) or not 0<value<=limit:
            raise ValueError('La estimación supera los recursos o no está documentada')
    return dict(schema_version=1,**spec,control=dict(control),trial=dict(trial),
        changed_variable=changes[0],state='registered-before-execution',physical_validation=False)


def classify_trial(*,completed,mesh_valid,baseline_rms,trial_rms,dominant_moved,regional_improved,
                   instrumentation_valid=True):
    if not (completed and mesh_valid and instrumentation_valid):
        return dict(status='inconclusive',reason='Execution, mesh or observational equivalence incomplete',accepted=False)
    if not all(math.isfinite(v) and v>=0 for v in (baseline_rms,trial_rms)):
        return dict(status='inconclusive',reason='Non-finite or missing residual metric',accepted=False)
    if trial_rms>baseline_rms or (dominant_moved and trial_rms>=baseline_rms and not regional_improved):
        return dict(status='hypothesis-closed',reason='Worse omega or displacement without global/regional improvement',accepted=False)
    return dict(status='requires-further-evidence',reason='Improvement is not convergence or physical validation',accepted=False)


def compare_exported_fields(reference,observed):
    a=np.asarray(reference); b=np.asarray(observed)
    if a.shape!=b.shape or a.dtype!=b.dtype or a.dtype not in (np.dtype('float32'),np.dtype('float64')):
        raise ValueError('Campos incompatibles; no cambiar precisión para aprobar equivalencia')
    if not np.isfinite(a).all() or not np.isfinite(b).all(): raise ValueError('Campos no finitos')
    unsigned=np.dtype('uint32' if a.dtype.itemsize==4 else 'uint64'); sign=1<<(a.dtype.itemsize*8-1)
    def ordinal(x):
        bits=np.ascontiguousarray(x).view(unsigned)
        return np.where(bits & sign,~bits,bits ^ sign)
    ia,ib=ordinal(a),ordinal(b)
    distances=np.where(a==b,0,np.maximum(ia,ib)-np.minimum(ia,ib))
    maximum=int(distances.max()) if distances.size else 0
    return dict(max_ulp=maximum,within_two_ulp=maximum<=2,exact=bool(np.array_equal(a,b)))
