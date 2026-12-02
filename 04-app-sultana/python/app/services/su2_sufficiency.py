"""Read-only evidence of numerical sensitivity, never a replacement acceptance gate."""
from __future__ import annotations

import csv
from contextlib import contextmanager
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import numpy as np

QUANTITIES = ('CFx','CFy','CFz','CMx','CMy','CMz','CD','CL','CSF')
RESIDUALS = ('rms[P]','rms[U]','rms[V]','rms[W]','rms[k]','rms[w]')


def _stats(values):
    a=np.asarray(values,dtype=float)
    half=len(a)//2
    x=np.arange(len(a),dtype=float); x-=x.mean()
    trend=abs(float(np.dot(x,a-a.mean())/np.dot(x,x))*len(a)) if len(a)>1 else 0.
    return dict(count=len(a),mean=float(a.mean()),minimum=float(a.min()),maximum=float(a.max()),
        std=float(a.std()),peak_to_peak=float(np.ptp(a)),
        p05=float(np.percentile(a,5)),p95=float(np.percentile(a,95)),
        linear_trend_over_window_abs=trend,
        half_window_drift_abs=float(abs(a[half:].mean()-a[:half].mean())) if half else None)


def history_diagnostics(rows, *, window=500, scheme_ids=None):
    if not rows or window<1: raise ValueError('Historial o ventana inválidos')
    if any(not math.isfinite(float(v)) for row in rows for v in row.values()):
        raise ValueError('Historial no finito')
    report=dict(iterations_written=len(rows),window=window,physical_validation=False,
        legacy_acceptance_modified=False,quantities={},residuals={})
    iteration_key=next((key for key in ('Inner_Iter','Iteration','Iter') if key in rows[0]),None)
    tail=rows[-2*window:]
    if scheme_ids is not None and len(scheme_ids)!=len(rows):
        raise ValueError('Un identificador de esquema por fila es requerido')
    scheme_consistent=scheme_ids is None or len(set(scheme_ids[-2*window:]))==1
    contiguous=(len(tail)==2*window and (iteration_key is None or
        (all(iteration_key in row for row in tail) and
         all(right[iteration_key]-left[iteration_key]==1 for left,right in zip(tail,tail[1:]))))
         and scheme_consistent)
    report['window_sampling']=dict(contiguous=contiguous,iteration_column=iteration_key,
        single_scheme=scheme_consistent if scheme_ids is not None else None,
        limitation='Without an iteration column, one row per iteration is assumed. Caller must isolate a single numerical scheme.')
    for key in QUANTITIES:
        if any(key not in row for row in rows): report['quantities'][key]=None; continue
        values=[row[key] for row in rows]
        last=_stats(values[-window:]) if len(values)>=window else None
        previous=_stats(values[-2*window:-window]) if len(values)>=2*window else None
        mean_change=abs(last['mean']-previous['mean']) if previous else None
        drift=max(mean_change,last['linear_trend_over_window_abs']) if contiguous else None
        report['quantities'][key]=dict(last_window=last,previous_window=previous,
            window_mean_change_abs=mean_change,drift_abs=drift,
            iteration_indicator_abs=max(drift,2*last['std']) if drift is not None else None,
            indicator_is_confidence_interval=False)
    for key in RESIDUALS:
        if any(key not in row for row in rows): report['residuals'][key]=None; continue
        first=float(rows[0][key]); final=float(rows[-1][key])
        report['residuals'][key]=dict(log10_initial=first,log10_final=final,
            absolute_initial=10.**max(-300.,min(300.,first)),
            absolute_final=10.**max(-300.,min(300.,final)),decades_reduction=first-final,
            last_window_log10=_stats([r[key] for r in rows[-window:]]))
    report['residual_interpretation']='Raw SU2 equation-balance RMS; not a relative physical error. Scaling and mesh-dependent.'
    return report


