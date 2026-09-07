"""Composition and transparent reporting for OpenRocket compatibility mode."""
from __future__ import annotations

import copy
from dataclasses import dataclass
import math
from typing import Literal

from .openrocket import OpenRocketProject, OpenRocketSimulationProfile
from .rasp_motor import RaspMotor, validate_motor_match


ImportStatus = Literal["importado", "derivado", "sustituido", "ignorado", "pendiente"]


@dataclass(frozen=True)
class ImportReportRow:
    parameter: str
    openrocket_value: str
    applied_value: str
    status: ImportStatus
    explanation: str


def _number(value: float, unit: str, digits: int = 3) -> str:
    return f"{value:.{digits}f} {unit}".strip()


def build_import_report(
    project: OpenRocketProject,
    *,
    rasp_motor: RaspMotor | None,
    motor_id: str,
    environment_source: Literal["current", "openrocket"],
) -> tuple[ImportReportRow, ...]:
    """Describe every consequential OpenRocket import decision for the UI."""
    model, simulation = project.model, project.simulation
    rows: list[ImportReportRow] = [
        ImportReportRow("Masa seca del fuselaje", _number(model.dry_mass_kg, "kg"), _number(model.dry_mass_kg, "kg"), "importado", "Suma de masas de componentes sin motor."),
        ImportReportRow("CG seco", _number(model.cg_dry_m, "m"), _number(model.cg_dry_m, "m"), "importado", "Coordenada axial desde la punta."),
        ImportReportRow("Geometría", f"L {_number(model.body_length_m, 'm')} · Ø {_number(model.diameter_m * 1000, 'mm', 1)}", f"L {_number(model.body_length_m, 'm')} · Ø {_number(model.diameter_m * 1000, 'mm', 1)}", "importado", "Longitud, diámetro y área de referencia del fuselaje."),
        ImportReportRow("Fuselaje/ojiva", f"Cnα {model.body_cn_alpha_per_rad:.3f}/rad · CP {_number(model.body_cp_m, 'm')}", f"Cnα {model.body_cn_alpha_per_rad:.3f}/rad · CP {_number(model.body_cp_m, 'm')}", "derivado", "Contribución Barrowman separada de las superficies."),
        ImportReportRow("Aletas fijas", f"Cnα {model.fixed_fin_cn_alpha_per_rad:.3f}/rad · CP {_number(model.fixed_fin_cp_m, 'm')}", f"Cnα {model.fixed_fin_cn_alpha_per_rad:.3f}/rad · CP {_number(model.fixed_fin_cp_m, 'm')}", "derivado", "Conjunto posterior identificado como aletas pasivas."),
        ImportReportRow("Canards", f"Cnα {model.canard_cn_alpha_per_rad:.3f}/rad · CP {_number(model.canard_cp_m, 'm')}", f"Cnα {model.canard_cn_alpha_per_rad:.3f}/rad · CP {_number(model.canard_cp_m, 'm')}", "derivado", "Conjunto delantero identificado como superficies de control."),
    ]
    if model.parachute_area_m2 is None:
        rows.append(ImportReportRow("Paracaídas", "No definido", "Recuperación Sultana", "sustituido", "El proyecto no contiene un paracaídas utilizable."))
    else:
        rows.append(ImportReportRow("Paracaídas", _number(model.parachute_area_m2, "m²"), _number(model.parachute_area_m2, "m²"), "importado", "Área, Cd y número de líneas del sistema de recuperación."))

    reference_motor = None if simulation is None else simulation.motor
    if reference_motor is None:
        rows.append(ImportReportRow("Motor OpenRocket", "No definido", "No disponible", "ignorado", "No existe una referencia de motor en la simulación."))
    elif rasp_motor is None:
        rows.append(ImportReportRow("Motor OpenRocket", f"{reference_motor.manufacturer} {reference_motor.designation}", "Falta curva .eng", "pendiente", "Vincula una curva RASP compatible para habilitar este motor."))
    else:
        rows.append(ImportReportRow("Motor OpenRocket", f"{reference_motor.manufacturer} {reference_motor.designation}", f"{rasp_motor.manufacturer} {rasp_motor.designation}", "importado", f"Curva SHA-256 {rasp_motor.sha256[:12]}… · impulso {rasp_motor.total_impulse_ns:.1f} N·s."))
    selected_label = "Motor OpenRocket (.eng)" if motor_id.startswith("openrocket:") else f"Motor local {motor_id}"
    selected_status: ImportStatus = "importado" if motor_id.startswith("openrocket:") and rasp_motor is not None else "sustituido"
    rows.append(ImportReportRow("Propulsión utilizada", "Motor de la configuración ORK", selected_label, selected_status, "El selector de motor controla la curva y las masas usadas por el núcleo."))

    if environment_source == "openrocket" and simulation is not None:
        rows.append(ImportReportRow("Entorno", f"{simulation.atmosphere_model.upper()} · viento {_number(simulation.wind_speed_mps, 'm/s')}", "Condiciones de referencia OpenRocket", "importado", "Sitio, atmósfera, viento y riel provienen de <simulation>."))
        rows.append(ImportReportRow("Riel", _number(simulation.rail_length_m, "m"), _number(simulation.rail_length_m, "m"), "importado", "Longitud y orientación de la referencia OpenRocket."))
    else:
        reference = "Sin simulación" if simulation is None else f"{simulation.atmosphere_model.upper()} · viento {_number(simulation.wind_speed_mps, 'm/s')}"
        rows.append(ImportReportRow("Entorno", reference, "Clima actual del mapa", "sustituido", "La ubicación, terreno y perfil Open-Meteo cargados permanecen activos."))
        rows.append(ImportReportRow("Riel", "Referencia ORK no aplicada", "Riel del escenario Sultana", "sustituido", "El entorno actual conserva el riel configurado localmente."))
    return tuple(rows)


