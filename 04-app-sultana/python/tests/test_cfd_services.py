from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
import shutil
import zipfile
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from app.services.cfd import (CanardMotionInterval, CfdCaseRequest, CfdResult, CfdRunFailure,
    detect_canard_motion_intervals, export_result_bundle, parse_result, prepare_case, run_case,
    recovery_force_from_cds, schedule_for_motion_interval, speed_schedule_for_motion_interval,
    select_flight_phase_snapshots, select_representative_snapshots, vector_schedule_for_motion_interval)
from app.services.config_loader import load_scenario
from app.services.scenario_store import save_laboratory_scenario
import app.ui.cfd_tab as cfd_tab_module
from app.ui.cfd_tab import CfdTab, body_relative_velocity_from_sample, canard_correction_label
from app.ui.cfd_viewport import (
    CFD_VISUAL_MODES, CfdViewport, DISPLAY_LAYERS, aerodynamic_force_vectors, aerodynamic_metrics, flow_direction,
    robust_scalar_range,
)
from app.ui.rocket_viewport import RocketViewport


ROOT = Path(__file__).resolve().parents[2]


def _request() -> CfdCaseRequest:
    return CfdCaseRequest("prueba cfd", "steady", 42.0, 3.0, 1.0, 0.0, (1.0, -1.0, -1.0, 1.0), False)


def test_friction_layer_is_unavailable_without_resolved_viscous_force():
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._cfd_available_fields = {"velocity": "U"}
    viewport._cfd_frames = (SimpleNamespace(force_n=(1, 2, 3), viscous_force_n=None),)
    assert not viewport.cfd_available_layers()["friction"]






def test_exit_134_reenables_cfd_controls_and_shows_the_actionable_failure() -> None:
    class Button:
        def __init__(self) -> None: self.enabled = False
        def setEnabled(self, value: bool) -> None: self.enabled = value

    class Label:
        def __init__(self) -> None: self.text = ""
        def setText(self, value: str) -> None: self.text = value
        def setStyleSheet(self, _value: str) -> None: pass

    class Progress:
        def setVisible(self, _value: bool) -> None: pass
        def setRange(self, _low: int, _high: int) -> None: pass

    tab = CfdTab.__new__(CfdTab)
    tab.filtered_display = False
    tab.run_button, tab.cancel_button, tab.status, tab.run_progress = Button(), Button(), Label(), Progress()
    tab.run_announcement = Label()
    tab.download_button, tab.readout = Button(), Label()
    tab.download_button.setEnabled(True)
    tab._last_cfd_result = object()
    # This partial fixture exercises failure controls only. Real-widget tests
    # cover live lifecycle cleanup, whose timers do not exist in this fixture.
    tab._reset_live_view = lambda: None
    tab._live_snapshots, tab._live_pending = [], []
    tab.live_status = Label()
    tab._sync_cfd_view_controls = lambda: None
    failure = CfdRunFailure("validación de malla", "SU2 terminó con código 134; revisa checkMesh", Path("run.log"), "FOAM aborting")
    tab.set_run_finished(None, f"CFD no ejecutado: {failure}")
    assert tab.run_button.enabled and not tab.cancel_button.enabled
    assert "validación de malla" in tab.status.text and "run.log" in tab.status.text
    assert not tab.download_button.enabled and tab._last_cfd_result is None













def test_live_flow_metrics_and_direction_respond_to_conditions() -> None:
    direction = flow_direction(12.0, -8.0)
    dry = aerodynamic_metrics(30.0, 12.0, -8.0, (4.0, -3.0, -4.0, 3.0), 0.0)
    wet = aerodynamic_metrics(30.0, 12.0, -8.0, (4.0, -3.0, -4.0, 3.0), 8.0)
    assert sum(component * component for component in direction) == pytest.approx(1.0)
    assert dry["lift_n"] > 0.0
    assert dry["vorticity_s"] > 0.0
    assert wet["drag_n"] > dry["drag_n"]


def test_integrated_forces_are_projected_on_the_real_inlet_basis() -> None:
    # U∞ is diagonal, so no Cartesian component is itself "drag".
    components = aerodynamic_force_vectors((3.0, 4.0, 5.0), (-6.0, 8.0, 0.0))
    assert components["drag"] == pytest.approx((-0.84, 1.12, 0.0))
    reconstructed = components["drag"] + components["side"] + components["lift"]
    assert reconstructed == pytest.approx((3.0, 4.0, 5.0))



