"""SU2 CFD service. Static snapshots and shared flight-history contracts."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import queue
import uuid
import zipfile
from collections import deque
from dataclasses import asdict, dataclass, replace, field
from pathlib import Path
from typing import Callable

from app.services.cfd_geometry import NACA_MODEL_STL, PHYSICAL_BODY_LENGTH_M, prepare_snapshot_surface


PRIMARY_MODEL_STL = NACA_MODEL_STL


@dataclass(frozen=True)
class ExecutionBackend:
    label: str
    uses_gpu: bool
    detail: str


def select_execution_backend(*, cuda_solver_available: bool = False, gpu_runtime_available: bool = False, mpi_cores: int = 1) -> ExecutionBackend:
    if getattr(sys, 'frozen', False):
        return ExecutionBackend('CPU/OpenMP', False, f'SU2 nativo integrado en CPU con {mpi_cores} hilos OpenMP.')
    return ExecutionBackend("CPU paralelo" if mpi_cores > 1 else "CPU", False, "SU2 ejecuta este backend en CPU; MPI si se solicitan varios procesos.")

class CfdRunFailure(RuntimeError):
    """A solver failure that preserves the actionable phase and log location."""

    def __init__(self, phase: str, detail: str, log_path: Path, last_line: str = "") -> None:
        self.phase = phase
        self.log_path = log_path
        self.last_line = last_line
        lowered = detail.lower()
        self.status = "cancelled" if "cancel" in lowered else "timeout" if "timeout" in lowered else "failed"
        tail = f" Última línea: {last_line[:240]}." if last_line else ""
        super().__init__(f"Fase {phase}: {detail}.{tail} Log: {log_path}")


@dataclass(frozen=True)
class CfdCaseRequest:
    case_name: str
    mode: str  # snapshot | steady | transient
    speed_mps: float
    alpha_deg: float
    beta_deg: float
    rain_rate_mm_h: float
    canard_deg: tuple[float, float, float, float]
    use_multiphase: bool
    # Leave capacity for the desktop UI and WSL while using the CPU
    # available on a typical development laptop.  The solver is launched with
    # MPI, so this is an actual parallelism setting rather than only a SU2
    # quota.
    cores: int = field(default_factory=lambda: 2 if getattr(sys, 'frozen', False) else max(2, min(6, (os.cpu_count() or 4) - 2)))
    memory_gb: int = 6
    canard_schedule: tuple[tuple[float, float, float, float, float], ...] = ()
    # Airspeed magnitude from the 6-DoF solution. A transient case uses this
    # table at the inlet instead of confusing ambient wind with vehicle speed.
    speed_schedule: tuple[tuple[float, float], ...] = ()
    # Body-axis relative air velocity from the 6-DoF solution. When available
    # it takes precedence over ``speed_schedule`` so crosswind and attitude
    # reach the SU2 inlet rather than becoming display-only metadata.
    inlet_velocity_schedule: tuple[tuple[float, float, float, float], ...] = ()
    wind_enu_mps: tuple[float, float, float] = (0.0, 0.0, 0.0)
    weather_source: str = ""
    temperature_k: float = 288.15
    pressure_pa: float = 101325.0
    humidity_ratio: float = 0.0
    turbulence_intensity_mps: float = 0.0
    transient_end_time_s: float = 1.5
    transient_write_interval_s: float = 0.05
    execution_scope: str = "full_flight"  # full_flight | motion_interval | steady
    source_time_start_s: float = 0.0
    source_time_end_s: float = 0.0
    # Optional user-provided CAD surface. It is copied into each unique case,
    # so later edits to the source file cannot change an audited result.
    rocket_stl_path: str = ""
    snapshot_source_time_s: float | None = None
    snapshot_reason: str = ""
    wall_time_limit_s: int = 1800
    # Recovery is not part of the closed rocket STL.  Preserve the inflated
    # CdS from the 6-DoF state so its load can be reported separately instead
    # of silently pretending that SU2 resolved a missing parachute.
    recovery_cds_m2: float = 0.0
    # Geometry is centred at x=0 while the calibrated CG is measured from the
    # nose.  This body-axis coordinate is the reference used for moments and
    # for the arrows in the viewport.
    center_of_gravity_body_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    solver_iterations: int = 1500
    ref_area_m2: float = 0.00636172512352
    ref_length_m: float = PHYSICAL_BODY_LENGTH_M
    mesh_size_m: float = 0.02
    farfield_size_m: float = 0.3
    flow_order: int = 2
    sst_warmup_iterations: int = 0
    # Opt-in CAD resolution; legacy scenarios retain their exact meshing policy.
    surface_resolution: str = 'legacy'
    surface_refinement_scale: float = 1.0
    live_preview: bool = False
    live_write_interval: int = 250
    turbulence_order: int = 1


# These boxes are in the tunnel coordinates *after* the supplied OBJ has been
# centred, scaled and rotated.  They bound the four articulated OBJ groups
# (10, 13, 12, 11) with a small mesh-motion clearance.  Keeping a gap around
# the fuselage axes is intentional: a cell may belong to one motion zone only.
# The old broad boxes overlapped by design and made the four body motions
# physically ambiguous.
CANARD_ZONE_BOXES: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = (
    ((0.020, -0.020, -0.096), (0.151, 0.020, -0.020)),  # C1, OBJ group 10
    ((0.010, 0.020, -0.020), (0.140, 0.096, 0.020)),   # C2, OBJ group 13
    ((0.020, -0.020, 0.020), (0.151, 0.020, 0.096)),   # C3, OBJ group 12
    ((0.010, -0.096, -0.020), (0.140, -0.020, 0.020)), # C4, OBJ group 11
)


def _boxes_overlap(
    left: tuple[tuple[float, float, float], tuple[float, float, float]],
    right: tuple[tuple[float, float, float], tuple[float, float, float]],
) -> bool:
    """Whether two axis-aligned cell-zone boxes overlap by positive volume."""
    return all(max(left[0][axis], right[0][axis]) < min(left[1][axis], right[1][axis]) for axis in range(3))


def validate_canard_zone_boxes(
    boxes: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = CANARD_ZONE_BOXES,
) -> None:
    """Reject invalid or overlapping moving-cell regions before a case exists."""
    if len(boxes) != 4:
        raise ValueError("Se requieren exactamente cuatro zonas de canards")
    for index, (low, high) in enumerate(boxes, start=1):
        if any(low[axis] >= high[axis] for axis in range(3)):
            raise ValueError(f"La zona del canard C{index} no tiene volumen positivo")
    for left_index, left in enumerate(boxes, start=1):
        for right_index, right in enumerate(boxes[left_index:], start=left_index + 1):
            if _boxes_overlap(left, right):
                raise ValueError(f"Las zonas de canards C{left_index} y C{right_index} se superponen")


def _validate_request(request: CfdCaseRequest) -> None:
    if type(request.live_preview) is not bool:
        raise ValueError('Seguimiento CFD debe ser booleano')
    if (type(request.live_write_interval) is not int or request.live_write_interval < 1):
        raise ValueError('Intervalo de salida CFD debe ser un entero positivo')
    if type(request.turbulence_order) is not int or request.turbulence_order not in (1, 2):
        raise ValueError('Orden de turbulencia: sólo primero o segundo')
    if request.surface_resolution not in ('legacy', 'cad_local_v1', 'cad_local_v2'):
        raise ValueError('Perfil de resolución superficial desconocido')
    if (isinstance(request.surface_refinement_scale, bool)
            or not math.isfinite(request.surface_refinement_scale)
            or not 0 < request.surface_refinement_scale <= 1):
        raise ValueError('Escala de refinamiento superficial fuera de (0,1]')
    if request.flow_order not in (1, 2) or isinstance(request.flow_order, bool):
        raise ValueError("Orden de flujo: sólo primer o segundo orden")
    warmup = request.sst_warmup_iterations
    if (isinstance(warmup, bool) or not math.isfinite(float(warmup)) or int(warmup) != warmup
            or warmup < 0 or (warmup and (request.flow_order != 1 or warmup < 5 or warmup > request.solver_iterations - 5))):
        raise ValueError('Estabilización SST: primer orden explícito, ≥5 iteraciones y reserva ≥5 para la etapa final')
    if request.mode not in {"snapshot", "steady"}:
        raise ValueError("SU2: esta integración sólo ejecuta snapshots RANS estáticos; no flujo transitorio")
    if request.use_multiphase:
        raise ValueError("SU2: lluvia multifásica no implementada")
    values = (request.ref_area_m2, request.ref_length_m, request.mesh_size_m, request.farfield_size_m,
              request.speed_mps, request.alpha_deg, request.beta_deg, request.temperature_k,
              request.pressure_pa, request.humidity_ratio, request.turbulence_intensity_mps,
              request.rain_rate_mm_h, request.recovery_cds_m2, *request.canard_deg, *request.center_of_gravity_body_m,
              *(v for row in request.inlet_velocity_schedule for v in row))
    if not all(math.isfinite(float(v)) for v in values):
        raise ValueError("SU2: configuración contiene valores no finitos")
    if len(request.canard_deg) != 4 or len(request.center_of_gravity_body_m) != 3:
        raise ValueError("Se requieren cuatro ángulos y un CG de tres coordenadas")
    if request.speed_mps < 0 or request.temperature_k < 150 or request.pressure_pa <= 0:
        raise ValueError("Velocidad, temperatura o presión inválidas")
    if not 0 <= request.humidity_ratio <= 1 or request.turbulence_intensity_mps < 0 or request.recovery_cds_m2 < 0:
        raise ValueError("Humedad, turbulencia o CdS inválidos")
    if any(len(row) != 4 for row in request.inlet_velocity_schedule):
        raise ValueError("La velocidad corporal necesita tiempo y tres componentes")
    if len(request.inlet_velocity_schedule) > 1 or len(request.canard_schedule) > 1 or len(request.speed_schedule) > 1:
        raise ValueError("Un snapshot no resuelve tablas temporales")
    if request.solver_iterations < 5 or min(request.ref_area_m2, request.ref_length_m, request.mesh_size_m, request.farfield_size_m) <= 0:
        raise ValueError("Iteraciones y referencias de malla deben ser positivas")
    if any(isinstance(v, bool) or not math.isfinite(float(v)) or int(v) != v for v in
           (request.cores, request.memory_gb, request.solver_iterations, request.wall_time_limit_s)):
        raise ValueError("CPU, memoria, iteraciones y tiempo deben ser enteros")
    if int(request.cores) < 1 or int(request.memory_gb) < 1:
        raise ValueError("CPU y memoria deben ser positivas")
    if not 1 <= int(request.wall_time_limit_s) <= 1800:
        raise ValueError("El límite de pared debe estar entre 1 y 1800 s")


@dataclass(frozen=True)
class CanardMotionInterval:
    """A bounded, independent CFD window extracted from the PID history."""

    start_s: float
    end_s: float
    canard_indices: tuple[int, ...]

    @property
    def label(self) -> str:
        canards = ", ".join(f"C{index + 1}" for index in self.canard_indices)
        return f"{self.start_s:.2f}–{self.end_s:.2f} s · {canards}"


@dataclass(frozen=True)
class SnapshotSelection:
    source_time_s: float
    reason: str
    index: int


def select_representative_snapshots(samples: tuple[dict[str, object], ...]) -> tuple[SnapshotSelection, ...]:
    """Choose three distinct 6-DoF states for bounded local RANS cases."""
    usable: list[tuple[int, dict[str, object], float, float, float]] = []
    for index, sample in enumerate(samples):
        try:
            time_s = float(sample["time_s"]); q = max(0.0, float(sample.get("dynamic_pressure_pa", 0.0)))
            canards = tuple(float(value) for value in sample.get("canards", (0.0, 0.0, 0.0, 0.0)))
            lateral = abs(float(sample.get("lateral_velocity_mps", 0.0)))
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(time_s) or not math.isfinite(q) or len(canards) != 4:
            continue
        usable.append((index, sample, q, q * sum(abs(value) for value in canards), q * lateral * lateral))
    if len(usable) < 3:
        raise ValueError("Se requieren al menos tres muestras 6-DoF completas para seleccionar snapshots")
    criteria = (("máxima presión dinámica", 2), ("máximo esfuerzo combinado de canards × presión dinámica", 3),
                ("máxima presión dinámica lateral", 4))
    chosen: list[SnapshotSelection] = []; used: set[int] = set()
    for reason, score_index in criteria:
        for row in sorted(usable, key=lambda item: item[score_index], reverse=True):
            if row[0] not in used:
                used.add(row[0]); chosen.append(SnapshotSelection(float(row[1]["time_s"]), reason, row[0])); break
    return tuple(chosen)


def select_flight_phase_snapshots(samples: tuple[dict[str, object], ...]) -> tuple[SnapshotSelection, ...]:
    """Return the five static CFD states that describe one recovered flight.

    The launch and landing samples are authoritative endpoints.  The two
    intermediate states are nearest real telemetry samples to the midpoint of
    their respective flight phases, never interpolated states.
    """
    if len(samples) < 5:
        raise ValueError("La trayectoria 6-DoF debe contener al menos cinco muestras")
    times: list[float] = []
    for sample in samples:
        try:
            time_s = float(sample["time_s"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("La trayectoria 6-DoF no contiene tiempos de telemetría válidos") from exc
        if not math.isfinite(time_s):
            raise ValueError("La trayectoria 6-DoF contiene un tiempo no finito")
        times.append(time_s)
    if any(right <= left for left, right in zip(times, times[1:])):
        raise ValueError("Los tiempos de la trayectoria 6-DoF deben ser estrictamente crecientes")
    parachute_index = next((index for index, sample in enumerate(samples) if bool(sample.get("parachute_deployed", False))), None)
    if parachute_index is None:
        raise ValueError("La trayectoria no desplegó paracaídas; ejecuta una simulación 6-DoF con recuperación activa")
    landing_index = len(samples) - 1
    if parachute_index < 2 or parachute_index > landing_index - 2:
        raise ValueError("No hay muestras suficientes antes y después del despliegue de paracaídas para formar cinco snapshots")

    def closest_index(target_time: float, candidates: range) -> int:
        return min(candidates, key=lambda index: abs(times[index] - target_time))

    ascent_index = closest_index(0.5 * (times[0] + times[parachute_index]), range(1, parachute_index))
    descent_index = closest_index(0.5 * (times[parachute_index] + times[landing_index]), range(parachute_index + 1, landing_index))
    indices = (0, ascent_index, parachute_index, descent_index, landing_index)
    if len(set(indices)) != 5:
        raise ValueError("No se pudieron obtener cinco momentos de vuelo distintos")
    reasons = (
        "despegue", "intermedio entre despegue y paracaídas", "despliegue de paracaídas",
        "intermedio entre paracaídas y aterrizaje", "aterrizaje",
    )
    return tuple(SnapshotSelection(times[index], reason, index) for index, reason in zip(indices, reasons))


@dataclass(frozen=True)
class CfdFrame:
    """One auditable SU2 state used by the detailed-CFD player.

    A frame is deliberately a discrete solver output.  The UI never invents
    intermediate flow fields between these states.
    """

    time_s: float
    canard_deg: tuple[float, float, float, float]
    vtk_path: Path | None = None
    surface_vtk_path: Path | None = None
    force_n: tuple[float, float, float] = (0.0, 0.0, 0.0)
    moment_nm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    pressure_force_n: tuple[float, float, float] | None = None
    viscous_force_n: tuple[float, float, float] | None = None
    inlet_velocity_body_mps: tuple[float, float, float] = (1.0, 0.0, 0.0)
    recovery_force_n: tuple[float, float, float] = (0.0, 0.0, 0.0)
    center_of_gravity_body_m: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @property
    def system_force_n(self) -> tuple[float, float, float]:
        return tuple(self.force_n[index] + self.recovery_force_n[index] for index in range(3))


@dataclass(frozen=True)
class CfdResult:
    case_dir: Path
    force_n: tuple[float, float, float]
    moment_nm: tuple[float, float, float]
    pressure_pa: float
    log_path: Path
    vtk_path: Path | None = None
    backend: str = "SU2"
    execution_backend: str = "CPU paralelo"
    execution_scope: str = "full_flight"
    note: str = ""
    available_fields: tuple[str, ...] = ()
    air_density_kg_m3: float = 1.225
    pressure_force_n: tuple[float, float, float] | None = None
    viscous_force_n: tuple[float, float, float] | None = None
    frames: tuple[CfdFrame, ...] = ()
    status: str = "completed"
    wall_time_s: float = 0.0
    converged: bool = False
    geometry_hash: str = ""
    snapshot_source_time_s: float | None = None
    snapshot_reason: str = ""
    inlet_velocity_body_mps: tuple[float, float, float] = (1.0, 0.0, 0.0)
    recovery_force_n: tuple[float, float, float] = (0.0, 0.0, 0.0)
    center_of_gravity_body_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    convergence_reason: str = ""
    force_stability_ratio: float | None = None
    residual_ratio: float | None = None
    coefficients: dict[str, float] = field(default_factory=dict)
    mesh_audit: dict[str, object] = field(default_factory=dict)

    @property
    def is_su2(self) -> bool:
        """True only for a completed case whose data came from SU2."""
        return self.backend == "SU2"

    @property
    def system_force_n(self) -> tuple[float, float, float]:
        return tuple(self.force_n[index] + self.recovery_force_n[index] for index in range(3))


def moist_air_density(temperature_k: float, pressure_pa: float, relative_humidity: float) -> float:
    """Return moist-air density from the UI weather fields.

    ``humidity_ratio`` is a historical field name in the scenario format, but
    its UI and weather provider both supply *relative humidity* in [0, 1].
    Treating (for example) 0.79 as a mass mixing ratio reduced density by a
    non-physical 32 %.  Use partial pressures instead.
    """
    temperature = max(float(temperature_k), 150.0)
    pressure = max(float(pressure_pa), 1_000.0)
    rh = min(1.0, max(0.0, float(relative_humidity)))
    celsius = temperature - 273.15
    # Buck equation, adequate for the near-surface atmospheric conditions
    # accepted by the laboratory UI.
    saturation_pressure = 611.21 * math.exp((18.678 - celsius / 234.5) * (celsius / (257.14 + celsius)))
    vapour_pressure = min(rh * saturation_pressure, pressure * 0.99)
    dry_pressure = pressure - vapour_pressure
    return max(0.2, dry_pressure / (287.05 * temperature) + vapour_pressure / (461.495 * temperature))


def detect_canard_motion_intervals(
    schedule: tuple[tuple[float, float, float, float, float], ...], *,
    threshold_deg: float = 0.05, merge_gap_s: float = 0.25, margin_s: float = 0.30,
) -> tuple[CanardMotionInterval, ...]:
    """Find and group meaningful PID canard movements into CFD-ready windows."""
    ordered = tuple(sorted(schedule, key=lambda row: row[0]))
    if len(ordered) < 2:
        return ()
    raw: list[CanardMotionInterval] = []
    threshold = max(0.0, float(threshold_deg))
    for previous, current in zip(ordered, ordered[1:]):
        moved = tuple(index for index in range(4) if abs(current[index + 1] - previous[index + 1]) >= threshold)
        if moved:
            raw.append(CanardMotionInterval(float(previous[0]), float(current[0]), moved))
    if not raw:
        return ()
    grouped: list[CanardMotionInterval] = []
    for interval in raw:
        if grouped and interval.start_s <= grouped[-1].end_s + merge_gap_s:
            previous = grouped[-1]
            grouped[-1] = CanardMotionInterval(
                previous.start_s, max(previous.end_s, interval.end_s),
                tuple(sorted(set(previous.canard_indices).union(interval.canard_indices))),
            )
        else:
            grouped.append(interval)
    first_time, last_time = float(ordered[0][0]), float(ordered[-1][0])
    padded: list[CanardMotionInterval] = []
    for interval in grouped:
        expanded = CanardMotionInterval(max(first_time, interval.start_s - margin_s), min(last_time, interval.end_s + margin_s), interval.canard_indices)
        if padded and expanded.start_s <= padded[-1].end_s:
            previous = padded[-1]
            padded[-1] = CanardMotionInterval(
                previous.start_s, max(previous.end_s, expanded.end_s),
                tuple(sorted(set(previous.canard_indices).union(expanded.canard_indices))),
            )
        else:
            padded.append(expanded)
    return tuple(padded)


def _strictly_increasing_time_rows(rows: list[tuple[object, ...]], *, tolerance_s: float = 1e-9) -> tuple[tuple[object, ...], ...]:
    """Normalise tabulated-function keys required by tablas temporales.

    Floating-point endpoint interpolation can otherwise append a timestamp
    that is equal to the final sampled row at display precision (for example,
    two ``11.701`` rows).  tablas temporales  tables require strictly
    increasing keys, so retain the explicit endpoint and replace its near-
    duplicate rather than shortening the requested interval.
    """
    normalised: list[tuple[object, ...]] = []
    for row in rows:
        current = (float(row[0]), *row[1:])
        if normalised and current[0] <= normalised[-1][0] + tolerance_s:
            if abs(current[0] - normalised[-1][0]) <= tolerance_s:
                normalised[-1] = current
            continue
        normalised.append(current)
    return tuple(normalised)


def schedule_for_motion_interval(
    schedule: tuple[tuple[float, float, float, float, float], ...], interval: CanardMotionInterval,
) -> tuple[tuple[float, float, float, float, float], ...]:
    """Extract one interval and shift it to local CFD time zero."""
    ordered = tuple(sorted(schedule, key=lambda row: row[0]))
    if not ordered:
        return ()
    start, end = interval.start_s, interval.end_s
    def values_at(time_s: float) -> tuple[float, float, float, float]:
        if time_s <= ordered[0][0]:
            return tuple(float(value) for value in ordered[0][1:])
        if time_s >= ordered[-1][0]:
            return tuple(float(value) for value in ordered[-1][1:])
        for low, high in zip(ordered, ordered[1:]):
            if low[0] <= time_s <= high[0]:
                ratio = (time_s - low[0]) / max(high[0] - low[0], 1e-12)
                return tuple(float(low[index] + ratio * (high[index] - low[index])) for index in range(1, 5))
        return tuple(float(value) for value in ordered[-1][1:])
    selected = [(start, *values_at(start))]
    selected.extend(row for row in ordered if start < row[0] < end)
    selected.append((end, *values_at(end)))
    return _strictly_increasing_time_rows([
        (float(row[0] - start), *(float(value) for value in row[1:])) for row in selected
    ])


def speed_schedule_for_motion_interval(
    schedule: tuple[tuple[float, float], ...], interval: CanardMotionInterval,
) -> tuple[tuple[float, float], ...]:
    """Extract an airspeed history for one motion case and shift it to zero.

    The vehicle's airspeed and the ambient wind are different quantities.  The
    former belongs at the CFD inlet; the latter remains meteorological context
    for the coupled 6-DoF trajectory.  Endpoint interpolation keeps a local
    canard case continuous even when its requested interval starts between
    6-DoF samples.
    """
    ordered = tuple(sorted((float(time_s), max(0.0, float(speed_mps))) for time_s, speed_mps in schedule))
    if not ordered:
        return ()
    start, end = float(interval.start_s), float(interval.end_s)

    def value_at(time_s: float) -> float:
        if time_s <= ordered[0][0]:
            return ordered[0][1]
        if time_s >= ordered[-1][0]:
            return ordered[-1][1]
        for low, high in zip(ordered, ordered[1:]):
            if low[0] <= time_s <= high[0]:
                fraction = (time_s - low[0]) / max(high[0] - low[0], 1e-12)
                return low[1] + fraction * (high[1] - low[1])
        return ordered[-1][1]

    selected = [(start, value_at(start))]
    selected.extend(row for row in ordered if start < row[0] < end)
    selected.append((end, value_at(end)))
    return _strictly_increasing_time_rows([(time_s - start, speed_mps) for time_s, speed_mps in selected])


def vector_schedule_for_motion_interval(
    schedule: tuple[tuple[float, float, float, float], ...], interval: CanardMotionInterval,
) -> tuple[tuple[float, float, float, float], ...]:
    """Interpolate a body-axis inlet-velocity history onto a local CFD window."""
    ordered = tuple(sorted((float(row[0]), *(float(value) for value in row[1:4])) for row in schedule))
    if not ordered:
        return ()
    start, end = float(interval.start_s), float(interval.end_s)

    def value_at(time_s: float) -> tuple[float, float, float]:
        if time_s <= ordered[0][0]: return ordered[0][1:]
        if time_s >= ordered[-1][0]: return ordered[-1][1:]
        for low, high in zip(ordered, ordered[1:]):
            if low[0] <= time_s <= high[0]:
                fraction = (time_s - low[0]) / max(high[0] - low[0], 1e-12)
                return tuple(low[index] + fraction * (high[index] - low[index]) for index in range(1, 4))
        return ordered[-1][1:]

    selected = [(start, *value_at(start))]
    selected.extend(row for row in ordered if start < row[0] < end)
    selected.append((end, *value_at(end)))
    return _strictly_increasing_time_rows([(row[0] - start, *row[1:]) for row in selected])


def _vector_magnitude(vector: tuple[float, float, float]) -> float:
    return math.sqrt(sum(float(value) * float(value) for value in vector))


def _vector_at(
    schedule: tuple[tuple[float, float, float, float], ...], time_s: float,
    default: tuple[float, float, float] = (1.0, 0.0, 0.0),
) -> tuple[float, float, float]:
    if not schedule:
        return default
    ordered = sorted(schedule, key=lambda row: row[0])
    if time_s <= ordered[0][0]:
        return tuple(float(value) for value in ordered[0][1:4])
    if time_s >= ordered[-1][0]:
        return tuple(float(value) for value in ordered[-1][1:4])
    for low, high in zip(ordered, ordered[1:]):
        if low[0] <= time_s <= high[0]:
            ratio = (time_s - low[0]) / max(high[0] - low[0], 1e-12)
            return tuple(float(low[index] + ratio * (high[index] - low[index])) for index in range(1, 4))
    return default


def recovery_force_from_cds(
    inlet_velocity_body_mps: tuple[float, float, float], density_kg_m3: float, cds_m2: float,
) -> tuple[float, float, float]:
    """Return the auditable 6-DoF recovery load, separate from rocket CFD."""
    speed = _vector_magnitude(inlet_velocity_body_mps)
    if speed <= 1e-12 or cds_m2 <= 0.0:
        return (0.0, 0.0, 0.0)
    magnitude = 0.5 * max(float(density_kg_m3), 0.0) * speed * speed * max(float(cds_m2), 0.0)
    return tuple(magnitude * float(value) / speed for value in inlet_velocity_body_mps)


def _force_stability_ratio(
    series: dict[float, tuple[tuple[float, float, float], tuple[float, float, float] | None, tuple[float, float, float] | None]],
    window: int = 5,
) -> float | None:
    """Maximum normalized force change across the final written iterations."""
    vectors = [series[key][0] for key in sorted(series)]
    if len(vectors) < window:
        return None
    tail = vectors[-window:]
    scale = max(max(_vector_magnitude(vector) for vector in tail), 0.02)
    return max(
        _vector_magnitude(tuple(current[index] - previous[index] for index in range(3))) / scale
        for previous, current in zip(tail, tail[1:])
    )

