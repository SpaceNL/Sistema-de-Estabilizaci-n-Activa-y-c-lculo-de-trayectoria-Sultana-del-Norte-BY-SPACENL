"""Mode switches use real Qt controls and a small real VTK field, without SU2."""
from dataclasses import replace
import os
import shutil
from types import SimpleNamespace
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pyvista as pv
import pytest
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QApplication

from app.services.cfd_contract import CfdFrame, CfdResult
from app.ui.cfd_tab import CfdTab


@pytest.fixture
def tab(monkeypatch):
    import pyvistaqt

    def no_native_window(*args, **kwargs):
        raise ImportError("Use a real offscreen VTK plotter without a native Qt interactor")

    monkeypatch.setattr(pyvistaqt, "QtInteractor", no_native_window)
    app = QApplication.instance() or QApplication([])
    widget = CfdTab()
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.viewport._plotter = pv.Plotter(off_screen=True)
    yield widget
    widget._timer.stop()
    widget._live_status_timer.stop()
    widget._live_play_timer.stop()
    widget.viewport.shutdown()
    widget.close()
    app.processEvents()


@pytest.fixture
def field_paths(tmp_path):
    field = pv.ImageData(dimensions=(5, 5, 5), spacing=(.25, .1, .1), origin=(-.5, -.2, -.2))
    field["U"] = np.tile((-20., 0., 0.), (field.n_points, 1))
    field["pressure_pa"] = 12. + field.points[:, 0] * 3.
    volume = tmp_path / "volume.vtu"
    surface = tmp_path / "surface.vtp"
    field.cast_to_unstructured_grid().save(volume)
    field.extract_surface(algorithm="dataset_surface").save(surface)
    return volume, surface


def load_accepted(tab, field_paths):
    volume, _ = field_paths
    result = CfdResult(volume.parent, (1., 2., 3.), (.1, .2, .3), 0., volume.parent / "run.log",
                       vtk_path=volume, converged=True)
    tab.set_run_finished(result, "Resultado existente")
    return result


def load_history(tab):
    sample = SimpleNamespace(time_s=0., canard_deflection_rad=(0., 0., 0., 0.), airspeed_mps=20.)
    last = SimpleNamespace(time_s=1., canard_deflection_rad=(.1, -.1, .05, -.05), airspeed_mps=22.)
    tab.set_flight_result(SimpleNamespace(samples=(sample, last)))


def provisional_snapshot(field_paths, iteration=250):
    volume, surface = field_paths
    return SimpleNamespace(case_id=str(volume.parent.resolve()), case_dir=volume.parent,
        stage="main", iteration=iteration, captured_unix_s=time.time(), elapsed_s=10., force_n=None,
        moment_nm=None, loads_iteration=None, provisional=True, physical_time_s=None,
        available_fields=("U", "pressure_pa"), vtk_path=volume, surface_vtk_path=surface,
        canard_deg=(0., 0., 0., 0.))


def test_no_flight_disables_canard_playback_with_reason(tab):
    # Removing the missing-history gate must make a user-visible disabled control fail.
    assert not tab.play_canards.isEnabled()
    assert "6-DoF" in tab.play_canards.toolTip()
    assert "historial" in tab.play_canards.toolTip().lower()


def test_finished_rejection_is_diagnostic_not_a_running_provisional_field(tab, field_paths):
    load_history(tab)
    snapshot=provisional_snapshot(field_paths)
    tab.begin_live_case(snapshot.case_dir)
    tab.show_live_snapshot(snapshot)
    assert 'PROVISIONAL' in tab.live_status.text().upper()
    tab.set_run_finished(None,'Fase convergencia: residuos no convergidos')
    assert 'SOLO DIAGNÓSTICO' in tab.live_status.text().upper()
    assert 'PROVISIONAL' not in tab.live_status.text().upper()
    assert tab.viewport._live_field_qualification=='diagnostic'
    tab.play_canards.click(); tab._timer.stop(); tab.play_canards.click()
    assert tab.viewport._live_field_qualification=='diagnostic'
    tab._display_live_iteration(0)
    assert tab.viewport._live_field_qualification=='diagnostic'
    assert not tab.download_button.isEnabled()


def test_converged_label_does_not_claim_experimental_validation(tab, field_paths):
    load_accepted(tab,field_paths)
    assert 'ACEPTADO NUMÉRICAMENTE' in tab.run_announcement.text().upper()
    assert 'EXPERIMENTAL' in tab.run_announcement.text().upper()
    assert tab.download_button.isEnabled()