def test_weather_direction_and_pid_action_are_preserved() -> None:
    action = canard_correction_label((5.0, -2.0, -5.0, 2.0), (4.0, -1.0, -4.0, 1.0))
    assert "pitch +5.00°" in action
    assert "yaw −2.00°" in action
    assert "C1↑" in action and "C3↓" in action


def test_canard_motion_intervals_merge_nearby_actions_and_keep_stabilizing_margins() -> None:
    schedule = (
        (0.0, 0, 0, 0, 0), (0.1, 1, 0, 0, 0), (0.2, 2, 0, 0, 0),
        (1.0, 2, 0, 0, 0), (1.1, 2, -2, 0, 0), (1.2, 2, -4, 0, 0),
    )
    intervals = detect_canard_motion_intervals(schedule, threshold_deg=0.5, merge_gap_s=0.25, margin_s=0.1)
    assert [(interval.start_s, interval.end_s, interval.canard_indices) for interval in intervals] == [
        (0.0, 0.30000000000000004, (0,)), (0.9, 1.2, (1,)),
    ]
    local = schedule_for_motion_interval(schedule, intervals[1])
    assert local[0] == pytest.approx((0.0, 2, 0, 0, 0))
    assert local[-1][0] == pytest.approx(0.3)
    local_speed = speed_schedule_for_motion_interval(((0.0, 5), (1.0, 15), (1.2, 25)), intervals[1])
    assert local_speed[0] == pytest.approx((0.0, 14.0))
    assert local_speed[-1] == pytest.approx((0.3, 25.0))
    local_vector = vector_schedule_for_motion_interval(((0.0, 5, 1, 0), (1.0, 15, -3, 4), (1.2, 25, 0, 8)), intervals[1])
    assert local_vector[0] == pytest.approx((0.0, 14.0, -2.6, 3.6))
    assert local_vector[-1] == pytest.approx((0.3, 25.0, 0.0, 8.0))


def test_motion_interval_tables_drop_near_duplicate_endpoints_required_by_su2() -> None:
    interval = CanardMotionInterval(0.0, 1.000000000000001, (0,))
    vector = vector_schedule_for_motion_interval(
        ((0.0, 5.0, 0.0, 0.0), (1.0000000000000002, 10.0, 1.0, 0.0)), interval,
    )
    speed = speed_schedule_for_motion_interval(((0.0, 5.0), (1.0000000000000002, 10.0)), interval)
    assert len(vector) == len(speed) == 2
    assert vector[-1][0] == pytest.approx(interval.end_s)
    assert speed[-1][0] == pytest.approx(interval.end_s)


def test_phase_snapshots_make_five_static_requests() -> None:
    details = tuple({"time_s": float(index), "parachute_deployed": index >= 3} for index in range(7))
    captured: list[dict[str, object]] = []
    tab = SimpleNamespace(_flight_details=details, case_name=SimpleNamespace(text=lambda: "canards"))
    tab._request = lambda **kwargs: captured.append(kwargs) or object()
    assert len(CfdTab._requests(tab)) == 5
    assert [entry["snapshot_time_s"] for entry in captured] == [0.0, 1.0, 3.0, 4.0, 6.0]
    assert [entry["snapshot_reason"] for entry in captured] == [
        "despegue", "intermedio entre despegue y paracaídas", "despliegue de paracaídas",
        "intermedio entre paracaídas y aterrizaje", "aterrizaje",
    ]


def test_phase_snapshots_require_parachute_deployment() -> None:
    tab = SimpleNamespace(_flight_details=tuple({"time_s": float(index), "parachute_deployed": False} for index in range(6)))
    with pytest.raises(ValueError, match="no desplegó paracaídas"):
        CfdTab._requests(tab)


