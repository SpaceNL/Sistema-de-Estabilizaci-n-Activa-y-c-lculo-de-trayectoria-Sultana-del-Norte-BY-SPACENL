"""Audit evidence without silently replacing historical physical parameters."""
import importlib
import importlib.util
import math
from pathlib import Path
import pytest
from app.services.config_loader import load_scenario

ROOT = Path(__file__).resolve().parents[2]


def api(name):
    module = 'app.services.parameter_audit'
    assert importlib.util.find_spec(module), 'Missing physical parameter audit'
    function = getattr(importlib.import_module(module), name, None)
    assert callable(function), f'Missing audit function {name}'
    return function


def test_component_mass_cg_and_parallel_axes_use_positions_not_solid_cfd_volume():
    r = api('component_mass_properties')([
        dict(name='a', mass_kg=1., position_m=[-1.,0.,0.], inertia_cg_kg_m2=[[0.,0.,0.]]*3),
        dict(name='b', mass_kg=1., position_m=[1.,0.,0.], inertia_cg_kg_m2=[[0.,0.,0.]]*3)])
    assert r['mass_kg'] == 2.
    assert r['cg_m'] == [0.,0.,0.]
    assert r['inertia_cg_kg_m2'] == [[0.,0.,0.],[0.,2.,0.],[0.,0.,2.]]
    assert api('component_mass_properties')([dict(name='missing',mass_kg=1.)])['cg_m'] is None
    with pytest.raises(ValueError):
        api('component_mass_properties')([dict(name='bad', mass_kg=-1.,position_m=[0.,0.,0.])])


def test_historical_cg_combination_implies_propellant_outside_body():
    r = api('mass_consistency')(dry_mass=1.2,propellant_mass=.25,cg_dry=.63,cg_wet=.72,length=.902,
        inertia_dry=[.025,.22,.22],inertia_wet=[.028,.25,.25])
    assert r['wet_mass_kg'] == 1.45
    assert r['implied_propellant_cg_from_nose_m'] == pytest.approx(1.152)
    assert not r['propellant_cg_within_body']
    assert r['status'] == 'discrepante'


@pytest.mark.parametrize('cg_wet,inertia_wet', [
    (.72, [.025,.22,.22]),
    (.63, [.028,.25,.25]),
])
def test_zero_propellant_rejects_different_dry_and_wet_mass_properties(cg_wet,inertia_wet):
    # Same dry configuration and zero added mass cannot move its CG or inertia.
    r=api('mass_consistency')(dry_mass=1.2,propellant_mass=0.,cg_dry=.63,
        cg_wet=cg_wet,length=.902,inertia_dry=[.025,.22,.22],inertia_wet=inertia_wet)
    assert r['status']=='discrepante'
    assert r['implied_propellant_cg_from_nose_m'] is None
    assert r['physical_validation'] is False


def test_zero_propellant_with_identical_dry_and_wet_properties_remains_estimated():
    r=api('mass_consistency')(dry_mass=1.2,propellant_mass=0.,cg_dry=.63,
        cg_wet=.63,length=.902,inertia_dry=[.025,.22,.22],inertia_wet=[.025,.22,.22])
    assert r['status']=='consistente pero estimado'
    assert r['wet_mass_kg']==1.2
    assert r['implied_propellant_cg_from_nose_m'] is None
    assert r['propellant_cg_within_body'] is None
    assert r['physical_validation'] is False


def test_inertia_bound_rejects_tensor_impossible_inside_declared_envelope():
    r=api('inertia_envelope_check')(mass_kg=1.,inertia=[3.,3.,3.],cg_body_m=[0.,0.,0.],
        bounds_body_m=[-1.,1.,-1.,1.,-1.,1.])
    assert r['diagonal_upper_bound_kg_m2']==[2.,2.,2.]
    assert r['compatible'] is False


def test_cg_transform_uses_declared_nose_position_and_preserves_reference_point():
    assert api('cg_from_nose_to_body')(.63,nose_body_x_m=.4508458)==pytest.approx(-.1791542)
    with pytest.raises(ValueError): api('cg_from_nose_to_body')(float('nan'),nose_body_x_m=.45)


def test_inventory_preserves_scenario_differences_and_pending_measurements():
    base = load_scenario(ROOT/'configs/vehicle/sultana_4canard.yaml',ROOT/'configs/environments/guadalupe_example.yaml')
    saved = load_scenario(ROOT/'configs/scenarios/ensayo-cfd/vehicle.yaml',ROOT/'configs/scenarios/ensayo-cfd/environment.yaml')
    before=base.vehicle_path.read_bytes()
    r=api('audit_scenario')(base)
    entries={row['path']:row for row in r['parameters']}
    assert entries['vehicle.mass.dry_mass_kg']['status']=='pendiente de medición'
    assert entries['vehicle.mass.dry_mass_kg']['effective_value']==1.2
    assert entries['vehicle.actuators.max_canard_rate_deg_s']['effective_value']==pytest.approx(math.radians(500))
    assert entries['vehicle.actuators.max_canard_rate_deg_s']['effective_unit']=='rad/s'
    assert r['derived']['parachute_cda_m2']==pytest.approx(.29452431)
    assert r['derived']['frontal_area_m2']==pytest.approx(.0020268299163899908)
    assert r['physical_validation'] is False
    assert base.vehicle_path.read_bytes()==before
    differences=api('compare_scenarios')(base,saved)
    assert 'vehicle.recovery.parachute_area_m2' in {d['path'] for d in differences}
    assert all('source' in e and 'uncertainty' in e and 'coordinate_origin' in e for e in r['parameters'])


