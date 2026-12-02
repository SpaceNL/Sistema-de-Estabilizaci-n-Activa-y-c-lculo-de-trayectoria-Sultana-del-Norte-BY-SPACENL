"""Diagnostic measurements must not turn a small residual into physical validation."""
import math
import importlib
import importlib.util
import numpy as np
import pytest

def api(name):
    module = 'app.services.su2_sufficiency'
    assert importlib.util.find_spec(module) is not None, 'Falta el diagnóstico de suficiencia'
    function = getattr(importlib.import_module(module), name, None)
    assert callable(function), f'Falta el cálculo diagnóstico {name}'
    return function


def test_long_windows_detect_slow_drift_hidden_by_adjacent_iteration_changes():
    rows = [{'CFx': float(i), 'CMx': 0., 'rms[w]': -4.} for i in range(1000)]
    report = api('history_diagnostics')(rows, window=500)
    q = report['quantities']['CFx']
    assert q['last_window']['mean'] == 749.5
    assert q['previous_window']['mean'] == 249.5
    assert q['window_mean_change_abs'] == 500.
    assert q['last_window']['half_window_drift_abs'] == 250.
    assert q['last_window']['peak_to_peak'] == 499.
    assert report['residuals']['rms[w]']['absolute_final'] == pytest.approx(1e-4)


def test_missing_history_quantities_and_initial_zero_residual_are_unavailable():
    report = api('history_diagnostics')([{'CFx': 2., 'rms[w]': -300.}]*100, window=50)
    assert report['quantities']['CMy'] is None
    assert report['residuals']['rms[k]'] is None
    assert report['physical_validation'] is False
    assert report['legacy_acceptance_modified'] is False


def test_diagnostic_rejects_nonfinite_history_including_unused_coefficients():
    with pytest.raises(ValueError, match='finito'):
        api('history_diagnostics')([{'CFx': 2., 'CL': math.nan}])


def test_near_zero_moment_difference_does_not_invent_huge_relative_error():
    report = api('quantity_difference')(-1e-5, 1e-5, reference_scale=1.)
    assert report['absolute_difference'] == pytest.approx(2e-5)
    assert report['relative_difference'] is None
    assert report['reference_scale'] == 1.


def test_physical_drag_follows_relative_air_velocity_not_reported_cd_sign():
    result = api('physical_quantities')({'CFx': -.5, 'CFy': .1, 'CFz': 0.,
        'CMx': 0., 'CMy': .2, 'CMz': 0.}, density=1., velocity=(-2.,0.,0.),
        area=3., length=4.)
    assert result['force_n'] == pytest.approx((-3., .6, 0.))
    assert result['drag_n'] == 3.
    assert result['drag_coefficient'] == .5
    assert result['moment_nm'] == pytest.approx((0., 4.8, 0.))


def test_force_projection_is_covariant_under_rigid_rotation():
    result = api('physical_quantities')({'CFx': 0., 'CFy': -.5, 'CFz': .1,
        'CMx': 0., 'CMy': 0., 'CMz': .2}, density=1., velocity=(0.,-2.,0.),
        area=3., length=4.)
    assert result['drag_n'] == 3.


def test_gci_recovers_hand_derived_second_order_sequence():
    result = api('grid_convergence')([1.,2.,4.], [1.01,1.04,1.16])
    assert result['applicable']
    assert result['observed_order'] == pytest.approx(2.)
    assert result['extrapolated_value'] == pytest.approx(1.)
    assert result['fine_uncertainty_abs'] == pytest.approx(.0125)
    assert result['asymptotic_ratio'] == pytest.approx(1.)


@pytest.mark.parametrize('h,q', [([1.,1.05,1.1],[1.,2.,3.]),
    ([1.,2.,4.],[1.,2.,1.]), ([1.,2.,4.],[1.,1.,1.])])
def test_gci_declines_insufficient_refinement_oscillation_or_constant_data(h,q):
    result = api('grid_convergence')(h,q)
    assert not result['applicable']
    assert result['fine_uncertainty_abs'] is None


def test_comparison_does_not_resolve_overlapping_uncertainty_bands():
    assert api('compare_designs')(1.,.1,1.15,.1)['distinguishable'] is False
    assert api('compare_designs')(1.,.1,1.3,.1)['distinguishable'] is True
    assert api('compare_designs')(1.,None,1.3,.1)['distinguishable'] is None


