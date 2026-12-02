from dataclasses import replace
import json
from pathlib import Path
import threading

import numpy as np
import pyvista as pv
import pytest

from app.services.cfd import CfdCaseRequest, CfdRunFailure, prepare_case, parse_result, run_case


def request(**changes):
    return replace(CfdCaseRequest('su2-test', 'snapshot', 30, 3, -2, 0, (5, -5, 2, -2), False, cores=1), **changes)


def test_case_generates_su2_config_and_preserves_signed_velocity_and_cg(tmp_path):
    case = prepare_case(tmp_path, request(inlet_velocity_schedule=((0, -20, 4, -3),), center_of_gravity_body_m=(.12, 0, 0)))
    cfg = (case / 'config.cfg').read_text()
    assert 'SOLVER= INC_RANS' in cfg
    assert 'INC_VELOCITY_INIT= (-20, 4, -3)' in cfg
    assert 'REF_ORIGIN_MOMENT_X= 0.12' in cfg
    audit = json.loads((case / 'laboratory.json').read_text())
    assert audit['backend'] == 'SU2'
    assert audit['canard_deg'] == [5, -5, 2, -2]
    assert (case / 'geometry/source.step').is_file()


@pytest.mark.parametrize('changes', [dict(mode='transient'), dict(use_multiphase=True), dict(speed_mps=float('nan'))])
def test_unsupported_or_nonfinite_physics_fails_before_creating_case(tmp_path, changes):
    with pytest.raises(ValueError):
        prepare_case(tmp_path, request(**changes))
    assert not (tmp_path / 'out/cfd').exists()


def test_missing_su2_never_returns_algebraic_fallback(tmp_path, monkeypatch):
    from app.services import su2_runtime
    case = prepare_case(tmp_path, request())
    monkeypatch.setattr(su2_runtime, 'find_runtime', lambda root=None: None)
    with pytest.raises(CfdRunFailure, match='SU2'):
        run_case(case, request(), lambda line: None, threading.Event())


@pytest.mark.parametrize("zero_flow", [True, False])
def test_preflight_failure_preserves_log_and_execution_without_starting_mesh(tmp_path, monkeypatch, zero_flow):
    from app.services import su2_runtime
    r = request(speed_mps=0 if zero_flow else 30, cores=1 if zero_flow else 2)
    case = prepare_case(tmp_path, r)
    monkeypatch.setattr(su2_runtime, "find_runtime", lambda root=None: su2_runtime.Su2Runtime("native", "SU2_CFD"))
    monkeypatch.setattr(su2_runtime, "supervise", lambda *args: pytest.fail("preflight started a child"))
    with pytest.raises(CfdRunFailure):
        run_case(case, r, lambda line: None, threading.Event())
    assert (case / "run.log").read_text(encoding="utf-8").strip()
    assert json.loads((case / "execution.json").read_text())["status"] == "failed"


def converged_fixture_case(tmp_path):
    case = prepare_case(tmp_path, request(inlet_velocity_schedule=((0, 10, 0, 0),)))
    audit = json.loads((case / 'laboratory.json').read_text())
    audit.update(air_density_kg_m3=1.2, ref_area_m2=.01, ref_length_m=.9)
    audit['geometry']['sha256'] = 'fixture-geometry-hash'
    (case / 'laboratory.json').write_text(json.dumps(audit))
    (case / 'history.csv').write_text('"Inner_Iter","CFx","CFy","CFz","CMx","CMy","CMz","rms[P]","rms[U]","rms[V]","rms[W]","rms[k]","rms[w]"\n' + ''.join(f'{i},2,-1,0.5,1,2,-3,-7,-7,-7,-7,-7,-7\n' for i in range(10)))
    field = pv.Wavelet().cast_to_unstructured_grid()
    field['Velocity'] = np.tile((10., 0, 0), (field.n_points, 1))
    field['Pressure'] = np.full(field.n_points, 123.)
    field.save(case / 'flow.vtu')
    (case / 'mesh_audit.json').write_text(json.dumps({'valid': True, 'cells': 100, 'min_sicn': .1}))
    (case / 'execution.json').write_text(json.dumps({'status': 'completed', 'solver_returncode': 0}))
    (case / 'surface_frontier_audit.json').write_text(json.dumps({'valid': True, 'intersection_scan_complete': True}))
    return case