def comparison_budget(*,drag_reference_n,length_m,target_fraction=.05):
    """Pre-registered allocation, deliberately not an uncertainty estimate."""
    if not all(math.isfinite(v) and v>0 for v in (drag_reference_n,length_m,target_fraction)):
        raise ValueError('Presupuesto inválido')
    budget=target_fraction*drag_reference_n/4
    return dict(target_fraction=target_fraction,drag_reference_n=drag_reference_n,
        per_design_n=budget,per_source_n=budget/5,regression_force_n=budget/100,
        regression_moment_nm=budget*length_m/100,measured_uncertainty_n=None,
        rationale='Two design bands occupy at most half the target difference; five allocated sources. Not a universal tolerance or experimental validation.')


def mass_balance_diagnostics(fluxes,*,density,speed,area,force_budget):
    """Use signed discrete boundary fluxes, never reconstructed display vectors."""
    if not all(math.isfinite(v) and v>0 for v in (density,speed,area,force_budget)):
        raise ValueError('Escala de balance inválida')
    result=dict(net_mass_flux_kg_s=None,throughflow_normalized=None,
        body_scale_normalized=None,momentum_scale_n=None,budget_check=None,
        is_force_error_bound=False,source='discrete solver boundary fluxes')
    if fluxes is None: return result
    values=np.asarray(fluxes,dtype=float)
    if values.ndim!=1 or not np.isfinite(values).all(): raise ValueError('Flujos inválidos')
    if not len(values) or not np.any(values): return result
    net=float(math.fsum(values)); magnitude=abs(net)
    result.update(net_mass_flux_kg_s=net,
        throughflow_normalized=magnitude/(.5*float(np.abs(values).sum())),
        body_scale_normalized=magnitude/(density*speed*area),
        momentum_scale_n=speed*magnitude,budget_check=speed*magnitude<=force_budget/10)
    return result


def quantity_difference(reference,value,*,reference_scale):
    if not all(math.isfinite(float(v)) for v in (reference,value,reference_scale)) or reference_scale<=0:
        raise ValueError('Referencia inválida')
    difference=abs(value-reference)
    return dict(absolute_difference=difference,reference_scale=reference_scale,
        relative_difference=difference/abs(reference) if abs(reference)>1e-3*reference_scale else None,
        near_zero_display_cutoff=1e-3*reference_scale)


def physical_quantities(row,*,density,velocity,area,length):
    velocity=np.asarray(velocity,dtype=float)
    if velocity.shape!=(3,) or not np.isfinite(velocity).all(): raise ValueError('Velocidad inválida')
    if not all(math.isfinite(v) and v>0 for v in (density,area,length)): raise ValueError('Referencia física inválida')
    speed=float(np.linalg.norm(velocity)); scale=.5*density*speed**2*area
    if not all(k in row for k in ('CFx','CFy','CFz','CMx','CMy','CMz')):
        return dict(force_n=None,moment_nm=None,drag_n=None,drag_coefficient=None,force_scale_n=scale)
    if not all(math.isfinite(row[k]) for k in ('CFx','CFy','CFz','CMx','CMy','CMz')):
        raise ValueError('Coeficiente físico no finito')
    force=tuple(float(row[k]*scale) for k in ('CFx','CFy','CFz'))
    moment=tuple(float(row[k]*scale*length) for k in ('CMx','CMy','CMz'))
    drag=float(np.dot(force,velocity)/speed) if speed else None
    return dict(force_n=force,moment_nm=moment,drag_n=drag,
        drag_coefficient=drag/scale if scale else None,force_scale_n=scale,moment_scale_nm=scale*length)


