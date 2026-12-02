"""Physical with/without-canards OpenRocket pair validation."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
from typing import Literal

from .openrocket import OpenRocketProject, load_openrocket_project


PairStatus = Literal[
    "igual", "eliminado", "modificado", "derivado", "sustituido", "ignorado",
]


class VariantPairError(ValueError):
    """Raised when two ORK files cannot form a physical comparison pair."""


@dataclass(frozen=True)
class PairDifference:
    element: str
    with_value: str
    without_value: str
    status: PairStatus
    allowed: bool
    explanation: str


@dataclass(frozen=True)
class VariantReportRow:
    element: str
    with_canards: str
    without_canards: str
    status: PairStatus
    used_by_sultana: str


@dataclass(frozen=True)
class OpenRocketVariantPair:
    with_canards: OpenRocketProject
    without_canards: OpenRocketProject
    with_sha256: str
    without_sha256: str
    differences: tuple[PairDifference, ...]
    removed_correction_mass_kg: float


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _same_tail_fins(first: OpenRocketProject, second: OpenRocketProject) -> bool:
    first_fins = [fin for fin in first.model.fin_sets if fin.role == "fixed_fin"]
    second_fins = [fin for fin in second.model.fin_sets if fin.role == "fixed_fin"]
    if len(first_fins) != len(second_fins):
        return False
    for left, right in zip(first_fins, second_fins):
        if left.count != right.count:
            return False
        for left_value, right_value in (
            (left.start_m, right.start_m),
            (left.root_chord_m, right.root_chord_m),
            (left.tip_chord_m, right.tip_chord_m),
            (left.span_m, right.span_m),
            (left.sweep_m, right.sweep_m),
        ):
            if not math.isclose(left_value, right_value, abs_tol=0.0005):
                return False
    return True


def _same_recovery(first: OpenRocketProject, second: OpenRocketProject) -> bool:
    left, right = first.model, second.model
    if (left.parachute_area_m2 is None) != (right.parachute_area_m2 is None):
        return False
    if left.parachute_area_m2 is not None and not math.isclose(
        left.parachute_area_m2, right.parachute_area_m2, rel_tol=0.01,
    ):
        return False
    if (left.parachute_cd is None) != (right.parachute_cd is None):
        return False
    if left.parachute_cd is not None and not math.isclose(
        left.parachute_cd, right.parachute_cd, rel_tol=0.01,
    ):
        return False
    return left.parachute_line_count == right.parachute_line_count


def _same_motor_mount(first: OpenRocketProject, second: OpenRocketProject) -> bool:
    left = [item for item in first.model.components if item.role == "propulsion_mount"]
    right = [item for item in second.model.components if item.role == "propulsion_mount"]
    if len(left) != len(right):
        return False
    for first_item, second_item in zip(left, right):
        if first_item.kind != second_item.kind:
            return False
        for first_value, second_value in (
            (first_item.axial_start_m, second_item.axial_start_m),
            (first_item.length_m, second_item.length_m),
            (first_item.radius_m, second_item.radius_m),
        ):
            if not math.isclose(first_value, second_value, abs_tol=0.0005):
                return False
        if not math.isclose(first_item.mass_kg, second_item.mass_kg, rel_tol=0.01):
            return False
    return True


def validate_variant_pair(
    with_project: OpenRocketProject,
    without_project: OpenRocketProject,
) -> OpenRocketVariantPair:
    with_source = with_project.model.source_path.resolve()
    without_source = without_project.model.source_path.resolve()
    if with_source == without_source:
        raise VariantPairError("Se seleccionó el mismo archivo para ambas variantes")
    if not with_project.model.has_canards and without_project.model.has_canards:
        raise VariantPairError("Los archivos con y sin canards están invertidos")
    if not with_project.model.has_canards:
        raise VariantPairError("La variante con canards no contiene superficies de control utilizables")
    if without_project.model.has_canards:
        raise VariantPairError("La variante sin canards todavía contiene canards")
    incompatible: list[str] = []
    if not math.isclose(
        with_project.model.body_length_m,
        without_project.model.body_length_m,
        abs_tol=0.0005,
    ):
        incompatible.append("longitud total")
    if not math.isclose(
        with_project.model.diameter_m,
        without_project.model.diameter_m,
        abs_tol=0.0005,
    ):
        incompatible.append("diámetro máximo")
    if not _same_tail_fins(with_project, without_project):
        incompatible.append("aletas traseras")
    if not _same_recovery(with_project, without_project):
        incompatible.append("recuperación")
    if not _same_motor_mount(with_project, without_project):
        incompatible.append("montaje del motor")
    if incompatible:
        raise VariantPairError(
            "Los modelos no comparten el mismo cohete base: " + ", ".join(incompatible)
        )
    removed_mass = sum(
        component.mass_kg
        for component in with_project.model.components
        if component.role in {"canard", "correction_system"}
    )
    without_names = {
        (component.kind, component.name.casefold())
        for component in without_project.model.components
    }
    removed_components = tuple(
        PairDifference(
            element=component.name,
            with_value=f"{component.mass_kg:.6f} kg",
            without_value="Ausente",
            status="eliminado",
            allowed=True,
            explanation="Componente del sistema de canards/corrección eliminado.",
        )
        for component in with_project.model.components
        if component.role in {"canard", "correction_system"}
        and (component.kind, component.name.casefold()) not in without_names
    )
    return OpenRocketVariantPair(
        with_canards=with_project,
        without_canards=without_project,
        with_sha256=_sha256(with_project.model.source_path),
        without_sha256=_sha256(without_project.model.source_path),
        differences=removed_components,
        removed_correction_mass_kg=removed_mass,
    )


def load_variant_pair(
    with_path: str | Path,
    without_path: str | Path,
) -> OpenRocketVariantPair:
    return validate_variant_pair(
        load_openrocket_project(with_path),
        load_openrocket_project(without_path),
    )


def build_variant_pair_report(
    pair: OpenRocketVariantPair,
) -> tuple[VariantReportRow, ...]:
    with_model = pair.with_canards.model
    without_model = pair.without_canards.model
    with_flightdata = bool(pair.with_canards.simulation and pair.with_canards.simulation.metrics)
    without_flightdata = bool(
        pair.without_canards.simulation and pair.without_canards.simulation.metrics
    )
    return (
        VariantReportRow(
            "Geometría base",
            f"L {with_model.body_length_m:.4f} m · Ø {with_model.diameter_m:.4f} m",
            f"L {without_model.body_length_m:.4f} m · Ø {without_model.diameter_m:.4f} m",
            "igual",
            "Sí",
        ),
        VariantReportRow(
            "Masa seca",
            f"{with_model.dry_mass_kg:.6f} kg",
            f"{without_model.dry_mass_kg:.6f} kg",
            "modificado",
            "Sí; cada variante usa su propio valor",
        ),
        VariantReportRow(
            "Sistema de canards y corrección",
            f"Instalado · {pair.removed_correction_mass_kg:.6f} kg",
            "Eliminado",
            "eliminado",
            "Sólo en la variante con canards",
        ),
        VariantReportRow(
            "Resultados <flightdata>",
            "Presentes" if with_flightdata else "No presentes",
            "Presentes" if without_flightdata else "No presentes",
            "ignorado",
            "No",
        ),
    )