def test_native_checkpoints_preserve_equations_and_require_uniform_cold_start():
    checkpoint_config = api('checkpoint_config')
    config = checkpoint_config('ITER= 3000\nMAX_UPDATE_SST= 1e10\n'
        'MUSCL_FLOW= YES\nOUTPUT_FILES= (PARAVIEW, SURFACE_PARAVIEW)\n'
        'OUTPUT_WRT_FREQ= 3000\nVOLUME_OUTPUT= (COORDINATES, SOLUTION)\n', iterations=6000)
    assert 'MAX_UPDATE_SST= 1e10' in config
    assert 'ITER= 6000' in config
    assert 'RESTART_SOL= NO' in config
    assert 'WRT_VOLUME_OVERWRITE= NO' in config
    assert 'OUTPUT_WRT_FREQ= 1000' in config
    assert 'CONV_STARTITER= 6001' in config
    assert 'RESTART' in config
    with pytest.raises(ValueError, match='reinicio'):
        checkpoint_config('RESTART_SOL= YES\nITER= 3000', iterations=6000)


def test_nonuniform_gci_uses_actual_refinement_ratios():
    result = api('grid_convergence')([1.,1.5,2.], [1.01,1.0225,1.04])
    assert result['observed_order'] == pytest.approx(2.)
    assert result['extrapolated_value'] == pytest.approx(1.)


def test_node_correspondence_accounts_for_float32_output_without_healing():
    points = np.array([[.0860754326, -.002407917, -.0373612829], [0.,0.,0.]])
    solver = points.astype(np.float32)
    match = api('match_solver_nodes')(points, solver)
    assert match.tolist() == [0,1]
    bad = solver.astype(float); bad[0,0] += 1e-4
    with pytest.raises(ValueError, match='correspondencia'):
        api('match_solver_nodes')(points,bad)


def test_unknown_duplicate_node_correspondence_is_not_arbitrarily_assigned():
    with pytest.raises(ValueError, match='correspondencia'):
        api('match_solver_nodes')(np.array([[0.,0.,0.],[0.,0.,0.]]),np.array([[0.,0.,0.]]))


def test_missing_uncertainty_cannot_be_interpreted_as_zero():
    result = api('iteration_assessment')(iteration_variation=.01, grid_uncertainty=None)
    assert result['status'] == 'inconclusive'
    assert result['physical_validation'] is False
    assert api('iteration_assessment')(iteration_variation=.01,grid_uncertainty=.2)['status'] == 'iteration-small-relative-to-grid'
    assert api('iteration_assessment')(iteration_variation=.1,grid_uncertainty=.2)['status'] == 'iteration-not-negligible'


def test_area_weighted_wall_report_does_not_confuse_marker_area_with_node_count():
    points=np.array([[0.,0,0],[2.,0,0],[0,1.,0],[0.,0,1.],[1.,0,1.],[0,1.,1.]])
    result=api('wall_statistics')(points,np.array([[0,1,2],[3,4,5]]),
        np.array(['rocket','canard_1']),np.array([1.,1.,1.,10.,10.,10.]))
    assert result['rocket']['area_m2'] == 1.
    assert result['rocket']['yplus_area_mean'] == 1.
    assert result['canard_1']['area_m2'] == .5
    assert result['canard_1']['yplus_area_mean'] == 10.
    assert result['all_walls']['yplus_area_mean'] == 4.


def test_retrospective_report_does_not_rewrite_legacy_case_or_accept_missing_audits(tmp_path):
    import json
    (tmp_path/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,
        inlet_velocity_body_mps=[-2.,0.,0.], ref_area_m2=3., ref_length_m=4.,
        geometry={}, center_of_gravity_body_m=[0.,0.,0.])))
    (tmp_path/'config.cfg').write_text('MUSCL_FLOW= YES\nINC_NONDIM= DIMENSIONAL\n')
    (tmp_path/'history.csv').write_text('Inner_Iter,CFx,CFy,CFz,CMx,CMy,CMz,rms[w]\n'
        '0,-0.5,0.1,0,0,0.2,0,-4\n1,-0.5,0.1,0,0,0.2,0,-4\n')
    (tmp_path/'repro_report.json').write_text('{"converged":false}')
    before={p.name:p.read_bytes() for p in tmp_path.iterdir()}
    result=api('read_case_diagnostics')(tmp_path,window=1,include_fields=False)
    assert result['final_physical_quantities']['drag_n'] == 3.
    assert result['configuration']['flow_order'] == 2
    assert result['configuration']['turbulence_order'] == 1
    assert result['legacy_converged'] is False
    assert result['geometry_mesh_checks_complete'] is False
    assert result['qualification'] == 'inconclusive'
    assert {p.name:p.read_bytes() for p in tmp_path.iterdir()} == before