def grid_convergence(h,values):
    """Conditional three-grid Richardson estimate; does not establish grid homology."""
    report=dict(applicable=False,observed_order=None,extrapolated_value=None,
        fine_uncertainty_abs=None,asymptotic_ratio=None,
        limitation='Requires homologous grids and negligible iterative error; three values do not prove asymptotic convergence.')
    h=np.asarray(h,dtype=float); q=np.asarray(values,dtype=float)
    if h.shape!=(3,) or q.shape!=(3,) or not np.isfinite(h).all() or not np.isfinite(q).all() or np.any(h<=0):
        report['reason']='three finite grids/quantities required'; return report
    order=np.argsort(h); h=h[order]; q=q[order]
    r21=h[1]/h[0]; r32=h[2]/h[1]
    report['refinement_ratios']=[float(r21),float(r32)]
    d21=q[1]-q[0]; d32=q[2]-q[1]
    if min(r21,r32)<1.1 or d21*d32<=0:
        report['reason']='insufficient refinement, constant or non-monotone sequence'; return report
    def equation(p):
        return r21**p*math.expm1(p*math.log(r32))/math.expm1(p*math.log(r21))-d32/d21
    lo,hi=1e-4,10.
    if equation(lo)*equation(hi)>=0:
        report['reason']='no plausible positive observed order'; return report
    for _ in range(100):
        middle=(lo+hi)/2
        if equation(lo)*equation(middle)<=0: hi=middle
        else: lo=middle
    p=(lo+hi)/2
    error=abs(d21)/(r21**p-1.)
    coarse_error=1.25*abs(d32)/(r32**p-1.)
    report.update(applicable=True,reason='conditional estimate, not physical validation',
        observed_order=p,extrapolated_value=float(q[0]-d21/(r21**p-1.)),
        fine_uncertainty_abs=float(1.25*error),
        asymptotic_ratio=float(coarse_error/(r21**p*1.25*error)))
    return report


def compare_designs(a,uncertainty_a,b,uncertainty_b):
    if uncertainty_a is None or uncertainty_b is None:
        return dict(distinguishable=None,reason='uncertainty unavailable',physical_validation=False)
    if not all(math.isfinite(v) for v in (a,b,uncertainty_a,uncertainty_b)) or min(uncertainty_a,uncertainty_b)<0:
        raise ValueError('Incertidumbre inválida')
    return dict(distinguishable=abs(a-b)>uncertainty_a+uncertainty_b,
        absolute_difference=abs(a-b),combined_observed_band=uncertainty_a+uncertainty_b,
        physical_validation=False,limitation='Numerical bands only; unmeasured model error is not bounded.')


def iteration_assessment(*,iteration_variation,grid_uncertainty):
    status='inconclusive'
    if grid_uncertainty is not None and grid_uncertainty>0 and iteration_variation is not None:
        if not all(math.isfinite(v) and v>=0 for v in (grid_uncertainty,iteration_variation)):
            raise ValueError('Variación inválida')
        status='iteration-small-relative-to-grid' if iteration_variation<=.1*grid_uncertainty else 'iteration-not-negligible'
    return dict(status=status,physical_validation=False,
        criterion='Diagnostic error-budget allocation: iterative variation <=10% of measured grid uncertainty; not a universal physical threshold.')


def parse_config(text):
    result={}
    for line in text.splitlines():
        line=line.split('%',1)[0]
        if '=' in line:
            key,value=line.split('=',1); key=key.strip(); value=value.strip()
            if key in result and result[key]!=value: raise ValueError(f'Configuración contradictoria: {key}')
            result[key]=value
    return result


