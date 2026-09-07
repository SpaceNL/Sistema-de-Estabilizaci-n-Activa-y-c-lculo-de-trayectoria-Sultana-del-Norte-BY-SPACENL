from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from .config_loader import LoadedScenario, build_core_config
from .weather import WeatherProfile
from .weather_application import apply_weather_profile
from .canard_comparison import VariantScenarioSet


DEFAULT_UNCERTAINTIES = {
    "thrust_scale_std": 0.05, "dry_mass_scale_std": 0.02, "propellant_scale_std": 0.04,
    "cd_scale_std": 0.08, "wind_east_std_mps": 1.5, "wind_north_std_mps": 1.5,
    "recovery_delay_std_s": 0.15,
}


@dataclass(frozen=True)
class MonteCarloSummary:
    runs: int
    apogee_p95_m: tuple[float, float]
    max_speed_p95_mps: tuple[float, float]
    landing_center_enu_m: tuple[float, float]
    landing_semi_axes_95_m: tuple[float, float, float]
    descent_time_p95_s: tuple[float, float]
    sensitivities: dict[str, float]
    primary_dispersion_cause: str
    seed: int
    uncertainties: dict[str, float]

    def to_manifest(self) -> dict[str, Any]:
        return {
            "runs": self.runs, "seed": self.seed, "uncertainties": self.uncertainties,
            "apogee_p95_m": list(self.apogee_p95_m), "max_speed_p95_mps": list(self.max_speed_p95_mps),
            "landing_center_enu_m": list(self.landing_center_enu_m),
            "landing_semi_axes_95_m": list(self.landing_semi_axes_95_m),
            "descent_time_p95_s": list(self.descent_time_p95_s), "sensitivities": self.sensitivities,
            "primary_dispersion_cause": self.primary_dispersion_cause,
        }


@dataclass(frozen=True)
class PerturbationDraw:
    thrust: float
    dry_mass: float
    propellant: float
    cd: float
    wind_east: float
    wind_north: float
    recovery_delay: float


@dataclass(frozen=True)
class PairedMonteCarloSummary:
    with_canards: MonteCarloSummary
    without_canards: MonteCarloSummary
    requested_pairs: int
    valid_pairs: int
    failed_pairs: int
    seed: int

    def to_manifest(self) -> dict[str, Any]:
        return {
            "requested_pairs": self.requested_pairs,
            "valid_pairs": self.valid_pairs,
            "failed_pairs": self.failed_pairs,
            "seed": self.seed,
            "with_canards": self.with_canards.to_manifest(),
            "without_canards": self.without_canards.to_manifest(),
        }


def _interval(values: list[float]) -> tuple[float, float]:
    return tuple(float(value) for value in np.percentile(values, (2.5, 97.5)))  # type: ignore[return-value]


def ellipse_dimensions_label(semi_axes_95_m: tuple[float, float, float]) -> str:
    major, minor, _ = semi_axes_95_m
    return f"Elipse 95% — semiejes: {major:.0f} × {minor:.0f} m; extensión total: {2 * major:.0f} × {2 * minor:.0f} m"


def prepare_monte_carlo_config(
    scenario: LoadedScenario, weather_profile: WeatherProfile, launch_site: tuple[float, float, float] | None,
):
    """Build one draw's baseline with precisely the same weather as nominal."""
    cfg = build_core_config(scenario, duration_s=180.0, request_prediction=False)
    if launch_site:
        cfg.launch_site.latitude_deg, cfg.launch_site.longitude_deg, cfg.launch_site.altitude_msl_m = launch_site
    apply_weather_profile(cfg, weather_profile)
    return cfg


def _safe_correlation(values: list[float], landing_distance: np.ndarray) -> float:
    if np.std(values) < 1e-12 or np.std(landing_distance) < 1e-12:
        return 0.0
    return float(np.corrcoef(values, landing_distance)[0, 1])