def test_repeated_snapshot_batches_have_distinct_reloadable_names() -> None:
    details = tuple({"time_s": float(i), "parachute_deployed": i >= 3} for i in range(7))
    tab = SimpleNamespace(_flight_details=details, case_name=SimpleNamespace(text=lambda: "canards"))
    tab._request = lambda **kwargs: kwargs
    first, second = CfdTab._requests(tab), CfdTab._requests(tab)
    first_names = {r["case_name"] for r in first}
    second_names = {r["case_name"] for r in second}
    assert first_names.isdisjoint(second_names)
    assert len({name.rsplit("-fase-", 1)[0] for name in first_names}) == 1
    assert sorted(int(name.rsplit("-fase-", 1)[1]) for name in first_names) == [1, 2, 3, 4, 5]


def test_no_canard_flight_is_sanitized_before_cfd_snapshots() -> None:
    enabled: list[bool] = []
    status: list[str] = []
    sample = SimpleNamespace(
        time_s=0.0,
        canard_deflection_rad=(0.1, -0.2, 0.3, -0.4),
        airspeed_mps=20.0,
        relative_velocity_enu_mps=(20.0, 0.0, 0.0),
        quaternion=SimpleNamespace(w=1.0, x=0.0, y=0.0, z=0.0),
        dynamic_pressure_pa=240.0,
        canard_lift_n=17.0,
        drag_force_n=5.0,
        wind_enu_mps=(0.0, 0.0, 0.0),
        air_temperature_k=290.0,
        air_pressure_pa=95_000.0,
        air_relative_humidity=0.3,
        air_density_kg_m3=1.1,
        parachute_deployed=False,
        parachute_cds_m2=0.0,
        cg_m=0.5,
    )
    tab = SimpleNamespace(
        _weather_wind_enu=(0.0, 0.0, 0.0),
        _vehicle={"mass": {"cg_dry_m": 0.5}},
        _weather_value=lambda _field, fallback: fallback,
        _populate_history_table=lambda: None,
        _populate_phase_snapshots=lambda: None,
        _phase_snapshots=(),
        _phase_snapshot_error="sin snapshots",
        _animate_sample=lambda _index: None,
        play_canards=SimpleNamespace(setEnabled=enabled.append, setToolTip=lambda _text: None),
        status=SimpleNamespace(setText=status.append),
    )

    CfdTab.set_flight_result(
        tab, SimpleNamespace(samples=(sample,)), canards_present=False
    )

    assert tab._flight_schedule == ((0.0, 0.0, 0.0, 0.0, 0.0),)
    assert tab._flight_details[0]["canards"] == (0.0, 0.0, 0.0, 0.0)
    assert tab._flight_details[0]["lift_n"] == 0.0
    assert tab._flight_details[0]["action"] == "sistema de canards ausente"
    assert enabled[-1] is False


def test_flight_phase_snapshot_selection_uses_ordered_distinct_telemetry_states() -> None:
    snapshots = select_flight_phase_snapshots(tuple(
        {"time_s": float(index), "parachute_deployed": index >= 3} for index in range(7)
    ))
    assert [snapshot.index for snapshot in snapshots] == [0, 1, 3, 4, 6]
    assert [snapshot.source_time_s for snapshot in snapshots] == [0.0, 1.0, 3.0, 4.0, 6.0]
    assert [snapshot.reason for snapshot in snapshots] == [
        "despegue", "intermedio entre despegue y paracaídas", "despliegue de paracaídas",
        "intermedio entre paracaídas y aterrizaje", "aterrizaje",
    ]


def test_body_relative_velocity_uses_the_inverse_body_to_enu_quaternion() -> None:
    identity = SimpleNamespace(
        relative_velocity_enu_mps=(10.0, -2.0, 1.0),
        quaternion=SimpleNamespace(w=1.0, x=0.0, y=0.0, z=0.0),
    )
    assert body_relative_velocity_from_sample(identity) == pytest.approx((-10.0, 2.0, -1.0))
    # 180° body-to-ENU yaw maps vehicle ENU +X to body -X; SU2 needs
    # the opposite air velocity, body +X.
    yaw_180 = SimpleNamespace(
        relative_velocity_enu_mps=(10.0, 0.0, 0.0),
        quaternion=SimpleNamespace(w=0.0, x=0.0, y=0.0, z=1.0),
    )
    assert body_relative_velocity_from_sample(yaw_180) == pytest.approx((10.0, 0.0, 0.0))


