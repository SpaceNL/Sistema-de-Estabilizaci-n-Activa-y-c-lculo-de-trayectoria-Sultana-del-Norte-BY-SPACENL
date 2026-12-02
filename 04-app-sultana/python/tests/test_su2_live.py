"""Real VTU/CSV tests: previews never promote a solver result."""
from dataclasses import replace
import importlib
import json

import numpy as np
import pyvista as pv
import pytest

from app.services.cfd_contract import CfdCaseRequest, _validate_request
from app.services.su2_case import su2_config


def live_module():
    return importlib.import_module('app.services.su2_live')


def test_stop_owns_reader_until_delayed_child_cleanup_has_finished(tmp_path):
    import threading
    import time
    monitor = live_module().LiveSnapshotMonitor(tmp_path, stage='main', started=time.monotonic())
    release = threading.Event()
    reader = threading.Thread(target=release.wait)
    monitor._thread = reader
    reader.start()
    timer = threading.Timer(2.25, release.set)
    timer.start()
    try:
        monitor.stop()
        assert not reader.is_alive(), 'onefile resources would be released before the reader exits'
    finally:
        release.set(); reader.join(); timer.join()


def request(**values):
    return CfdCaseRequest('live', 'steady', 20., 0., 0., 0., (0.,)*4, False, **values)


def fixture_case(path, *, iteration=250, invalid=False):
    path.mkdir(exist_ok=True)
    audit = dict(backend='SU2', solver='INC_RANS', pressure_pa=101325., air_density_kg_m3=1.2,
        inlet_velocity_body_mps=[-20., 0., 0.], ref_area_m2=.01, ref_length_m=.9,
        canard_deg=[0.]*4, center_of_gravity_body_m=[0.]*3, geometry={'format': 'step'})
    (path/'laboratory.json').write_text(json.dumps(audit))
    (path/'mesh_audit.json').write_text(json.dumps({'valid': True, 'min_sicn': .1}))
    (path/'surface_frontier_audit.json').write_text(json.dumps({'valid': True, 'intersection_scan_complete': True}))
    (path/'history.csv').write_text('Inner_Iter,CFx,CFy,CFz,CMx,CMy,CMz,rms[w]\n'
        f'{iteration},-2,1,.5,1,2,3,-4\n{iteration+10},-3,1,.5,1,2,3,-4\n')
    grid = pv.UnstructuredGrid(np.array([4, 0, 1, 2, 3]), [pv.CellType.TETRA],
                              np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]))
    grid['Velocity'] = np.tile((-20., 0., 0.), (4, 1))
    grid['Pressure'] = np.full(4, np.nan if invalid else 12.)
    grid['Turb_Kin_Energy'] = np.full(4, .01)
    grid['Omega'] = np.full(4, 5.)
    grid.save(path/f'flow_{iteration:06d}.vtu')
    grid.extract_surface().cast_to_unstructured_grid().save(path/f'surface_{iteration:06d}.vtu')
    return audit


def test_live_config_is_opt_in_and_retains_numbered_outputs():
    old = su2_config(request())
    assert 'OUTPUT_WRT_FREQ= 1500' in old
    configured = replace(request(), live_preview=True, live_write_interval=250)
    cfg = su2_config(configured)
    assert 'OUTPUT_WRT_FREQ= 250' in cfg
    assert 'WRT_VOLUME_OVERWRITE= NO' in cfg
    assert 'WRT_SURFACE_OVERWRITE= NO' in cfg
    assert 'TIME_DOMAIN= NO' in cfg
    for value in (0, True, 1.5):
        with pytest.raises(ValueError):
            _validate_request(replace(configured, live_write_interval=value))


