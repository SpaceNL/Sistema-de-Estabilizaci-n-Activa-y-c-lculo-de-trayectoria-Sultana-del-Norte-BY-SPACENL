"""Physical comparison of the Sultana variants with and without canards.

Saved OpenRocket ``flightdata`` never enters this boundary.  Both variants are
built from their independent airframe properties and one shared Sultana
environment/motor snapshot.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import json
import math
from typing import Literal

import numpy as np

from .config_loader import LoadedScenario, build_core_config
from .openrocket import OpenRocketSimulationProfile
from .openrocket_compatibility import (
    apply_openrocket_reference_environment,
    compose_openrocket_scenario,
)
from .openrocket_variants import OpenRocketVariantPair
from .rasp_motor import RaspMotor
from .weather import WeatherProfile
from .weather_application import apply_weather_profile


VariantKey = Literal["with_canards", "without_canards"]


@dataclass(frozen=True)
class VariantSelection:
    with_canards: bool
    without_canards: bool

    def keys(self) -> tuple[VariantKey, ...]:
        if not self.with_canards and not self.without_canards:
            raise ValueError("Selecciona al menos una variante")
        return tuple(
            key
            for key, enabled in (
                ("with_canards", self.with_canards),
                ("without_canards", self.without_canards),
            )
            if enabled
        )


@dataclass(frozen=True)
class VariantScenarioSet:
    with_canards: LoadedScenario
    without_canards: LoadedScenario


@dataclass(frozen=True)
class VariantConfigSet:
    with_canards: object
    without_canards: object
    common_fingerprint: str


@dataclass(frozen=True)
class FlightMetrics:
    apogee_agl_m: float
    max_speed_mps: float
    max_acceleration_mps2: float
    duration_s: float
    landing_distance_m: float
    max_inclination_deg: float


@dataclass(frozen=True)
class MetricComparison:
    key: str
    label: str
    unit: str
    with_canards: float
    without_canards: float
    difference: float
    relative_percent: float | None


@dataclass(frozen=True)
class CanardRunBundle:
    with_canards: object | None
    without_canards: object | None
    metrics: tuple[MetricComparison, ...]
    common_inputs: dict[str, object]

    def result_for(self, key: VariantKey) -> object | None:
        return getattr(self, key)


def _tag_variant(
    scenario: LoadedScenario,
    *,
    variant: VariantKey,
    source: str,
    sha256: str,
) -> LoadedScenario:
    vehicle = copy.deepcopy(scenario.vehicle)
    environment = copy.deepcopy(scenario.environment)
    present = variant == "with_canards"
    vehicle["actuators"].update({
        "count": 4 if present else 0,
        "canards_present": present,
        "correction_enabled": present,
    })
    if not present:
        vehicle["aerodynamics"].update({
            "canard_surface": {
                "cn_alpha_per_rad": 0.0,
                "cp_axial_m": 0.0,
            },
            "canard_area_m2": 0.0,
            "canard_arm_m": 0.0,
            "canard_cl_alpha_per_rad": 0.0,
        })
        inventory = vehicle.setdefault("physical_inventory", {})
        inventory.pop("servos", None)
        inventory.pop("electronics", None)
        inventory["correction_system"] = {
            "present": False,
            "status": "eliminado físicamente en la variante sin canards",
        }
    else:
        vehicle.setdefault("physical_inventory", {})["correction_system"] = {
            "present": True,
            "status": "canards y corrección activos",
        }
    vehicle.setdefault("physical_inventory", {}).setdefault(
        "openrocket_import", {}
    ).update({
        "variant": variant,
        "source": source,
        "sha256": sha256,
        "flightdata_policy": "ignored",
    })
    return LoadedScenario(
        vehicle,
        environment,
        scenario.vehicle_path,
        scenario.environment_path,
        scenario.parameter_registry_path,
        scenario.parameter_registry,
    )


def compose_variant_scenarios(
    base: LoadedScenario,
    pair: OpenRocketVariantPair,
    *,
    selected_motor_id: str,
    rasp_motor: RaspMotor | None,
) -> VariantScenarioSet:
    """Compose both independent ORK airframes with exactly one motor choice."""
    with_scenario = compose_openrocket_scenario(
        base,
        pair.with_canards,
        selected_motor_id=selected_motor_id,
        rasp_motor=rasp_motor,
    )
    without_scenario = compose_openrocket_scenario(
        base,
        pair.without_canards,
        selected_motor_id=selected_motor_id,
        rasp_motor=rasp_motor,
    )
    return VariantScenarioSet(
        with_canards=_tag_variant(
            with_scenario,
            variant="with_canards",
            source=str(pair.with_canards.model.source_path),
            sha256=pair.with_sha256,
        ),
        without_canards=_tag_variant(
            without_scenario,
            variant="without_canards",
            source=str(pair.without_canards.model.source_path),
            sha256=pair.without_sha256,
        ),
    )


def _point_values(point: object) -> list[object]:
    return [
        float(point.altitude_agl_m),
        float(point.temperature_k),
        float(point.pressure_pa),
        float(point.relative_humidity),
        [float(value) for value in point.wind_enu_mps],
    ]


def _common_snapshot(config: object) -> dict[str, object]:
    vehicle = config.vehicle
    environment = config.environment
    return {
        "motor_curve": [
            [float(point.time_s), float(point.thrust_n)]
            for point in vehicle.thrust_curve
        ],
        "launch_site": [
            float(config.launch_site.latitude_deg),
            float(config.launch_site.longitude_deg),
            float(config.launch_site.altitude_msl_m),
        ],
        "weather": {
            "surface_temperature_k": float(environment.surface_temperature_k),
            "surface_pressure_pa": float(environment.surface_pressure_pa),
            "humidity_ratio": float(environment.humidity_ratio),
            "mean_wind_enu_mps": [
                float(value) for value in environment.mean_wind_enu_mps
            ],
            "turbulence_intensity_mps": float(environment.turbulence_intensity_mps),
            "turbulence_seed": int(environment.turbulence_seed),
            "rain_rate_mm_h": float(environment.rain_rate_mm_h),
            "rain_cd_delta": float(environment.rain_cd_delta),
            "profile": [_point_values(point) for point in environment.profile],
        },
        "rail": [
            float(config.rail.length_m),
            float(config.rail.elevation_rad),
            float(config.rail.azimuth_rad),
        ],
        "recovery": {
            "mode": str(vehicle.recovery_mode),
            "parachute_area_m2": float(vehicle.parachute_area_m2),
            "parachute_cd": float(vehicle.parachute_cd),
            "deploy_delay_s": float(vehicle.parachute_deploy_delay_s),
            "inflation_time_s": float(vehicle.parachute_inflation_time_s),
            "altitude_agl_m": float(vehicle.recovery_altitude_agl_m),
        },
        "numerics": {
            "duration_s": float(config.duration_s),
            "integration_step_s": float(config.integration_step_s),
            "telemetry_period_s": float(config.telemetry_period_s),
            "request_prediction": bool(config.request_flight_prediction),
        },
        "seeds": {
            "sensor": int(config.sensors.seed),
            "turbulence": int(environment.turbulence_seed),
        },
    }


def build_variant_configs(
    scenarios: VariantScenarioSet,
    *,
    duration_s: float,
    request_prediction: bool,
    weather_profile: WeatherProfile | None,
    launch_site: tuple[float, float, float] | None,
    openrocket_profile: OpenRocketSimulationProfile | None,
) -> VariantConfigSet:
    """Build both configs from one common environment snapshot."""
    if (weather_profile is None) == (openrocket_profile is None):
        raise ValueError("Selecciona exactamente una fuente de entorno")
    configs = [
        build_core_config(scenario, duration_s, request_prediction)
        for scenario in (scenarios.with_canards, scenarios.without_canards)
    ]
    for config in configs:
        if weather_profile is not None:
            apply_weather_profile(config, weather_profile)
            if launch_site is not None:
                (
                    config.launch_site.latitude_deg,
                    config.launch_site.longitude_deg,
                    config.launch_site.altitude_msl_m,
                ) = (float(value) for value in launch_site)
        else:
            apply_openrocket_reference_environment(config, openrocket_profile)
    with_snapshot = _common_snapshot(configs[0])
    without_snapshot = _common_snapshot(configs[1])
    if with_snapshot != without_snapshot:
        raise ValueError(
            "Las variantes no comparten exactamente clima, motor, riel y recuperación"
        )
    canonical = json.dumps(
        with_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return VariantConfigSet(
        with_canards=configs[0],
        without_canards=configs[1],
        common_fingerprint=hashlib.sha256(canonical).hexdigest(),
    )


def _inclination_deg(quaternion: object) -> float:
    w, x, y, z = (
        float(quaternion.w),
        float(quaternion.x),
        float(quaternion.y),
        float(quaternion.z),
    )
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 1e-12:
        return 0.0
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    body_x_up = 2.0 * (x * z - w * y)
    return math.degrees(math.acos(max(-1.0, min(1.0, body_x_up))))


def _flight_metrics(result: object) -> FlightMetrics:
    samples = list(result.samples)
    if not samples:
        raise ValueError("La simulación no contiene muestras")
    accelerations = []
    for first, second in zip(samples, samples[1:]):
        delta_t = float(second.time_s) - float(first.time_s)
        if delta_t > 0.0:
            delta_v = np.asarray(second.velocity_enu_mps, dtype=float) - np.asarray(
                first.velocity_enu_mps, dtype=float
            )
            accelerations.append(float(np.linalg.norm(delta_v) / delta_t))
    landing = np.asarray(samples[-1].position_enu_m, dtype=float)
    return FlightMetrics(
        apogee_agl_m=max(float(sample.altitude_agl_m) for sample in samples),
        max_speed_mps=max(float(sample.airspeed_mps) for sample in samples),
        max_acceleration_mps2=max(accelerations, default=0.0),
        duration_s=max(0.0, float(samples[-1].time_s) - float(samples[0].time_s)),
        landing_distance_m=float(np.linalg.norm(landing[:2])),
        max_inclination_deg=max(
            _inclination_deg(sample.quaternion) for sample in samples
        ),
    )


_METRICS = (
    ("apogee_agl_m", "Apogeo AGL", "m"),
    ("max_speed_mps", "Velocidad máxima", "m/s"),
    ("max_acceleration_mps2", "Aceleración máxima", "m/s²"),
    ("duration_s", "Duración de vuelo", "s"),
    ("landing_distance_m", "Distancia de aterrizaje", "m"),
    ("max_inclination_deg", "Inclinación máxima", "°"),
)


def build_run_bundle(
    with_canards: object | None,
    without_canards: object | None,
    *,
    common_inputs: dict[str, object],
) -> CanardRunBundle:
    """Build comparisons exclusively from native Sultana simulation results."""
    comparisons: list[MetricComparison] = []
    if with_canards is not None and without_canards is not None:
        with_metrics = _flight_metrics(with_canards)
        without_metrics = _flight_metrics(without_canards)
        for key, label, unit in _METRICS:
            with_value = float(getattr(with_metrics, key))
            without_value = float(getattr(without_metrics, key))
            difference = with_value - without_value
            relative = (
                None
                if abs(without_value) < 1e-12
                else 100.0 * difference / without_value
            )
            comparisons.append(MetricComparison(
                key=key,
                label=label,
                unit=unit,
                with_canards=with_value,
                without_canards=without_value,
                difference=difference,
                relative_percent=relative,
            ))
    return CanardRunBundle(
        with_canards=with_canards,
        without_canards=without_canards,
        metrics=tuple(comparisons),
        common_inputs=copy.deepcopy(common_inputs),
    )