def _cylinder_inertia(mass_kg: float, radius_m: float, length_m: float) -> tuple[float, float, float]:
    axial = 0.5 * mass_kg * radius_m * radius_m
    transverse = mass_kg * (3.0 * radius_m * radius_m + length_m * length_m) / 12.0
    return axial, transverse, transverse


def _combined_inertia(
    first_mass: float,
    first_cg: float,
    first_inertia: tuple[float, float, float],
    second_mass: float,
    second_cg: float,
    second_inertia: tuple[float, float, float],
) -> tuple[float, tuple[float, float, float]]:
    total = first_mass + second_mass
    cg = (first_mass * first_cg + second_mass * second_cg) / max(total, 1e-12)
    return cg, (
        first_inertia[0] + second_inertia[0],
        first_inertia[1] + first_mass * (first_cg - cg) ** 2 + second_inertia[1] + second_mass * (second_cg - cg) ** 2,
        first_inertia[2] + first_mass * (first_cg - cg) ** 2 + second_inertia[2] + second_mass * (second_cg - cg) ** 2,
    )


def _remaining_propellant_curve(motor: RaspMotor) -> list[tuple[float, float]]:
    remaining: list[tuple[float, float]] = []
    accumulated_impulse = 0.0
    previous_time, previous_thrust = motor.points[0]
    remaining.append((previous_time, motor.propellant_mass_kg))
    for time_s, thrust_n in motor.points[1:]:
        accumulated_impulse += 0.5 * (previous_thrust + thrust_n) * (time_s - previous_time)
        fraction = max(0.0, 1.0 - accumulated_impulse / max(motor.total_impulse_ns, 1e-12))
        remaining.append((time_s, motor.propellant_mass_kg * fraction))
        previous_time, previous_thrust = time_s, thrust_n
    if remaining:
        remaining[-1] = (remaining[-1][0], 0.0)
    return remaining


