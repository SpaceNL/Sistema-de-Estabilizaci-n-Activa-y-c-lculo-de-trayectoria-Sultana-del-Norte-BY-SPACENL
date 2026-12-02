from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import monte_carlo
from app.services.canard_comparison import compose_variant_scenarios
from app.services.config_loader import load_scenario
from app.services.monte_carlo import (
    DEFAULT_UNCERTAINTIES,
    PairedMonteCarloSummary,
    generate_draws,
    run_paired_monte_carlo,
)
from app.services.openrocket import default_variant_paths
from app.services.openrocket_variants import load_variant_pair
from app.services.weather import WeatherProfile


ROOT = Path(__file__).resolve().parents[2]


def scenario_pair():
    base = load_scenario(
        ROOT / "configs/vehicle/sultana_4canard.yaml",
        ROOT / "configs/environments/guadalupe_example.yaml",
    )
    return compose_variant_scenarios(
        base,
        load_variant_pair(*default_variant_paths(ROOT)),
        selected_motor_id="knsb_20cm",
        rasp_motor=None,
    )


def weather_profile() -> WeatherProfile:
    return WeatherProfile(
        "paired-test", 298.15, 95_400.0, 0.006, (2.0, -1.0, 0.0), 0.0, {}
    )


def fake_result(index: int):
    samples = [
        SimpleNamespace(
            time_s=0.0,
            altitude_agl_m=0.0,
            airspeed_mps=0.0,
            parachute_deployed=False,
            position_enu_m=np.array([0.0, 0.0, 0.0]),
        ),
        SimpleNamespace(
            time_s=10.0,
            altitude_agl_m=100.0 + index,
            airspeed_mps=25.0,
            parachute_deployed=True,
            position_enu_m=np.array([float(index), float(index) * 0.5, 0.0]),
        ),
    ]
    return SimpleNamespace(samples=samples)


def uncertainties(wind_sigma: float) -> dict[str, float]:
    return {
        **DEFAULT_UNCERTAINTIES,
        "wind_east_std_mps": wind_sigma,
        "wind_north_std_mps": wind_sigma,
    }


def test_generate_draws_is_deterministic() -> None:
    first = generate_draws(10, 99, uncertainties(1.5))
    second = generate_draws(10, 99, uncertainties(1.5))

    assert first == second
    assert len(first) == 10
    assert first[:3] != first[3:6]


def test_paired_monte_carlo_applies_identical_draws_to_both_variants(
    monkeypatch,
) -> None:
    seen = {"with_canards": [], "without_canards": []}
    call_index = 0

    def capture(scenario, _weather, _launch_site, draw, _turbulence_seed):
        nonlocal call_index
        key = (
            "with_canards"
            if scenario.vehicle["actuators"]["canards_present"]
            else "without_canards"
        )
        seen[key].append(draw)
        result = fake_result(call_index // 2)
        call_index += 1
        return result

    monkeypatch.setattr(monte_carlo, "_run_config", capture)

    summary = run_paired_monte_carlo(
        scenario_pair(),
        weather_profile(),
        runs=10,
        seed=20260824,
        launch_site=(25.681, -100.311, 537.0),
        wind_sigma_mps=1.5,
    )

    assert seen["with_canards"] == seen["without_canards"]
    assert summary.valid_pairs == 10
    assert summary.with_canards.seed == summary.without_canards.seed == 20260824
    assert isinstance(summary, PairedMonteCarloSummary)


def test_paired_run_requires_ten_complete_pairs(monkeypatch) -> None:
    calls = 0

    def fail_after_nine(*_args):
        nonlocal calls
        calls += 1
        if calls > 18:
            raise RuntimeError("pair failed")
        return fake_result(calls // 2)

    monkeypatch.setattr(monte_carlo, "_run_config", fail_after_nine)

    with pytest.raises(RuntimeError, match="al menos 10 pares válidos"):
        run_paired_monte_carlo(
            scenario_pair(), weather_profile(), runs=10, seed=1
        )
