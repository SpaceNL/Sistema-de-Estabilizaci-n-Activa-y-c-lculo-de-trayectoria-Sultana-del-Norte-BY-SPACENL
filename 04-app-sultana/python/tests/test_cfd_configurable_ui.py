"""Real Qt form/selection/persistence; no solver processes in UI unit tests."""
from dataclasses import replace
from pathlib import Path
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from app.ui.cfd_tab import CfdTab


@pytest.fixture
def tab(monkeypatch, request):
    # Other UI suites set QT_QPA_PLATFORM=offscreen during collection. Windows
    # VTK's native interactor cannot attach there (access violation). Exercise
    # the real form/viewport fallback here; rendering gets a separate native
    # process in scripts/verify_cfd_configurable_ui.py, not a fake field.
    import pyvistaqt
    def no_native_window(*args, **kwargs):
        raise ImportError('Native VTK rendering is verified in a separate process')
    monkeypatch.setattr(pyvistaqt, 'QtInteractor', no_native_window)
    app = QApplication.instance() or QApplication([])
    widget = CfdTab(filtered_display=getattr(request, 'param', False))
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    yield widget
    widget.viewport.shutdown(); widget.close(); app.processEvents()


@pytest.mark.parametrize('tab', [True], indirect=True)
def test_filtered_interface_omits_provisional_fields_and_case_labels(tab):
    from types import SimpleNamespace

    assert tab.live_status.isHidden() and tab.live_iteration.isHidden()
    assert tab.experiments.table.isColumnHidden(3)
    assert tab.experiments.table.isColumnHidden(5)
    tab.experiments.live_preview.setChecked(True)
    assert not tab.experiments.requests()[0].live_preview
    tab._live_case_id = 'previous'
    tab.show_live_snapshot(SimpleNamespace(case_id='previous'))
    assert not tab._live_snapshots

    tab.set_run_finished(None, 'Cola CFD finalizada. Último error: Fase convergencia: residuos no convergidos')
    assert tab.run_announcement.text() == 'Cálculo CFD finalizado. No hay un campo para mostrar.'
    assert not tab.readout.text()
    assert not tab.download_button.isEnabled()

    tab.set_run_finished(None, 'Fase mallado: frontera abierta')
    assert tab.run_announcement.text().startswith('No se pudo completar')
    tab.set_run_finished(None, 'CFD cancelado: Fase convergencia: cancelado')
    assert tab.run_announcement.text() == 'Cálculo CFD cancelado.'


def test_manual_form_runs_without_flight_and_transmits_all_settings(tab):
    tab.case_mode.setCurrentIndex(tab.case_mode.findData('manual'))
    tab.speed.setValue(20); tab.canards[0].setValue(-5)
    panel = tab.experiments
    panel.fields['cores'].setValue(2); panel.fields['memory_gb'].setValue(5)
    panel.fields['solver_iterations'].setValue(3000)
    panel.fields['mesh_size_m'].setValue(.012)
    panel.fields['farfield_size_m'].setValue(.2)
    panel.fields['ref_area_m2'].setValue(.007)
    panel.fields['ref_length_m'].setValue(.9)
    panel.cg[0].setValue(.1)
    panel.order.setCurrentIndex(panel.order.findData(1))
    requests = tab._requests()
    assert len(requests) == 1
    r = requests[0]
    assert r.inlet_velocity_schedule == ((0., -20., 0., 0.),)
    assert r.canard_deg == (-5., 0., 0., 0.)
    assert (r.cores, r.memory_gb, r.solver_iterations, r.flow_order) == (2, 5, 3000, 1)
    assert (r.mesh_size_m, r.farfield_size_m, r.ref_area_m2, r.ref_length_m) == (.012, .2, .007, .9)
    assert r.center_of_gravity_body_m == (.1, 0., 0.)
    assert r.wall_time_limit_s == 1800
    emitted = []
    tab.run_requested.connect(lambda requests, *_: emitted.extend(requests))
    tab._run()
    assert len(emitted) == 1 and not tab.run_button.isEnabled()


def test_manual_weather_is_editable_in_case_form_and_reaches_solver(tab):
    panel = tab.experiments
    for key, value in [('temperature_k', 291.), ('pressure_pa', 94000.),
                       ('humidity_ratio', .6), ('turbulence_intensity_mps', .3)]:
        panel.air_fields[key].setValue(value)
    r = panel.manual_request()
    assert (r.temperature_k, r.pressure_pa, r.humidity_ratio, r.turbulence_intensity_mps) == (291., 94000., .6, .3)


