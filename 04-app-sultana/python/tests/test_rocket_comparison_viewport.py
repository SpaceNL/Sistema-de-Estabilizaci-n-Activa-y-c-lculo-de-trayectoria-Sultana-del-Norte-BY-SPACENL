from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from app.ui.rocket_viewport import RocketViewport


class FakeActor:
    def __init__(self) -> None:
        self.visible = True
        self.user_matrix = None

    def SetVisibility(self, visible: bool) -> None:
        self.visible = bool(visible)


class FakeCamera:
    def SetViewUp(self, *_args) -> None:
        pass


class FakePlotter:
    def __init__(self) -> None:
        self.names: list[str] = []
        self.camera = FakeCamera()
        self.camera_position = None
        self.suppress_rendering = True

    def clear(self) -> None:
        self.names.clear()

    def set_background(self, *_args, **_kwargs) -> None:
        pass

    def add_axes(self, **_kwargs) -> None:
        pass

    def add_mesh(self, _mesh, **kwargs):
        self.names.append(kwargs.get("name", ""))
        return FakeActor()

    def add_point_labels(self, *_args, **kwargs) -> None:
        self.names.append(kwargs.get("name", ""))

    def add_text(self, *_args, **kwargs) -> None:
        self.names.append(kwargs.get("name", ""))

    def render(self) -> None:
        pass


def sample(time_s: float, east_m: float, *, landed: bool = False):
    return SimpleNamespace(
        time_s=time_s,
        position_enu_m=np.array([east_m, 0.0, 0.0 if landed else time_s * 10.0]),
        velocity_enu_mps=np.array([1.0, 0.0, 10.0]),
        quaternion=SimpleNamespace(
            w=2.0 ** -0.5,
            x=0.0,
            y=-(2.0 ** -0.5),
            z=0.0,
        ),
        canard_deflection_rad=(0.01, -0.01, -0.01, 0.01),
        parachute_deployed=landed,
        rain_impact_force_n=0.0,
        latitude_deg=25.681,
        longitude_deg=-100.311,
    )


def result(times: tuple[float, ...], east_offset: float = 0.0):
    return SimpleNamespace(
        samples=[
            sample(time_s, east_offset + time_s, landed=index == len(times) - 1)
            for index, time_s in enumerate(times)
        ]
    )


def fake_bundle(
    *,
    with_times: tuple[float, ...] = (0.0, 2.0),
    without_times: tuple[float, ...] = (0.0, 1.0),
):
    with_result = result(with_times)
    without_result = result(without_times, east_offset=2.0)
    return SimpleNamespace(
        with_canards=with_result,
        without_canards=without_result,
        result_for=lambda key: (
            with_result if key == "with_canards" else without_result
        ),
    )


def viewport_with_fake_plotter() -> RocketViewport:
    import pyvista as pv

    viewport = RocketViewport.__new__(RocketViewport)
    viewport._plotter = FakePlotter()
    viewport._pv = pv
    viewport._samples = []
    viewport._render_enabled = False
    viewport._widget_visible = False
    viewport._closed = False
    viewport._render_pending = False
    viewport._visual_scale = 3.0
    viewport._extent = 50.0
    viewport._current_index = 0
    viewport._terrain = None
    viewport._rocket_mesh = None
    viewport._rocket_mesh_center = None
    viewport._rocket_mesh_length = 1.0
    viewport._rocket_actors = {}
    viewport._parachute_actor = None
    viewport._parachute_shroud_actors = []
    viewport._parachute_shroud_meshes = []
    viewport._parachute_line_count = 2
    viewport._variant_samples = {}
    viewport._variant_actor_sets = {}
    viewport._variant_actor_modes = {}
    viewport._variant_parachute_actors = {}
    viewport._variant_shroud_actors = {}
    viewport._variant_shroud_meshes = {}
    viewport._variant_times = {}
    viewport._primary_variant = "with_canards"
    return viewport


def test_without_variant_never_builds_canard_or_collar_actors() -> None:
    viewport = viewport_with_fake_plotter()
    viewport.show_bundle(fake_bundle(), "with_canards")
    viewport.set_playback_time(1.0)

    without_names = set(viewport._variant_actor_sets["without_canards"])
    assert "rocket-canards" not in without_names
    assert "rocket-collar" not in without_names
    assert not any(name.startswith("canard-") for name in without_names)
    assert "rocket-body" in without_names
    assert "rocket-nose" in without_names


def test_common_time_interpolates_both_results_and_clamps_landed_vehicle() -> None:
    viewport = viewport_with_fake_plotter()
    bundle = fake_bundle(with_times=(0.0, 2.0), without_times=(0.0, 1.0))
    viewport.show_bundle(bundle, "with_canards")

    viewport.set_playback_time(1.5)

    assert viewport._variant_times["with_canards"] == pytest.approx(1.5)
    assert viewport._variant_times["without_canards"] == pytest.approx(1.0)


def test_sample_index_uses_primary_time_for_both_variants() -> None:
    viewport = viewport_with_fake_plotter()
    viewport.show_bundle(
        fake_bundle(with_times=(0.0, 2.0), without_times=(0.0, 3.0)),
        "with_canards",
    )

    viewport.set_sample_index(1)

    assert viewport._variant_times == pytest.approx({
        "with_canards": 2.0,
        "without_canards": 2.0,
    })