def compose_openrocket_scenario(
    base: object,
    project: OpenRocketProject,
    *,
    selected_motor_id: str,
    rasp_motor: RaspMotor | None,
):
    """Compose an OpenRocket airframe with either local KNSB or linked RASP propulsion."""
    from .config_loader import LoadedScenario, motor_options
    from .openrocket import OpenRocketImportError, apply_openrocket_model

    if not isinstance(base, LoadedScenario):
        raise TypeError("base must be a LoadedScenario")
    base_vehicle = copy.deepcopy(base.vehicle)
    base_environment = copy.deepcopy(base.environment)
    local_ids = {identifier for identifier, _label in motor_options(base)}
    if selected_motor_id in local_ids:
        base_vehicle["propulsion"]["selected_motor_id"] = selected_motor_id
    working = LoadedScenario(
        base_vehicle,
        base_environment,
        base.vehicle_path,
        base.environment_path,
        base.parameter_registry_path,
        base.parameter_registry,
    )
    scenario = apply_openrocket_model(working, project.model)
    vehicle = copy.deepcopy(scenario.vehicle)
    environment = copy.deepcopy(scenario.environment)
    canards_present = bool(project.model.has_canards)
    vehicle["actuators"].update({
        "count": 4 if canards_present else 0,
        "canards_present": canards_present,
        "correction_enabled": canards_present,
    })
    if not canards_present:
        vehicle["aerodynamics"].update({
            "canard_surface": {
                "cn_alpha_per_rad": 0.0,
                "cp_axial_m": 0.0,
            },
            "canard_area_m2": 0.0,
            "canard_arm_m": 0.0,
            "canard_cl_alpha_per_rad": 0.0,
        })

    if selected_motor_id in local_ids:
        vehicle["propulsion"]["selected_motor_id"] = selected_motor_id
        vehicle["recovery"]["mode"] = "apogee"
        vehicle["recovery"].pop("altitude_agl_m", None)
        return LoadedScenario(
            vehicle,
            environment,
            scenario.vehicle_path,
            scenario.environment_path,
            scenario.parameter_registry_path,
            scenario.parameter_registry,
        )

    if not selected_motor_id.startswith("openrocket:"):
        raise OpenRocketImportError(f"Motor no reconocido: {selected_motor_id}")
    profile = project.simulation
    reference = None if profile is None else profile.motor
    if reference is None or rasp_motor is None:
        raise OpenRocketImportError("El motor OpenRocket requiere su referencia ORK y una curva RASP .eng compatible")
    validate_motor_match(
        rasp_motor,
        manufacturer=reference.manufacturer,
        designation=reference.designation,
        diameter_m=reference.diameter_m,
        length_m=reference.length_m,
    )

    model = project.model
    inert_mass = max(0.0, rasp_motor.total_mass_kg - rasp_motor.propellant_mass_kg)
    motor_radius = max(0.5 * rasp_motor.diameter_m, 1e-6)
    inert_local_inertia = _cylinder_inertia(inert_mass, motor_radius, rasp_motor.length_m)
    dry_cg, dry_inertia = _combined_inertia(
        model.dry_mass_kg,
        model.cg_dry_m,
        model.inertia_dry_kg_m2,
        inert_mass,
        reference.axial_center_m,
        inert_local_inertia,
    )
    combined_dry_mass = model.dry_mass_kg + inert_mass
    mass_curve: list[list[float]] = []
    propellant_local_full = _cylinder_inertia(
        rasp_motor.propellant_mass_kg, motor_radius, rasp_motor.length_m
    )
    for time_s, propellant_mass in _remaining_propellant_curve(rasp_motor):
        fraction = propellant_mass / max(rasp_motor.propellant_mass_kg, 1e-12)
        propellant_inertia = tuple(value * fraction for value in propellant_local_full)
        current_cg, current_inertia = _combined_inertia(
            combined_dry_mass,
            dry_cg,
            dry_inertia,
            propellant_mass,
            reference.axial_center_m,
            propellant_inertia,
        )
        mass_curve.append([time_s, propellant_mass, current_cg, *current_inertia])
    wet_cg = mass_curve[0][2]
    wet_inertia = mass_curve[0][3:6]

    vehicle["mass"].update({
        "dry_mass_kg": combined_dry_mass,
        "propellant_mass_kg": rasp_motor.propellant_mass_kg,
        "cg_dry_m": dry_cg,
        "cg_wet_m": wet_cg,
        "inertia_dry_kg_m2": list(dry_inertia),
        "inertia_wet_kg_m2": wet_inertia,
        "mass_curve_inline": mass_curve,
    })
    vehicle["mass"].pop("mass_curve_csv", None)
    motor_record = {
        "id": selected_motor_id,
        "label": f"{rasp_motor.manufacturer} {rasp_motor.designation} · OpenRocket/.eng",
        "grain_length_m": rasp_motor.length_m,
        "propellant_mass_kg": rasp_motor.propellant_mass_kg,
        "burn_time_s": rasp_motor.burn_time_s,
        "thrust_curve_inline": [list(point) for point in rasp_motor.points],
        "sha256": rasp_motor.sha256,
    }
    motors = [
        copy.deepcopy(item)
        for item in vehicle["propulsion"].get("motors", [])
        if item.get("id") != selected_motor_id
    ]
    motors.append(motor_record)
    vehicle["propulsion"].update({
        "selected_motor_id": selected_motor_id,
        "motors": motors,
        "burn_time_s": rasp_motor.burn_time_s,
    })
    recovery = profile.recovery
    recovery_event = "ejection" if recovery is None else recovery.event
    recovery_mode = recovery_event if recovery_event in {"apogee", "ejection", "altitude"} else "apogee"
    delay = 0.0 if recovery is None else max(0.0, recovery.delay_s)
    if recovery_mode == "ejection":
        delay += max(0.0, reference.delay_s)
    vehicle["recovery"]["mode"] = recovery_mode
    vehicle["recovery"]["parachute_deploy_delay_s"] = delay
    if recovery_mode == "altitude" and recovery is not None and recovery.altitude_m is not None:
        vehicle["recovery"]["altitude_agl_m"] = recovery.altitude_m
    else:
        vehicle["recovery"].pop("altitude_agl_m", None)
    vehicle["calibration"].update({
        "thrust_curve": False,
        "mass_properties": False,
        "aerodynamics": False,
    })
    vehicle.setdefault("physical_inventory", {}).setdefault("openrocket_import", {}).update({
        "motor_curve": str(rasp_motor.source_path),
        "motor_curve_sha256": rasp_motor.sha256,
        "status": "airframe and reference simulation composed in native 6-DoF mode",
    })
    return LoadedScenario(
        vehicle,
        environment,
        scenario.vehicle_path,
        scenario.environment_path,
        scenario.parameter_registry_path,
        scenario.parameter_registry,
    )


def apply_openrocket_reference_environment(
    config: object,
    profile: OpenRocketSimulationProfile,
) -> None:
    """Apply saved ORK launch conditions to one core config without changing UI weather state."""
    import numpy as np

    config.launch_site.latitude_deg = profile.launch_latitude_deg
    config.launch_site.longitude_deg = profile.launch_longitude_deg
    config.launch_site.altitude_msl_m = profile.launch_altitude_msl_m
    config.rail.length_m = profile.rail_length_m
    config.rail.elevation_rad = math.radians(profile.rail_elevation_deg)
    config.rail.azimuth_rad = math.radians(profile.rail_azimuth_deg)
    config.environment.surface_temperature_k = 288.15
    config.environment.surface_pressure_pa = 101325.0
    config.environment.humidity_ratio = 0.0
    config.environment.profile = []
    direction = profile.wind_direction_rad
    config.environment.mean_wind_enu_mps = np.array(
        [
            -profile.wind_speed_mps * math.sin(direction),
            -profile.wind_speed_mps * math.cos(direction),
            0.0,
        ],
        dtype=float,
    )
    config.environment.turbulence_intensity_mps = max(0.0, profile.wind_turbulence_mps)