@pytest.mark.parametrize('reason',['CFD cancelado: mallado cancelado',
                                 'Fase geometría: auditoría rechazada'])
def test_finished_without_any_field_does_not_keep_waiting_for_provisional_snapshot(tab,tmp_path,reason):
    tab.set_active_case_request(replace(tab.experiments.manual_request(),live_preview=True))
    tab.begin_live_case(tmp_path/'case')
    assert 'esperando' in tab.live_status.text().lower()
    tab.set_run_finished(None,reason)
    assert not tab._live_snapshots and tab._live_pending is None
    assert 'esperando' not in tab.live_status.text().lower()
    assert 'provisional' not in tab.live_status.text().lower()
    assert 'sin campos' in tab.live_status.text().lower()
    assert tab.run_button.isEnabled() and not tab.cancel_button.isEnabled()
    assert not tab.download_button.isEnabled()


def test_parameter_report_captures_draft_and_effective_solver_without_mutating_queue(tab,tmp_path):
    import json
    from app.runtime import application_root
    from app.services.config_loader import load_scenario
    root=application_root()
    scenario=load_scenario(root/'configs/vehicle/sultana_4canard.yaml',root/'configs/environments/guadalupe_example.yaml')
    tab.set_scenario(scenario)
    tab.speed.setValue(4.189)
    tab._controls['recovery.parachute_area_m2'].setValue(.5)
    target=tmp_path/'auditoría.json'
    assert hasattr(tab,'export_parameter_audit'), 'Expose parameter audit from current form'
    tab.export_parameter_audit(target)
    result=json.loads(target.read_text(encoding='utf-8'))
    assert result['draft_request']['speed_mps']==4.189
    assert result['form_model']['derived']['parachute_cda_m2']==pytest.approx(.75)
    assert result['source_scenario']['derived']['parachute_cda_m2']==pytest.approx(.29452431)
    assert result['draft_cfd']['derived']['turbulence_intensity_percent']==pytest.approx(19.09763666746)
    assert result['physical_validation'] is False
    assert not tab.experiments.cases


def test_live_resolution_and_turbulence_options_survive_form_edit(tab):
    panel = tab.experiments
    panel.live_preview.setChecked(True)
    panel.live_interval.setValue(500)
    panel.resolution.setCurrentIndex(panel.resolution.findData('cad_local_v1'))
    panel.resolution_scale.setValue(.8)
    panel.turbulence_order.setCurrentIndex(panel.turbulence_order.findData(2))
    case = panel.manual_request()
    assert case.live_preview and case.live_write_interval == 500
    assert case.surface_resolution == 'cad_local_v1' and case.surface_refinement_scale == .8
    assert case.turbulence_order == 2
    panel.add_cases([case]); panel.table.selectRow(0); panel.edit_selected()
    assert panel.manual_request().live_write_interval == 500


def test_topological_nose_profile_survives_ui_and_case_reload(tab,tmp_path):
    from app.services.cfd_experiments import save_cases,load_cases
    panel=tab.experiments
    index=panel.resolution.findData('cad_local_v2')
    assert index>=0, 'Expose the topology-aware nose refinement separately from historical profiles'
    panel.resolution.setCurrentIndex(index);panel.resolution_scale.setValue(.8)
    case=panel.manual_request()
    assert case.surface_resolution=='cad_local_v2'
    path=tmp_path/'punta refinada.json'
    save_cases(path,[case]);loaded,_=load_cases(path)
    panel.add_cases(loaded);panel.table.selectRow(0);panel.edit_selected()
    restored=panel.manual_request()
    assert restored.surface_resolution=='cad_local_v2'
    assert restored.surface_refinement_scale==.8


def test_provisional_snapshot_cannot_enable_download_and_stale_case_is_ignored(tab, tmp_path):
    from types import SimpleNamespace
    import time
    snapshot = SimpleNamespace(case_id=str(tmp_path.resolve()), case_dir=tmp_path, stage='main', iteration=250,
        captured_unix_s=time.time(), elapsed_s=30., force_n=None, moment_nm=None, loads_iteration=None,
        provisional=True, physical_time_s=None, available_fields=('pressure_pa', 'U', 'k', 'Omega', 'Q'),
        vtk_path=tmp_path/'volume.vtu', surface_vtk_path=tmp_path/'surface.vtu', canard_deg=(0.,)*4)
    tab.begin_live_case(tmp_path)
    tab.show_live_snapshot(snapshot)
    assert 'PROVISIONAL' in tab.live_status.text()
    assert '250' in tab.live_status.text()
    assert 'no disponible' in tab.readout.text()
    assert tab._last_cfd_result is None and not tab.download_button.isEnabled()
    tab.live_follow.setChecked(False)
    newer = SimpleNamespace(**{**vars(snapshot), 'iteration': 500})
    tab.show_live_snapshot(newer)
    assert tab.live_iteration.maximum() == 1
    assert tab.live_iteration.value() == 0
    assert '500' in tab.live_status.text() and '250' in tab.live_status.text()
    tab.live_follow.setChecked(True)
    assert tab.live_iteration.value() == 1
    tab.begin_live_case(tmp_path/'next')
    tab.show_live_snapshot(snapshot)
    assert '250' not in tab.live_status.text()