def test_cfd_request_carries_the_stl_selected_in_the_interface() -> None:
    class Value:
        def __init__(self, value: float) -> None: self._value = value
        def value(self) -> float: return self._value

    class Text:
        def __init__(self, value: str) -> None: self._value = value
        def text(self) -> str: return self._value

    tab = SimpleNamespace(
        _flight_details=({
            "time_s": 1.0, "canards": (1.0, -2.0, 3.0, -4.0),
            "body_velocity_mps": (12.0, -3.0, 1.0), "wind_enu_mps": (1.0, 0.0, 0.0),
            "temperature_k": 286.0, "pressure_pa": 90000.0, "humidity_ratio": 0.5,
            "parachute_cds_m2": 0.25, "cg_from_nose_m": 0.63,
        },),
        rain=Value(0), _weather_source="prueba",
        surface_stl_path=Text("C:/CAD/cohete-estanco.stl"),
        _vehicle={"geometry": {"body_length_m": .902, "reference_area_m2": .004}},
    )
    tab._weather_value = lambda _field, fallback: fallback
    request = CfdTab._request(tab, case_name="con-cad-fase-1", snapshot_time_s=1.0, snapshot_reason="despegue")
    assert request.rocket_stl_path == "C:/CAD/cohete-estanco.stl"
    assert request.mode == "snapshot" and request.execution_scope == "snapshot"
    assert request.canard_deg == (1.0, -2.0, 3.0, -4.0)
    assert request.inlet_velocity_schedule == ((0.0, 12.0, -3.0, 1.0),)
    assert request.recovery_cds_m2 == pytest.approx(0.25)
    assert request.ref_area_m2 == pytest.approx(.004)
    assert request.center_of_gravity_body_m == pytest.approx((-0.179, 0.0, 0.0))


def test_color_layer_filters_cover_each_visual_quantity() -> None:
    assert {"flow", "vortices", "particles", "rain", "drag", "lift", "side", "friction", "cfd_field"} <= set(DISPLAY_LAYERS)
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._layer_visibility = {key: True for key in DISPLAY_LAYERS}
    viewport._plotter = None
    viewport._streamline_names = []
    viewport._vortex_names = []
    viewport._force_actor_names = {}
    viewport._force_metrics = {}
    viewport.set_layer_visible("drag", False)
    assert not viewport.layer_visible("drag")
    with pytest.raises(ValueError, match="Capa CFD desconocida"):
        viewport.set_layer_visible("magenta", True)


def test_cfd_magnitude_selector_is_exclusive_and_covers_all_audited_views() -> None:
    _application = QApplication.instance() or QApplication([])
    _group, buttons = CfdTab._layer_controls()
    assert set(buttons) == {
        "velocity", "pressure", "vorticity", "turbulence",
        "drag", "lift", "side", "friction", "moment",
        "pressure_streamlines", "tke", "omega", "q_criterion",
    }
    assert set(buttons) == set(CFD_VISUAL_MODES)
    assert [key for key, button in buttons.items() if button.isChecked()] == ["velocity"]
    buttons["pressure"].click()
    assert [key for key, button in buttons.items() if button.isChecked()] == ["pressure"]


@pytest.mark.parametrize('mode,read_volume', [('pressure', False), ('moment', False),
                                            ('velocity', True), ('pressure_streamlines', True)])
def test_cfd_frame_renderer_reads_volume_only_when_selected_mode_needs_it(tmp_path, mode, read_volume):
    import numpy as np
    import pyvista as pv
    path = tmp_path / 'volume.vtu'; field = pv.Wavelet().cast_to_unstructured_grid()
    field['U'] = np.tile((10., 0, 0), (field.n_points, 1)); field.save(path)
    reads, renders = [], []
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._plotter = SimpleNamespace(add_text=lambda *args, **kwargs: None)
    viewport._pv = SimpleNamespace(read=lambda path: reads.append(path) or pv.read(path))
    viewport._cfd_frames = (SimpleNamespace(vtk_path=path, canard_deg=(0, 0, 0, 0)),)
    viewport._cfd_frame_index = None; viewport._cfd_layer = mode; viewport._canards = (0, 0, 0, 0)
    viewport._cfd_available_fields = {}; viewport._clear_active_cfd_visual = lambda: None
    viewport._set_visual_mode_background = lambda: None; viewport._render_scene = lambda: None
    viewport.set_canard_deflections = lambda angles: None
    viewport._render_active_cfd_mode = lambda field, frame: renders.append(field is not None)
    assert viewport.set_cfd_frame(0) == (0., 0., 0., 0.)
    assert bool(reads) is read_volume
    assert renders == [read_volume]