def test_result_converts_coefficients_to_newtons_and_moments_and_pressure(tmp_path):
    case = converged_fixture_case(tmp_path)
    result = parse_result(case)
    assert result.force_n == pytest.approx((1.2, -.6, .3))
    assert result.moment_nm == pytest.approx((.54, 1.08, -1.62))
    assert result.pressure_pa == pytest.approx(123)
    assert result.converged
    assert result.is_su2
    assert result.frames[0].canard_deg == (5, -5, 2, -2)
    assert 'U' in pv.read(result.vtk_path).array_names


def test_unconverged_equation_exposes_actual_residual_and_preserves_rejection(tmp_path):
    case = converged_fixture_case(tmp_path)
    history = case / 'history.csv'
    history.write_text(history.read_text().replace('-7,-7,-7,-7,-7,-7', '-7,-7,-7,-7,-7,-2.14966'))
    result = parse_result(case)
    assert not result.converged
    assert 'rms[w]' in result.convergence_reason
    assert '7.085' in result.convergence_reason
    assert '1e-06' in result.convergence_reason
    diagnostic = json.loads((case / 'convergence_diagnostics.json').read_text())
    assert diagnostic['accepted'] is False
    assert diagnostic['residuals']['rms[w]']['required'] is True
    assert diagnostic['residuals']['rms[w]']['value'] == pytest.approx(.007085003)
    assert diagnostic['residuals']['rms[P]']['passed'] is True


def test_missing_turbulence_residual_is_reported_as_missing_not_zero(tmp_path):
    case = converged_fixture_case(tmp_path)
    history = case / 'history.csv'
    history.write_text(history.read_text().replace('rms[w]', 'unused'))
    result = parse_result(case)
    assert not result.converged
    assert 'rms[w]' in result.convergence_reason
    diagnostic = json.loads((case / 'convergence_diagnostics.json').read_text())
    assert diagnostic['residuals']['rms[w]']['value'] is None
    assert diagnostic['residuals']['rms[w]']['passed'] is False


def test_numerical_rejection_preserves_successful_solver_execution(tmp_path, monkeypatch):
    from dataclasses import asdict
    from app.services import su2_runtime, su2_case
    case = converged_fixture_case(tmp_path)
    history = case / 'history.csv'
    history.write_text(history.read_text().replace('-7,-7,-7,-7,-7,-7', '-7,-7,-7,-7,-7,-2.14966'))
    runtime = su2_runtime.Su2Runtime('native', 'SU2_CFD.exe', parallelism='openmp')
    monkeypatch.setattr(su2_runtime, 'find_runtime', lambda root=None: runtime)
    # External processes alone are replaced. The runner, parser, finite-field
    # checks, convergence decision and execution/audit writes are real.
    monkeypatch.setattr(su2_runtime, 'supervise', lambda *args: None)
    def finalize(case, action, *args):
        assert action == 'finalize'
        result = parse_result(case)
        (case / 'postprocessed_result.json').write_text(json.dumps(asdict(result), default=str))
    monkeypatch.setattr(su2_case, 'supervise_postprocess', finalize)
    with pytest.raises(CfdRunFailure, match='convergencia'):
        run_case(case, request(), lambda line: None, threading.Event())
    execution = json.loads((case / 'execution.json').read_text())
    assert execution['status'] == 'completed'
    assert execution['solver_returncode'] == 0
    assert execution['acceptance_status'] == 'rejected'
    assert 'rms[w]' in execution['detail']
    reparsed = parse_result(case)
    assert not reparsed.converged
    assert 'solver no terminó' not in reparsed.convergence_reason