def require_neutral_configuration(text,audit):
    """Reject metadata/config mismatches before converting coefficients to N/Nm."""
    config=parse_config(text)
    flags=dict(SOLVER='INC_RANS',KIND_TURB_MODEL='SST',SYSTEM_MEASUREMENTS='SI',
        TIME_DOMAIN='NO',INC_NONDIM='DIMENSIONAL',VISCOSITY_MODEL='CONSTANT_VISCOSITY',
        MESH_FILENAME='mesh.su2',MESH_FORMAT='SU2')
    if any(config.get(k)!=v for k,v in flags.items()): raise ValueError('configuración física incompatible')
    if config.get('INC_ENERGY_EQUATION','NO')!='NO' or config.get('INC_DENSITY_MODEL','CONSTANT')!='CONSTANT':
        raise ValueError('configuración incomprensible incompatible')
    def tokens(key): return [v.strip() for v in config.get(key,'').strip('()').split(',') if v.strip()]
    def close(key,expected):
        try: actual=float(config[key])
        except (KeyError,ValueError): raise ValueError(f'configuración incompleta: {key}') from None
        if not math.isfinite(actual) or not math.isclose(actual,float(expected),rel_tol=5e-11,abs_tol=1e-12):
            raise ValueError(f'configuración no coincide con laboratory.json: {key}')
    try: velocity=np.asarray([float(v) for v in tokens('INC_VELOCITY_INIT')])
    except ValueError: raise ValueError('configuración: velocidad inválida') from None
    expected=np.asarray(audit['inlet_velocity_body_mps'])
    if velocity.shape!=(3,) or not np.allclose(velocity,expected,rtol=5e-11,atol=1e-12):
        raise ValueError('configuración: velocidad no coincide con laboratory.json')
    close('INC_DENSITY_INIT',audit['air_density_kg_m3']); close('REF_AREA',audit['ref_area_m2'])
    close('REF_LENGTH',audit['ref_length_m'])
    for axis,value in zip('XYZ',audit['center_of_gravity_body_m']): close('REF_ORIGIN_MOMENT_'+axis,value)
    t=audit['temperature_k']
    close('MU_CONSTANT',1.716e-5*(t/273.15)**1.5*(273.15+110.4)/(t+110.4))
    intensity=max(.001,min(1.,audit.get('turbulence_intensity_mps',0.)/max(float(np.linalg.norm(expected)),.001)))
    close('FREESTREAM_TURBULENCEINTENSITY',intensity)
    from app.services.su2_step import WALLS
    heat=tokens('MARKER_HEATFLUX'); monitored=tokens('MARKER_MONITORING')
    if (len(heat)!=2*len(WALLS) or set(heat[::2])!=set(WALLS) or tokens('MARKER_FAR')!=['farfield']
        or len(monitored)!=len(WALLS) or set(monitored)!=set(WALLS)):
        raise ValueError('configuración: marcadores no corresponden a cuerpo y cuatro canards')


def require_retained_frontier(proof,path):
    if (proof.get('valid') is not True or proof.get('retained_frontier_match') is not True
        or not path.is_file() or proof.get('retained_frontier_sha256')!=sha256(path.read_bytes()).hexdigest()):
        raise ValueError('Falta prueba de frontera retenida vinculada al archivo auditado')


def remaining_case_budget(mesh_elapsed_s,limit_s=1800):
    if not math.isfinite(mesh_elapsed_s) or mesh_elapsed_s<0: raise ValueError('Coste de mallado inválido')
    return max(0.,limit_s-mesh_elapsed_s)


def set_diagnostic_configuration(text,*,muscl_turb=False,turbulence=None):
    entries=parse_config(text)
    if muscl_turb: entries['MUSCL_TURB']='YES'
    if turbulence is not None: entries['FREESTREAM_TURBULENCEINTENSITY']=str(turbulence)
    return ''.join(f'{key}= {value}\n' for key,value in entries.items())


def checkpoint_config(text,*,iterations=6000):
    entries=parse_config(text)
    if entries.get('RESTART_SOL','NO').upper()!='NO': raise ValueError('Control frío no permite reinicio externo')
    if iterations<1000: raise ValueError('Control de checkpoints requiere >=1000 iteraciones')
    entries.update(ITER=str(iterations),RESTART_SOL='NO',OUTPUT_FILES='(RESTART, PARAVIEW, SURFACE_PARAVIEW)',
        OUTPUT_WRT_FREQ='1000',WRT_RESTART_OVERWRITE='NO',WRT_VOLUME_OVERWRITE='NO',WRT_SURFACE_OVERWRITE='NO',
        RESTART_FILENAME='restart',HISTORY_WRT_FREQ_INNER='1',CONV_STARTITER=str(iterations+1))
    return '% Diagnostic only: identical equations, uniform cold start, retained native checkpoints.\n'+''.join(f'{k}= {v}\n' for k,v in entries.items())


