from __future__ import annotations

from pathlib import Path

import pytest

from app.services.rasp_motor import (
    RaspMotorError,
    load_rasp_motor,
    normalize_motor_designation,
    validate_motor_match,
)


FIXTURES = Path(__file__).parent / "fixtures"


def test_h115dm_rasp_file_exposes_curve_mass_and_traceability() -> None:
    motor = load_rasp_motor(FIXTURES / "h115dm.eng")

    assert motor.designation == "H115DM-14A"
    assert motor.normalized_designation == "H115DM"
    assert motor.manufacturer == "AT"
    assert motor.diameter_m == pytest.approx(0.029)
    assert motor.length_m == pytest.approx(0.203)
    assert motor.propellant_mass_kg == pytest.approx(0.113)
    assert motor.total_mass_kg == pytest.approx(0.205)
    assert motor.points[0] == pytest.approx((0.0, 0.0))
    assert motor.points[-1] == pytest.approx((1.693, 0.0))
    assert motor.total_impulse_ns == pytest.approx(177.7, rel=0.01)
    assert len(motor.sha256) == 64


def test_motor_designations_normalize_openrocket_prefix_and_delay() -> None:
    assert normalize_motor_designation("HP-H115DM") == "H115DM"
    assert normalize_motor_designation("H115DM-14A") == "H115DM"


def test_rasp_parser_rejects_negative_thrust(tmp_path: Path) -> None:
    path = tmp_path / "bad.eng"
    path.write_text("H1 29 100 0 0.01 0.02 AT\n0 -1\n1 0\n", encoding="utf-8")

    with pytest.raises(RaspMotorError, match="empuje no puede ser negativo"):
        load_rasp_motor(path)


def test_rasp_parser_rejects_non_increasing_times(tmp_path: Path) -> None:
    path = tmp_path / "bad-time.eng"
    path.write_text("H1 29 100 0 0.01 0.02 AT\n0 1\n0 0\n", encoding="utf-8")

    with pytest.raises(RaspMotorError, match="estrictamente crecientes"):
        load_rasp_motor(path)


def test_motor_match_accepts_aerotech_alias_and_rejects_wrong_dimensions() -> None:
    motor = load_rasp_motor(FIXTURES / "h115dm.eng")
    validate_motor_match(
        motor,
        manufacturer="AeroTech",
        designation="HP-H115DM",
        diameter_m=0.029,
        length_m=0.203,
    )

    with pytest.raises(RaspMotorError, match="longitud"):
        validate_motor_match(
            motor,
            manufacturer="AeroTech",
            designation="HP-H115DM",
            diameter_m=0.029,
            length_m=0.150,
        )