def test_canards_leave_cfd_and_same_button_restores_field_layer_and_camera(tab, field_paths):
    # Leaving computed actors active, losing selected mode, or dispatching SU2 breaks this round trip.
    load_history(tab)
    accepted = load_accepted(tab, field_paths)
    tab.cfd_layer.setCurrentIndex(tab.cfd_layer.findData("pressure"))
    camera = ((2., 1., .6), (0., 0., 0.), (0., 0., 1.))
    tab.viewport._plotter.camera_position = camera
    original_readout = tab.readout.text()
    emitted = []
    tab.run_requested.connect(lambda *args: emitted.append(args))

    tab.play_canards.click()
    tab._timer.stop()
    assert tab.play_canards.text() == "Visualizar CFD"
    assert "ilustrativa" in tab.readout.text().lower()
    assert not tab.viewport.is_cfd_view_active()
    assert not tab.cfd_layer.isEnabled()
    tab.timeline.setValue(600)
    assert tuple(box.value() for box in tab.canards) == pytest.approx((5.73, -5.73, 2.86, -2.86))

    tab.play_canards.click()
    assert tab.viewport.is_cfd_view_active()
    assert tab.viewport._cfd_layer == "pressure"
    assert np.asarray(list(tab.viewport._plotter.camera_position), dtype=float) == pytest.approx(np.asarray(camera))
    assert tab.readout.text() == original_readout
    assert tab._last_cfd_result is accepted
    assert tab.download_button.isEnabled()
    assert not tab._timer.isActive()
    assert emitted == []


def test_canard_round_trip_preserves_manual_request_speed_and_editable_conditions(tab, field_paths):
    # Playback speed must not silently replace the manual solver draft with a later flight sample.
    first = SimpleNamespace(time_s=0., canard_deflection_rad=(0., 0., 0., 0.), airspeed_mps=20.)
    last = SimpleNamespace(time_s=1., canard_deflection_rad=(.1, -.1, .05, -.05), airspeed_mps=80.)
    tab.set_flight_result(SimpleNamespace(samples=(first, last)))
    tab.case_mode.setCurrentIndex(tab.case_mode.findData("manual"))
    tab.speed.setValue(33.)
    tab.alpha.setValue(7.); tab.beta.setValue(-3.); tab.rain.setValue(2.)
    for control, value in zip(tab.canards, (1., -2., 3., -4.)):
        control.setValue(value)
    for control, value in zip(tab.experiments.cg, (.12, .02, -.03)):
        control.setValue(value)
    load_accepted(tab, field_paths)
    tab.play_canards.click()
    tab._timer.stop()
    tab.timeline.setValue(600)
    assert tab.speed.value() == 80.
    tab.play_canards.click()
    restored = tab.experiments.manual_request()
    assert restored.speed_mps == 33.
    assert (restored.alpha_deg, restored.beta_deg, restored.rain_rate_mm_h) == (7., -3., 2.)
    assert restored.canard_deg == (1., -2., 3., -4.)
    assert restored.center_of_gravity_body_m == (.12, .02, -.03)


def test_cfd_scene_is_not_articulated_by_idle_canard_timeline(tab, field_paths):
    # A static accepted case has no exported timeline; scrubbing must not move its solved geometry.
    load_history(tab)
    load_accepted(tab, field_paths)
    before = tuple(tab.viewport._canards)
    tab.timeline.setValue(600)
    assert tuple(tab.viewport._canards) == before


def test_switch_loads_verified_illustrative_parts_instead_of_moving_computed_boundary(tab, field_paths):
    # A loaded case may have only a baked boundary and no four articulated CAD parts.
    load_history(tab)
    load_accepted(tab, field_paths)
    baked = pv.Cube(x_length=.9, y_length=.09, z_length=.09)
    actor = tab.viewport._plotter.add_mesh(baked, name="step-case-boundary", scalars=None)
    boundary_points = baked.points.copy()
    boundary_matrix = np.asarray(actor.user_matrix).copy()
    assert len(tab.viewport._canard_actors) == 0
    tab.play_canards.click()
    tab._timer.stop()
    assert len(tab.viewport._canard_actors) == 4
    assert len(tab.viewport._step_hinges) == 4
    neutral = np.asarray(tab.viewport._canard_actors[0].user_matrix).copy()
    tab.timeline.setValue(600)
    assert not np.allclose(np.asarray(tab.viewport._canard_actors[0].user_matrix), neutral)
    assert np.array_equal(baked.points, boundary_points)
    assert np.array_equal(np.asarray(actor.user_matrix), boundary_matrix)
    tab.play_canards.click()
    assert tab.viewport.is_cfd_view_active()


