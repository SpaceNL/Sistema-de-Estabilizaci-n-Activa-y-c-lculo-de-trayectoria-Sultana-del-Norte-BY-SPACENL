"""Contracts that catch lost settings, reversed inflow and fabricated outputs."""
from dataclasses import replace
import json
import pytest

from app.services import cfd_experiments as experiments
from app.services.cfd_contract import CfdCaseRequest
from app.services.su2_case import su2_config


def base(**changes):
    return replace(CfdCaseRequest('manual', 'steady', 20, 0, 0, 0, (0, 0, 0, 0), False), **changes)


def test_manual_airflow_hits_nose_and_angles_keep_signs():
    assert experiments.manual_inlet(20, 0, 0) == pytest.approx((-20, 0, 0))
    assert experiments.manual_inlet(20, 30, 0) == pytest.approx((-17.3205080757, 0, 10))
    assert experiments.manual_inlet(20, 0, 30) == pytest.approx((-17.3205080757, -10, 0))


def test_incompressible_coefficient_basis_matches_explicit_incoming_velocity():
    config = su2_config(base(inlet_velocity_schedule=((0., -20., 0., 0.),)))
    assert 'AOA= 180' in config
    assert 'SIDESLIP_ANGLE= 0' in config


def test_order_is_explicit_and_defaults_to_second():
    assert 'MUSCL_FLOW= YES' in su2_config(base())
    assert 'MUSCL_FLOW= NO' in su2_config(base(flow_order=1))
    with pytest.raises(ValueError):
        experiments.validate_case(base(flow_order=3))


def test_sweep_changes_only_one_canard_and_updates_manual_inflow():
    cases = experiments.sweep_cases(base(canard_deg=(1, 2, 3, 4)), 'C1', [-5, 0, 5])
    assert [r.canard_deg for r in cases] == [(-5, 2, 3, 4), (0, 2, 3, 4), (5, 2, 3, 4)]
    assert len({r.case_name for r in cases}) == 3
    assert [r.speed_mps for r in cases] == [20, 20, 20]
    cases = experiments.sweep_cases(base(), 'speed_mps', [10, 30])
    assert [r.inlet_velocity_schedule for r in cases] == [((0., -10., 0., 0.),), ((0., -30., 0., 0.),)]


def test_persistence_roundtrip_has_no_five_case_requirement(tmp_path):
    cases = [base(flow_order=1, cores=2, memory_gb=5, canard_deg=(-5, 0, 3, 0),
                  temperature_k=290, pressure_pa=95000, humidity_ratio=.4,
                  center_of_gravity_body_m=(.12, -.02, .01)), base(case_name='otro')]
    path = tmp_path / 'cases.json'
    experiments.save_cases(path, cases, selected=[False, True])
    loaded, selected = experiments.load_cases(path)
    assert loaded == tuple(cases)
    assert selected == (False, True)
    old = json.loads(path.read_text()); del old['cases'][0]['flow_order']
    path.write_text(json.dumps(old))
    assert experiments.load_cases(path)[0][0].flow_order == 2


@pytest.mark.parametrize('changes', [dict(canard_deg=(16, 0, 0, 0)), dict(wall_time_limit_s=1801),
                                      dict(mesh_size_m=float('nan')), dict(cores=1.5)])
def test_invalid_case_rejected_before_save(tmp_path, changes):
    with pytest.raises(ValueError):
        experiments.save_cases(tmp_path / 'bad.json', [base(**changes)])
    assert not (tmp_path / 'bad.json').exists()


def test_sweep_rejects_flight_inflow_and_invalid_or_empty_values():
    with pytest.raises(ValueError):
        experiments.sweep_cases(base(mode='snapshot'), 'speed_mps', [10])
    with pytest.raises(ValueError):
        experiments.sweep_cases(base(), 'C1', [])
    with pytest.raises(ValueError):
        experiments.sweep_cases(base(), 'C1', [20])


def test_components_are_read_from_su2_breakdown_not_total_force(tmp_path):
    from app.services.su2_case import force_components
    path = tmp_path / 'forces_breakdown.dat'
    path.write_text('Total CFx: -2 | Pressure (75%): -1.5 | Friction (25%): -.5 | Momentum (0%): 0\n'
                    'Total CFy: 1 | Pressure (80%): .8 | Friction (20%): .2 | Momentum (0%): 0\n'
                    'Total CFz: .4 | Pressure (50%): .2 | Friction (50%): .2 | Momentum (0%): 0\n')
    assert force_components(path, 2., (-4., 2., .8)) == ((-3., 1.6, .4), (-1., .4, .4))
    assert force_components(tmp_path / 'missing.dat', 2., (-4., 2., .8)) == (None, None)
    path.write_text(path.read_text().replace('-.5', 'nan'))
    with pytest.raises(ValueError):
        force_components(path, 2., (-4., 2., .8))