def match_solver_nodes(reference_points,solver_points):
    """Account only for solver coordinate serialization, not tolerance welding."""
    import pyvista as pv
    import vtk
    expected=np.asarray(reference_points,dtype=float); actual=np.asarray(solver_points,dtype=float)
    if (expected.ndim!=2 or actual.ndim!=2 or expected.shape[1]!=3 or actual.shape[1]!=3
        or not np.isfinite(expected).all() or not np.isfinite(actual).all() or len(expected)>len(actual)):
        raise ValueError('Sin correspondencia inequívoca de nodos')
    locator=vtk.vtkStaticPointLocator(); locator.SetDataSet(pv.PolyData(actual)); locator.BuildLocator()
    tolerance=2*np.maximum(np.abs(np.spacing(expected.astype(np.float32))).astype(float),np.finfo(float).eps*(1+abs(expected)))
    result=[]
    for point,bounds in zip(expected,tolerance):
        candidates=vtk.vtkIdList(); locator.FindPointsWithinRadius(float(np.linalg.norm(bounds)),point,candidates)
        valid=[candidates.GetId(i) for i in range(candidates.GetNumberOfIds())
               if np.all(abs(actual[candidates.GetId(i)]-point)<=bounds)]
        if len(valid)!=1: raise ValueError('Sin correspondencia inequívoca de nodos a precisión de exportación')
        result.append(valid[0])
    if len(set(result))!=len(result): raise ValueError('Sin correspondencia uno a uno de nodos')
    return np.asarray(result,dtype=int)


def wall_statistics(points,triangles,labels,yplus):
    points=np.asarray(points); triangles=np.asarray(triangles); labels=np.asarray(labels)
    result={}
    mask=labels!='farfield'; triangles=triangles[mask]; labels=labels[mask]
    areas=.5*np.linalg.norm(np.cross(points[triangles[:,1]]-points[triangles[:,0]],
                                      points[triangles[:,2]]-points[triangles[:,0]]),axis=1)
    values=np.asarray(yplus)[triangles].mean(axis=1)
    if not np.isfinite(values).all() or np.any(values<0) or np.any(areas<=0): raise ValueError('Estadística de pared inválida')
    for name in [*sorted(set(labels)),'all_walls']:
        selected=np.ones(len(labels),dtype=bool) if name=='all_walls' else labels==name
        a=areas[selected]; v=values[selected]; order=np.argsort(v); cdf=np.cumsum(a[order])/a.sum()
        result[str(name)]=dict(area_m2=float(a.sum()),triangles=int(selected.sum()),
            yplus_area_mean=float(np.average(v,weights=a)),
            yplus_area_quantiles={str(p):float(v[order][min(np.searchsorted(cdf,p),len(v)-1)]) for p in (.5,.9,.99)},
            area_fraction_yplus_le_1=float(a[v<=1].sum()/a.sum()),
            area_fraction_yplus_le_5=float(a[v<=5].sum()/a.sum()),
            definition='Area-weighted triangle averages of SU2 wall Y_Plus, not first-cell heights or CAD symmetry proof.')
    return result