def test_starting_any_new_case_stops_provisional_replay_and_discards_old_states(tab):
    tab._live_snapshots = [object()]
    tab._live_play_timer.start()
    tab.set_active_case_request(tab.experiments.manual_request())
    assert tab._live_snapshots == []
    assert not tab._live_play_timer.isActive()


def test_new_manual_case_writes_live_fields_by_default_without_changing_saved_opt_out(tab):
    assert tab.experiments.manual_request().live_preview is True
    saved = replace(tab.experiments.manual_request(), live_preview=False)
    tab.experiments.add_cases([saved]); tab.experiments.table.selectRow(0)
    tab.experiments.edit_selected()
    assert tab.experiments.manual_request().live_preview is False


def test_numerical_rejection_keeps_complete_provisional_fields_replayable(tab, tmp_path):
    from types import SimpleNamespace
    import time
    snapshot = SimpleNamespace(case_id=str(tmp_path.resolve()), case_dir=tmp_path, stage='main', iteration=250,
        captured_unix_s=time.time(), elapsed_s=30., force_n=None, moment_nm=None, loads_iteration=None,
        provisional=True, physical_time_s=None, available_fields=('pressure_pa', 'U'),
        vtk_path=tmp_path/'volume.vtu', surface_vtk_path=tmp_path/'surface.vtu', canard_deg=(0.,)*4)
    tab.begin_live_case(tmp_path)
    tab.show_live_snapshot(snapshot)
    final = SimpleNamespace(**{**vars(snapshot), 'iteration': 1499})
    tab.enqueue_live_snapshot(final)
    tab.set_run_finished(None, 'Fase convergencia: residuos no convergidos (rms[w]=2.84e-02). Log: caso/run.log')
    assert [s.iteration for s in tab._live_snapshots] == [250, 1499]
    assert tab.live_iteration.maximum() == 1
    assert not tab.download_button.isEnabled() and tab._last_cfd_result is None
    assert 'RECHAZADO' in tab.run_announcement.text()
    assert 'SOLO DIAGNÓSTICO' in tab.live_status.text()
    assert 'PROVISIONAL' not in tab.live_status.text() and 'no convergidos' in tab.live_status.text()
    tab.live_follow.setChecked(False); tab.live_iteration.setValue(0)
    assert 'SOLO DIAGNÓSTICO' in tab.live_status.text()
    tab.set_active_case_request(tab.experiments.manual_request())
    assert tab._live_snapshots == [] and tab._live_case_id is None


def test_finishing_case_stops_replay_before_accepted_result_can_be_replaced(tab,tmp_path):
    from types import SimpleNamespace
    import time
    snapshot=SimpleNamespace(case_id=str(tmp_path.resolve()),case_dir=tmp_path,stage='main',iteration=250,
        captured_unix_s=time.time(),elapsed_s=30.,force_n=None,moment_nm=None,loads_iteration=None,
        provisional=True,physical_time_s=None,available_fields=('pressure_pa','U'),
        vtk_path=tmp_path/'volume.vtu',surface_vtk_path=tmp_path/'surface.vtu',canard_deg=(0.,)*4)
    tab.begin_live_case(tmp_path)
    tab.show_live_snapshot(snapshot)
    tab._live_play_timer.start()
    tab.set_run_finished(None, 'fin')
    assert not tab._live_play_timer.isActive()
    assert tab._live_snapshots == [snapshot]
    assert 'SOLO DIAGNÓSTICO' in tab.live_status.text()


