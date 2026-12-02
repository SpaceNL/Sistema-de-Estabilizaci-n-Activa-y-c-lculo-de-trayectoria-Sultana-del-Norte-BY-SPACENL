"""Authorized CFD copy closes cavities without losing its physical hinges."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from test_su2_step import cad_step, step_request
from app.services.cfd import prepare_case


def sealed_copy(source, target, *, timeout_s=120):
    from app.services import su2_step
    assert hasattr(su2_step, "seal_step_copy"), "CFD-only cavity closure is not implemented"
    result = subprocess.run([sys.executable, "-c", """
import sys
from pathlib import Path
from app.services.su2_step import seal_step_copy
seal_step_copy(Path(sys.argv[1]), Path(sys.argv[2]))
""", str(source), str(target)], capture_output=True, text=True, timeout=timeout_s)
    assert result.returncode == 0, result.stdout + result.stderr
    return target


def read_pose(source, angles):
    import gmsh
    from app.services.su2_step import load_step_geometry
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        geom = load_step_geometry(source, angles)
        centers = [gmsh.model.occ.getCenterOfMass(3, t) for t in geom["canard_tags"]]
        return geom, centers
    finally:
        gmsh.finalize()


def test_closed_copy_keeps_original_and_rotates_filled_canard_on_original_axis(tmp_path, cad_step):
    before = cad_step.read_bytes()
    target = sealed_copy(cad_step, tmp_path / "sealed.step")
    assert cad_step.read_bytes() == before
    geom, centers = read_pose(target, (15, 0, 0, 0))
    assert geom["components_closed"] == 5
    assert geom["apertures_sealed"] is True
    assert geom["hinges"][0]["pivot_m"] == pytest.approx([-.01, 0, .0295], abs=1e-6)
    # Filled box COM is STEP (-45, 0, 295) mm before rotation, hinge z=290.
    assert centers[0][1] == pytest.approx(.005*np.sin(np.radians(15)), abs=1e-8)
    meta = json.loads(target.with_suffix(".hinges.json").read_text())
    assert meta["step_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert meta["cfd_validated"] is False


def test_prepared_case_carries_verified_hinges_with_sealed_step(tmp_path, cad_step):
    target = sealed_copy(cad_step, tmp_path / "sealed.step")
    case = prepare_case(tmp_path, step_request(target))
    assert (case / "geometry/source.hinges.json").read_bytes() == target.with_suffix(".hinges.json").read_bytes()
    geom, _ = read_pose(case / "geometry/source.step", (0, 10, 0, 0))
    assert geom["apertures_sealed"] is True
    assert geom["hinges"][1]["angle_deg"] == 10
    assert json.loads((case / "laboratory.json").read_text())["geometry"]["apertures_sealed"] is True


def test_modified_step_rejects_stale_hinge_metadata(tmp_path, cad_step):
    target = sealed_copy(cad_step, tmp_path / "sealed.step")
    with target.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="SHA256"):
        read_pose(target, (0, 0, 0, 0))


def test_sealed_volume_excludes_occupied_bore_and_reports_approximation(tmp_path, cad_step):
    import pyvista as pv
    from app.services.su2_mesh import build_mesh
    target = sealed_copy(cad_step, tmp_path / "sealed.step")
    case = prepare_case(tmp_path, step_request(target))
    audit = build_mesh(case)
    assert audit["geometry_simplified"] is True
    mesh = pv.read(case / "mesh_preview.vtu")
    assert mesh.find_containing_cell([[-.010, 0, -.028]])[0] == -1
    assert set(audit["wall_markers"]) == {"rocket", "canard_1", "canard_2", "canard_3", "canard_4"}


def test_negative_frontier_audit_never_exports_accepted_mesh(tmp_path, cad_step, monkeypatch):
    from app.services.su2_mesh import build_mesh
    from app.services import su2_surface_audit
    # Inject the slow numerical auditor's negative boundary result. Keep CAD,
    # surface generation, frontier persistence and acceptance consumer real.
    monkeypatch.setattr(su2_surface_audit, "audit_surface", lambda *args: {
        "valid": False, "intersection_pairs": [[0, 1]], "intersection_scan_complete": True})
    target = sealed_copy(cad_step, tmp_path / "sealed.step")
    case = prepare_case(tmp_path, step_request(target))
    with pytest.raises(ValueError, match="frontera"):
        build_mesh(case)
    assert (case / "surface_frontier_audit.json").is_file()
    assert not (case / "mesh.su2").exists()
    assert not (case / "mesh_audit.json").exists()


def test_selecting_closed_step_loads_its_own_preview_not_original(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QFileDialog
    from app.ui import cfd_tab
    source = tmp_path / "closed.step"
    source.write_bytes(b"closed CAD")
    preview = tmp_path / "closed_preview.vtp"
    preview.write_bytes(b"viewer consumes preview")
    monkeypatch.setattr(cfd_tab, "application_root", lambda: tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), "STEP"))
    class Text:
        value = ""
        def text(self): return self.value
        def setText(self, value): self.value = value
    class Viewer:
        selected = None
        def clear_rocket_model(self): self.selected = None
        def set_step_preview(self, preview_path, source_path): self.selected = (preview_path, source_path)
    tab = SimpleNamespace(surface_stl_path=Text(), status=Text(), viewport=Viewer())
    cfd_tab.CfdTab._choose_surface_stl(tab)
    assert tab.surface_stl_path.text() == str(source)
    assert tab.viewport.selected == (preview, source)


def test_sealing_refuses_overwrite(tmp_path, cad_step):
    from app.services import su2_step
    assert hasattr(su2_step, "seal_step_copy"), "CFD-only cavity closure is not implemented"
    with pytest.raises(ValueError):
        su2_step.seal_step_copy(cad_step, cad_step)
    target = tmp_path / "existing.step"
    target.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        su2_step.seal_step_copy(cad_step, target)
    assert target.read_bytes() == b"keep"


def test_real_rocket_motor_cavity_and_canard_bores_are_solid(tmp_path):
    import gmsh
    from app.services.su2_step import load_step_geometry
    source = Path(__file__).resolve().parents[2] / "data/models/cohete_canards_con_holgura.step"
    # Full-CAD OCC reconstruction is much slower than the synthetic fixtures.
    # The 120s harness cutoff expired on the laptop before any assertion ran.
    # This test-only allowance does not change the product's 1800s case budget.
    target = sealed_copy(source, tmp_path / "real-sealed.step", timeout_s=600)
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        geom = load_step_geometry(target, (0, 0, 0, 0))
        fixed = next(t for _, t in geom["solids"] if t not in geom["canard_tags"])
        # Explicit points were empty in the original tube/aft opening.
        for point in ([0, 0, .119], [0, 0, .5]):
            assert gmsh.model.isInside(3, fixed, point) == 1
        assert len(geom["solids"]) == 5
        for hinge, tag in zip(json.loads(target.with_suffix(".hinges.json").read_text())["hinges_native_m"],
                              geom["canard_tags"]):
            assert gmsh.model.isInside(3, tag, hinge["pivot_m"]) == 1
            assert gmsh.model.occ.getDistance(3, fixed, 3, tag)[0] == pytest.approx(.00033, abs=1e-7)
    finally:
        gmsh.finalize()