def test_failed_suspension_does_not_start_playback_on_computed_scene(tab, field_paths, monkeypatch):
    # An unavailable articulated preview must fail closed rather than animate solved geometry.
    load_history(tab)
    load_accepted(tab, field_paths)
    monkeypatch.setattr(tab.viewport, "suspend_cfd_for_canards", lambda: False)
    tab.play_canards.click()
    assert not tab.play_canards.isChecked()
    assert not tab._timer.isActive()
    assert tab.viewport.is_cfd_view_active()
    assert "ilustrativa" in tab.status.text().lower()


def test_preview_load_failure_restores_computed_field_and_mode(tab, field_paths, monkeypatch):
    # A malformed CAD preview discovered at load time must leave the previous CFD scene usable.
    load_history(tab)
    accepted = load_accepted(tab, field_paths)
    tab.cfd_layer.setCurrentIndex(tab.cfd_layer.findData("pressure"))

    def bad_preview(*_args):
        raise ValueError("Preview CAD no longer matches its source")

    monkeypatch.setattr(tab.viewport, "set_step_preview", bad_preview)
    blocker = QSignalBlocker(tab.play_canards)
    tab.play_canards.setChecked(True)
    del blocker
    caught = None
    try:
        tab._toggle_canards_play(True)
    except ValueError as exc:
        caught = exc
    assert caught is None, "The preview-load failure must be handled before returning to Qt"
    assert tab.viewport.is_cfd_view_active()
    assert tab.viewport._cfd_result is accepted
    assert tab.viewport._cfd_layer == "pressure"
    assert not tab.play_canards.isChecked()
    assert not tab._timer.isActive()


def test_unidentified_stl_case_cannot_pick_an_unrelated_globbed_cad_preview(tab, field_paths, tmp_path, monkeypatch):
    # Selecting an arbitrary verified preview would silently substitute an unrelated rocket shape.
    import app.ui.cfd_viewport as viewport_module

    load_history(tab)
    load_accepted(tab, field_paths)
    model_root = tmp_path / "other_installation"
    model_dir = model_root / "data/models"
    model_dir.mkdir(parents=True)
    original_models = viewport_module.application_root() / "data/models"
    for name in ("cohete_canards_ajustados.step", "cohete_canards_ajustados_preview.vtp", "cohete_canards_ajustados_preview.json"):
        shutil.copy2(original_models / name, model_dir / name)
    monkeypatch.setattr(viewport_module, "application_root", lambda: model_root)
    tab.play_canards.click()
    assert tab.viewport.is_cfd_view_active()
    assert not tab.play_canards.isChecked()
    assert not tab._timer.isActive()


def test_exported_cfd_frames_do_not_enable_playback_for_canard_free_variant(tab, field_paths):
    # Loading accepted field history must preserve the physical no-canards gate.
    sample = SimpleNamespace(time_s=0., canard_deflection_rad=(0., 0., 0., 0.), airspeed_mps=20.)
    tab.set_flight_result(SimpleNamespace(samples=(sample,)), canards_present=False)
    accepted = load_accepted(tab, field_paths)
    volume, surface = field_paths
    frame = CfdFrame(0., (0., 0., 0., 0.), volume, surface)
    tab.set_run_finished(replace(accepted, frames=(frame,)), "Resultado existente")
    assert not tab.play_canards.isEnabled()
    assert "no tiene canards" in tab.play_canards.toolTip().lower()


