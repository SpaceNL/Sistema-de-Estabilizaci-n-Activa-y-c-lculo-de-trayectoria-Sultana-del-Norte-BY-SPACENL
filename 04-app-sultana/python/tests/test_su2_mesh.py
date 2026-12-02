import json

import pyvista as pv
import pytest

from app.services.su2_mesh import build_mesh


def test_nearly_degenerate_volume_elements_are_rejected():
    from app.services.su2_mesh import validate_tetra_quality
    with pytest.raises(ValueError, match="calidad"):
        validate_tetra_quality([.3, 3e-12])
    assert validate_tetra_quality([.3, .1]) == pytest.approx(.1)


def test_edge_refinement_is_conforming_and_keeps_closed_cad():
    from app.services.su2_mesh import refine_surface
    source = pv.Box(bounds=(-.1, .1, -.1, .1, -.1, .1)).triangulate()
    refined = refine_surface(source, .05)
    assert refined.n_open_edges == 0
    assert refined.volume == pytest.approx(source.volume)
    import numpy as np
    triangles = refined.faces.reshape(-1, 4)[:, 1:]
    vertices = refined.points[triangles]
    assert max(np.linalg.norm(vertices[:, i]-vertices[:, (i+1)%3], axis=1).max() for i in range(3)) <= .050001


def test_overlapping_closed_solids_are_unioned_into_fluid_envelope(tmp_path):
    from app.services.su2_mesh import exterior_envelope
    a = pv.Sphere(radius=.1, theta_resolution=16, phi_resolution=16)
    b = pv.Sphere(radius=.1, center=(.1,0,0), theta_resolution=16, phi_resolution=16)
    original = a.merge(b).triangulate()
    envelope, audit = exterior_envelope(original)
    assert envelope.n_open_edges == 0
    assert len(envelope.split_bodies()) == 1
    assert audit["input_shells"] == 2
    assert 0.005 < envelope.volume < 0.008


def test_closed_sphere_produces_real_exterior_volume_and_markers(tmp_path):
    pytest.importorskip("gmsh")
    (tmp_path / "geometry").mkdir()
    pv.Sphere(radius=.1, theta_resolution=12, phi_resolution=12).save(tmp_path / "geometry/rocket.stl")
    (tmp_path / "laboratory.json").write_text(json.dumps({"mesh_size_m": .05, "farfield_size_m": .3}))
    audit = build_mesh(tmp_path)
    assert audit["valid"] and audit["cells"] > 50 and audit["min_sicn"] > 0
    text = (tmp_path / "mesh.su2").read_text()
    assert "NDIME= 3" in text
    assert "MARKER_TAG= rocket" in text and "MARKER_TAG= farfield" in text
    mesh = pv.read(tmp_path / "mesh_preview.vtu")
    # Fluid volume must exclude the sphere, not tetrahedralize the solid.
    if isinstance(mesh, pv.MultiBlock):
        mesh = mesh.combine()
    assert min((mesh.cell_centers().points**2).sum(axis=1)**.5) > .08


def test_open_surface_is_rejected_before_volume_generation(tmp_path):
    (tmp_path / "geometry").mkdir()
    pv.Plane().triangulate().save(tmp_path / "geometry/rocket.stl")
    (tmp_path / "laboratory.json").write_text("{}")
    with pytest.raises(ValueError, match="STL"):
        build_mesh(tmp_path)
