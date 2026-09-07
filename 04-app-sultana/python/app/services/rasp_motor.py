"""Validated, traceable reader for RASP ``.eng`` motor files."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re


class RaspMotorError(ValueError):
    """Raised when a RASP motor file is invalid or does not match an ORK motor."""


@dataclass(frozen=True)
class RaspMotor:
    source_path: Path
    sha256: str
    designation: str
    normalized_designation: str
    manufacturer: str
    diameter_m: float
    length_m: float
    delays: tuple[str, ...]
    propellant_mass_kg: float
    total_mass_kg: float
    points: tuple[tuple[float, float], ...]
    total_impulse_ns: float
    average_thrust_n: float
    peak_thrust_n: float
    burn_time_s: float


_MAX_ENG_BYTES = 2 * 1024 * 1024


def normalize_motor_designation(value: str) -> str:
    """Return the motor family without OpenRocket prefixes or delay suffixes."""
    normalized = re.sub(r"\s+", "", value).upper()
    normalized = re.sub(r"^HP-", "", normalized)
    return re.sub(r"-\d+(?:[A-Z]+)?$", "", normalized)


def _number(value: str, label: str, *, allow_zero: bool = False) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise RaspMotorError(f"{label} no es numérico") from exc
    if not math.isfinite(parsed) or parsed < 0.0 or (parsed == 0.0 and not allow_zero):
        qualifier = "no negativo" if allow_zero else "positivo"
        raise RaspMotorError(f"{label} debe ser {qualifier}")
    return parsed


def load_rasp_motor(path: str | Path) -> RaspMotor:
    """Load one RASP motor without trusting its extension or numeric contents."""
    source = Path(path).expanduser().resolve()
    if source.suffix.lower() != ".eng" or not source.is_file():
        raise RaspMotorError("Selecciona un archivo de motor existente con extensión .eng")
    if source.stat().st_size > _MAX_ENG_BYTES:
        raise RaspMotorError("El archivo .eng es demasiado grande")
    raw = source.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RaspMotorError("El archivo .eng debe usar texto UTF-8") from exc
    lines = [
        line.strip() for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(";")
    ]
    if len(lines) < 3:
        raise RaspMotorError("El archivo .eng necesita un encabezado y al menos dos puntos")
    header = lines[0].split()
    if len(header) < 7:
        raise RaspMotorError(
            "El encabezado .eng requiere designación, diámetro, longitud, retardos, masas y fabricante"
        )
    designation = header[0]
    diameter_m = _number(header[1], "diámetro") / 1000.0
    length_m = _number(header[2], "longitud") / 1000.0
    delays = tuple(part for part in re.split(r"[,/]", header[3]) if part)
    propellant_mass = _number(header[4], "masa de propelente")
    total_mass = _number(header[5], "masa total")
    if total_mass <= propellant_mass:
        raise RaspMotorError("La masa total debe ser mayor que la masa de propelente")
    manufacturer = " ".join(header[6:])

    points: list[tuple[float, float]] = []
    for line_number, line in enumerate(lines[1:], start=2):
        columns = line.split()
        if len(columns) != 2:
            raise RaspMotorError(f"La línea {line_number} debe contener tiempo y empuje")
        time_s = _number(columns[0], f"tiempo de la línea {line_number}", allow_zero=True)
        try:
            thrust_n = float(columns[1])
        except ValueError as exc:
            raise RaspMotorError(f"El empuje de la línea {line_number} no es numérico") from exc
        if not math.isfinite(thrust_n):
            raise RaspMotorError(f"El empuje de la línea {line_number} debe ser finito")
        if thrust_n < 0.0:
            raise RaspMotorError(f"El empuje no puede ser negativo en la línea {line_number}")
        if points and time_s <= points[-1][0]:
            raise RaspMotorError("Los tiempos de la curva deben ser estrictamente crecientes")
        points.append((time_s, thrust_n))
    if len(points) < 2:
        raise RaspMotorError("La curva .eng necesita al menos dos puntos")
    if points[0][0] > 0.0:
        points.insert(0, (0.0, 0.0))
    if points[-1][1] != 0.0:
        raise RaspMotorError("La curva .eng debe terminar con empuje cero")
    impulse = sum(
        (right[0] - left[0]) * 0.5 * (left[1] + right[1])
        for left, right in zip(points, points[1:])
    )
    if impulse <= 0.0:
        raise RaspMotorError("El impulso total de la curva debe ser positivo")
    burn_time = points[-1][0]
    return RaspMotor(
        source_path=source,
        sha256=hashlib.sha256(raw).hexdigest(),
        designation=designation,
        normalized_designation=normalize_motor_designation(designation),
        manufacturer=manufacturer,
        diameter_m=diameter_m,
        length_m=length_m,
        delays=delays,
        propellant_mass_kg=propellant_mass,
        total_mass_kg=total_mass,
        points=tuple(points),
        total_impulse_ns=impulse,
        average_thrust_n=impulse / burn_time,
        peak_thrust_n=max(thrust for _, thrust in points),
        burn_time_s=burn_time,
    )


def _manufacturer_key(value: str) -> str:
    key = re.sub(r"[^A-Z0-9]", "", value.upper())
    return "AEROTECH" if key in {"AT", "AEROTECH", "AEROTECHRCS"} else key


def validate_motor_match(
    motor: RaspMotor,
    *,
    manufacturer: str,
    designation: str,
    diameter_m: float,
    length_m: float,
) -> None:
    """Reject a curve that cannot represent the motor referenced by OpenRocket."""
    if normalize_motor_designation(designation) != motor.normalized_designation:
        raise RaspMotorError(
            f"La designación {motor.designation} no coincide con {designation}"
        )
    if _manufacturer_key(manufacturer) != _manufacturer_key(motor.manufacturer):
        raise RaspMotorError(
            f"El fabricante {motor.manufacturer} no coincide con {manufacturer}"
        )
    if abs(diameter_m - motor.diameter_m) > 0.001:
        raise RaspMotorError(
            f"El diámetro .eng {motor.diameter_m * 1000:.1f} mm no coincide con {diameter_m * 1000:.1f} mm"
        )
    if abs(length_m - motor.length_m) > 0.002:
        raise RaspMotorError(
            f"La longitud .eng {motor.length_m * 1000:.1f} mm no coincide con {length_m * 1000:.1f} mm"
        )