def test_cfd_robust_scalar_range_ignores_non_finite_outliers_and_centres_pressure() -> None:
    import numpy as np

    low, high = robust_scalar_range([-10.0, -2.0, 0.0, 2.0, 10.0, np.nan], symmetric=True)
    assert low == pytest.approx(-high)
    assert 8.0 < high <= 10.0


def test_streamline_rake_is_placed_upstream_of_actual_su2_velocity() -> None:
    import numpy as np
    import pyvista as pv

    viewport = CfdViewport.__new__(CfdViewport)
    viewport._pv = pv
    field = SimpleNamespace(point_data={"U": np.tile((-20.0, 0.0, 0.0), (20, 1))})

    seeds = viewport._streamline_seed_cloud(field)

    assert seeds.n_points == 64
    assert float(np.mean(seeds.points[:, 0])) > 0.60
    assert float(np.max(np.abs(seeds.points[:, 1]))) == pytest.approx(0.205, abs=1e-6)


def test_detailed_cfd_views_use_ranked_pathlines_and_surface_pressure_without_vortex_mass() -> None:
    source = Path(cfd_tab_module.__file__).with_name("cfd_viewport.py").read_text(encoding="utf-8")
    assert 'integration_direction = "forward"' in source
    assert 'cmap="coolwarm"' in source and "Presión manométrica" in source
    assert "_ranked_streamline_cells" in source and "Sin envolventes ni volúmenes decorativos" in source
    assert "_wake_seed_cloud" in source
    assert '("vorticity", "curlU")' in source
    assert 'vector_name = str(vortex_vectors)' in source
    vorticity_source = inspect.getsource(CfdViewport._add_real_vorticity_surface)
    assert 'scalars="Q"' not in vorticity_source
    assert "_add_vortex_rotation_rings" in vorticity_source
    assert "Anillo y flecha = sentido local de curl(U)" in source


def test_detailed_cfd_viewer_uses_neutral_background_and_clears_preview_text() -> None:
    source = Path(cfd_tab_module.__file__).with_name("cfd_viewport.py").read_text(encoding="utf-8")
    assert 'self._plotter.set_background("#f3f5f7", top="#cfd5db")' in source
    assert '"preview-notice", "cfd-caption"' in source
    assert 'name="force-legend", position="upper_right"' in source
    assert 'color="#17212b"' in source
    assert '"#087da8", "#dd642b", "#285f78"' in source


def test_turbulence_view_is_derived_from_su2_k_and_velocity() -> None:
    source = inspect.getsource(CfdViewport._discover_cfd_fields)
    assert 'field.point_data["k"]' in source
    assert 'field.point_data["U"]' in source
    assert 'field.point_data["turbulence_intensity_pct"]' in source


def test_cfd_and_canard_playback_have_independent_controls() -> None:
    source = Path(cfd_tab_module.__file__).read_text(encoding="utf-8")
    assert 'QPushButton("Reproducir CFD")' in source
    assert 'QPushButton("Reproducir canards")' in source
    assert "def _toggle_cfd_play" in source and "def _toggle_canards_play" in source
    assert "Reproducir CFD + canards" not in source


def test_color_layer_filters_hide_only_the_selected_actors() -> None:
    class Actor:
        def __init__(self) -> None:
            self.visible = True

        def SetVisibility(self, visible: bool) -> None:
            self.visible = visible

    class Plotter:
        def __init__(self) -> None:
            self.actors = {"streamline-0": Actor(), "force-0": Actor()}
            self.scalar_bars = {"Velocidad (m/s)": Actor()}

        def add_text(self, *_args: object, **_kwargs: object) -> None:
            pass

        def render(self) -> None:
            pass

    viewport = CfdViewport.__new__(CfdViewport)
    viewport._layer_visibility = {key: True for key in DISPLAY_LAYERS}
    viewport._plotter = Plotter()
    viewport._streamline_names = ["streamline-0"]
    viewport._vortex_names = []
    viewport._force_actor_names = {"drag": "force-0"}
    viewport._force_metrics = {"drag_n": 1.0}
    viewport.set_layer_visible("flow", False)
    assert not viewport._plotter.actors["streamline-0"].visible
    assert not viewport._plotter.scalar_bars["Velocidad (m/s)"].visible
    assert viewport._plotter.actors["force-0"].visible
    viewport.set_layer_visible("drag", False)
    assert not viewport._plotter.actors["force-0"].visible