def test_provisional_round_trip_retains_history_and_selected_field(tab, field_paths):
    # A live update must stay in history without replacing the illustrative playback scene.
    load_history(tab)
    volume, surface = field_paths
    snapshot = SimpleNamespace(case_id=str(volume.parent.resolve()), case_dir=volume.parent,
        stage="main", iteration=250, captured_unix_s=time.time(), elapsed_s=10., force_n=None,
        moment_nm=None, loads_iteration=None, provisional=True, physical_time_s=None,
        available_fields=("U", "pressure_pa"), vtk_path=volume, surface_vtk_path=surface,
        canard_deg=(0., 0., 0., 0.))
    tab.begin_live_case(volume.parent)
    tab.show_live_snapshot(snapshot)
    original_readout = tab.readout.text()
    tab.play_canards.click()
    tab._timer.stop()
    assert tab.play_canards.text() == "Visualizar CFD"
    newer = SimpleNamespace(**{**vars(snapshot), "iteration": 500})
    tab.show_live_snapshot(newer)
    assert "ilustrativa" in tab.readout.text().lower()
    assert len(tab._live_snapshots) == 2
    assert tab.live_iteration.value() == 0
    assert not tab.viewport.is_cfd_view_active()
    tab.play_canards.click()
    assert tab.viewport.is_cfd_view_active()
    assert tab.viewport._live_snapshot is snapshot
    assert tab._live_snapshots == [snapshot, newer]
    assert tab.readout.text() == original_readout
    assert not tab.download_button.isEnabled()


def test_air_nodes_require_active_real_field_and_keep_their_setting_on_return(tab, field_paths):
    # Air samples must not be offered as computed data on an illustrative scene.
    assert hasattr(tab, "air_nodes"), "Add the Nodos del aire computed-field overlay control"
    assert not tab.air_nodes.isEnabled()
    load_history(tab)
    load_accepted(tab, field_paths)
    assert tab.air_nodes.isEnabled()
    tab.air_nodes.click()
    assert tab.air_nodes.isChecked()
    tab.play_canards.click()
    tab._timer.stop()
    assert not tab.air_nodes.isEnabled()
    tab.play_canards.click()
    assert tab.air_nodes.isEnabled() and tab.air_nodes.isChecked()


def test_hiding_tab_pauses_canards_and_keeps_explicit_cfd_return_action(tab, field_paths):
    # Leaving this laboratory must not silently switch the selected representation.
    load_history(tab)
    load_accepted(tab, field_paths)
    tab.play_canards.click()
    tab.set_active(False)
    assert not tab._timer.isActive()
    assert tab.play_canards.text() == "Visualizar CFD"
    assert not tab.viewport.is_cfd_view_active()
    tab.play_canards.click()
    assert tab.viewport.is_cfd_view_active()


def test_replacing_physical_flight_invalidates_old_return_action(tab, field_paths):
    # A later vehicle variant must never recover a saved CFD scene from the previous variant.
    load_history(tab)
    load_accepted(tab, field_paths)
    tab.play_canards.click()
    tab.clear_flight_result()
    assert tab._suspended_cfd_ui is None
    assert not tab.play_canards.isChecked()
    assert not tab.play_canards.isEnabled()
    assert not tab._timer.isActive()


def test_applying_manual_preview_discards_suspended_return_action(tab, field_paths):
    # Explicit conditions invalidate the frozen field on both sides, without deleting saved results.
    load_history(tab)
    accepted = load_accepted(tab, field_paths)
    tab.set_completed_snapshot_results((accepted,))
    tab.play_canards.click()
    tab.speed.setValue(23.)
    tab.apply_preview_button.click()
    assert not tab.viewport.has_cfd_field()
    assert tab._last_cfd_result is None
    assert not tab.download_button.isEnabled()
    assert tab._suspended_cfd_ui is None
    assert not tab._canards_preview_active
    assert not tab.play_canards.isChecked()
    assert tab.play_canards.text() == "Reproducir canards"
    assert not tab._timer.isActive()
    assert tab._completed_snapshot_results == (accepted,)
    tab.play_canards.click()
    assert tab.play_canards.text() == "Pausar canards"
    assert not tab.viewport.is_cfd_view_active()


def test_missing_viewport_restore_state_resets_return_action(tab, field_paths):
    # Losing the saved field must not leave a permanent Visualizar CFD action or running timer.
    load_history(tab)
    load_accepted(tab, field_paths)
    tab.play_canards.click()
    tab.viewport.set_conditions(23., 0., 0., (0., 0., 0., 0.), 0.)
    tab.play_canards.click()
    assert tab._last_cfd_result is None
    assert not tab.download_button.isEnabled()
    assert tab._suspended_cfd_ui is None
    assert not tab._canards_preview_active
    assert not tab.play_canards.isChecked()
    assert tab.play_canards.text() == "Reproducir canards"
    assert not tab._timer.isActive()
    assert "No hay un campo CFD" in tab.status.text()
    tab.play_canards.click()
    assert tab.play_canards.text() == "Pausar canards"
    assert not tab.viewport.is_cfd_view_active()