@pytest.mark.parametrize('field_name', ['Omega', 'Turb_Kin_Energy', 'Eddy_Viscosity'])
@pytest.mark.parametrize('bad_value', [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize('filename', ['flow.vtu', 'surface.vtu'])
def test_result_rejects_nonfinite_turbulence_even_with_finite_flow_and_converged_history(
        tmp_path, field_name, bad_value, filename):
    case = converged_fixture_case(tmp_path)
    field = pv.read(case / 'flow.vtu')
    values = np.ones(field.n_points)
    values[field.n_points // 2] = bad_value
    field[field_name] = values
    field.save(case / filename)
    with pytest.raises(ValueError, match='no finito'):
        parse_result(case)
    assert not (case / 'cfd_frames.json').exists()


def test_result_accepts_finite_turbulence_fields(tmp_path):
    case = converged_fixture_case(tmp_path)
    field = pv.read(case / 'flow.vtu')
    for name, value in [('Omega', 100.), ('Turb_Kin_Energy', 0.), ('Eddy_Viscosity', 1e-5)]:
        field[name] = np.full(field.n_points, value)
    field.save(case / 'flow.vtu')
    assert parse_result(case).converged


@pytest.mark.parametrize('packed', [False, True])
def test_normalisation_converts_exported_skin_coefficients_to_wall_stress(tmp_path, packed):
    from app.services.su2_case import normalise_field
    field = pv.Wavelet().cast_to_unstructured_grid()
    field['Velocity'] = np.tile((10., 0, 0), (field.n_points, 1)); field['Pressure'] = np.ones(field.n_points)
    if packed:
        field['Skin_Friction_Coefficient'] = np.tile((.01, -.02, 0.), (field.n_points, 1))
    else:
        for axis, value in zip('xyz', (.01, -.02, 0.)):
            field[f'Skin_Friction_Coefficient_{axis}'] = np.full(field.n_points, value)
    field.save(tmp_path / 'surface.vtu')
    normalise_field(tmp_path / 'surface.vtu', tmp_path / 'normal.vtu',
                    dict(pressure_pa=101325, solver='INC_RANS', air_density_kg_m3=1.2,
                         inlet_velocity_body_mps=(10, 0, 0)))
    values = pv.read(tmp_path / 'normal.vtu')['wallShearStress']
    assert values[0] == pytest.approx((.6, -1.2, 0.))


def test_normalisation_rejects_nonfinite_raw_cell_data_before_averaging(tmp_path):
    from app.services.su2_case import normalise_field
    field = pv.Wavelet().cast_to_unstructured_grid()
    field['Velocity'] = np.tile((10., 0, 0), (field.n_points, 1)); field['Pressure'] = np.ones(field.n_points)
    values = np.ones(field.n_cells); values[0] = np.nan; field.cell_data['diagnostic'] = values
    field.save(tmp_path / 'raw.vtu')
    with pytest.raises(ValueError, match='no finito'):
        normalise_field(tmp_path / 'raw.vtu', tmp_path / 'norm.vtu',
                        dict(pressure_pa=101325, solver='INC_RANS', air_density_kg_m3=1.2))


def sa_fixture_case(tmp_path):
    case = converged_fixture_case(tmp_path)
    config = case / 'config.cfg'
    config.write_text(config.read_text().replace('KIND_TURB_MODEL= SST', 'KIND_TURB_MODEL= SA'))
    history = case / 'history.csv'
    history.write_text(history.read_text().replace('"rms[k]","rms[w]"', '"rms[nu]"')
                       .replace('-7,-7,-7,-7,-7,-7', '-7,-7,-7,-7,-7'))
    field = pv.read(case / 'flow.vtu')
    field['Nu_Tilde'] = np.full(field.n_points, 1e-5)
    field.save(case / 'flow.vtu')
    return case


def test_explicit_sa_case_checks_its_own_equations_without_changing_sst_default(tmp_path):
    case = sa_fixture_case(tmp_path)
    result = parse_result(case)
    assert result.converged
    assert result.residual_ratio == pytest.approx(.1)
    assert 'SA' in result.note
    other = prepare_case(tmp_path, request(case_name='unchanged-default'))
    assert 'KIND_TURB_MODEL= SST' in (other / 'config.cfg').read_text()


@pytest.mark.parametrize('column', ['rms[P]', 'rms[U]', 'rms[V]', 'rms[W]', 'rms[nu]'])
def test_sa_rejects_each_unconverged_equation(tmp_path, column):
    import csv
    import io
    case = sa_fixture_case(tmp_path)
    history = case / 'history.csv'
    rows = list(csv.DictReader(io.StringIO(history.read_text())))
    for row in rows:
        row[column] = '-3'
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader(); writer.writerows(rows)
    history.write_text(stream.getvalue())
    result = parse_result(case)
    assert not result.converged
    assert 'residuos' in result.convergence_reason


def test_sa_rejects_missing_turbulence_field(tmp_path):
    case = sa_fixture_case(tmp_path)
    field = pv.read(case / 'flow.vtu')
    del field.point_data['Nu_Tilde']
    field.save(case / 'flow.vtu')
    assert not parse_result(case).converged


def test_unknown_turbulence_model_is_not_accepted_from_sst_history(tmp_path):
    case = converged_fixture_case(tmp_path)
    config = case / 'config.cfg'
    config.write_text(config.read_text().replace('KIND_TURB_MODEL= SST', 'KIND_TURB_MODEL= UNKNOWN'))
    assert not parse_result(case).converged


def test_exported_sa_bundle_names_actual_model(tmp_path):
    import zipfile
    from app.services.su2_case import export_result_bundle
    result = parse_result(sa_fixture_case(tmp_path))
    bundle = export_result_bundle(result, tmp_path / 'sa-result.zip')
    with zipfile.ZipFile(bundle) as archive:
        guide = archive.read('GUIA_DE_ANALISIS.md').decode('utf-8')
    assert 'RANS SA' in guide
    assert 'SST' not in guide


def test_result_rejects_nonfinite_derived_fields_from_finite_velocity(tmp_path):
    case = converged_fixture_case(tmp_path)
    field = pv.read(case / 'flow.vtu')
    x, y, z = np.asarray(field.points, dtype=float).T
    field['Velocity'] = np.column_stack((y, -x, z)) * 1e160
    assert np.isfinite(field['Velocity']).all()
    field.save(case / 'flow.vtu')
    with pytest.raises(ValueError, match='no finito'):
        parse_result(case)
    assert not (case / 'VTK/volume.vtu').exists()
    assert not (case / 'cfd_frames.json').exists()


@pytest.mark.parametrize('frontier', [None, {'valid': False, 'intersection_scan_complete': True},
                                    {'valid': True, 'intersection_scan_complete': False}])
def test_reopened_step_case_with_invalid_or_missing_frontier_is_not_accepted(tmp_path, frontier):
    case = converged_fixture_case(tmp_path)
    path = case / 'surface_frontier_audit.json'
    if frontier is None:
        path.unlink()
    else:
        path.write_text(json.dumps(frontier))
    result = parse_result(case)
    assert result.converged is False
    assert 'frontera' in result.convergence_reason


def test_old_solver_outputs_are_not_accepted_as_su2(tmp_path):
    (tmp_path / 'forces.csv').write_text('1 2 3 4 5 6')
    with pytest.raises(ValueError, match='SU2'):
        parse_result(tmp_path)


def test_compressible_config_preserves_reverse_flow_and_weather(tmp_path):
    case = prepare_case(tmp_path, request(inlet_velocity_schedule=((0, -200, 0, 0),), temperature_k=300, humidity_ratio=.8))
    config = (case / "config.cfg").read_text()
    assert "SOLVER= RANS" in config and "AOA= 180" in config
    assert "INIT_OPTION= TD_CONDITIONS" in config
    audit = json.loads((case / "laboratory.json").read_text())
    assert 1.1 < audit["air_density_kg_m3"] < 1.2
    assert audit["inlet_velocity_body_mps"] == [-200, 0, 0]


def test_custom_baked_stl_is_preserved_and_missing_surface_rejected(tmp_path):
    source = tmp_path / "custom.stl"
    pv.Sphere(radius=.1).save(source)
    case = prepare_case(tmp_path, request(rocket_stl_path=str(source)))
    assert (case / "geometry/rocket.stl").read_bytes() == source.read_bytes()
    with pytest.raises(ValueError, match="STL"):
        prepare_case(tmp_path, request(rocket_stl_path=str(tmp_path / "missing.stl")))
