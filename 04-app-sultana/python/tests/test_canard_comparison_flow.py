from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from app.main import MainWindow
from app.services.canard_comparison import (
    VariantConfigSet,
    VariantSelection,
    build_run_bundle,
)
from app.workers import VariantSimulationWorker


def fake_result(offset: float = 0.0):
    samples = []
    vertical = SimpleNamespace(
        w=2.0 ** -0.5, x=0.0, y=-(2.0 ** -0.5), z=0.0,
    )
    for time_s, altitude, east in (
        (0.0, 0.0, 0.0),
        (5.0, 100.0 + offset, 5.0),
        (10.0, 0.0, 10.0),
    ):
        samples.append(SimpleNamespace(
            time_s=time_s,
            altitude_agl_m=altitude,
            airspeed_mps=20.0,
            velocity_enu_mps=np.array([1.0, 0.0, altitude / 10.0]),
            position_enu_m=np.array([east, 0.0, altitude]),
            quaternion=vertical,
            latitude_deg=25.68 + east * 1e-5,
            longitude_deg=-100.31 + east * 1e-5,
            parachute_deployed=time_s >= 5.0,
        ))
    return SimpleNamespace(
        samples=samples,
        events=[],
        flight_prediction_allowed=False,
        classification="preliminary_analysis",
    )


def fake_config_set() -> VariantConfigSet:
    return VariantConfigSet(
        with_canards=SimpleNamespace(key="with"),
        without_canards=SimpleNamespace(key="without"),
        common_fingerprint="same-inputs",
    )


def test_worker_runs_only_selected_variants(monkeypatch, qtbot) -> None:
    calls = []
    monkeypatch.setattr(
        "sultana_core.run_simulation",
        lambda config: calls.append(config) or fake_result(),
    )
    worker = VariantSimulationWorker()
    bundles = []
    worker.completed.connect(bundles.append)

    worker.run(
        fake_config_set(),
        VariantSelection(False, True),
        {"flightdata_policy": "ignored"},
    )

    assert len(calls) == 1
    assert calls[0].key == "without"
    assert bundles[0].with_canards is None
    assert bundles[0].without_canards is not None
    assert bundles[0].common_inputs["common_fingerprint"] == "same-inputs"


def test_compare_failure_does_not_emit_partial_bundle(monkeypatch, qtbot) -> None:
    calls = 0

    def fail_second(_config):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("second failed")
        return fake_result()

    monkeypatch.setattr("sultana_core.run_simulation", fail_second)
    worker = VariantSimulationWorker()
    emitted, failed = [], []
    worker.completed.connect(emitted.append)
    worker.failed.connect(failed.append)

    worker.run(fake_config_set(), VariantSelection(True, True), {})

    assert emitted == []
    assert len(failed) == 1
    assert "second failed" in failed[0]


class _ResultTarget:
    def __init__(self) -> None:
        self.last_result = None

    def set_result(self, result) -> None:
        self.last_result = result


class _CfdTarget:
    def __init__(self) -> None:
        self.last_result = None

    def set_flight_result(self, result) -> None:
        self.last_result = result


class _MapTarget:
    def __init__(self) -> None:
        self.flight_variant_keys = set()

    def set_launch_site(self, *_args) -> None:
        pass

    def set_variant_flight(self, key, *_args) -> None:
        self.flight_variant_keys.add(key)


class _ViewportTarget:
    def __init__(self) -> None:
        self.last_result = None

    def show_result(self, result) -> None:
        self.last_result = result


def comparison_completion_harness():
    telemetry = _ResultTarget()
    cfd = _CfdTarget()
    map_target = _MapTarget()
    viewport = _ViewportTarget()
    simulator = SimpleNamespace(
        map=map_target,
        viewport=viewport,
        set_comparison_bundle=lambda _bundle: None,
        set_nominal_result_available=lambda *_args: None,
        set_animation_available=lambda *_args: None,
        set_flight_duration=lambda *_args: None,
        dispersion_requested=lambda: False,
        set_busy=lambda *_args: None,
    )
    return SimpleNamespace(
        _run_bundle=None,
        _result=None,
        _detail_variant="with_canards",
        _location_name="prueba",
        _variant_scenarios=None,
        simulator=simulator,
        telemetry=telemetry,
        cfd=cfd,
    )


def test_detail_variant_routes_telemetry_and_cfd_without_removing_both_map_paths() -> None:
    window = comparison_completion_harness()
    bundle = build_run_bundle(
        fake_result(20.0), fake_result(0.0), common_inputs={}
    )

    MainWindow._completed_bundle(window, bundle)
    MainWindow._select_detail_variant(window, "without_canards")

    assert window.telemetry.last_result is window._run_bundle.without_canards
    assert window.cfd.last_result is window._run_bundle.without_canards
    assert window.simulator.map.flight_variant_keys == {
        "with_canards",
        "without_canards",
    }