def compress_wall_normal(points,triangles,labels,*,factor,band_m):
    """A diagnostic interior-only coordinate probe, not an accepted layer mesh.

    Every boundary node, including farfield, stays exactly fixed. The caller must
    recompute signed tetra quality and audit the output; this map can invert cells.
    """
    import pyvista as pv
    if not 0<factor<=1 or not math.isfinite(band_m) or band_m<=0: raise ValueError('Compresión inválida')
    points=np.asarray(points,dtype=float); triangles=np.asarray(triangles); labels=np.asarray(labels)
    moved=points.copy(); interior=np.setdiff1d(np.arange(len(points)),np.unique(triangles))
    walls=triangles[labels!='farfield']
    surface=pv.PolyData(points,np.column_stack((np.full(len(walls),3),walls)).ravel())
    closest=surface.find_closest_cell(points[interior],return_closest_point=True)[1]
    vector=points[interior]-closest; distance=np.linalg.norm(vector,axis=1)
    t=np.clip((distance-band_m/2)/(band_m/2),0.,1.)
    scale=factor+(1-factor)*t*t*(3-2*t)
    ids=interior[distance<band_m]
    moved[ids]=closest[distance<band_m]+vector[distance<band_m]*scale[distance<band_m,None]
    return moved


@contextmanager
def diagnostic_mesher_context(scale):
    """Scope Gmsh spacing controls to one laboratory mesh; never change defaults.

    Requests and local VIn sizes must already be scaled. Cylinder cap/circle
    sampling otherwise stay fixed and defeat a nominal global refinement study.
    """
    import gmsh
    if not math.isfinite(scale) or not 0<scale<=2: raise ValueError('Escala de malla inválida')
    original_number=gmsh.option.setNumber
    original_callback=gmsh.model.mesh.setSizeCallback
    original_field=gmsh.model.mesh.field.setNumber
    def number(name,value):
        if name=='Mesh.MinimumCirclePoints': value=math.ceil(value/scale)
        return original_number(name,value)
    def field(tag,name,value):
        if name=='Sampling': value=math.ceil(value/scale)
        return original_field(tag,name,value)
    def callback(function):
        cylinder={}
        for _,tag in gmsh.model.getEntities(2):
            if gmsh.model.getType(2,tag)=='Cylinder':
                lo,hi=gmsh.model.getParametrizationBounds(2,tag)
                derivative=gmsh.model.getDerivative(2,tag,((lo+hi)/2).tolist())
                cylinder[tag]=float(np.linalg.norm(derivative[:3]))*math.pi/12*scale
        return original_callback(lambda dim,tag,x,y,z,lc:
            min(function(dim,tag,x,y,z,lc),cylinder.get(tag,math.inf)) if dim==2
            else function(dim,tag,x,y,z,lc))
    try:
        gmsh.option.setNumber=number
        gmsh.model.mesh.setSizeCallback=callback
        gmsh.model.mesh.field.setNumber=field
        yield
    finally:
        gmsh.option.setNumber=original_number
        gmsh.model.mesh.setSizeCallback=original_callback
        gmsh.model.mesh.field.setNumber=original_field