def test_case_audit_exposes_reference_origin_and_turbulence_without_accepting_case():
    meta=dict(temperature_k=298.15,pressure_pa=95400.,humidity_ratio=.45,
        inlet_velocity_body_mps=[-4.189,0.,0.],turbulence_intensity_mps=.8,
        ref_area_m2=.0020268,ref_length_m=.902,center_of_gravity_body_m=[0.,0.,0.])
    cfg='INC_VELOCITY_INIT= (-4.189,0,0)\nINC_DENSITY_INIT= 1.108397366955471\nMU_CONSTANT= 1.83714937346e-5\nREF_AREA= .0020268\nREF_LENGTH= .902\nFREESTREAM_TURBULENCEINTENSITY= .1909763666746\nREF_ORIGIN_MOMENT_X=0\nREF_ORIGIN_MOMENT_Y=0\nREF_ORIGIN_MOMENT_Z=0\n'
    r=api('audit_cfd_inputs')(meta,cfg)
    assert r['derived']['turbulence_intensity_percent']==pytest.approx(19.09763666746)
    assert r['derived']['dynamic_pressure_pa']==pytest.approx(9.724923876)
    assert r['moment_origin_is_measured_cg'] is False
    assert not r['discrepancies']
    assert api('audit_cfd_inputs')(meta,cfg.replace('REF_AREA= .0020268','REF_AREA= .02'))['discrepancies']


def test_audit_checks_compressible_case_using_its_actual_freestream_contract():
    from dataclasses import asdict
    from app.services.cfd_contract import CfdCaseRequest
    from app.services.su2_case import su2_config,inlet
    r=CfdCaseRequest('audit','steady',150,0,0,0,(0,0,0,0),False,
        inlet_velocity_schedule=((0,-150.,0.,0.),),temperature_k=298.15,pressure_pa=95400.,humidity_ratio=.45)
    meta={**asdict(r),'inlet_velocity_body_mps':inlet(r)}
    result=api('audit_cfd_inputs')(meta,su2_config(r))
    assert result['configuration']['SOLVER']=='RANS'
    assert not result['discrepancies']
    assert {c['parameter'] for c in result['checks']} >= {'MACH_NUMBER','FREESTREAM_DENSITY','AOA'}


def test_cad_inventory_keeps_four_canards_and_does_not_infer_mass():
    step=ROOT/'data/models/cohete_cfd_cerrado.step'
    before=step.read_bytes()
    r=api('inspect_step')(step)
    assert len(r['canards'])==4
    assert r['main_cylinder_diameter_m']==pytest.approx(.0504,abs=1e-7)
    assert .900 < r['body_length_m'] < .904
    assert {c['marker'] for c in r['canards']}=={f'canard_{i}' for i in range(1,5)}
    assert all(c['bounding_chord_m']>0 and c['bounding_thickness_m']>0 for c in r['canards'])
    assert r['mass_kg'] is None
    assert step.read_bytes()==before


def test_unmapped_inputs_are_pending_and_native_defaults_have_individual_provenance():
    scenario=load_scenario(ROOT/'configs/vehicle/sultana_4canard.yaml',ROOT/'configs/environments/guadalupe_example.yaml')
    r=api('audit_scenario')(scenario)
    assert all(row['status']=='pendiente de medición' for row in r['parameters']
               if row['method'].startswith('metadata or indirect'))
    defaults={row['path']:row for row in r['native_parameters']}
    assert defaults['integration_step_s']['effective_value']==.001
    assert defaults['integration_step_s']['source']
    assert r['native_probe']['duration_s']==1.
    assert r['native_probe']['represents_executed_flight'] is False


def test_cfd_audit_detects_metadata_density_used_to_convert_forces_and_turbulence_ratio():
    meta = dict(
        temperature_k=298.15, pressure_pa=95400., humidity_ratio=.45,
        inlet_velocity_body_mps=[-4.189, 0., 0.], air_density_kg_m3=10.,
        turbulence_intensity_mps=.8, ref_area_m2=.0020268, ref_length_m=.902,
        center_of_gravity_body_m=[0., 0., 0.],
    )
    cfg = "INC_DENSITY_INIT= 1.108397366955471\nFREESTREAM_TURB2LAMVISCRATIO= 1000\n"
    r = api('audit_cfd_inputs')(meta, cfg)
    assert 'metadata.air_density_kg_m3' in {x['parameter'] for x in r['discrepancies']}
    assert 'FREESTREAM_TURB2LAMVISCRATIO' in {x['parameter'] for x in r['discrepancies']}


def test_form_thrust_table_is_not_mistaken_for_selected_motor_effective_curve():
    from dataclasses import replace
    import copy
    scenario=load_scenario(ROOT/'configs/vehicle/sultana_4canard.yaml',ROOT/'configs/environments/guadalupe_example.yaml')
    vehicle=copy.deepcopy(scenario.vehicle)
    vehicle['propulsion']['thrust_curve_inline']=[[0,0],[1,10000],[2,0]]
    r=api('audit_scenario')(replace(scenario,vehicle=vehicle))
    assert r['derived']['thrust_impulse_ns']==pytest.approx(277.25)
    assert r['derived']['parent_inline_thrust_impulse_ns']==10000.
    assert any(x['key']=='propulsion.thrust_curve_precedence' for x in r['findings'])