def generate_draws(
    runs: int,
    seed: int,
    uncertainties: dict[str, float],
) -> tuple[PerturbationDraw, ...]:
    """Consume the random generator once and retain reproducible paired draws."""
    if runs <= 0:
        raise ValueError("El número de corridas debe ser positivo")
    rng = np.random.default_rng(seed)
    return tuple(
        PerturbationDraw(
            thrust=float(rng.normal(1.0, uncertainties["thrust_scale_std"])),
            dry_mass=float(rng.normal(1.0, uncertainties["dry_mass_scale_std"])),
            propellant=float(rng.normal(1.0, uncertainties["propellant_scale_std"])),
            cd=float(rng.normal(1.0, uncertainties["cd_scale_std"])),
            wind_east=float(rng.normal(0.0, uncertainties["wind_east_std_mps"])),
            wind_north=float(rng.normal(0.0, uncertainties["wind_north_std_mps"])),
            recovery_delay=float(
                rng.normal(0.0, uncertainties["recovery_delay_std_s"])
            ),
        )
        for _index in range(runs)
    )


def _apply_draw(config: object, draw: PerturbationDraw, turbulence_seed: int) -> None:
    config.vehicle.dry_mass_kg *= draw.dry_mass
    config.vehicle.propellant_mass_kg *= draw.propellant
    mass_curve = []
    for point in config.vehicle.mass_curve:
        point.propellant_mass_kg *= draw.propellant
        mass_curve.append(point)
    config.vehicle.mass_curve = mass_curve
    config.vehicle.parachute_deploy_delay_s = max(
        0.0, config.vehicle.parachute_deploy_delay_s + draw.recovery_delay
    )
    config.environment.mean_wind_enu_mps = np.asarray(
        config.environment.mean_wind_enu_mps, dtype=float
    ) + np.array([draw.wind_east, draw.wind_north, 0.0])
    config.environment.turbulence_seed = int(turbulence_seed)
    thrust = []
    for point in config.vehicle.thrust_curve:
        point.thrust_n *= draw.thrust
        thrust.append(point)
    config.vehicle.thrust_curve = thrust
    aero = []
    for point in config.vehicle.aero_curve:
        point.cd *= draw.cd
        aero.append(point)
    config.vehicle.aero_curve = aero


def _run_config(
    scenario: LoadedScenario,
    weather_profile: WeatherProfile,
    launch_site: tuple[float, float, float] | None,
    draw: PerturbationDraw,
    turbulence_seed: int,
) -> object:
    config = prepare_monte_carlo_config(scenario, weather_profile, launch_site)
    _apply_draw(config, draw, turbulence_seed)
    import sultana_core

    return sultana_core.run_simulation(config)


def _result_record(result: object) -> tuple[float, float, float, list[float]]:
    samples = result.samples
    apogee = max(float(sample.altitude_agl_m) for sample in samples)
    speed = max(float(sample.airspeed_mps) for sample in samples)
    parachute = next(
        (sample for sample in samples if sample.parachute_deployed), None
    )
    descent = float(samples[-1].time_s - parachute.time_s) if parachute else 0.0
    landing = samples[-1].position_enu_m
    return apogee, speed, descent, [float(landing[0]), float(landing[1])]


def _summary_from_records(
    records: list[tuple[float, float, float, list[float]]],
    draws: list[PerturbationDraw],
    *,
    seed: int,
    uncertainties: dict[str, float],
) -> MonteCarloSummary:
    apogees = [record[0] for record in records]
    speeds = [record[1] for record in records]
    descent_times = [record[2] for record in records]
    landing_array = np.asarray([record[3] for record in records])
    center = landing_array.mean(axis=0)
    covariance = np.cov(landing_array, rowvar=False)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    order = np.argsort(eigenvalues)[::-1]
    semi_axes = 2.4477 * np.sqrt(np.maximum(eigenvalues[order], 0.0))
    major_vector = eigenvectors[:, order[0]]
    heading = float(np.degrees(np.arctan2(major_vector[1], major_vector[0])))
    landing_distance = np.linalg.norm(landing_array - center, axis=1)
    draw_fields = {
        field: [float(getattr(draw, field)) for draw in draws]
        for field in (
            "thrust",
            "dry_mass",
            "propellant",
            "cd",
            "wind_east",
            "wind_north",
            "recovery_delay",
        )
    }
    sensitivities = {
        key: _safe_correlation(values, landing_distance)
        for key, values in draw_fields.items()
    }
    primary = max(sensitivities, key=lambda key: abs(sensitivities[key]))
    return MonteCarloSummary(
        len(records),
        _interval(apogees),
        _interval(speeds),
        (float(center[0]), float(center[1])),
        (float(semi_axes[0]), float(semi_axes[1]), heading),
        _interval(descent_times),
        sensitivities,
        primary,
        seed,
        uncertainties,
    )


