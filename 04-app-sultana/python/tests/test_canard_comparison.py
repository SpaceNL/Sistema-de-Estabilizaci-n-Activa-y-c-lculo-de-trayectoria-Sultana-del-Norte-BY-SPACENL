from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.services.canard_comparison import (
    VariantSelection,
    build_run_bundle,
    build_variant_configs,
    compose_variant_scenarios,
)
from app.services.config_loader import load_scenario
from app.services.openrocket import default_variant_paths
from app.services.openrocket_variants import load_variant_pair
from app.services.weather import WeatherProfile


ROOT = Path(__file__).resolve().parents[2]
VEHICLE = ROOT / "configs" / "vehicle" / "sultana_4canard.yaml"
ENVIRONMENT = ROOT / "configs" / "environments" / "guadalupe_example.yaml"


def contains(mapping: dict, expected: dict) -> bool:
    return all(mapping.get(key) == value for key, value in expected.items())


def current_weather_fixture() -> WeatherProfile:
    return WeatherProfile(
        source="test-current-weather",
        surface_temperature_k=303.15,
        surface_pressure_pa=95_500.0,
        humidity_ratio=0.008,
        mean_wind_enu_mps=(-2.8, 1.4, 0.0),
        rain_rate_mm_h=0.0,
        raw={"fixture": True},
        wind_gust_mps=4.2,
    )


def comparison_scenarios():
    pair = load_variant_pair(*default_variant_paths(ROOT))
    return compose_variant_scenarios(
        load_scenario(VEHICLE, ENVIRONMENT),
        pair,
        selected_motor_id="knsb_20cm",
        rasp_motor=None,
    )


def comparison_configs_fixture():
    return build_variant_configs(
        comparison_scenarios(),
        duration_s=180.0,
        request_prediction=False,
        weather_profile=current_weather_fixture(),
        launch_site=(25.681, -100.311, 537.0),
        openrocket_profile=None,
    )


def fake_result(apogee_m: float):
    samples = [
        SimpleNamespace(
            time_s=0.0,
            altitude_agl_m=0.0,
            airspeed_mps=0.0,
            velocity_enu_mps=np.array([0.0, 0.0, 0.0]),
            position_enu_m=np.array([0.0, 0.0, 0.0]),
            quaternion=SimpleNamespace(
                w=2.0 ** -0.5, x=0.0, y=-(2.0 ** -0.5), z=0.0,
            ),
        ),
        SimpleNamespace(
            time_s=10.0,
            altitude_agl_m=apogee_m,
            airspeed_mps=25.0,
            velocity_enu_mps=np.array([3.0, 4.0, 10.0]),
            position_enu_m=np.array([3.0, 4.0, apogee_m]),
            quaternion=SimpleNamespace(
                w=2.0 ** -0.5, x=0.0, y=-(2.0 ** -0.5), z=0.0,
            ),
        ),
        SimpleNamespace(
            time_s=20.0,
            altitude_agl_m=0.0,
            airspeed_mps=8.0,
            velocity_enu_mps=np.array([0.0, 0.0, -8.0]),
            position_enu_m=np.array([6.0, 8.0, 0.0]),
            quaternion=SimpleNamespace(
                w=2.0 ** -0.5, x=0.0, y=-(2.0 ** -0.5), z=0.0,
            ),
        ),
    ]
    return SimpleNamespace(samples=samples, events=[])


def test_variant_selection_requires_at_least_one_variant() -> None:
    assert VariantSelection(True, False).keys() == ("with_canards",)
    assert VariantSelection(False, True).keys() == ("without_canards",)
    assert VariantSelection(True, True).keys() == (
        "with_canards",
        "without_canards",
    )
    with pytest.raises(ValueError, match="at least one variant"):
        VariantSelection(False, False).keys()


