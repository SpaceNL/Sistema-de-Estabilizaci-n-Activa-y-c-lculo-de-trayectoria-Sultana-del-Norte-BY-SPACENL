"""Read-only traceability of configured versus effective simulator/CFD inputs.

Calculations check consistency, not measurement truth. No geometry-derived mass,
silent scenario migration, or change to CFD acceptance is performed here.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import math
from pathlib import Path
import numpy as np

from app.services.config_loader import build_core_config, load_thrust_curve, load_mass_curve, selected_motor
from app.services.cfd_contract import moist_air_density
from app.services.su2_sufficiency import parse_config


def cg_from_nose_to_body(distance_from_nose_m,*,nose_body_x_m):
    if not all(math.isfinite(v) for v in (distance_from_nose_m,nose_body_x_m)):
        raise ValueError('CG u origen no finitos')
    return nose_body_x_m-distance_from_nose_m


def inertia_envelope_check(*,mass_kg,inertia,cg_body_m,bounds_body_m):
    """Necessary (not sufficient) diagonal inertia bounds for mass inside AABB."""
    box=np.asarray(bounds_body_m,dtype=float).reshape(3,2)
    cg=np.asarray(cg_body_m,dtype=float); diag=np.asarray(inertia,dtype=float)
    if (cg.shape!=(3,) or diag.shape!=(3,) or not np.isfinite(box).all() or not np.isfinite(cg).all()
            or not np.isfinite(diag).all() or not math.isfinite(mass_kg) or mass_kg<=0
            or np.any(box[:,1]<box[:,0]) or np.any(diag<=0)):
        raise ValueError('Inercia o envolvente inválidas')
    r2=np.max((box-cg[:,None])**2,axis=1)
    maximum=mass_kg*(r2.sum()-r2)
    return dict(diagonal_upper_bound_kg_m2=maximum.tolist(),
        compatible=bool(np.all(diag<=maximum*(1+1e-10))),
        assumptions='All physical mass lies within declared envelope; inertia about supplied CG in body axes.',
        compatible_does_not_prove_correct=True)


def component_mass_properties(components):
    """Each tensor must be about its component CG, in the SAME declared axes."""
    result=dict(mass_kg=None,cg_m=None,inertia_cg_kg_m2=None,
        physical_validation=False,missing=[],coordinate_origin='caller-declared common frame')
    if not components: result['missing']=['component inventory']; return result
    for part in components:
        mass=part.get('mass_kg')
        if mass is not None and (not math.isfinite(mass) or mass<=0): raise ValueError('Masa inválida')
        if mass is None: result['missing'].append(f"{part['name']}: mass")
    if result['missing']: return result
    masses=np.array([part['mass_kg'] for part in components]); total=float(masses.sum())
    result['mass_kg']=total
    for part in components:
        if part.get('position_m') is None: result['missing'].append(f"{part['name']}: position")
    if result['missing']: return result
    positions=np.array([part['position_m'] for part in components],dtype=float)
    if positions.shape!=(len(components),3) or not np.isfinite(positions).all(): raise ValueError('Posición inválida')
    cg=(masses[:,None]*positions).sum(axis=0)/total; result['cg_m']=cg.tolist()
    tensor=np.zeros((3,3))
    for part,mass,position in zip(components,masses,positions):
        if part.get('inertia_cg_kg_m2') is None:
            result['missing'].append(f"{part['name']}: inertia"); continue
        local=np.array(part['inertia_cg_kg_m2'],dtype=float)
        if local.shape!=(3,3) or not np.isfinite(local).all() or not np.allclose(local,local.T):
            raise ValueError('Tensor inválido')
        eig=np.linalg.eigvalsh(local)
        if eig.min() < -1e-12 or 2*eig.max()>eig.sum()+1e-12: raise ValueError('Inercia no realizable')
        arm=position-cg
        tensor+=local+mass*(np.dot(arm,arm)*np.eye(3)-np.outer(arm,arm))
    if not result['missing']: result['inertia_cg_kg_m2']=tensor.tolist()
    return result


def mass_consistency(*,dry_mass,propellant_mass,cg_dry,cg_wet,length,inertia_dry,inertia_wet):
    values=[dry_mass,propellant_mass,cg_dry,cg_wet,length,*inertia_dry,*inertia_wet]
    if not all(math.isfinite(v) for v in values) or dry_mass<=0 or propellant_mass<0 or length<=0:
        raise ValueError('Propiedades de masa inválidas')
    total=dry_mass+propellant_mass
    prop_cg=(total*cg_wet-dry_mass*cg_dry)/propellant_mass if propellant_mass else None
    positive=all(len(v)==3 and min(v)>0 and 2*max(v)<=sum(v) for v in (inertia_dry,inertia_wet))
    within=0<=prop_cg<=length if prop_cg is not None else None
    # The declared dry configuration is unchanged. With no added propellant,
    # both sets describe the SAME mass distribution, not two independent CGs.
    # This tolerance absorbs arithmetic only; it is not measurement uncertainty.
    zero_match=(math.isclose(cg_dry,cg_wet,rel_tol=1e-12,abs_tol=1e-12)
        and len(inertia_dry)==len(inertia_wet)==3
        and all(math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
                for a,b in zip(inertia_dry,inertia_wet))) if propellant_mass==0 else None
    consistent=(positive and 0<=cg_dry<=length and 0<=cg_wet<=length
                and within is not False and zero_match is not False)
    return dict(wet_mass_kg=total,implied_propellant_cg_from_nose_m=prop_cg,
        propellant_cg_within_body=within,inertia_positive_and_triangle_inequality=positive,
        zero_propellant_dry_wet_match=zero_match,
        zero_propellant_comparison_tolerance='relative 1e-12; absolute 1e-12 m or kg m2; arithmetic identity only, not experimental uncertainty',
        products_of_inertia='assumed zero, not measured',
        status='consistente pero estimado' if consistent else 'discrepante',
        assumptions='Dry configuration unchanged; CG measured from nose; propellant inside body.',
        physical_validation=False)


def _flatten(value,path=''):
    if isinstance(value,dict):
        for key,item in value.items(): yield from _flatten(item,f'{path}.{key}' if path else key)
    elif isinstance(value,list) and any(isinstance(v,dict) for v in value):
        for i,item in enumerate(value): yield from _flatten(item,f'{path}[{i}]')
    else: yield path,value


def _json_value(value):
    if isinstance(value,np.ndarray): return value.tolist()
    if isinstance(value,(str,int,float,bool,list,tuple)) or value is None: return value
    return str(value)


def _native_values(obj,depth=0):
    """Snapshot actual pybind DTO values, including defaults omitted from YAML."""
    if isinstance(obj,np.ndarray): return obj.tolist()
    if isinstance(obj,(str,int,float,bool)) or obj is None: return obj
    if isinstance(obj,(list,tuple)): return [_native_values(v,depth+1) for v in obj]
    if hasattr(obj,'name') and hasattr(obj,'value'): return dict(name=str(obj.name),value=int(obj.value))
    if depth>6: return str(obj)
    if type(obj).__module__=='sultana_core':
        fields={key:_native_values(getattr(obj,key),depth+1) for key in dir(obj)
                if not key.startswith('_') and key not in ('name','value') and not callable(getattr(obj,key))}
        return fields or str(obj)
    return str(obj)


def _unit(key):
    for suffix,unit in (('_kg_m2','kg·m²'),('_nm_per_rad_s','N·m·s/rad'),('_deg_s','°/s'),
        ('_rad_s','rad/s'),('_mps2','m/s²'),('_mps','m/s'),('_m2','m²'),('_m3','m³'),
        ('_per_rad','1/rad'),('_kg','kg'),('_pa','Pa'),('_deg','°'),('_rad','rad'),
        ('_mm_h','mm/h'),('_k','K'),('_s','s'),('_m','m'),('_g','g')):
        if key.endswith(suffix): return unit
    if key.endswith(('_csv','_yaml')) or key in ('source','status','label','id'): return 'metadata'
    return 'sin unidad declarada; revisar'


def audit_scenario(scenario):
    """Include every configured leaf; unknown/unused values are visible, not omitted."""
    core=build_core_config(scenario,1.,False)
    registry=scenario.parameter_registry or {}
    parameters=[]
    section_targets={'geometry':core.vehicle,'mass':core.vehicle,'aerodynamics':core.vehicle,
        'recovery':core.vehicle,'actuators':core.vehicle,'propulsion':core.vehicle,
        'weather':core.environment,'launch_site':core.launch_site,'controller':core.controller,
        'rail':core.rail,'sensors':core.sensors}
    aliases={'max_canard_deflection_deg':'max_canard_deflection_rad',
        'max_canard_rate_deg_s':'max_canard_rate_rad_s', 'elevation_deg':'elevation_rad','azimuth_deg':'azimuth_rad'}
    for group,config,source in (('vehicle',scenario.vehicle,scenario.vehicle_path),
                                ('environment',scenario.environment,scenario.environment_path)):
        for path,value in _flatten(config,group):
            parts=path.split('.'); key=parts[-1]; reg=registry.get(key,{})
            effective=None; effective_unit=_unit(key); target=section_targets.get(parts[1]) if len(parts)>2 else None
            field=aliases.get(key,key)
            method='metadata or indirect input; direct core mapping not established'
            if len(parts)==3 and target is not None and hasattr(target,field):
                effective=_json_value(getattr(target,field)); method=f'build_core_config → {parts[1]}.{field}'
                if key in aliases: effective_unit='rad/s' if key.endswith('_s') else 'rad'
            state=reg.get('status')
            status='consistente pero estimado' if effective is not None and state!='pending' else 'pendiente de medición'
            parameters.append(dict(path=path,configured_value=value,effective_value=effective,
                unit=reg.get('unit',_unit(key)),effective_unit=effective_unit,
                source=str(source),physical_source=reg.get('source','Sin respaldo de medición registrado'),
                method=method,uncertainty=reg.get('uncertainty'),
                uncertainty_interpretation='Registry value, coverage/type not documented; not a verified uncertainty bound',
                coordinate_origin='from nose (axial scalar)' if key.startswith(('cg_','cp_')) or key=='cp_m' else
                    'ENU' if '_enu_' in key else 'body +X nose, +Y right, +Z up' if 'inertia' in key else 'not applicable or pending',
                status=status,nature=state or 'unverified configuration',
                conclusion='Effective configuration is not experimental validation.'))
    vehicle=core.vehicle; geom=scenario.vehicle['geometry']; mass=scenario.vehicle['mass']
    curve=load_thrust_curve(scenario)
    impulse=sum((b[0]-a[0])*(a[1]+b[1])/2 for a,b in zip(curve,curve[1:]))
    mass_check=mass_consistency(dry_mass=vehicle.dry_mass_kg,propellant_mass=vehicle.propellant_mass_kg,
        cg_dry=vehicle.cg_dry_m,cg_wet=vehicle.cg_wet_m,length=vehicle.body_length_m,
        inertia_dry=list(vehicle.inertia_dry_kg_m2),inertia_wet=list(vehicle.inertia_wet_kg_m2))
    frontal=math.pi*geom['diameter_m']**2/4
    findings=[]
    parent_curve=scenario.vehicle['propulsion'].get('thrust_curve_inline')
    parent_impulse=(sum((b[0]-a[0])*(a[1]+b[1])/2 for a,b in zip(parent_curve,parent_curve[1:]))
                    if parent_curve else None)
    if selected_motor(scenario) and parent_curve is not None and list(map(tuple,parent_curve))!=list(map(tuple,curve)):
        findings.append(dict(key='propulsion.thrust_curve_precedence',status='discrepante',
            reason='Selected catalogue motor overrides parent/form thrust table in load_thrust_curve. Both impulses retained; no motor selection changed.'))
    if mass_check['status']=='discrepante': findings.append(dict(key='mass.cg',status='discrepante',
        reason='Mass and CG combination or inertia constraints incompatible; measure before flight/control use.'))
    if not math.isclose(frontal,geom['reference_area_m2'],rel_tol=1e-4): findings.append(dict(
        key='geometry.reference_area_m2',status='discrepante',reason='Reference area differs from nominal frontal area; requires explicit convention, not automatic replacement.'))
    for name in ('electronics','servos','parachute'):
        if name in scenario.vehicle.get('physical_inventory',{}): findings.append(dict(key=f'physical_inventory.{name}',
            status='pendiente de medición',reason='Confirm inclusion in dry mass and component position; do not add twice.'))
    import sultana_core
    native=_native_values(core)
    native_defaults=dict(_flatten(_native_values(sultana_core.SimulationConfig())))
    mapped={row['method'].split(' → ')[-1] for row in parameters if ' → ' in row['method']}
    native_parameters=[]
    for path,value in _flatten(native):
        default=native_defaults.get(path)
        if path in mapped:
            source='python/app/services/config_loader.py: build_core_config'
        elif value==default:
            source='cpp/include/sultana/types.hpp: compiled SimulationConfig default (same value; may also be explicitly configured)'
        else:
            source='python/app/services/config_loader.py: build_core_config indirect transform/curve; individual YAML correspondence pending'
        native_parameters.append(dict(path=path,effective_value=value,compiled_default_value=default,unit=_unit(path.split('.')[-1]),
            source=source,status='consistente pero estimado' if path in mapped else 'pendiente de medición',
            conclusion='DTO inspection only, not a measurement. Audit probe overrides duration/prediction.'))
    return dict(schema_version=1,parameters=parameters,findings=findings,mass_consistency=mass_check,
        effective_native_config=native,native_parameters=native_parameters,
        native_probe=dict(duration_s=1.,request_flight_prediction=False,represents_executed_flight=False),
        native_module_sha256=sha256(Path(importlib.util.find_spec('sultana_core').origin).read_bytes()).hexdigest(),
        derived=dict(frontal_area_m2=frontal,reference_area_m2=geom['reference_area_m2'],
            total_initial_mass_kg=vehicle.dry_mass_kg+vehicle.propellant_mass_kg,
            parachute_cda_m2=vehicle.parachute_area_m2*vehicle.parachute_cd,
            thrust_impulse_ns=impulse,parent_inline_thrust_impulse_ns=parent_impulse,
            thrust_curve_precedence='selected_motor first; otherwise parent inline/CSV (load_thrust_curve)',
            thrust_curve_duration_s=curve[-1][0]-curve[0][0],
            mass_curve_effective=load_mass_curve(scenario)),
        source_hashes={str(p):sha256(p.read_bytes()).hexdigest() for p in
            (scenario.vehicle_path,scenario.environment_path,scenario.parameter_registry_path) if p},
        physical_validation=False,manual_cfd_blocked_by_missing_mass=False,
        limitation='Mass inventory is incomplete. Sealed CFD volume is never treated as material mass. Estimates cannot support measured flight claims.')


def compare_scenarios(left,right):
    a=dict(_flatten(dict(vehicle=left.vehicle,environment=left.environment)))
    b=dict(_flatten(dict(vehicle=right.vehicle,environment=right.environment)))
    return [dict(path=key,base_value=a.get(key),scenario_value=b.get(key),
        reason='Saved scenario retains its own values; no automatic migration')
        for key in sorted(set(a)|set(b)) if a.get(key)!=b.get(key)]


def audit_cfd_inputs(meta,config_text):
    config=parse_config(config_text); discrepancies=[]; checks=[]
    def check(key,expected):
        text=config.get(key)
        try:
            actual=[float(v.strip()) for v in text.strip('()').split(',')] if isinstance(expected,(list,tuple)) else float(text)
            same=np.shape(actual)==np.shape(expected) and np.allclose(actual,expected,rtol=5e-10,atol=1e-12)
        except (TypeError,ValueError,AttributeError): actual=None; same=False
        row=dict(parameter=key,configured_value=expected,effective_value=actual,
            status='comprobado por cálculo' if same else 'discrepante')
        checks.append(row)
        if not same: discrepancies.append(row)
    t=meta['temperature_k']; velocity=meta['inlet_velocity_body_mps']; speed=float(np.linalg.norm(velocity))
    rho=moist_air_density(t,meta['pressure_pa'],meta['humidity_ratio'])
    mu=1.716e-5*(t/273.15)**1.5*(273.15+110.4)/(t+110.4)
    intensity=max(.001,min(1.,meta['turbulence_intensity_mps']/max(speed,.001)))
    expected=dict(MU_CONSTANT=mu,
        REF_AREA=meta['ref_area_m2'],REF_LENGTH=meta['ref_length_m'],FREESTREAM_TURBULENCEINTENSITY=intensity)
    if 'FREESTREAM_TURB2LAMVISCRATIO' in config:
        expected['FREESTREAM_TURB2LAMVISCRATIO']=10. # su2_case.su2_config fixed contract
    if config.get('SOLVER')=='RANS':
        expected.update(FREESTREAM_DENSITY=rho,FREESTREAM_PRESSURE=meta['pressure_pa'],
            MACH_NUMBER=speed/math.sqrt(1.4*meta['pressure_pa']/rho),
            AOA=math.degrees(math.atan2(velocity[2],velocity[0])),
            SIDESLIP_ANGLE=math.degrees(math.atan2(velocity[1],math.hypot(velocity[0],velocity[2]))))
    else:
        expected.update(INC_VELOCITY_INIT=velocity,INC_DENSITY_INIT=rho)
    expected.update({f'REF_ORIGIN_MOMENT_{axis}':v for axis,v in zip('XYZ',meta['center_of_gravity_body_m'])})
    for key,value in expected.items(): check(key,value)
    if 'air_density_kg_m3' in meta:
        same=math.isfinite(meta['air_density_kg_m3']) and math.isclose(meta['air_density_kg_m3'],rho,rel_tol=5e-10,abs_tol=1e-12)
        row=dict(parameter='metadata.air_density_kg_m3',configured_value=rho,
            effective_value=meta['air_density_kg_m3'],status='comprobado por cálculo' if same else 'discrepante',
            purpose='Density consumed converting force/moment coefficients to N and N m')
        checks.append(row)
        if not same: discrepancies.append(row)
    else:
        checks.append(dict(parameter='metadata.air_density_kg_m3',configured_value=rho,effective_value=None,
            status='pendiente de medición',purpose='Not present in draft metadata; executed conversion not verified.'))
    if 'speed_mps' in meta:
        same=math.isfinite(meta['speed_mps']) and math.isclose(meta['speed_mps'],speed,rel_tol=5e-10,abs_tol=1e-12)
        row=dict(parameter='metadata.speed_mps',configured_value=speed,effective_value=meta['speed_mps'],
                 status='comprobado por cálculo' if same else 'discrepante')
        checks.append(row)
        if not same: discrepancies.append(row)
    return dict(schema_version=1,checks=checks,discrepancies=discrepancies,
        configuration=config,unchecked_solver_options=[dict(parameter=k,effective_value=v,
            source='actual config.cfg; contract/default not independently matched',status='pendiente de medición')
            for k,v in config.items() if k not in expected],moment_origin_is_measured_cg=False,
        moment_origin_note='Reference point is configured; no measured CG provenance supplied.',
        derived=dict(density_kg_m3=rho,viscosity_pa_s=mu,dynamic_pressure_pa=.5*rho*speed**2,
            reynolds_length=rho*speed*meta['ref_length_m']/mu,
            mach_dry_air_approx=speed/math.sqrt(1.4*287.05*t),
            turbulence_intensity_percent=100*intensity),physical_validation=False)


def inspect_step(path):
    """OCC measurements on the approved closed envelope, never a material model."""
    import gmsh
    from app.services.su2_step import load_step_geometry
    if gmsh.isInitialized(): raise RuntimeError('La inspección CAD requiere un proceso Gmsh aislado')
    before=sha256(path.read_bytes()).hexdigest()
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal',0)
        geom=load_step_geometry(path,(0.,0.,0.,0.))
        tags=geom['canard_tags']; rocket=next(t for _,t in geom['solids'] if t not in tags)
        components=[]; cylinders=[]
        for _,tag in geom['solids']:
            faces=[f for dim,f in gmsh.model.getBoundary([(3,tag)],oriented=False) if dim==2]
            box=gmsh.model.getBoundingBox(3,tag)
            area=sum(gmsh.model.occ.getMass(2,face) for face in faces)
            components.append(dict(solid_tag=int(tag),volume_envelope_m3=float(gmsh.model.occ.getMass(3,tag)),
                brep_boundary_area_m2=float(area),bounds_native_m=list(box),
                area_limitation='All B-rep faces; not necessarily external wetted area after excluding isolated cavities.'))
            if tag==rocket:
                for face in faces:
                    if gmsh.model.getType(2,face)!='Cylinder': continue
                    b=gmsh.model.getBoundingBox(2,face)
                    if b[5]-b[2] < .3*geom['body_length_m']: continue
                    lo,hi=gmsh.model.getParametrizationBounds(2,face)
                    du=np.asarray(gmsh.model.getDerivative(2,face,((lo+hi)/2).tolist()))[:3]
                    cylinders.append((b[5]-b[2],2*float(np.linalg.norm(du))))
        canards=[]
        for hinge in geom['hinges']:
            tag=hinge['solid_tag']; box=gmsh.model.getBoundingBox(3,tag)
            spans=np.asarray(box[3:])-box[:3]; radial=0 if hinge['canard'] in (1,3) else 1
            distance=gmsh.model.occ.getDistance(3,tag,3,rocket)
            canards.append(dict(marker=f"canard_{hinge['canard']}",**hinge,
                bounding_chord_m=float(spans[2]),bounding_span_m=float(spans[radial]),
                bounding_thickness_m=float(spans[1-radial]),
                min_distance_to_body_m=float(distance[0]),
                dimensions_method='axis-aligned OCC bounding dimensions (include CAD tolerance); not root/tip chord distribution',
                root_chord_m=None,tip_chord_m=None,planform_area_m2=None,
                missing='Section/silhouette measurement required for root/tip chord and planform area.'))
        diameter=max(cylinders)[1] if cylinders else None
        return dict(schema_version=1,step_sha256=before,gmsh_version=gmsh.__version__,
            body_length_m=geom['body_length_m'],main_cylinder_diameter_m=diameter,
            frontal_cylinder_area_m2=math.pi*diameter**2/4 if diameter else None,
            internal_diameter_m=None,mass_kg=None,physical_validation=False,
            coordinate_transform=geom['coordinate_transform'],
            longitudinal_origin_step_m=geom['longitudinal_origin_step_m'],
            components=components,canards=canards,
            limitation='Sealed external CFD envelope: not material volumes or density; no masses inferred. No STEP edits.')
    finally:
        gmsh.finalize()
        if sha256(path.read_bytes()).hexdigest()!=before: raise RuntimeError('El STEP cambió durante la inspección')
