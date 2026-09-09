from __future__ import annotations

from pathlib import Path
import zipfile

import pytest

from app.services.config_loader import (
    build_core_config,
    load_aero_table,
    load_mass_curve,
    load_scenario,
    load_thrust_curve,
    motor_options,
)
from app.services.openrocket import (
    OpenRocketImportError,
    apply_openrocket_model,
    load_openrocket,
    load_openrocket_project,
)
from app.services.openrocket_compatibility import (
    apply_openrocket_reference_environment,
    build_import_report,
    compose_openrocket_scenario,
)
from app.services.rasp_motor import load_rasp_motor


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"


ORK_XML = """<?xml version="1.0" encoding="utf-8"?>
<openrocket version="1.10" creator="OpenRocket 24.12">
  <rocket><name>Cohete de prueba</name><subcomponents><stage><subcomponents>
    <nosecone><name>Ojiva</name><overridemass>0.1</overridemass><overridecg>0.1</overridecg>
      <length>0.2</length><shape>ellipsoid</shape><aftradius>0.025</aftradius></nosecone>
    <bodytube><name>Cuerpo</name><overridemass>0.9</overridemass><overridecg>0.3</overridecg>
      <length>0.6</length><radius>0.025</radius><motormount><motor configid="external">
        <manufacturer>AeroTech</manufacturer><designation>H115DM</designation><length>0.2</length>
      </motor></motormount><subcomponents>
        <trapezoidfinset><name>Canards</name><position type="top">0.2</position>
          <overridemass>0.1</overridemass><overridecg>0.05</overridecg><fincount>4</fincount>
          <rootchord>0.1</rootchord><tipchord>0.05</tipchord><sweeplength>0.02</sweeplength><height>0.04</height>
        </trapezoidfinset>
        <parachute><name>Paracaídas</name><position type="top">0.05</position>
          <overridemass>0.1</overridemass><overridecg>0.02</overridecg><packedlength>0.08</packedlength>
          <packedradius>0.02</packedradius><diameter>0.5</diameter><linecount>10</linecount><cd>auto</cd>
        </parachute>
      </subcomponents></bodytube>
  </subcomponents></stage></subcomponents></rocket>
</openrocket>"""


def _ork(tmp_path: Path) -> Path:
    path = tmp_path / "rocket.ork"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("rocket.ork", ORK_XML)
    return path


def test_openrocket_import_extracts_airframe_and_reports_motor_needs_eng(tmp_path: Path) -> None:
    model = load_openrocket(_ork(tmp_path))
    assert model.name == "Cohete de prueba"
    assert model.dry_mass_kg == pytest.approx(1.2)
    assert model.body_length_m == pytest.approx(0.8)
    assert model.diameter_m == pytest.approx(0.05)
    assert model.parachute_area_m2 == pytest.approx(0.19634954)
    assert model.parachute_line_count == 10
    assert model.ignored_motors == ("AeroTech H115DM",)
    assert "Motor ORK declarado: AeroTech H115DM" in model.summary()
    assert "requiere curva .eng" in model.summary()


def test_openrocket_airframe_keeps_only_the_three_local_knsb_motor_choices(tmp_path: Path) -> None:
    base = load_scenario(
        ROOT / "configs/vehicle/sultana_4canard.yaml",
        ROOT / "configs/environments/guadalupe_example.yaml",
    )
    base.vehicle["propulsion"]["selected_motor_id"] = "knsb_10cm"
    imported = apply_openrocket_model(base, load_openrocket(_ork(tmp_path)))
    assert [identifier for identifier, _label in motor_options(imported)] == ["knsb_10cm", "knsb_15cm", "knsb_20cm"]
    assert imported.vehicle["mass"]["propellant_mass_kg"] == pytest.approx(0.125)
    assert load_mass_curve(imported)[0][1] == pytest.approx(0.125)
    assert load_mass_curve(imported)[-1][1] == 0.0
    assert len(load_aero_table(imported)) >= 2
    assert "AeroTech" not in str(imported.vehicle["propulsion"])
    assert imported.vehicle["physical_inventory"]["openrocket_import"]["ignored_motors"] == ["AeroTech H115DM"]


