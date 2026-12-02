from __future__ import annotations

import importlib.util
from dataclasses import replace
from pathlib import Path

import pytest

from app.services import openrocket
from app.services.openrocket import load_openrocket_project


ROOT = Path(__file__).resolve().parents[2]
WITH_CANARDS = ROOT / "data" / "openrocket" / "sultana_with_canards.ork"
WITHOUT_CANARDS = ROOT / "data" / "openrocket" / "sultana_without_canards.ork"


def test_single_rear_fin_set_is_fixed_not_canard() -> None:
    """Catch the importer assigning the only tail fin set to canard control."""
    model = load_openrocket_project(WITHOUT_CANARDS).model

    assert model.canard_cn_alpha_per_rad == pytest.approx(0.0)
    assert model.canard_area_m2 == pytest.approx(0.0)
    assert model.fixed_fin_cn_alpha_per_rad == pytest.approx(16.7484976453)


def test_default_pair_imports_independent_physical_properties() -> None:
    """Catch either variant being derived from the other's mass properties."""
    assert hasattr(openrocket, "default_variant_paths")
    with_path, without_path = openrocket.default_variant_paths(ROOT)

    with_model = load_openrocket_project(with_path).model
    without_model = load_openrocket_project(without_path).model

    assert with_model.dry_mass_kg == pytest.approx(0.894079256462313)
    assert with_model.cg_dry_m == pytest.approx(0.4547967011831367)
    assert with_model.inertia_dry_kg_m2 == pytest.approx(
        (0.0005497809906815532, 0.038820620108254496, 0.038820620108254496)
    )
    assert without_model.dry_mass_kg == pytest.approx(0.47285775646231293)
    assert without_model.cg_dry_m == pytest.approx(0.5085053952255421)
    assert without_model.inertia_dry_kg_m2 == pytest.approx(
        (0.00019657878454155289, 0.035163336104096866, 0.035163336104096866)
    )


def test_import_exposes_named_fin_and_correction_component_roles() -> None:
    """Catch a future pair validator having to infer roles from aggregate values."""
    model = load_openrocket_project(WITH_CANARDS).model

    assert hasattr(model, "fin_sets")
    assert hasattr(model, "components")
    assert model.has_canards is True
    fins = {fin.name.casefold(): fin for fin in model.fin_sets}
    assert fins["canards"].role == "canard"
    assert fins["aletas trapezoidales"].role == "fixed_fin"
    electronics = next(component for component in model.components if component.name == "Electronica")
    assert electronics.role == "correction_system"


def test_default_pair_validates_removed_correction_system() -> None:
    """Catch accepting two files without a verified physical difference report."""
    assert importlib.util.find_spec("app.services.openrocket_variants") is not None
    from app.services.openrocket_variants import load_variant_pair

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))

    assert pair.with_canards.model.has_canards is True
    assert pair.without_canards.model.has_canards is False
    assert pair.removed_correction_mass_kg == pytest.approx(0.4212215)
    assert len(pair.with_sha256) == 64
    assert len(pair.without_sha256) == 64


def test_pair_report_marks_openrocket_flightdata_ignored() -> None:
    """Catch saved OpenRocket outputs leaking into Sultana comparison inputs."""
    from app.services.openrocket_variants import (
        build_variant_pair_report,
        load_variant_pair,
    )

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))
    rows = build_variant_pair_report(pair)

    flightdata = next(row for row in rows if row.element == "Resultados <flightdata>")
    assert flightdata.status == "ignorado"
    assert flightdata.used_by_sultana == "No"
    assert {row.status for row in rows} >= {"igual", "eliminado", "modificado", "ignorado"}


def test_pair_rejects_same_or_reversed_files() -> None:
    """Catch ambiguous selection before a physically misleading comparison."""
    from app.services.openrocket_variants import VariantPairError, load_variant_pair

    with_path, without_path = openrocket.default_variant_paths(ROOT)
    with pytest.raises(VariantPairError, match="mismo archivo"):
        load_variant_pair(with_path, with_path)
    with pytest.raises(VariantPairError, match="invertidos"):
        load_variant_pair(without_path, with_path)


def test_pair_rejects_unrelated_base_geometry() -> None:
    """Catch comparing rockets whose common fuselage dimensions differ."""
    from app.services.openrocket_variants import (
        VariantPairError,
        load_variant_pair,
        validate_variant_pair,
    )

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))
    changed_model = replace(pair.without_canards.model, body_length_m=0.95)
    changed_project = replace(pair.without_canards, model=changed_model)

    with pytest.raises(VariantPairError, match="longitud total"):
        validate_variant_pair(pair.with_canards, changed_project)


def test_pair_rejects_different_tail_fin_geometry() -> None:
    """Catch treating a different stabilizer as a canard-system-only change."""
    from app.services.openrocket_variants import (
        VariantPairError,
        load_variant_pair,
        validate_variant_pair,
    )

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))
    tail = pair.without_canards.model.fin_sets[0]
    changed_model = replace(
        pair.without_canards.model,
        fin_sets=(replace(tail, span_m=tail.span_m + 0.01),),
    )

    with pytest.raises(VariantPairError, match="aletas traseras"):
        validate_variant_pair(
            pair.with_canards,
            replace(pair.without_canards, model=changed_model),
        )


def test_pair_rejects_different_recovery_or_motor_mount() -> None:
    """Catch common recovery/propulsion hardware changes hidden by the pair."""
    from app.services.openrocket_variants import (
        VariantPairError,
        load_variant_pair,
        validate_variant_pair,
    )

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))
    recovery_model = replace(
        pair.without_canards.model,
        parachute_area_m2=0.25,
    )
    with pytest.raises(VariantPairError, match="recuperación"):
        validate_variant_pair(
            pair.with_canards,
            replace(pair.without_canards, model=recovery_model),
        )

    components = list(pair.without_canards.model.components)
    mount_index = next(
        index for index, component in enumerate(components)
        if component.role == "propulsion_mount"
    )
    components[mount_index] = replace(
        components[mount_index], axial_start_m=components[mount_index].axial_start_m - 0.02,
    )
    mount_model = replace(pair.without_canards.model, components=tuple(components))
    with pytest.raises(VariantPairError, match="montaje del motor"):
        validate_variant_pair(
            pair.with_canards,
            replace(pair.without_canards, model=mount_model),
        )


def test_pair_records_each_removed_correction_component() -> None:
    """Catch a mass delta being accepted without naming the removed hardware."""
    from app.services.openrocket_variants import load_variant_pair

    pair = load_variant_pair(*openrocket.default_variant_paths(ROOT))
    removed = {
        difference.element: difference
        for difference in pair.differences
        if difference.status == "eliminado"
    }

    assert "canards" in removed
    assert "Electronica" in removed
    assert all(difference.allowed for difference in removed.values())