def checkpoint_field_difference(reference:Path,current:Path):
    """Observed field changes on the same grid, not errors against reality."""
    import pyvista as pv
    a=pv.read(reference); b=pv.read(current)
    if not np.all(a.celltypes==pv.CellType.TETRA): raise ValueError('Comparación requiere tetraedros')
    if a.n_points!=b.n_points or a.n_cells!=b.n_cells or not np.all(b.celltypes==pv.CellType.TETRA):
        raise ValueError('Comparación requiere la misma malla')
    for grid in (a,b):
        if any(not np.isfinite(values).all() for data in (grid.point_data,grid.cell_data)
               for values in data.values() if np.issubdtype(np.asarray(values).dtype,np.number)):
            raise ValueError('Campo no finito en comparación')
    match=match_solver_nodes(a.points,b.points)
    # Ensure the same tetrahedral topology, not merely coincident point clouds.
    inverse=np.empty(len(match),dtype=int); inverse[match]=np.arange(len(match))
    cells_a=np.sort(a.cells.reshape(-1,5)[:,1:],axis=1)
    cells_b=np.sort(inverse[b.cells.reshape(-1,5)[:,1:]],axis=1)
    if not np.array_equal(cells_a[np.lexsort(cells_a.T[::-1])],cells_b[np.lexsort(cells_b.T[::-1])]):
        raise ValueError('Comparación requiere la misma conectividad')
    volumes=a.compute_cell_sizes(length=False,area=False,volume=True)['Volume']
    if not np.isfinite(volumes).all() or np.any(volumes<=0): raise ValueError('Tetraedro con volumen no positivo')
    nodes=a.cells.reshape(-1,5)[:,1:]
    weights=np.bincount(nodes.ravel(),weights=np.repeat(volumes/4,4),minlength=a.n_points)
    if not np.isfinite(weights).all() or weights.sum()<=0: raise ValueError('Pesos de volumen inválidos')
    result=dict(physical_validation=False,same_grid=True,
        limitation='Observed changes, not physical errors; global volume norms can hide local wall/wake changes.')
    for key in ('Pressure','Velocity','Turb_Kin_Energy','Omega'):
        if key not in a.point_data or key not in b.point_data: result[key]=None; continue
        x=np.asarray(a[key],dtype=float); y=np.asarray(b[key],dtype=float)[match]
        if x.shape!=y.shape: raise ValueError('Forma de campo incompatible')
        delta=y-x
        norm=np.linalg.norm(delta,axis=1) if delta.ndim==2 else abs(delta)
        magnitude=np.linalg.norm(x,axis=1) if x.ndim==2 else abs(x)
        change=float(np.sqrt(np.average(norm**2,weights=weights)))
        baseline=float(np.sqrt(np.average(magnitude**2,weights=weights)))
        result[key]=dict(volume_weighted_l2_change=change,maximum_change=float(norm.max()),
            reference_l2=baseline,relative_l2_change=change/baseline if baseline else None,
            maximum_change_point_body_m=a.points[int(np.argmax(norm))].tolist(),
            reference_value_at_max=np.asarray(x[int(np.argmax(norm))]).tolist(),
            current_value_at_max=np.asarray(y[int(np.argmax(norm))]).tolist())
    return result