def test_report_checks_volume_fields_not_just_surface_fields(tmp_path):
    import json
    import pyvista as pv
    (tmp_path/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,
        inlet_velocity_body_mps=[-2.,0.,0.],ref_area_m2=3.,ref_length_m=4.,geometry={})))
    (tmp_path/'config.cfg').write_text('MUSCL_FLOW= YES\n')
    (tmp_path/'history.csv').write_text('CFx,CFy,CFz,CMx,CMy,CMz\n-.5,0,0,0,0,0\n')
    grid=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],np.eye(4,3))
    grid['Pressure']=[0.,1.,2.,3.]; grid.save(tmp_path/'surface.vtu')
    assert api('read_case_diagnostics')(tmp_path,window=1)['fields_finite'] is None
    grid['Omega']=[1.,2.,3.,np.nan]; grid.save(tmp_path/'flow.vtu')
    with pytest.raises(ValueError,match='finito'):
        api('read_case_diagnostics')(tmp_path,window=1)


def test_physical_quantities_reject_nonfinite_force_even_when_references_are_valid():
    with pytest.raises(ValueError,match='finito'):
        api('physical_quantities')({'CFx':math.nan,'CFy':0.,'CFz':0.,'CMx':0.,'CMy':0.,'CMz':0.},
            density=1.,velocity=(-2.,0.,0.),area=3.,length=4.)


def test_wall_normal_probe_moves_only_interior_nodes_and_preserves_all_boundaries():
    points=np.array([[0.,0,0],[1.,0,0],[0.,1,0],[0.,0,1],[.25,.25,.25]])
    triangles=np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    moved=api('compress_wall_normal')(points,triangles,np.array(['rocket']*4),factor=.5,band_m=10.)
    assert np.array_equal(moved[:4],points[:4])
    assert moved[4] == pytest.approx([7/24,7/24,7/24])
    assert np.array_equal(points[4], [.25,.25,.25])


def test_read_only_mesh_flags_without_hash_bound_input_audit_are_not_complete(tmp_path):
    import json
    (tmp_path/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,
        inlet_velocity_body_mps=[-2.,0.,0.],ref_area_m2=3.,ref_length_m=4.,geometry={})))
    (tmp_path/'config.cfg').write_text('MUSCL_FLOW= YES\n')
    (tmp_path/'history.csv').write_text('CFx,CFy,CFz,CMx,CMy,CMz\n-.5,0,0,0,0,0\n')
    (tmp_path/'mesh.su2').write_text('not audited')
    (tmp_path/'mesh_audit.json').write_text('{"valid":true,"min_sicn":0.1}')
    (tmp_path/'surface_frontier_audit.json').write_text('{"valid":true,"intersection_scan_complete":true}')
    assert api('read_case_diagnostics')(tmp_path,window=1,include_fields=False)['geometry_mesh_checks_complete'] is False


def test_diagnostic_domain_padding_preserves_default_and_validates_explicit_override():
    from app.services import su2_step
    pad=getattr(su2_step,'diagnostic_domain_padding',None)
    assert callable(pad), 'Falta el control explícito del dominio diagnóstico'
    assert pad(.9,{}) == pytest.approx(2.7)
    assert pad(.9,{'mesh_diagnostics':{'domain_padding_lengths':6}}) == pytest.approx(5.4)
    assert pad(.1,{}) == .5
    with pytest.raises(ValueError): pad(.9,{'mesh_diagnostics':{'domain_padding_lengths':float('nan')}})


def test_systematic_mesher_control_actually_refines_cad_cylinder_and_restores_hooks():
    import gmsh
    context=api('diagnostic_mesher_context')
    def count(scale):
        gmsh.initialize()
        original_set=gmsh.option.setNumber
        try:
            gmsh.option.setNumber('General.Terminal',0)
            gmsh.model.occ.addCylinder(0,0,0,0,0,2,1); gmsh.model.occ.synchronize()
            with context(scale):
                gmsh.option.setNumber('Mesh.MinimumCirclePoints',24)
                gmsh.model.mesh.setSizeCallback(lambda dim,tag,x,y,z,lc: min(lc,.4))
                gmsh.model.mesh.generate(2)
                triangles=sum(len(ids) for ids in gmsh.model.mesh.getElements(2)[1])
            assert gmsh.option.setNumber is original_set
            return triangles
        finally:
            gmsh.model.mesh.removeSizeCallback(); gmsh.finalize()
    assert count(.5)>count(1.)