def test_poll_waits_for_stable_files_then_publishes_real_fields_and_matching_loads(tmp_path):
    mod = live_module()
    fixture_case(tmp_path)
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    assert monitor.poll(now=1.) is None
    snapshot = monitor.poll(now=2.)
    assert snapshot.iteration == 250
    assert snapshot.physical_time_s is None
    assert snapshot.provisional is True
    assert snapshot.loads_iteration == 250
    assert snapshot.force_n == pytest.approx((-4.8, 2.4, 1.2))
    assert snapshot.moment_nm == pytest.approx((2.16, 4.32, 6.48))
    assert 'Q' in snapshot.available_fields
    assert pv.read(snapshot.vtk_path)['pressure_pa'][0] == 12.
    assert monitor.poll(now=3.) is None
    assert not (tmp_path/'execution.json').exists()
    assert not (tmp_path/'cfd_frames.json').exists()


def test_native_su2_padded_quoted_header_preserves_loads_and_both_w_residuals(tmp_path):
    mod = live_module()
    fixture_case(tmp_path)
    (tmp_path/'history.csv').write_text(
        '"Time_Iter","Outer_Iter","Inner_Iter",    "CFx"    ,    "CFy"    ,    "CFz"    ,'
        '    "CMx"    ,    "CMy"    ,    "CMz"    ,    "rms[W]"    ,    "rms[w]"    \n'
        '0,0,250,-2,1,.5,1,2,3,-6,-4\n')
    snapshot = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.).poll(final=True)
    assert snapshot.force_n == pytest.approx((-4.8, 2.4, 1.2))
    assert snapshot.moment_nm == pytest.approx((2.16, 4.32, 6.48))
    assert dict(snapshot.residuals) == {'rms[W]': -6., 'rms[w]': -4.}


@pytest.mark.parametrize('problem', ['nonfinite', 'incomplete', 'missing_turbulence', 'bad_frontier', 'surface_nan'])
def test_invalid_or_incomplete_preview_is_not_published(tmp_path, problem):
    mod = live_module()
    fixture_case(tmp_path, invalid=problem == 'nonfinite')
    raw = tmp_path/'flow_000250.vtu'
    if problem == 'incomplete':
        raw.write_bytes(b'<VTKFile>incomplete')
    if problem == 'missing_turbulence':
        grid = pv.read(raw)
        del grid.point_data['Omega']
        grid.save(raw)
    if problem == 'bad_frontier':
        (tmp_path/'surface_frontier_audit.json').write_text('{"valid":true,"intersection_scan_complete":false}')
    if problem == 'surface_nan':
        surface = pv.read(tmp_path/'surface_000250.vtu')
        surface.points[0, 0] = np.nan
        surface.save(tmp_path/'surface_000250.vtu')
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    assert monitor.poll(now=1.) is None
    assert monitor.poll(now=2.) is None
    assert not (tmp_path/'live/main/000250/snapshot.json').exists()


def test_preview_selects_latest_complete_pair_and_retries_partial_newer_files(tmp_path):
    mod = live_module()
    fixture_case(tmp_path, iteration=250)
    fixture_case(tmp_path, iteration=500)
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    monitor.poll(now=1.)
    assert monitor.poll(now=2.).iteration == 500
    fixture_case(tmp_path, iteration=750)
    monitor.poll(now=3.)
    assert monitor.poll(now=4.).iteration == 750


@pytest.mark.parametrize('quality', [float('nan'), float('inf'), -float('inf')])
def test_nonfinite_mesh_quality_does_not_enter_snapshot_reader(tmp_path, monkeypatch, quality):
    mod = live_module()
    fixture_case(tmp_path)
    (tmp_path/'mesh_audit.json').write_text(json.dumps({'valid': True, 'min_sicn': quality}))
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    def unexpected_reader(*args):
        pytest.fail('Invalid mesh quality must be rejected before starting a reader')
    monkeypatch.setattr(monitor, '_prepare', unexpected_reader)
    assert monitor.poll(now=1., final=True) is None