def read_case_diagnostics(case:Path,*,window=500,include_fields=True):
    """No parse_result call: it writes fields/frames. Never mutate the source case."""
    case=Path(case)
    def load(name):
        p=case/name
        return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}
    audit=load('laboratory.json'); mesh=load('mesh_audit.json'); frontier=load('surface_frontier_audit.json')
    execution=load('execution.json'); prior=load('repro_report.json') or load('probe_result.json')
    input_audit=load('reused_mesh_audit.json')
    actual_mesh_hash=sha256((case/'mesh.su2').read_bytes()).hexdigest() if (case/'mesh.su2').is_file() else None
    source_path=case/'geometry/source.step'
    actual_source_hash=sha256(source_path.read_bytes()).hexdigest() if source_path.is_file() else None
    try:
        require_retained_frontier(input_audit,case/'surface_frontier.npz')
        retained_complete=True
    except ValueError: retained_complete=False
    with (case/'history.csv').open(encoding='utf-8-sig') as stream:
        rows=[{k.strip().strip('"'):float(v) for k,v in row.items()} for row in csv.DictReader(stream,skipinitialspace=True)]
    report=history_diagnostics(rows,window=window)
    config=parse_config((case/'config.cfg').read_text(encoding='utf-8'))
    report.update(schema_version=1,diagnostic_only=True,case=str(case.resolve()),qualification='inconclusive',
        configuration_sha256=sha256((case/'config.cfg').read_bytes()).hexdigest(),
        mesh_sha256=actual_mesh_hash,
        source_sha256=audit.get('geometry',{}).get('source_sha256'),legacy_converged=prior.get('converged'),
        execution=execution,mesh=mesh,configuration=dict(flow_order=2 if config.get('MUSCL_FLOW')=='YES' else 1,
            turbulence_order=2 if config.get('MUSCL_TURB','NO')=='YES' else 1,
            dimensionalization=config.get('INC_NONDIM'),max_update_sst=config.get('MAX_UPDATE_SST','1.0'),
            wall_functions=config.get('MARKER_WALL_FUNCTIONS','NONE'),time_domain=config.get('TIME_DOMAIN','NO')),
        geometry_mesh_checks_complete=bool(mesh.get('valid') is True and mesh.get('min_sicn',0)>=1e-6
            and frontier.get('valid') is True and frontier.get('intersection_scan_complete') is True
            and input_audit.get('valid') is True and actual_mesh_hash is not None
            and input_audit.get('mesh_sha256')==actual_mesh_hash and actual_source_hash is not None
            and actual_source_hash==audit.get('geometry',{}).get('source_sha256') and retained_complete
            and input_audit.get('source_step_sha256')==actual_source_hash),
        wall_statistics=None,fields_finite=None,missing_evidence=['grid/wall/domain/model sensitivities','experimental measurements'])
    physical_kwargs=dict(density=audit['air_density_kg_m3'],velocity=audit['inlet_velocity_body_mps'],
                         area=audit['ref_area_m2'],length=audit['ref_length_m'])
    report['final_physical_quantities']=physical_quantities(rows[-1],**physical_kwargs)
    report['pressure_force_n']=report['viscous_force_n']=None
    if execution.get('status')=='completed' and (case/'forces_breakdown.dat').is_file():
        from app.services.su2_case import force_components
        total=report['final_physical_quantities']
        pressure,viscous=force_components(case/'forces_breakdown.dat',total['force_scale_n'],total['force_n'])
        report['pressure_force_n']=pressure; report['viscous_force_n']=viscous
    report['physical_windows']={}
    for end in range(1000,len(rows)+1,1000):
        tail=rows[end-window:end]
        means={k:float(np.mean([r[k] for r in tail])) for k in QUANTITIES if all(k in r for r in tail)}
        report['physical_windows'][str(end)]=physical_quantities(means,**physical_kwargs)
    if include_fields:
        import pyvista as pv
        surfaces=sorted(case.glob('surface*.vtu'))
        volumes=sorted(case.glob('flow*.vtu'))
        surface=case/'surface.vtu' if (case/'surface.vtu').is_file() else (surfaces[-1] if surfaces else None)
        volume=case/'flow.vtu' if (case/'flow.vtu').is_file() else (volumes[-1] if volumes else None)
        field_checks=[]
        report['missing_required_fields']={}
        for label,path in (('surface',surface),('volume',volume)):
            if path:
                field=pv.read(path)
                finite=all(np.isfinite(v).all() for data in (field.point_data,field.cell_data)
                    for v in data.values() if np.issubdtype(np.asarray(v).dtype,np.number))
                if not finite: raise ValueError(f'Campo no finito: {path.name}')
                missing=[name for name in ('Pressure','Velocity','Turb_Kin_Energy','Omega') if name not in field.point_data]
                report['missing_required_fields'][label]=missing
                field_checks.append(not missing)
            else: report['missing_required_fields'][label]=['output file unavailable']
        report['fields_finite']=True if len(field_checks)==2 and all(field_checks) else None
        if surface:
            grid=pv.read(surface)
            if 'Y_Plus' in grid.point_data and (case/'mesh.su2').is_file():
                from app.services.su2_diagnostics import _read_exported_mesh
                points,_,triangles,labels,_=_read_exported_mesh(case/'mesh.su2')
                wall_ids=np.unique(triangles[labels!='farfield'])
                match=match_solver_nodes(points[wall_ids],grid.points)
                yp=np.full(len(points),np.nan); yp[wall_ids]=grid['Y_Plus'][match]
                report['wall_statistics']=wall_statistics(points,triangles,labels,yp)
            report['surface_file']=str(surface)
    return report
