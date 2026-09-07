from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.main import MainWindow
from app.services.openrocket import load_openrocket_project
from app.services.rasp_motor import load_rasp_motor


FIXTURES = Path(__file__).parent / "fixtures"


class _Counter:
    def __init__(self) -> None:
        self.count = 0

    def __call__(self, *_args, **_kwargs) -> None:
        self.count += 1


def _fake_result():
    samples = [
        SimpleNamespace(
            time_s=0.0,
            latitude_deg=25.68,
            longitude_deg=-100.31,
            parachute_deployed=False,
        ),
        SimpleNamespace(
            time_s=12.0,
            latitude_deg=25.681,
            longitude_deg=-100.309,
            parachute_deployed=True,
        ),
        SimpleNamespace(
            time_s=30.0,
            latitude_deg=25.682,
            longitude_deg=-100.308,
            parachute_deployed=True,
        ),
    ]
    return SimpleNamespace(samples=samples, flight_prediction_allowed=False)


def _completion_harness(mode: str):
    viewport_shown = _Counter()
    flight_paths = _Counter()
    telemetry_results = _Counter()
    cfd_results = _Counter()
    map_stub = SimpleNamespace(
        set_launch_site=lambda *_args: None,
        set_flight_path=flight_paths,
    )
    simulator = SimpleNamespace(
        viewport=SimpleNamespace(show_result=viewport_shown),
        map=map_stub,
        set_nominal_result_available=lambda *_args: None,
        set_animation_available=lambda *_args: None,
        set_flight_duration=lambda *_args: None,
        dispersion_requested=lambda: False,
        set_busy=lambda *_args: None,
    )
    return SimpleNamespace(
        _rocket_mode=mode,
        _result=None,
        _location_name="prueba",
        simulator=simulator,
        telemetry=SimpleNamespace(set_result=telemetry_results),
        cfd=SimpleNamespace(set_flight_result=cfd_results),
        counters=(viewport_shown, flight_paths, telemetry_results, cfd_results),
    )


def test_openrocket_and_normal_results_use_existing_map_path() -> None:
    for mode in ("normal", "openrocket"):
        window = _completion_harness(mode)
        MainWindow._completed(window, _fake_result())

        assert [counter.count for counter in window.counters] == [1, 1, 1, 1]


def test_manifest_records_openrocket_rasp_and_reference_sources() -> None:
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    motor = load_rasp_motor(FIXTURES / "h115dm.eng")
    window = SimpleNamespace(
        _active_vehicle_path=Path("vehicle.yaml"),
        _active_environment_path=Path("environment.yaml"),
        _selected_motor_id="openrocket:h115dm",
        _rocket_mode="openrocket",
        _environment_source="openrocket",
        _openrocket_project=project,
        _openrocket_motor=motor,
        _monte_carlo_summary=None,
        _weather_context=None,
        _weather_profile=None,
        _scenario=SimpleNamespace(parameter_registry=None),
        simulator=SimpleNamespace(wind_uncertainty_mps=lambda: 1.5),
    )

    manifest = MainWindow._result_manifest(window)

    assert manifest["rocket_mode"] == "openrocket"
    assert manifest["environment_source"] == "openrocket"
    assert manifest["motor_source"] == "openrocket_rasp"
    assert manifest["rasp_motor"]["sha256"] == motor.sha256
    assert manifest["flightdata_policy"] == "ignored"
    assert manifest["flightdata_used"] is False
    assert "reference_metrics" not in manifest["openrocket_import"]
    assert {row["status"] for row in manifest["import_report"]} >= {"importado", "derivado"}