def test_missing_loads_are_unavailable_not_zero_and_cancel_stops_publication(tmp_path):
    mod = live_module()
    fixture_case(tmp_path)
    (tmp_path/'history.csv').write_text('Inner_Iter,CFx\n250,-2\n')
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='warmup', started=0.)
    monitor.poll(now=1.)
    snapshot = monitor.poll(now=2.)
    assert snapshot.force_n is None and snapshot.moment_nm is None
    assert snapshot.stage == 'warmup'
    monitor.stop()
    fixture_case(tmp_path, iteration=500)
    assert monitor.poll(now=3.) is None


def test_final_aliases_require_last_history_iteration(tmp_path):
    mod = live_module()
    fixture_case(tmp_path)
    # Latest retained field is older than the final history row: fail closed.
    with pytest.raises(ValueError):
        mod.retain_final_aliases(tmp_path)
    fixture_case(tmp_path, iteration=260)
    (tmp_path/'history.csv').write_text('Inner_Iter\n260\n')
    mod.retain_final_aliases(tmp_path)
    assert (tmp_path/'flow.vtu').read_bytes() == (tmp_path/'flow_000260.vtu').read_bytes()


def test_stationary_streamline_particle_uses_exported_speed_not_decorative_phase():
    mod = live_module()
    tracer = mod.StreamlineAdvection([np.array([[0., 0., 0.], [1., 0., 0.]])],
                                    [np.array([[2., 0., 0.], [2., 0., 0.]])])
    points, speed = tracer.advance(.25)
    assert points[0] == pytest.approx((.5, 0., 0.))
    assert speed[0] == 2.
    # Recirculation is explicit tracer reseeding, not a physical periodic BC.
    assert tracer.advance(.25)[0][0] == pytest.approx((0., 0., 0.))


def test_final_poll_reads_finished_files_without_sleep_and_does_not_duplicate(tmp_path):
    mod = live_module()
    fixture_case(tmp_path)
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    assert monitor.poll(now=1., final=True).iteration == 250
    assert monitor.poll(now=2., final=True) is None


def test_live_mesh_fields_and_history_cannot_be_exported_as_an_accepted_result(tmp_path):
    from app.services.cfd_contract import CfdResult
    from app.services.su2_case import export_result_bundle
    mod = live_module()
    fixture_case(tmp_path)
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=0.)
    monitor.poll(now=1.)
    snapshot = monitor.poll(now=2.)
    rejected = CfdResult(tmp_path, snapshot.force_n, snapshot.moment_nm, 12., tmp_path/'log',
                         vtk_path=snapshot.vtk_path, converged=False)
    with pytest.raises(ValueError):
        export_result_bundle(rejected, tmp_path.parent/'preview.zip')


def test_worker_exposes_separate_snapshot_signal_and_optional_request_is_roundtripped(tmp_path):
    from app.workers import CfdWorker
    from app.services.cfd_experiments import save_cases, load_cases
    assert hasattr(CfdWorker, 'snapshot_ready')
    case = request(live_preview=True, live_write_interval=500, surface_resolution='cad_local_v1',
                   surface_refinement_scale=.8, turbulence_order=2)
    save_cases(tmp_path/'cases.json', [case])
    assert load_cases(tmp_path/'cases.json')[0] == (case,)