def test_checkpoint_field_change_aligns_nodes_and_reports_weighted_physical_difference(tmp_path):
    import pyvista as pv
    points=np.array([[0.,0,0],[1.,0,0],[0.,1,0],[0.,0,1]])
    a=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],points)
    a['Pressure']=[0.,1.,2.,3.]; a['Velocity']=np.column_stack(([1.,2.,3.,4.],np.zeros((4,2))))
    a.save(tmp_path/'a.vtu')
    b=pv.UnstructuredGrid([4,1,0,2,3],[pv.CellType.TETRA],points[[1,0,2,3]])
    b['Pressure']=[2.,1.,3.,4.]; b['Velocity']=a['Velocity'][[1,0,2,3]]+[1.,0.,0.]
    b.save(tmp_path/'b.vtu')
    result=api('checkpoint_field_difference')(tmp_path/'a.vtu',tmp_path/'b.vtu')
    assert result['Pressure']['volume_weighted_l2_change'] == pytest.approx(1.)
    assert result['Velocity']['volume_weighted_l2_change'] == pytest.approx(1.)
    assert result['Omega'] is None
    assert result['physical_validation'] is False


def test_checkpoint_comparison_rejects_different_node_sets_before_indexing(tmp_path):
    import pyvista as pv
    points=np.array([[0.,0,0],[1.,0,0],[0.,1,0],[0.,0,1]])
    a=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],points); a.save(tmp_path/'a.vtu')
    b=pv.UnstructuredGrid([4,1,2,3,4],[pv.CellType.TETRA],np.vstack(([10.,10.,10.],points)))
    b.save(tmp_path/'b.vtu')
    with pytest.raises(ValueError,match='misma malla'):
        api('checkpoint_field_difference')(tmp_path/'a.vtu',tmp_path/'b.vtu')


def test_control_configuration_rejects_wrong_velocity_before_dimensional_reporting():
    audit=dict(air_density_kg_m3=1.22501226599,inlet_velocity_body_mps=[-20.,0.,0.],
        ref_area_m2=.00636172512352,ref_length_m=.902,center_of_gravity_body_m=[0.,0.,0.],
        temperature_k=288.15,turbulence_intensity_mps=0.)
    config='''SOLVER= INC_RANS
KIND_TURB_MODEL= SST
SYSTEM_MEASUREMENTS= SI
MESH_FILENAME= mesh.su2
MESH_FORMAT= SU2
TIME_DOMAIN= NO
INC_NONDIM= DIMENSIONAL
INC_DENSITY_INIT= 1.22501226599
INC_VELOCITY_INIT= (-20, 0, 0)
MU_CONSTANT= 1.78929762604e-05
VISCOSITY_MODEL= CONSTANT_VISCOSITY
REF_AREA= .00636172512352
REF_LENGTH= .902
REF_ORIGIN_MOMENT_X= 0
REF_ORIGIN_MOMENT_Y= 0
REF_ORIGIN_MOMENT_Z= 0
MARKER_HEATFLUX= (rocket,0,canard_1,0,canard_2,0,canard_3,0,canard_4,0)
MARKER_FAR= (farfield)
MARKER_MONITORING= (rocket,canard_1,canard_2,canard_3,canard_4)
FREESTREAM_TURBULENCEINTENSITY= .001
'''
    assert api('require_neutral_configuration')(config,audit) is None
    with pytest.raises(ValueError,match='configuración'):
        api('require_neutral_configuration')(config.replace('(-20, 0, 0)','(-10, 0, 0)'),audit)
    with pytest.raises(ValueError,match='configuración'):
        api('require_neutral_configuration')(config.replace('REF_AREA= .00636172512352','REF_AREA= .012'),audit)