def test_canard_hinges_stay_at_the_body_side_while_the_fin_rotates() -> None:
    bounds = (-0.4, 2.7, -2.7, 0.4, 61.3, 64.3)
    assert tuple(CfdViewport._canard_hinge_pivot(0, bounds)) == pytest.approx((-0.4, -1.15, 64.3))
    assert tuple(CfdViewport._canard_hinge_pivot(1, bounds)) == pytest.approx((1.15, -2.7, 64.3))
    assert tuple(CfdViewport._canard_hinge_pivot(2, bounds)) == pytest.approx((2.7, -1.15, 64.3))
    assert tuple(CfdViewport._canard_hinge_pivot(3, bounds)) == pytest.approx((1.15, 0.4, 64.3))


def test_primary_stl_canard_tip_moves_but_its_hinge_does_not() -> None:
    import numpy as np
    import pyvista as pv

    mesh = pv.read(ROOT / "data/models/ensamble_todo_v2.stl")
    split = CfdViewport._stl_components(mesh)
    assert split is not None
    _fixed, canards = split
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._length = float(mesh.bounds[5] - mesh.bounds[4])
    viewport._canard_meshes = [
        piece.copy(deep=True).translate(-np.asarray(mesh.center), inplace=False)
        for piece in canards
    ]
    fin = viewport._canard_meshes[0]
    pivot = CfdViewport._canard_hinge_pivot(0, fin.bounds)
    rest = viewport._canard_transform(0, 0.0)
    deflected = viewport._canard_transform(0, 15.0)
    pivot_h = np.append(pivot, 1.0)
    assert rest @ pivot_h == pytest.approx(deflected @ pivot_h)
    tip = fin.points[np.argmin(fin.points[:, 2])]
    assert np.linalg.norm((rest @ np.append(tip, 1.0)) - (deflected @ np.append(tip, 1.0))) > 0.01


def test_panned_terrain_keeps_its_geographic_offset_from_the_launch_site() -> None:
    viewport = RocketViewport.__new__(RocketViewport)
    viewport._samples = [SimpleNamespace(latitude_deg=25.0, longitude_deg=-100.0)]
    viewport._terrain = SimpleNamespace(
        center_east_m=12.0, center_north_m=-8.0,
        reference_latitude_deg=25.01, reference_longitude_deg=-99.99,
    )
    center = viewport._terrain_center_in_launch_enu()
    assert center[0] > 900.0
    assert center[1] > 1_000.0


def test_visual_canard_angle_is_readable_but_limited() -> None:
    assert CfdViewport._visual_canard_angle(15.0) == pytest.approx(15.0)
    assert CfdViewport._visual_canard_angle(-15.0) == pytest.approx(-15.0)
    assert CfdViewport._visual_canard_angle(120.0) == pytest.approx(90.0)


def test_canard_angle_control_accepts_negative_decimals_without_live_preview() -> None:
    _application = QApplication.instance() or QApplication([])
    control = CfdTab._spin(0.0, -15.0, 15.0, decimals=2, step=0.1)
    control.lineEdit().setText("-12.35")
    control.interpretText()
    assert control.value() == pytest.approx(-12.35)
    assert control.singleStep() == pytest.approx(0.1)
    assert not control.keyboardTracking()


def test_preview_changes_are_marked_dirty_until_the_apply_button_is_used() -> None:
    class Button:
        text = ""

        def setText(self, value: str) -> None:
            self.text = value

    class Readout:
        text = ""

        def setText(self, value: str) -> None:
            self.text = value

    tab = CfdTab.__new__(CfdTab)
    tab._preview_dirty = False
    tab.apply_preview_button = Button()
    tab.readout = Readout()
    tab._mark_preview_dirty(-12.35)
    assert tab._preview_dirty
    assert "Aplicar" in tab.apply_preview_button.text
    assert "sin aplicar" in tab.readout.text