def test_numerical_rejection_is_not_reported_as_unexecuted_and_disables_stale_export(tab):
    tab._last_cfd_result = object()
    tab.download_button.setEnabled(True)
    detail = 'Fase convergencia: residuos no convergidos (rms[w]=7.085e-03; criterio <= 1e-06). Log: caso/run.log'
    tab.set_run_finished(None, 'Cola CFD finalizada: 0 válido(s), 1 fallido(s). Último error: ' + detail)
    assert 'NO COMPLETADA' not in tab.run_announcement.text()
    assert 'RECHAZADO' in tab.run_announcement.text()
    assert 'rms[w]=7.085e-03' in tab.readout.text()
    assert tab._last_cfd_result is None
    assert not tab.download_button.isEnabled()


def test_technical_failure_still_reports_incomplete_and_disables_stale_export(tab):
    tab._last_cfd_result = object()
    tab.download_button.setEnabled(True)
    tab.set_run_finished(None, 'Fase mallado: frontera abierta. Log: caso/run.log')
    assert 'NO COMPLETADA' in tab.run_announcement.text()
    assert tab._last_cfd_result is None
    assert not tab.download_button.isEnabled()


def test_pending_live_updates_are_coalesced_before_rendering(tab, tmp_path):
    from types import SimpleNamespace
    tab.begin_live_case(tmp_path)
    first = SimpleNamespace(case_id=str(tmp_path.resolve()), iteration=250)
    last = SimpleNamespace(case_id=str(tmp_path.resolve()), iteration=500)
    displayed = []
    tab.show_live_snapshot = displayed.append
    tab.enqueue_live_snapshot(first); tab.enqueue_live_snapshot(last)
    assert not displayed
    tab.flush_live_snapshot()
    assert displayed == [last]


def test_case_selection_edit_duplicate_and_reload_are_not_fixed_to_five(tab, tmp_path):
    panel = tab.experiments
    panel.add_cases([panel.manual_request()])
    panel.table.selectRow(0); panel.duplicate_selected()
    panel.table.item(0, 0).setCheckState(Qt.Unchecked)
    assert len(tab._requests()) == 1
    path = tmp_path / 'cases.json'; panel.save_to(path)
    panel.load_from(path)
    assert panel.table.rowCount() == 2
    assert panel.table.item(0, 0).checkState() == Qt.Unchecked
    panel.table.selectRow(1); panel.edit_selected()
    tab.canards[2].setValue(5); panel.apply_selected()
    assert panel.cases[1].canard_deg == (0., 0., 5., 0.)
    assert len(tab._requests()) == 1


def test_sweep_count_is_shown_before_generation_and_selection_can_be_empty(tab):
    panel = tab.experiments
    panel.sweep_variable.setCurrentIndex(panel.sweep_variable.findData('C1'))
    panel.sweep_values.setText('-5, 0, 5')
    assert '3' in panel.sweep_count.text()
    panel.generate_sweep()
    assert [r.canard_deg[0] for r in panel.cases] == [-5., 0., 5.]
    for row in range(3):
        panel.table.item(row, 0).setCheckState(Qt.Unchecked)
    with pytest.raises(ValueError, match='seleccion'):
        tab._requests()


def test_flight_selection_can_use_two_phases_and_single_real_instant(tab):
    tab._flight_details = tuple(dict(time_s=float(i), parachute_deployed=i >= 3,
        canards=(0, 0, 0, 0), body_velocity_mps=(-20, 0, 0), wind_enu_mps=(0, 0, 0),
        temperature_k=288.15, pressure_pa=101325, humidity_ratio=0) for i in range(7))
    tab._populate_phase_snapshots()
    for row in (1, 2, 3): tab.snapshot_list.item(row).setCheckState(Qt.Unchecked)
    tab.case_mode.setCurrentIndex(tab.case_mode.findData('flight'))
    tab.experiments.add_from_form()
    assert len(tab._requests()) == 2
    tab.experiments.flight_time.setValue(2.2); tab.experiments.add_flight_instant()
    assert tab.experiments.cases[-1].snapshot_source_time_s == 2.


def test_case_states_retain_failure_evidence_and_accepted_results(tab):
    panel = tab.experiments
    requests = tab._requests()
    panel.update_state(requests[0], 'mallando')
    panel.update_state(requests[0], 'rechazado', 'malla inválida · log en caso/run.log')
    assert panel.table.item(0, 3).text() == 'rechazado'
    assert 'run.log' in panel.table.item(0, 5).text()
    assert float(panel.table.item(0, 4).text()) >= 0