def test_retained_frontier_proof_requires_matching_retained_file_hash(tmp_path):
    p=tmp_path/'frontier.npz'; p.write_bytes(b'original evidence')
    proof=dict(valid=True,retained_frontier_match=None)
    with pytest.raises(ValueError,match='frontera'):
        api('require_retained_frontier')(proof,p)
    import hashlib
    proof.update(retained_frontier_match=True,retained_frontier_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    assert api('require_retained_frontier')(proof,p) is None
    p.write_bytes(b'changed evidence')
    with pytest.raises(ValueError,match='frontera'):
        api('require_retained_frontier')(proof,p)


def test_new_mesh_elapsed_cost_is_deducted_from_whole_case_limit():
    assert api('remaining_case_budget')(350.) == 1450.
    assert api('remaining_case_budget')(1800.) == 0.
    with pytest.raises(ValueError): api('remaining_case_budget')(float('nan'))


def test_two_geometry_only_outputs_are_not_complete_finite_sst_fields(tmp_path):
    import json
    import pyvista as pv
    (tmp_path/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,
        inlet_velocity_body_mps=[-2.,0.,0.],ref_area_m2=3.,ref_length_m=4.,geometry={})))
    (tmp_path/'config.cfg').write_text('MUSCL_FLOW= YES\n')
    (tmp_path/'history.csv').write_text('CFx,CFy,CFz,CMx,CMy,CMz\n-.5,0,0,0,0,0\n')
    grid=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],np.eye(4,3))
    grid.save(tmp_path/'flow.vtu'); grid.save(tmp_path/'surface.vtu')
    report=api('read_case_diagnostics')(tmp_path,window=1)
    assert report['fields_finite'] is None
    assert 'Omega' in report['missing_required_fields']['volume']


def test_explicit_first_order_turbulence_can_be_changed_without_duplicate_keys():
    text=api('set_diagnostic_configuration')('MUSCL_TURB= NO\nITER= 3000\n',muscl_turb=True)
    assert text.count('MUSCL_TURB=') == 1
    assert 'MUSCL_TURB= YES' in text


def test_negative_tetrahedral_volume_is_not_used_as_positive_field_weight(tmp_path):
    import pyvista as pv
    points=np.array([[0.,0,0],[1.,0,0],[0.,1,0],[0.,0,1]])
    grid=pv.UnstructuredGrid([4,0,1,2,3,4,0,1,2,3,4,1,0,2,3],[pv.CellType.TETRA]*3,points)
    grid['Pressure']=[0.,1.,2.,3.]; grid.save(tmp_path/'a.vtu'); grid.save(tmp_path/'b.vtu')
    with pytest.raises(ValueError,match='volumen'):
        api('checkpoint_field_difference')(tmp_path/'a.vtu',tmp_path/'b.vtu')


def test_mesh_cancellation_persists_current_case_and_campaign_summary(tmp_path,monkeypatch,capfd):
    import hashlib
    import importlib.util
    import json
    import sys
    from pathlib import Path
    spec=importlib.util.spec_from_file_location('mesh_sufficiency',Path(__file__).resolve().parents[2]/'scripts/mesh_su2_sufficiency.py')
    runner=importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
    source=tmp_path/'source.step'; source.write_text('external mesher is interrupted before reading this fixture')
    origin=tmp_path/'origin'; origin.mkdir()
    original=dict(case_name='fixture',mode='steady',speed_mps=20,alpha_deg=0,beta_deg=0,
        rain_rate_mm_h=0,canard_deg=[0.,0.,0.,0.],use_multiphase=False,geometry={})
    (origin/'laboratory.json').write_text(json.dumps(original)); (origin/'config.cfg').write_text('SOLVER= INC_RANS\n')
    monkeypatch.setattr(runner,'ROOT',tmp_path); monkeypatch.setattr(runner,'SOURCE',source)
    monkeypatch.setattr(runner,'SOURCE_HASH',hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(runner,'ORIGIN',origin)
    def interrupted(*args,**kwargs): raise KeyboardInterrupt()
    monkeypatch.setattr(runner.su2_runtime,'supervise',interrupted)
    monkeypatch.setattr(sys,'argv',['mesh_su2_sufficiency.py','meshes','--scales','1','--prefix','cancel-probe'])
    with capfd.disabled(),pytest.raises((KeyboardInterrupt,SystemExit)):
        runner.main()
    executions=list((tmp_path/'out/cfd').glob('cancel-probe-*/execution.json'))
    assert len(executions)==1
    assert json.loads(executions[0].read_text())['status']=='cancelled'
    summaries=list((tmp_path/'out/cfd').glob('cancel-probe-meshes-*.json'))
    assert len(summaries)==1
    assert json.loads(summaries[0].read_text())[0]['status']=='cancelled'