def test_apply_detaches_provisional_deliveries_and_keeps_only_explicit_history_reload(tab, field_paths):
    # An old case's pending or later delivery must never cover the explicitly edited preview.
    load_history(tab)
    snapshot = provisional_snapshot(field_paths)
    tab.begin_live_case(snapshot.case_dir)
    tab.show_live_snapshot(snapshot)
    tab.set_run_finished(None, "Fase convergencia: residuos no convergidos")
    pending = provisional_snapshot(field_paths, 500)
    tab.enqueue_live_snapshot(pending)
    tab.play_canards.click()
    tab.speed.setValue(23.)
    tab.apply_preview_button.click()
    assert not tab.viewport.is_cfd_view_active()
    assert tab._live_case_id is None
    assert tab._live_pending is None
    assert not tab._live_delivery_timer.isActive()
    assert not tab._live_status_timer.isActive()
    assert not tab._live_play_timer.isActive()
    assert not tab.live_follow.isChecked()
    assert tab._live_snapshots == [snapshot]
    tab.flush_live_snapshot()
    tab.show_live_snapshot(pending)
    tab.enqueue_live_snapshot(pending)
    tab.flush_live_snapshot()
    assert not tab.viewport.is_cfd_view_active()
    assert tab._live_snapshots == [snapshot]
    tab._display_live_iteration(0)
    assert tab.viewport.is_cfd_view_active()
    assert tab.viewport._live_snapshot is snapshot
    assert not tab.download_button.isEnabled()


def test_apply_is_disabled_until_active_cfd_job_finishes(tab, field_paths):
    # A calculating job owns its request geometry until it completes or acknowledges cancellation.
    load_history(tab)
    tab.set_active_case_request(tab.experiments.manual_request())
    snapshot = provisional_snapshot(field_paths)
    tab.begin_live_case(snapshot.case_dir)
    tab.show_live_snapshot(snapshot)
    tab.play_canards.click()
    state = tab._suspended_cfd_ui
    assert state is not None
    assert not tab.apply_preview_button.isEnabled()
    tab.speed.setValue(23.)
    tab.apply_preview()
    assert tab._suspended_cfd_ui is state
    assert tab.play_canards.text() == "Visualizar CFD"
    tab.set_run_finished(None, "Fase convergencia: residuos no convergidos")
    assert tab.apply_preview_button.isEnabled()


def test_tracer_controls_apply_bounded_options_to_computed_flow(tab, field_paths):
    # Incorrect wiring or defaults changes the observable computed-flow tracer settings.
    assert hasattr(tab, "tracer_count_per_path"), "Expose bounded visual tracer controls"
    load_accepted(tab, field_paths)
    assert tab.tracer_count_per_path.value() == 3
    assert tab.tracer_size_px.value() == 5
    assert tab.tracer_speed_scale.value() == .10
    tab.tracer_count_per_path.setValue(99)
    tab.tracer_size_px.setValue(99)
    tab.tracer_speed_scale.setValue(99)
    assert tab.tracer_count_per_path.value() == 12
    assert tab.tracer_size_px.value() == 14
    assert tab.tracer_speed_scale.value() == 2.
    assert tab.viewport._tracer_count_per_path == 12
    assert tab.viewport._tracer_size_px == 14
    assert tab.viewport._tracer_speed_scale == 2.


def test_new_streamline_control_uses_thin_default_without_overwriting_chosen_radius(tab):
    # A new control must not generate 5 mm diameter tubes near the wall, while edits keep their chosen width.
    tab.streamline_count.setValue(35)
    assert tab.viewport._streamline_radius_m == .0008
    tab.streamline_radius.setValue(.003)
    tab.streamline_count.setValue(36)
    assert tab.viewport._streamline_radius_m == .003


def test_manual_configuration_survives_visual_controls(tab):
    # Visual options must not change the existing manual solver request or saved opt out.
    tab.case_mode.setCurrentIndex(tab.case_mode.findData("manual"))
    tab.speed.setValue(20.)
    tab.canards[0].setValue(-5.)
    saved = replace(tab.experiments.manual_request(), live_preview=False)
    tab.experiments.add_cases([saved])
    tab.experiments.table.selectRow(0)
    tab.experiments.edit_selected()
    request = tab.experiments.manual_request()
    assert request.canard_deg == (-5., 0., 0., 0.)
    assert request.live_preview is False
    assert request.inlet_velocity_schedule == ((0., -20., 0., 0.),)