def test_loading_individual_previous_case_adds_it_to_result_selection(tab, tmp_path, monkeypatch):
    from app.services.cfd_contract import CfdResult
    import app.ui.cfd_tab as module
    result = CfdResult(tmp_path, (1, 0, 0), (0, 0, 0), 0, tmp_path / 'run.log', converged=True)
    monkeypatch.setattr(module, 'parse_result', lambda path: result)
    # File parsing tested in service suite; this boundary avoids re-reading a
    # large CFD solution while checking the real tab's collection and selector.
    tab.load_case_directory(tmp_path)
    assert tab._completed_snapshot_results == (result,)
    assert tab.snapshot_result_selector.count() == 1


def test_rejected_case_cannot_be_loaded_as_accepted(tab, tmp_path, monkeypatch):
    from app.services.cfd_contract import CfdResult
    import app.ui.cfd_tab as module
    rejected = CfdResult(tmp_path, (1, 0, 0), (0, 0, 0), 0, tmp_path / 'run.log', converged=False)
    monkeypatch.setattr(module, 'parse_result', lambda path: rejected)
    with pytest.raises(ValueError): tab.load_case_directory(tmp_path)
    assert not tab._completed_snapshot_results


def test_duplicated_flight_state_becomes_editable_manual_without_losing_sample(tab):
    panel = tab.experiments
    sampled = replace(panel.manual_request(), mode='snapshot', execution_scope='snapshot',
        inlet_velocity_schedule=((0., 20., 0., 0.),), snapshot_source_time_s=2.,
        temperature_k=291., pressure_pa=94000., center_of_gravity_body_m=(.1, .02, -.01))
    panel.add_cases([sampled]); panel.table.selectRow(0); panel.duplicate_selected()
    manual = panel.cases[1]
    assert manual.mode == 'steady'
    assert manual.inlet_velocity_schedule == ((0., 20., 0., 0.),)
    assert manual.center_of_gravity_body_m == (.1, .02, -.01)
    assert (manual.temperature_k, manual.pressure_pa) == (291., 94000.)
    panel.table.selectRow(1); panel.edit_selected()
    assert tab.alpha.value() == 180.
    panel.apply_selected()
    assert panel.cases[1].inlet_velocity_schedule[0][1:] == pytest.approx((20., 0., 0.))


def test_unused_draft_geometry_does_not_block_selected_valid_case(tab):
    panel = tab.experiments
    panel.add_cases([panel.manual_request()])
    tab.surface_stl_path.setText('missing-draft.step')
    emitted = []; tab.run_requested.connect(lambda requests, *_: emitted.extend(requests))
    tab._run()
    assert len(emitted) == 1
    assert Path(emitted[0].rocket_stl_path).is_file()


def test_latest_nonphase_result_is_registered_for_comparison(tab, tmp_path, monkeypatch):
    from app.services.cfd_contract import CfdResult
    import app.ui.cfd_tab as module
    case = tmp_path / 'out/cfd/manual-batch-1'; case.mkdir(parents=True)
    vtk = case / 'volume.vtu'; vtk.write_text('fixture')
    result = CfdResult(case, (1, 0, 0), (0, 0, 0), 0, case / 'run.log', vtk_path=vtk, converged=True)
    monkeypatch.setattr(module, 'application_root', lambda: tmp_path)
    monkeypatch.setattr(module, 'writable_root', lambda: tmp_path)
    monkeypatch.setattr(module, 'parse_result', lambda path: result)
    tab._load_latest_result()
    assert tab._completed_snapshot_results == (result,)
    assert tab.experiments.comparison.rowCount() == 1


def test_progress_uses_configured_total_and_both_explicit_stages(tab):
    request = replace(tab.experiments.manual_request(), flow_order=1, solver_iterations=3000, sst_warmup_iterations=1500)
    tab.set_active_case_request(request)
    tab.set_run_progress('CFD_PHASE: solver SU2')
    tab.set_run_progress('| 1499| -7 | 1 | 0 |')
    warm_progress = tab.run_progress.value()
    tab.set_run_progress('CFD_PHASE: solver SU2 · continuación SST explícita de primer orden')
    tab.set_run_progress('| 1000| -7 | 1 | 0 |')
    assert warm_progress < tab.run_progress.value() < 100


def test_combined_pressure_mode_and_streamline_controls_are_available_without_rerun(tab):
    from app.ui.cfd_viewport import CFD_VISUAL_MODES
    assert 'pressure_streamlines' in CFD_VISUAL_MODES
    tab.streamline_count.setValue(12); tab.streamline_radius.setValue(.001)
    assert tab.viewport._streamline_count == 12
    assert tab.viewport._streamline_radius_m == .001