def test_comparison_reports_absent_components_as_unavailable_and_excludes_rejected(tmp_path):
    from app.services.cfd_contract import CfdResult
    good = CfdResult(tmp_path / 'aceptado', (1., 2., 3.), (0., .1, .2), 5., tmp_path / 'log', converged=True)
    bad = replace(good, case_dir=tmp_path / 'rechazado', converged=False)
    rows = experiments.comparison_rows([good, bad])
    assert len(rows) == 1
    assert rows[0]['F_viscosa_N_x'] == 'no disponible'
    assert rows[0]['CD'] == 'no disponible'
    experiments.export_comparison(tmp_path / 'comparison.csv', [good, bad])
    assert 'rechazado' not in (tmp_path / 'comparison.csv').read_text(encoding='utf-8-sig')


def test_sst_stabilization_requires_explicit_first_order_and_counts_all_iterations():
    with pytest.raises(ValueError):
        experiments.validate_case(base(sst_warmup_iterations=750))
    with pytest.raises(ValueError):
        experiments.validate_case(base(flow_order=1, sst_warmup_iterations=1500))
    experiments.validate_case(base(flow_order=1, sst_warmup_iterations=750))


def test_restart_release_checks_stable_flow_and_preserves_warmup_evidence(tmp_path):
    from app.services.su2_case import prepare_sst_restart
    r = base(flow_order=1, solver_iterations=3000, sst_warmup_iterations=1500)
    (tmp_path / 'config.cfg').write_text(su2_config(r))
    (tmp_path / 'history.csv').write_text('rms[P],rms[U],rms[V],rms[W]\n-7,-7,-7,-7\n')
    (tmp_path / 'restart.dat').write_bytes(b'RESTART_TEST')
    prepare_sst_restart(tmp_path, r)
    cfg = (tmp_path / 'config.cfg').read_text()
    assert 'ITER= 1500' in cfg and 'MUSCL_FLOW= NO' in cfg
    assert 'MAX_UPDATE_SST= 1e10' in cfg and 'RESTART_SOL= YES' in cfg
    assert (tmp_path / 'warmup/history.csv').is_file()
    assert (tmp_path / 'warmup/config.cfg').is_file()
    assert (tmp_path / 'input_restart.dat').read_bytes() == b'RESTART_TEST'
    (tmp_path / 'history.csv').write_text('rms[P],rms[U],rms[V],rms[W]\n-3,-7,-7,-7\n')
    with pytest.raises(ValueError, match='flujo'):
        prepare_sst_restart(tmp_path, r)


def test_normalised_q_criterion_is_discoverable_by_integrated_viewer(tmp_path):
    import numpy as np
    import pyvista as pv
    from app.services.su2_case import normalise_field
    from app.ui.cfd_viewport import CfdViewport
    field = pv.Wavelet().cast_to_unstructured_grid()
    field['Velocity'] = np.tile((10., 0, 0), (field.n_points, 1)); field['Pressure'] = np.ones(field.n_points)
    field.save(tmp_path / 'raw.vtu')
    normalise_field(tmp_path / 'raw.vtu', tmp_path / 'volume.vtu',
                    dict(solver='INC_RANS', air_density_kg_m3=1.2))
    normalized = pv.read(tmp_path / 'volume.vtu')
    viewport = CfdViewport.__new__(CfdViewport); viewport._cfd_available_fields = {}
    viewport._discover_cfd_fields(normalized)
    assert 'q_criterion' in viewport._cfd_available_fields


@pytest.mark.parametrize('data', [None, [], dict(schema='sultana.cfd-cases', version=1, cases=[None]),
                                dict(schema='sultana.cfd-cases', version=1, cases=[{'case_name': None}])])
def test_malformed_json_is_rejected_as_validation_error(tmp_path, data):
    path = tmp_path / 'malformed.json'; path.write_text(json.dumps(data))
    with pytest.raises(ValueError): experiments.load_cases(path)