def test_invalid_or_missing_openrocket_mass_is_rejected(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.ork"
    invalid.write_text("<openrocket><rocket><name>Vacío</name></rocket></openrocket>", encoding="utf-8")
    with pytest.raises(OpenRocketImportError, match="masas utilizables"):
        load_openrocket(invalid)


def test_reference_ork_extracts_simulation_motor_recovery_and_metrics() -> None:
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    simulation = project.simulation

    assert project.model.dry_mass_kg == pytest.approx(0.8940792565)
    assert simulation is not None
    assert simulation.motor is not None
    assert simulation.motor.designation == "HP-H115DM"
    assert simulation.motor.delay_s == pytest.approx(14.0)
    assert simulation.rail_length_m == pytest.approx(1.0)
    assert simulation.wind_speed_mps == pytest.approx(2.0)
    assert simulation.launch_latitude_deg == pytest.approx(28.61)
    assert simulation.recovery is not None
    assert simulation.recovery.event == "ejection"
    assert simulation.metrics.apogee_m == pytest.approx(669.371)
    assert simulation.metrics.max_velocity_mps == pytest.approx(141.848)
    assert simulation.metrics.time_to_apogee_s == pytest.approx(11.209)
    assert simulation.metrics.flight_time_s == pytest.approx(72.024)


def test_reference_ork_separates_body_fixed_fins_and_canards() -> None:
    model = load_openrocket_project(FIXTURES / "aefcsefef.ork").model

    assert model.body_cn_alpha_per_rad > 0.0
    assert model.fixed_fin_cn_alpha_per_rad > 0.0
    assert model.canard_cn_alpha_per_rad > 0.0
    assert model.canard_cp_m < model.fixed_fin_cp_m
    assert (
        model.body_cn_alpha_per_rad
        + model.fixed_fin_cn_alpha_per_rad
        + model.canard_cn_alpha_per_rad
    ) == pytest.approx(model.total_cn_alpha_per_rad)


def test_import_report_marks_current_weather_and_unresolved_motor() -> None:
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    rows = build_import_report(
        project,
        rasp_motor=None,
        motor_id="knsb_20cm",
        environment_source="current",
    )
    by_parameter = {row.parameter: row for row in rows}

    assert by_parameter["OpenRocket motor"].status == "pending"
    assert by_parameter["Environment"].status == "replaced"
    assert "current map weather" in by_parameter["Environment"].applied_value.lower()


def test_ork_without_simulation_keeps_airframe_and_disables_reference(tmp_path: Path) -> None:
    project = load_openrocket_project(_ork(tmp_path))

    assert project.model.name == "Cohete de prueba"
    assert project.simulation is None


def _compatibility_inputs():
    base = load_scenario(
        ROOT / "configs/vehicle/sultana_4canard.yaml",
        ROOT / "configs/environments/guadalupe_example.yaml",
    )
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    motor = load_rasp_motor(FIXTURES / "h115dm.eng")
    return base, project, motor


def test_openrocket_motor_adds_inert_case_and_impulse_based_mass_curve() -> None:
    base, project, motor = _compatibility_inputs()
    scenario = compose_openrocket_scenario(
        base,
        project,
        selected_motor_id="openrocket:h115dm",
        rasp_motor=motor,
    )

    assert scenario.vehicle["mass"]["dry_mass_kg"] == pytest.approx(
        project.model.dry_mass_kg + 0.092
    )
    curve = load_mass_curve(scenario)
    assert curve[0][1] == pytest.approx(0.113)
    assert curve[-1][1] == pytest.approx(0.0)
    assert len(curve) == len(motor.points)
    assert load_thrust_curve(scenario)[-1] == pytest.approx((1.693, 0.0))


def test_knsb_selection_keeps_knsb_curve_on_openrocket_airframe() -> None:
    base, project, motor = _compatibility_inputs()
    scenario = compose_openrocket_scenario(
        base,
        project,
        selected_motor_id="knsb_20cm",
        rasp_motor=motor,
    )

    assert scenario.vehicle["propulsion"]["selected_motor_id"] == "knsb_20cm"
    assert load_thrust_curve(scenario)[-1][0] == pytest.approx(2.0)
    assert scenario.vehicle["recovery"]["mode"] == "apogee"


def test_reference_environment_overrides_core_config_only_when_selected() -> None:
    base, project, motor = _compatibility_inputs()
    scenario = compose_openrocket_scenario(
        base,
        project,
        selected_motor_id="openrocket:h115dm",
        rasp_motor=motor,
    )
    config = build_core_config(scenario, 180.0, False)
    assert project.simulation is not None
    apply_openrocket_reference_environment(config, project.simulation)

    assert config.rail.length_m == pytest.approx(1.0)
    assert config.launch_site.latitude_deg == pytest.approx(28.61)
    assert config.environment.mean_wind_enu_mps[0] == pytest.approx(-2.0, abs=1e-6)