def test_combined_legends_have_separate_positions():
    from app.ui.cfd_viewport import CfdViewport
    p = CfdViewport._scalar_bar('Presión manométrica (Pa)', combined=True)
    u = CfdViewport._scalar_bar('Velocidad (m/s)', combined=True)
    assert p['position_x'] != u['position_x']


def test_switching_live_modes_removes_dynamic_scalar_bars():
    import numpy as np
    import pyvista as pv
    from types import SimpleNamespace
    from app.ui.cfd_viewport import CfdViewport
    plotter = pv.Plotter(off_screen=True)
    try:
        mesh = pv.Plane()
        mesh['test_pressure'] = np.arange(mesh.n_points, dtype=float)
        plotter.add_mesh(mesh, scalars='test_pressure', name='cfd-live-field',
                         scalar_bar_args={'title': 'Presión sobre el cohete · Pa'})
        state = SimpleNamespace(_plotter=plotter, _streamline_names=['cfd-live-field'],
                                _vortex_names=[], _force_names=[], _force_actor_names={})
        CfdViewport._clear_active_cfd_visual(state)
        assert not list(plotter.scalar_bars.keys()), 'Previous mode legend must not survive actor replacement'
    finally:
        plotter.close()


def test_live_wall_stress_legend_uses_pressure_units_not_integrated_force_units():
    from app.ui.cfd_viewport import CfdViewport
    assert CfdViewport._live_scalar_bar_title('friction') == 'Esfuerzo cortante (Pa)'
    assert CfdViewport._live_scalar_bar_title('pressure_streamlines') == 'Presión manométrica (Pa)'


def test_window_close_cancels_active_cfd_and_defers_destruction_until_thread_finishes():
    from types import SimpleNamespace
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMainWindow
    from app.main import MainWindow
    app = QApplication.instance() or QApplication([])
    window = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(window)
    running, callbacks, cancelled, closed, stopped = [True], [], [], [], []
    window._cfd_thread = SimpleNamespace(isRunning=lambda: running[0],
                                        finished=SimpleNamespace(connect=callbacks.append))
    window._cancel_cfd = lambda: cancelled.append(True)
    window.close = lambda: closed.append(True)
    window.wind_tunnel = SimpleNamespace(stop=lambda: stopped.append(True))
    first = QCloseEvent()
    window.closeEvent(first)
    assert not first.isAccepted() and cancelled == [True] and stopped == []
    second = QCloseEvent()
    window.closeEvent(second)
    assert not second.isAccepted() and len(callbacks) == 1 and len(cancelled) == 1
    running[0] = False
    callbacks[0]()
    assert closed == [True]
    # Complete the real Qt close once the worker has stopped.
    QMainWindow.close(window)
    window.deleteLater(); app.processEvents()


def test_queue_routes_two_cases_serially_and_cancel_preserves_previous_result(tab, tmp_path):
    from types import SimpleNamespace
    from app.main import MainWindow
    from app.services.cfd_contract import CfdResult
    panel = tab.experiments
    panel.add_cases([panel.manual_request(), replace(panel.manual_request(), case_name='otro')])
    requests = tab._requests(); panel.set_busy(True)
    starts = []
    harness = SimpleNamespace(cfd=tab, _active_cfd_request=requests[0], _cfd_results=[],
        _cfd_queue=[requests[1]], _cfd_queue_total=2, _cfd_failures=[], _cfd_cancelled=False,
        _cfd_case_dirs={}, _cfd_running=True, _start_next_cfd=lambda: starts.append('next'))
    MainWindow._cfd_progress(harness, f'CFD_CASE_DIR: {tmp_path}')
    MainWindow._cfd_progress(harness, 'CFD_PHASE: solver SU2')
    assert panel.table.item(0, 3).text() == 'calculando'
    assert harness._cfd_case_dirs[requests[0].case_name] == str(tmp_path)
    good = CfdResult(tmp_path / 'valid', (1, 0, 0), (0, 0, 0), 0, tmp_path / 'run.log', converged=True)
    MainWindow._cfd_completed(harness, good)
    assert starts == ['next'] and len(harness._cfd_results) == 1
    assert panel.table.item(0, 3).text() == 'convergido'
    harness._cfd_worker = SimpleNamespace(cancel=lambda: None)
    MainWindow._cancel_cfd(harness)
    assert harness._cfd_queue == []
    assert panel.table.item(1, 3).text() == 'cancelado'
    # The active worker has not acknowledged cancellation yet: still busy.
    assert harness._cfd_running is True