def test_documented_flow_axis_convention_matches_alpha_and_beta() -> None:
    assert flow_direction(8.0, 0.0)[2] > 0.0  # positive alpha -> +Z
    assert flow_direction(0.0, 8.0)[1] > 0.0  # positive beta -> +Y/right


def test_orange_obj_groups_are_the_only_articulated_canards() -> None:
    assert CfdViewport._CANARD_GROUPS == (10, 13, 12, 11)
    assert set(CfdViewport._CANARD_GROUPS).isdisjoint(CfdViewport._FIXED_GROUPS)


def test_pid_replay_sends_its_exact_four_angles_to_the_orange_canard_viewport() -> None:
    class Scalar:
        def __init__(self, value: float) -> None:
            self._value = value

        def value(self) -> float:
            return self._value

    class Timeline:
        @staticmethod
        def maximum() -> int:
            return 600

    class Viewport:
        received: tuple[float, ...] | None = None

        def set_canard_deflections(self, canards: tuple[float, ...]) -> None:
            self.received = canards

    tab = CfdTab.__new__(CfdTab)
    tab.timeline = Timeline()
    tab._flight_schedule = (
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (1.0, 12.0, -7.0, -12.0, 7.0),
    )
    tab._flight_details = ()
    displayed: list[tuple[float, ...]] = []
    tab._set_pid_canard_readouts = displayed.append
    tab.viewport = Viewport()
    tab.speed = Scalar(20.0)
    tab.alpha = Scalar(2.0)
    tab.beta = Scalar(-1.0)
    tab.rain = Scalar(3.0)

    tab._animate_sample(600)

    assert displayed == [(12.0, -7.0, -12.0, 7.0)]
    assert tab.viewport.received == (12.0, -7.0, -12.0, 7.0)


def test_cfd_replay_accepts_legacy_dictionary_frames_without_crashing() -> None:
    class Viewport:
        @staticmethod
        def set_cfd_frame(index: int) -> tuple[float, float, float, float]:
            assert index == 0
            return (1.0, -2.0, 3.0, -4.0)

    class Label:
        text = ""

        def setText(self, value: str) -> None:
            self.text = value

    tab = CfdTab.__new__(CfdTab)
    tab._cfd_frame_count = 1
    tab.viewport = Viewport()
    tab._set_pid_canard_readouts = lambda values: None
    tab._last_cfd_result = SimpleNamespace(frames=({
        "time_s": 50.0, "force_n": (1.0, 2.0, 3.0), "moment_nm": (0.1, 0.2, 0.3),
    },))
    tab.history_detail = Label()

    CfdTab._animate_sample(tab, 0)

    assert "t = 50" in tab.history_detail.text
    assert "F = (1, 2, 3) N" in tab.history_detail.text


def test_snapshot_picker_loads_the_finished_phase_requested_by_the_user() -> None:
    class Selector:
        @staticmethod
        def currentIndex() -> int:
            return 1

        @staticmethod
        def currentText() -> str:
            return "2/5 · intermedio entre despegue y paracaídas · t=4.00 s"

    first, second = object(), object()
    tab = CfdTab.__new__(CfdTab)
    tab.snapshot_result_selector = Selector()
    tab._completed_snapshot_results = (first, second)
    captured: list[tuple[object, str]] = []
    tab.set_run_finished = lambda result, message: captured.append((result, message))

    CfdTab._show_selected_snapshot(tab)

    assert captured == [(second, "Mostrando snapshot CFD seleccionado: 2/5 · intermedio entre despegue y paracaídas · t=4.00 s")]


