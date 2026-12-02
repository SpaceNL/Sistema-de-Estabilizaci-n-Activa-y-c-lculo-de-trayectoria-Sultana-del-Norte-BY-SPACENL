"""Stream laboratory balances without changing solver histories or acceptance."""
from __future__ import annotations
import csv
import math
from hashlib import sha256
import re
import numpy as np


def observation_run_identity(case,execution,final_iteration):
    """Bind observation equivalence to actual input/output files, not just labels."""
    def digest(path):
        return sha256(path.read_bytes()).hexdigest()
    for key in ('solver_sha256','mesh_sha256','config_sha256','step_sha256'):
        value=execution.get(key)
        if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):
            raise ValueError(f'Invalid observation provenance: {key}')
    for name,key in (('mesh.su2','mesh_sha256'),('config.cfg','config_sha256')):
        if digest(case/name)!=execution[key]:
            raise ValueError(f'Observation execution {key} does not match current file')
    if execution.get('iterations')!=final_iteration+1:
        raise ValueError('Observation execution/history iteration mismatch')
    files=['history.csv',f'flow_{final_iteration:06d}.vtu',f'surface_{final_iteration:06d}.vtu']
    if (case/'sst-observation.csv').is_file():files.append('sst-observation.csv')
    return dict(execution_sha256=digest(case/'execution.json'),
        **{key:execution[key] for key in ('solver_sha256','mesh_sha256','config_sha256','step_sha256')},
        artifacts_sha256={name:digest(case/name) for name in files})


def read_case_observation(case,execution,reference_points,final_iteration,*,equivalent):
    """Verify every requested physical node against this case's input mesh."""
    requested=execution.get('trace_nodes')
    if (not isinstance(requested,list) or not requested or
            any(type(i) is not int or not 0<=i<len(reference_points) for i in requested)
            or len(requested)!=len(set(requested))):
        raise ValueError('Invalid or absent registered observation nodes')
    path=case/'sst-observation.csv';mapping=[]
    with path.open(encoding='utf-8') as stream:
        for row in csv.DictReader(stream):
            if row['phase']=='node_map':
                if int(row['iteration'])!=0:
                    raise ValueError('Observation node map must belong to initial iteration')
                mapping.append((int(row['point']),[float(row[key]) for key in 'abc']))
    local=read_observation(path)
    local.update(validate_observation_coverage(local,mapping,requested_nodes=requested,
        reference_points=reference_points,final_iteration=final_iteration,equivalent=equivalent))
    return local


def validate_observation_coverage(local,mapping_rows,*,requested_nodes,reference_points,final_iteration,equivalent):
    """Fail closed: exact coverage, unique mappings and two closed terminal equations.

    Closure tolerance 1e-10 * max(1, |spatial residual|): serialization/arithmetic
    consistency only, not the solver convergence or physical-error tolerance.
    """
    requested=set(requested_nodes); observed={int(k) for k in local['nodes']}
    mapped=[int(i) for i,_ in mapping_rows]
    mapping_ok=(bool(requested) and set(mapped)==requested and len(mapped)==len(set(mapped)) and
        observed==requested and all(0<=i<len(reference_points) and
        np.allclose(reference_points[i],xyz,rtol=0,atol=1e-14) for i,xyz in mapping_rows))
    complete=True
    for equations in local['nodes'].values():
        if set(equations)!={'k','omega'}: complete=False
        for node in equations.values():
            scale=max(1.,abs(node.get('balance_sum') or 0.))
            complete=complete and node.get('instrumentation_complete') is True and node['iteration']==final_iteration
            for name in ('balance_closure_abs','native_rhs_sign_closure_abs'):
                value=node.get(name)
                complete=complete and value is not None and math.isfinite(value) and value<=1e-10*scale
    return dict(node_mapping_verified=bool(mapping_ok),terminal_balances_verified=bool(complete and observed==requested),
        observation_equivalence_passed=bool(equivalent),
        local_causal_interpretation_enabled=bool(equivalent and mapping_ok and complete),
        closure_tolerance='1e-10 * max(1, abs(spatial residual)); numerical bookkeeping only')


def read_observation(path,*,conservative=True):
    by_node={}; fluxes={}; rows=0
    with path.open(encoding='utf-8') as stream:
        for row in csv.DictReader(stream):
            iteration,point,var=(int(row[key]) for key in ('iteration','point','variable'))
            values=tuple(float(row[key]) for key in 'abcd'); phase=row['phase']; rows+=1
            if not all(math.isfinite(v) for v in values): raise ValueError('Observación no finita')
            if phase=='mass_farfield':
                fluxes.setdefault(iteration,[]).append(values[0]); continue
            if var not in (0,1): raise ValueError('Variable SST no reconocida')
            key=(point,var)
            if key not in by_node or iteration>by_node[key]['iteration']:
                by_node[key]=dict(iteration=iteration,phases={})
            record=by_node[key]
            if iteration<record['iteration']: raise ValueError('Registro de iteraciones fuera de orden')
            record['phases'].setdefault(phase,[]).append(values)
    result=dict(schema_version=1,rows=rows,nodes={},mass_fluxes_by_iteration=fluxes,
        conservative_update=conservative,physical_validation=False,
        note='Signed spatial residual contributions; native implicit RHS is their negative. Observation is meaningful only after on/off equivalence.')
    for (point,var),data in by_node.items():
        phases=data['phases']
        def one(name):
            values=phases.get(name)
            if values is None: return None
            if len(values)!=1: raise ValueError(f'Duplicated node-stage observation: {name}')
            return values[0]
        terms={name:math.fsum(v[0] for v in phases[name]) if name in phases else None
            for name in ('convective','bounded_correction','diffusive','source')}
        source,wall,pre,post,limits=(one(name) for name in ('after_source','after_boundary','before_update','after_update','limits'))
        complete=all(terms[k] is not None for k in ('convective','diffusive','source')) and all(
            value is not None for value in (source,wall,pre,post,limits))
        total=math.fsum(v for v in terms.values() if v is not None) if complete else None
        rho=limits[2] if limits else None
        if conservative and rho is not None and rho<=0: raise ValueError('Densidad de actualización inválida')
        requested=pre[1]*pre[2]/(rho if conservative else 1.) if pre and limits else None
        applied=post[0]-pre[0] if post and pre else None
        clipped=(not math.isclose(applied,requested,rel_tol=1e-7,abs_tol=2e-15*max(1.,abs(pre[0])))) if applied is not None and requested is not None else None
        node=dict(iteration=data['iteration'],terms=terms,balance_sum=total,
            balance_closure_abs=abs(total-source[0]) if total is not None else None,
            native_rhs_sign_closure_abs=abs(pre[3]+wall[0]) if pre and wall else None,
            boundary_change=wall[0]-source[0] if wall and source else None,
            value_before=pre[0] if pre else None,value_after=post[0] if post else None,
            raw_linear_update=pre[1] if pre else None,under_relaxation=pre[2] if pre else None,
            relaxed_requested_update=requested,applied_update=applied,clipping_detected=clipped,
            lower_limit=limits[0] if limits else None,upper_limit=limits[1] if limits else None,
            at_lower_limit=math.isclose(post[0],limits[0],rel_tol=1e-8,abs_tol=0.) if post and limits else None,
            wall_distance_m=limits[3] if limits else None,instrumentation_complete=complete,
            source_context=one('source_context'))
        result['nodes'].setdefault(str(point),{})['k' if var==0 else 'omega']=node
    return result