def test_variant_scenarios_share_motor_but_keep_independent_mass_properties() -> None:
    scenarios = comparison_scenarios()
    with_vehicle = scenarios.with_canards.vehicle
    without_vehicle = scenarios.without_canards.vehicle

    assert with_vehicle["propulsion"]["selected_motor_id"] == "knsb_20cm"
    assert without_vehicle["propulsion"]["selected_motor_id"] == "knsb_20cm"
    assert with_vehicle["mass"]["dry_mass_kg"] == pytest.approx(0.894079256462313)
    assert without_vehicle["mass"]["dry_mass_kg"] == pytest.approx(0.47285775646231293)
    assert contains(with_vehicle["actuators"], {
        "count": 4,
        "canards_present": True,
        "correction_enabled": True,
    })
    assert contains(without_vehicle["actuators"], {
        "count": 0,
        "canards_present": False,
        "correction_enabled": False,
    })
    assert without_vehicle["aerodynamics"]["canard_surface"]["cn_alpha_per_rad"] == 0.0
    assert without_vehicle["aerodynamics"]["canard_area_m2"] == 0.0


def test_comparison_configs_have_identical_common_inputs() -> None:
    configs = comparison_configs_fixture()

    assert configs.common_fingerprint
    assert configs.with_canards.launch_site.latitude_deg == pytest.approx(
        configs.without_canards.launch_site.latitude_deg
    )
    assert configs.with_canards.launch_site.longitude_deg == pytest.approx(
        configs.without_canards.launch_site.longitude_deg
    )
    assert configs.with_canards.launch_site.altitude_msl_m == pytest.approx(
        configs.without_canards.launch_site.altitude_msl_m
    )
    assert tuple(configs.with_canards.environment.mean_wind_enu_mps) == tuple(
        configs.without_canards.environment.mean_wind_enu_mps
    )
    assert [
        (point.time_s, point.thrust_n)
        for point in configs.with_canards.vehicle.thrust_curve
    ] == [
        (point.time_s, point.thrust_n)
        for point in configs.without_canards.vehicle.thrust_curve
    ]


def test_config_builder_requires_exactly_one_environment_source() -> None:
    scenarios = comparison_scenarios()
    common = dict(
        scenarios=scenarios,
        duration_s=180.0,
        request_prediction=False,
        launch_site=(25.681, -100.311, 537.0),
    )
    with pytest.raises(ValueError, match="exactly one environment source"):
        build_variant_configs(
            **common, weather_profile=None, openrocket_profile=None,
        )
    with pytest.raises(ValueError, match="exactly one environment source"):
        build_variant_configs(
            **common,
            weather_profile=current_weather_fixture(),
            openrocket_profile=load_variant_pair(
                *default_variant_paths(ROOT)
            ).with_canards.simulation,
        )


def test_metric_delta_is_with_minus_without_and_never_reads_ork_metrics() -> None:
    bundle = build_run_bundle(
        fake_result(120.0),
        fake_result(100.0),
        common_inputs={"flightdata_policy": "ignored"},
    )
    apogee = next(item for item in bundle.metrics if item.key == "apogee_agl_m")

    assert apogee.with_canards == pytest.approx(120.0)
    assert apogee.without_canards == pytest.approx(100.0)
    assert apogee.difference == pytest.approx(20.0)
    assert apogee.relative_percent == pytest.approx(20.0)
    assert bundle.common_inputs["flightdata_policy"] == "ignored"


def test_metrics_use_velocity_differences_and_quaternion_inclination() -> None:
    bundle = build_run_bundle(fake_result(120.0), fake_result(100.0), common_inputs={})
    metrics = {metric.key: metric for metric in bundle.metrics}

    assert metrics["landing_distance_m"].with_canards == pytest.approx(10.0)
    assert metrics["max_acceleration_mps2"].with_canards == pytest.approx(
        np.linalg.norm(np.array([-3.0, -4.0, -18.0])) / 10.0
    )
    assert metrics["max_inclination_deg"].with_canards == pytest.approx(0.0, abs=1e-9)