def test_packaged_cfd_tab_can_load_a_development_su2_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A locally packaged EXE can inspect the adjacent source-run VTK too."""
    project = tmp_path / "project"
    (project / "python" / "app").mkdir(parents=True)
    case_dir = project / "out" / "cfd" / "finished"; case_dir.mkdir(parents=True)
    vtk = case_dir / "VTK" / "case_500" / "internal.vtu"; vtk.parent.mkdir(parents=True); vtk.write_text("vtk", encoding="utf-8")
    frozen_root = project / "output" / "SultanaSimulator" / "_internal"; frozen_root.mkdir(parents=True)

    class Label:
        text = ""

        def setText(self, value: str) -> None:
            self.text = value

    class Tab:
        status = Label()
        finished: tuple[object, str] | None = None

        def set_run_finished(self, result: object, message: str) -> None:
            self.finished = (result, message)

    result = type("Result", (), {"is_su2": True, "vtk_path": vtk, "converged": True})()
    tab = Tab()
    monkeypatch.setattr(cfd_tab_module, "application_root", lambda: frozen_root)
    monkeypatch.setattr(cfd_tab_module, "parse_result", lambda path: result if path == case_dir else None)

    CfdTab._load_latest_result(tab)  # type: ignore[arg-type]

    assert tab.finished == (result, "Resultado CFD/SU2 cargado: finished")



def test_recovery_load_is_audited_separately_from_su2_force() -> None:
    force = recovery_force_from_cds((-3.0, 4.0, 0.0), 1.2, 0.30)
    # q = 15 Pa and q*CdS = 4.5 N, aligned with the actual air velocity.
    assert force == pytest.approx((-2.7, 3.6, 0.0))








def test_snapshot_selection_uses_three_distinct_ranked_states() -> None:
    selected = select_representative_snapshots((
        {"time_s": 0.0, "dynamic_pressure_pa": 5.0, "canards": (0, 0, 0, 0), "lateral_velocity_mps": 0.0},
        {"time_s": 1.0, "dynamic_pressure_pa": 20.0, "canards": (1, 0, 0, 0), "lateral_velocity_mps": 1.0},
        {"time_s": 2.0, "dynamic_pressure_pa": 18.0, "canards": (12, 0, 0, 0), "lateral_velocity_mps": 4.0},
        {"time_s": 3.0, "dynamic_pressure_pa": 15.0, "canards": (2, 0, 0, 0), "lateral_velocity_mps": 8.0},
    ))
    assert [entry.index for entry in selected] == [1, 2, 3]
    assert len({entry.source_time_s for entry in selected}) == 3


def test_naca_snapshot_is_normalized_and_audited(tmp_path: Path) -> None:
    model_dir = tmp_path / "data" / "models"; model_dir.mkdir(parents=True)
    shutil.copy2(ROOT / "data/models/ensamble_naca_661_212.stl", model_dir / "ensamble_naca_661_212.stl")
    case = prepare_case(tmp_path, CfdCaseRequest("naca-snapshot", "snapshot", 30, 0, 0, 0, (5, -5, 5, -5), False,
                                                  snapshot_source_time_s=1.25, snapshot_reason="máxima presión dinámica"),
                        rocket_stl=model_dir / "ensamble_naca_661_212.stl")
    audit = __import__("json").loads((case / "laboratory.json").read_text(encoding="utf-8"))
    assert audit["geometry"]["body_length_m"] == pytest.approx(0.902)
    assert audit["geometry"]["components_closed"] == 8 and audit["geometry"]["canards"] == 4
    assert audit["snapshot_reason"] == "máxima presión dinámica"
    assert (case / "geometry/rocket.stl").is_file()


def test_saved_laboratory_scenario_is_independent_and_loadable(tmp_path: Path) -> None:
    root = tmp_path / "project"; (root / "configs").mkdir(parents=True); (root / "data").mkdir()
    base = load_scenario(ROOT / "configs/vehicle/sultana_4canard.yaml", ROOT / "configs/environments/guadalupe_example.yaml")
    # Retain the registry only if the temporary root also holds it; the scenario
    # itself still preserves all calibration booleans unchanged.
    vehicle = dict(base.vehicle); vehicle.pop("parameter_registry_yaml", None)
    saved = save_laboratory_scenario(root, "Ensayo lluvia", vehicle, base.environment,
                                     [[0.0, 0.0], [1.0, 10.0]],
                                     [[0.0, 0.2, 0.7, 0.02, 0.2, 0.2], [1.0, 0.0, 0.6, 0.02, 0.2, 0.2]],
                                     [[0.0, 0.5, 2.0], [1.0, 0.6, 2.1]])
    assert saved.vehicle_path.parent.name == "ensayo-lluvia"
    assert saved.vehicle["propulsion"]["thrust_curve_csv"].startswith("configs/scenarios/ensayo-lluvia")
    assert (root / "configs" / "scenarios" / "ensayo-lluvia" / "data" / "aero_table.csv").is_file()
