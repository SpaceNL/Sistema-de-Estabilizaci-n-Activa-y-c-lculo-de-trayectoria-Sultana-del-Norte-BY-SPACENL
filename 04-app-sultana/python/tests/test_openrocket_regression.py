from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.services.config_loader import build_core_config, load_scenario
from app.services.canard_comparison import (
    build_run_bundle,
    build_variant_configs,
    compose_variant_scenarios,
)
from app.services.openrocket import default_variant_paths, load_openrocket_project
from app.services.openrocket_compatibility import (
    apply_openrocket_reference_environment,
    compose_openrocket_scenario,
)
from app.services.openrocket_variants import load_variant_pair
from app.services.rasp_motor import load_rasp_motor
from app.services.weather import WeatherProfile


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"


def _inputs():
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    motor = load_rasp_motor(FIXTURES / "h115dm.eng")
    base = load_scenario(
        ROOT / "configs/vehicle/sultana_4canard.yaml",
        ROOT / "configs/environments/guadalupe_example.yaml",
    )
    scenario = compose_openrocket_scenario(
        base,
        project,
        selected_motor_id="openrocket:h115dm",
        rasp_motor=motor,
    )
    return project, scenario


def _run(*, calm: bool):
    import sultana_core

    project, scenario = _inputs()
    assert project.simulation is not None
    config = build_core_config(scenario, 180.0, request_prediction=False)
    apply_openrocket_reference_environment(config, project.simulation)
    if calm:
        config.environment.mean_wind_enu_mps = np.zeros(3)
        config.environment.turbulence_intensity_mps = 0.0
        config.sensors.attitude_noise_std_rad = 0.0
    return project, config, sultana_core.run_simulation(config)


@pytest.fixture(scope="module")
def reference_run():
    return _run(calm=False)


@pytest.fixture(scope="module")
def calm_run():
    return _run(calm=True)


def _metrics(result):
    samples = result.samples
    apogee_sample = max(samples, key=lambda sample: sample.altitude_agl_m)
    return SimpleNamespace(
        apogee_m=float(apogee_sample.altitude_agl_m),
        max_velocity_mps=max(float(sample.airspeed_mps) for sample in samples),
        time_to_apogee_s=float(apogee_sample.time_s),
        flight_time_s=float(samples[-1].time_s),
        apogee_sample=apogee_sample,
    )


def test_variant_results_are_computed_under_sultana_inputs_not_flightdata() -> None:
    import sultana_core

    pair = load_variant_pair(*default_variant_paths(ROOT))
    scenarios = compose_variant_scenarios(
        load_scenario(
            ROOT / "configs/vehicle/sultana_4canard.yaml",
            ROOT / "configs/environments/guadalupe_example.yaml",
        ),
        pair,
        selected_motor_id="knsb_20cm",
        rasp_motor=None,
    )
    weather = WeatherProfile(
        source="regression-current-weather",
        surface_temperature_k=303.15,
        surface_pressure_pa=95_500.0,
        humidity_ratio=0.008,
        mean_wind_enu_mps=(-2.8, 1.4, 0.0),
        rain_rate_mm_h=0.0,
        raw={},
        wind_gust_mps=4.2,
    )
    configs = build_variant_configs(
        scenarios,
        duration_s=180.0,
        request_prediction=False,
        weather_profile=weather,
        launch_site=(25.681, -100.311, 537.0),
        openrocket_profile=None,
    )

    assert configs.common_fingerprint
    assert pair.with_canards.simulation.metrics is not None  # recognized only
    with_result = sultana_core.run_simulation(configs.with_canards)
    without_result = sultana_core.run_simulation(configs.without_canards)
    bundle = build_run_bundle(
        with_result,
        without_result,
        common_inputs={"flightdata_policy": "ignored"},
    )

    assert bundle.common_inputs["flightdata_policy"] == "ignored"
    assert all(
        np.isfinite(value)
        for metric in bundle.metrics
        for value in (
            metric.with_canards,
            metric.without_canards,
            metric.difference,
        )
    )


def test_windless_vertical_reference_is_laterally_symmetric(calm_run) -> None:
    _project, _config, result = calm_run
    apogee = _metrics(result).apogee_sample

    assert np.linalg.norm(np.asarray(apogee.position_enu_m[:2], dtype=float)) < 0.5


def test_two_mps_crosswind_retains_most_of_calm_apogee(reference_run, calm_run) -> None:
    crosswind_apogee = _metrics(reference_run[2]).apogee_m
    calm_apogee = _metrics(calm_run[2]).apogee_m

    assert crosswind_apogee >= 0.70 * calm_apogee


def test_pid_vertical_start_has_no_singularity_saturation(calm_run) -> None:
    _project, config, result = calm_run
    early = [sample for sample in result.samples if sample.time_s <= 0.25]
    maximum = max(abs(float(value)) for sample in early for value in sample.canard_deflection_rad)

    assert config.controller.kp > 0.0
    assert maximum < 0.25 * config.vehicle.max_canard_deflection_rad


def test_reference_run_is_deterministic(reference_run) -> None:
    _project, _config, first = reference_run
    _project_again, _config_again, second = _run(calm=False)
    first_metrics, second_metrics = _metrics(first), _metrics(second)

    assert second_metrics.apogee_m == pytest.approx(first_metrics.apogee_m, abs=1e-9)
    assert second.samples[-1].position_enu_m == pytest.approx(first.samples[-1].position_enu_m, abs=1e-9)