def test_run_case_captures_final_native_snapshot_without_promotion(tmp_path, monkeypatch):
    """Only external processes are replaced; real config, VTU and acceptance run."""
    from app.services import su2_runtime
    from app.services.su2_case import prepare_case, run_case
    from app.services.cfd_contract import CfdRunFailure
    case = prepare_case(tmp_path, request(live_preview=True, cores=1))
    monkeypatch.setattr(su2_runtime, 'find_runtime', lambda root=None: su2_runtime.Su2Runtime('native', 'SU2_CFD'))
    real_supervise = su2_runtime.supervise
    def child(command, directory, phase, log, progress, cancel, deadline, memory, runtime=None):
        if phase.startswith(('snapshot CFD', 'posproceso')):
            return real_supervise(command, directory, phase, log, progress, cancel, deadline, memory, runtime)
        if phase == 'solver SU2':
            original = json.loads((directory/'laboratory.json').read_text(encoding='utf-8'))
            fixture_case(directory)
            data = json.loads((directory/'laboratory.json').read_text())
            data = {**original, **data, 'geometry': {**original['geometry'], 'format': 'step', 'sha256': 'fixture'}}
            (directory/'laboratory.json').write_text(json.dumps(data))
            (directory/'history.csv').write_text('Inner_Iter,CFx,CFy,CFz,CMx,CMy,CMz,rms[w]\n250,-2,1,.5,1,2,3,-4\n')
    monkeypatch.setattr(su2_runtime, 'supervise', child)
    snapshots = []
    import threading
    with pytest.raises((CfdRunFailure, ValueError)):
        run_case(case, request(live_preview=True, cores=1), lambda _: None, threading.Event(), snapshot_ready=snapshots.append)
    assert snapshots and snapshots[-1].provisional
    assert (case/'flow.vtu').is_file()


def test_preparation_time_is_charged_to_the_same_case_deadline(tmp_path, monkeypatch):
    import threading
    import time
    from app.services import su2_runtime
    from app.services.su2_case import prepare_case, run_case
    from app.services.cfd_contract import CfdRunFailure
    case = prepare_case(tmp_path, request(cores=1))
    monkeypatch.setattr(su2_runtime, 'find_runtime', lambda root=None: su2_runtime.Su2Runtime('native', 'SU2_CFD'))
    started = time.monotonic()-30.
    def child(command, directory, phase, log, progress, cancel, deadline, memory, runtime=None):
        assert deadline == pytest.approx(started+1800, abs=.01)
        raise CfdRunFailure(phase, 'controlled stop', directory/'run.log')
    monkeypatch.setattr(su2_runtime, 'supervise', child)
    with pytest.raises(CfdRunFailure):
        run_case(case, request(cores=1), lambda _: None, threading.Event(), started_at=started)


def test_live_slice_accepts_si_offsets_and_rejects_invalid_axis_or_nonfinite():
    from app.ui.cfd_viewport import CfdViewport
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._plotter = None
    viewport.set_live_slice('z', .012, enabled=True)
    assert viewport._live_slice_axis == 'z' and viewport._live_slice_offset_m == .012
    for axis, offset in (('t', 0.), ('x', float('nan'))):
        with pytest.raises(ValueError):
            viewport.set_live_slice(axis, offset)


def test_cancel_interrupts_heavy_snapshot_reader_not_only_the_solver(tmp_path, monkeypatch):
    import sys
    import threading
    import time
    mod = live_module()
    fixture_case(tmp_path)
    monkeypatch.setattr(mod, 'snapshot_command', lambda *args: [sys.executable, '-c', 'import time; time.sleep(20)'])
    monitor = mod.LiveSnapshotMonitor(tmp_path, stage='main', started=time.monotonic())
    reader = threading.Thread(target=lambda: monitor.poll(final=True))
    reader.start()
    time.sleep(.3)
    started = time.monotonic()
    monitor.stop()
    reader.join(timeout=3.)
    assert not reader.is_alive()
    assert time.monotonic()-started < 3.


def test_finalization_is_a_deadline_supervised_process(tmp_path, monkeypatch):
    import sys
    import threading
    import time
    from app.services import su2_case
    from app.services.cfd_contract import CfdRunFailure
    monkeypatch.setattr(su2_case, 'postprocess_command', lambda *args: [sys.executable, '-c', 'import time; time.sleep(20)'])
    started = time.monotonic()
    with (tmp_path/'log').open('w') as log, pytest.raises(CfdRunFailure):
        su2_case.supervise_postprocess(tmp_path, 'finalize', log, lambda _: None, threading.Event(), started+.3, 2)
    assert time.monotonic()-started < 3.