def run_monte_carlo(
    scenario: LoadedScenario, weather_profile: WeatherProfile, runs: int = 100, seed: int = 20260729,
    launch_site: tuple[float, float, float] | None = None, wind_sigma_mps: float = 1.5,
    uncertainty_overrides: dict[str, float] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> MonteCarloSummary:
    """Run reproducible draws around an explicit, unperturbed weather profile."""
    if not 10 <= runs <= 1000:
        raise ValueError("Monte Carlo requires between 10 and 1000 runs")
    if wind_sigma_mps < 0:
        raise ValueError("Wind uncertainty must be non-negative")
    uncertainties = {**DEFAULT_UNCERTAINTIES, "wind_east_std_mps": wind_sigma_mps, "wind_north_std_mps": wind_sigma_mps, **(uncertainty_overrides or {})}
    draws = list(generate_draws(runs, seed, uncertainties))
    records: list[tuple[float, float, float, list[float]]] = []
    for index, draw in enumerate(draws):
        result = _run_config(
            scenario, weather_profile, launch_site, draw, seed + index
        )
        records.append(_result_record(result))
        if progress:
            progress(index + 1, runs)
    return _summary_from_records(
        records, draws, seed=seed, uncertainties=uncertainties
    )


def run_paired_monte_carlo(
    scenarios: VariantScenarioSet,
    weather_profile: WeatherProfile,
    runs: int = 100,
    seed: int = 20260824,
    launch_site: tuple[float, float, float] | None = None,
    wind_sigma_mps: float = 1.5,
    uncertainty_overrides: dict[str, float] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> PairedMonteCarloSummary:
    """Run both physical variants with identical random draws per pair."""
    if not 10 <= runs <= 1000:
        raise ValueError("Monte Carlo requiere entre 10 y 1000 pares")
    if wind_sigma_mps < 0:
        raise ValueError("La incertidumbre de viento no puede ser negativa")
    uncertainties = {
        **DEFAULT_UNCERTAINTIES,
        "wind_east_std_mps": wind_sigma_mps,
        "wind_north_std_mps": wind_sigma_mps,
        **(uncertainty_overrides or {}),
    }
    requested_draws = generate_draws(runs, seed, uncertainties)
    successful_draws: list[PerturbationDraw] = []
    with_records: list[tuple[float, float, float, list[float]]] = []
    without_records: list[tuple[float, float, float, list[float]]] = []
    failures = 0
    for index, draw in enumerate(requested_draws):
        try:
            with_result = _run_config(
                scenarios.with_canards,
                weather_profile,
                launch_site,
                draw,
                seed + index,
            )
            without_result = _run_config(
                scenarios.without_canards,
                weather_profile,
                launch_site,
                draw,
                seed + index,
            )
            with_record = _result_record(with_result)
            without_record = _result_record(without_result)
        except Exception:
            failures += 1
        else:
            successful_draws.append(draw)
            with_records.append(with_record)
            without_records.append(without_record)
        if progress:
            progress(index + 1, runs)
    if len(successful_draws) < 10:
        raise RuntimeError(
            "Monte Carlo pareado requiere al menos 10 pares válidos; "
            f"se obtuvieron {len(successful_draws)}"
        )
    return PairedMonteCarloSummary(
        with_canards=_summary_from_records(
            with_records,
            successful_draws,
            seed=seed,
            uncertainties=uncertainties,
        ),
        without_canards=_summary_from_records(
            without_records,
            successful_draws,
            seed=seed,
            uncertainties=uncertainties,
        ),
        requested_pairs=runs,
        valid_pairs=len(successful_draws),
        failed_pairs=failures,
        seed=seed,
    )
