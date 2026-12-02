"""STEP input must retain CAD units, apertures and independent canard motion."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pyvista as pv
import pytest

from app.services.cfd import CfdCaseRequest, prepare_case
from app.services.su2_mesh import build_mesh


@pytest.fixture
def cad_step(tmp_path):
    # All dimensions are mm. Four separate canards have real radial bores.
    source = tmp_path / "original.step"
    # OCC retains its internal length-unit state across initialize/finalize.
    # Create the mm fixture in a fresh process, like the production mesher.
    subprocess.run([sys.executable, "-c", """
import gmsh, math, sys
gmsh.initialize()
gmsh.option.setNumber('General.Terminal', 0)
gmsh.model.add('fixture')
gmsh.model.occ.addCylinder(0, 0, 0, 0, 0, 600, 20)
for k in range(4):
    plate = gmsh.model.occ.addBox(25, -3, 270, 40, 6, 50)
    bore = gmsh.model.occ.addCylinder(24, 0, 290, 10, 0, 0, 2)
    parts, _ = gmsh.model.occ.cut([(3, plate)], [(3, bore)])
    gmsh.model.occ.rotate(parts, 0, 0, 0, 0, 0, 1, k*math.pi/2)
gmsh.model.occ.synchronize()
gmsh.write(sys.argv[1])
gmsh.finalize()
""", str(source)], check=True, capture_output=True)
    return source


def step_request(source, angles=(0, 0, 0, 0)):
    return CfdCaseRequest("step-test", "snapshot", 20, 0, 0, 0, angles, False,
                          cores=1, rocket_stl_path=str(source), mesh_size_m=.02,
                          farfield_size_m=.3)


def test_step_case_copies_original_and_configures_five_wall_markers(tmp_path, cad_step):
    original = cad_step.read_bytes()
    case = prepare_case(tmp_path, step_request(cad_step, (10, -5, 0, 3)))
    assert (case / "geometry/source.step").read_bytes() == original
    assert cad_step.read_bytes() == original
    audit = json.loads((case / "laboratory.json").read_text())
    assert audit["geometry"]["format"] == "step"
    assert audit["geometry"]["source_sha256"] == hashlib.sha256(original).hexdigest()
    cfg = (case / "config.cfg").read_text()
    assert "MARKER_MONITORING= (rocket, canard_1, canard_2, canard_3, canard_4)" in cfg


def test_partitioned_air_groups_exclude_shared_interfaces_and_keep_all_walls(cad_step):
    import gmsh
    from app.services.su2_step import load_step_geometry,external_air_volume,_wall_groups
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal',0)
        geom=load_step_geometry(cad_step,(0.,)*4)
        bounds=(-.25,-.25,-.25,.25,.25,.85)
        box=gmsh.model.occ.addBox(-.25,-.25,-.25,.5,.5,1.1)
        air,_=gmsh.model.occ.cut([(3,box)],geom['solids'],removeTool=False)
        gmsh.model.occ.synchronize();fluid=external_air_volume(air,bounds)
        p=[gmsh.model.occ.addPoint(x,y,.1) for x,y in ((-.25,-.25),(.25,-.25),(.25,.25),(-.25,.25))]
        curves=[gmsh.model.occ.addLine(p[i],p[(i+1)%4]) for i in range(4)]
        plane=gmsh.model.occ.addPlaneSurface([gmsh.model.occ.addCurveLoop(curves)])
        _,mapping=gmsh.model.occ.fragment([(3,fluid)],[(2,plane)])
        gmsh.model.occ.synchronize();parts=[t for d,t in mapping[0] if d==3]
        assert len(parts)==2
        owners={}
        for t in parts:
            for _,f in gmsh.model.getBoundary([(3,t)],oriented=False):owners[f]=owners.get(f,0)+1
        groups=_wall_groups(parts,geom,bounds)
        marked=[f for group in groups.values() for f in group]
        assert set(groups)=={'rocket','canard_1','canard_2','canard_3','canard_4','farfield'}
        assert all(groups.values()) and len(marked)==len(set(marked))
        assert set(marked)=={f for f,n in owners.items() if n==1}
        assert all(f not in marked for f,n in owners.items() if n==2)
    finally:gmsh.finalize()


def test_default_case_uses_original_step_instead_of_rescaling_old_stl(tmp_path):
    req = CfdCaseRequest("original-default", "snapshot", 20, 0, 0, 0, (0, 0, 0, 0), False)
    case = prepare_case(tmp_path, req)
    audit = json.loads((case / "laboratory.json").read_text())
    assert audit["geometry"]["format"] == "step"
    assert audit["geometry"]["source_sha256"] == "013ceaed162cedb11c41109f139563b94a8c377ffa857df33c347fd9cdb96bfe"


def test_step_volume_preserves_scale_excludes_solids_and_keeps_bores(tmp_path, cad_step):
    case = prepare_case(tmp_path, step_request(cad_step))
    audit = build_mesh(case)
    assert audit["valid"] and audit["min_sicn"] >= 1e-6
    assert set(audit["wall_markers"]) == {"rocket", "canard_1", "canard_2", "canard_3", "canard_4"}
    geom = json.loads((case / "laboratory.json").read_text())["geometry"]
    assert geom["body_length_m"] == pytest.approx(.6, abs=1e-6)
    assert geom["canards"] == 4
    assert geom["apertures_sealed"] is False
    surface = pv.read(case / "geometry/rocket.stl")
    assert surface.bounds[1]-surface.bounds[0] == pytest.approx(.6, abs=1e-6)
    volume = pv.read(case / "mesh_preview.vtu")
    centers = volume.cell_centers().points
    # Body axis becomes +X and its origin is the longitudinal bounds midpoint.
    body_cells = (np.abs(centers[:, 0]) < .299) & (np.linalg.norm(centers[:, 1:], axis=1) < .019)
    assert not body_cells.any()
    # A connected bore at STEP (28, 0, 290) maps to (-.010, 0, -.028).
    point = pv.PolyData([[-.010, 0, -.028]])
    assert volume.find_containing_cell(point.points)[0] >= 0


def test_step_retains_tagged_frontier_when_volume_meshing_fails(tmp_path, cad_step, monkeypatch):
    import gmsh
    case = prepare_case(tmp_path, step_request(cad_step))
    generate = gmsh.model.mesh.generate
    def fail_volume(dimension):
        if dimension == 3:
            raise RuntimeError("intentional volume failure")
        return generate(dimension)
    monkeypatch.setattr(gmsh.model.mesh, "generate", fail_volume)
    with pytest.raises(RuntimeError, match="intentional volume failure"):
        build_mesh(case)
    assert (case / "surface_frontier.npz").is_file()
    retained = np.load(case / "surface_frontier.npz", allow_pickle=False)
    assert retained["points_m"].shape[1] == 3
    assert len(retained["triangles"]) == len(retained["face_ids"])
    assert set(retained["marker_names"].tolist()) == {
        "rocket", "canard_1", "canard_2", "canard_3", "canard_4", "farfield"}
    report = json.loads((case / "surface_frontier_audit.json").read_text())
    assert report["triangles"] > 0 and report["intersection_scan_complete"]
    assert not (case / "mesh.su2").exists()


def test_step_canards_rotate_about_cad_bore_not_the_surface_root(tmp_path, cad_step):
    # A false surface-root pivot would move the shaft and fail these literals.
    from app.services.su2_step import load_step_geometry
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        geom = load_step_geometry(cad_step, (15, -10, 5, -3))
        assert geom["body_length_m"] == pytest.approx(.6, abs=1e-6)
        assert geom["hinges"][0]["pivot_m"] == pytest.approx([-.01, 0, .0295], abs=1e-6)
        assert geom["hinges"][0]["axis"] == pytest.approx([0, 0, 1], abs=1e-6)
        assert geom["hinges"][1]["pivot_m"] == pytest.approx([-.01, .0295, 0], abs=1e-6)
        assert geom["hinges"][1]["axis"] == pytest.approx([0, 1, 0], abs=1e-6)
        assert geom["hinges"][0]["angle_deg"] == 15
        # Analytic centroid of the plate minus its radius-2 mm cylindrical
        # bore: rotation of C1 by +15 degrees must move its centroid into +Y.
        center = gmsh.model.occ.getCenterOfMass(3, geom["canard_tags"][0])
        assert center[1] == pytest.approx(.00130640783, abs=1e-8)
    finally:
        gmsh.finalize()


def test_ui_accepts_step_without_trying_to_read_it_as_stl(monkeypatch):
    from types import SimpleNamespace
    from app.ui.cfd_tab import CfdTab
    from PySide6.QtWidgets import QFileDialog
    class Text:
        value = ""
        def text(self): return self.value
        def setText(self, value): self.value = value
        def clear(self): self.value = ""
    path = "C:/CAD/original.step"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (path, "STEP"))
    tab = SimpleNamespace(surface_stl_path=Text(), status=Text(),
                          viewport=SimpleNamespace(set_model_path=lambda p: pytest.fail("STEP passed to STL viewer")))
    CfdTab._choose_surface_stl(tab)
    assert tab.surface_stl_path.text() == path
    assert "STEP" in tab.status.text()


def test_external_air_selection_uses_true_farfield_faces_not_padded_occ_bounds():
    import gmsh
    from app.services.su2_step import load_step_geometry, external_air_volume
    source = Path(__file__).resolve().parents[2] / "data/models/cohete_con_canards.step"
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        geom = load_step_geometry(source, (0, 0, 0, 0))
        outer = gmsh.model.occ.addBox(-3, -3, -3, 6, 6, 6)
        volumes, _ = gmsh.model.occ.cut([(3, outer)], geom["solids"], removeTool=False)
        gmsh.model.occ.synchronize()
        fluid = external_air_volume(volumes, (-3, -3, -3, 3, 3, 3))
        assert gmsh.model.occ.getMass(3, fluid) == pytest.approx(216, abs=.001)
    finally:
        gmsh.finalize()


def test_body_cap_inside_canard_bore_is_not_assigned_to_the_canard():
    import gmsh
    from app.services.su2_step import _wall_groups, external_air_volume
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        plate = gmsh.model.occ.addBox(0, -2, -2, 1, 4, 4)
        bore = gmsh.model.occ.addCylinder(-.1, 0, 0, 1.2, 0, 0, .5)
        canard, _ = gmsh.model.occ.cut([(3, plate)], [(3, bore)])
        shaft = gmsh.model.occ.addCylinder(-1, 0, 0, 1, 0, 0, .25)
        others = [gmsh.model.occ.addBox(2, y, 2, .5, .5, .5) for y in (-3, 0, 3)]
        solids = [*canard, (3, shaft), *((3, t) for t in others)]
        outer = gmsh.model.occ.addBox(-5, -5, -5, 10, 10, 10)
        vols, _ = gmsh.model.occ.cut([(3, outer)], solids, removeTool=False)
        gmsh.model.occ.synchronize()
        fluid = external_air_volume(vols, (-5, -5, -5, 5, 5, 5))
        groups = _wall_groups(fluid, {"canard_tags": [canard[0][1], *others]}, (-5, -5, -5, 5, 5, 5))
        cap = [s for _, s in gmsh.model.getBoundary([(3, fluid)], oriented=False)
               if np.linalg.norm(gmsh.model.occ.getCenterOfMass(2, s)) < 1e-8
               and gmsh.model.occ.getMass(2, s) < 1.]
        assert len(cap) == 1 and cap[0] in groups["rocket"]
        assert cap[0] not in groups["canard_1"]
    finally:
        gmsh.finalize()


def test_original_cad_pole_vertices_remain_in_the_cad_frame_until_mesh_export():
    import gmsh
    from app.services.su2_step import load_step_geometry
    source = Path(__file__).resolve().parents[2] / "data/models/cohete_con_canards.step"
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        geom = load_step_geometry(source, (0, 0, 0, 0))
        # Zero-length pole edges of the original ogive must stay on its tip.
        # Applying OCC.rotate to the whole assembly leaves those pole vertices
        # at the old location while moving the supporting B-spline surfaces.
        nose = max(geom["solids"], key=lambda item: gmsh.model.occ.getCenterOfMass(*item)[2])
        assert gmsh.model.getBoundingBox(*nose)[2] > .84
        assert gmsh.model.getBoundingBox(*nose)[5] == pytest.approx(1.02, abs=1e-6)
    finally:
        gmsh.finalize()


def test_step_preview_has_original_units_and_explicit_canard_groups(tmp_path, cad_step):
    from app.services.step_preview import export_step_preview
    target = tmp_path / "preview.vtp"
    original = cad_step.read_bytes()
    meta = export_step_preview(cad_step, target)
    surface = pv.read(target)
    assert surface.bounds[1]-surface.bounds[0] == pytest.approx(.6, abs=1e-6)
    assert set(surface.cell_data["cad_part"]) == {0, 1, 2, 3, 4}
    assert meta["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert cad_step.read_bytes() == original
    top = surface.extract_cells(surface.cell_data["cad_part"] == 1)
    bottom = surface.extract_cells(surface.cell_data["cad_part"] == 3)
    assert top.center[2] > .025 and bottom.center[2] < -.025
    from types import SimpleNamespace
    from app.ui.cfd_viewport import CfdViewport
    class Plotter:
        actors = {}
        def add_mesh(self, mesh, **kwargs):
            actor = SimpleNamespace(mesh=mesh.copy(), user_matrix=None)
            self.actors[kwargs["name"]] = actor
            return actor
        def remove_actor(self, name, **kwargs): self.actors.pop(name, None)
    viewport = SimpleNamespace(_pv=pv, _plotter=Plotter(), _canard_meshes=[], _canard_actors=[],
                               _CANARD_COLORS=CfdViewport._CANARD_COLORS,
                               clear_rocket_model=lambda: None, _canards=(15, 0, 0, 0),
                               _rotate=CfdViewport._rotate, _render_scene=lambda: None)
    viewport._canard_transform = lambda k, angle: CfdViewport._canard_transform(viewport, k, angle)
    CfdViewport.set_step_preview(viewport, target, cad_step)
    assert viewport._canard_meshes[0].center[2] > .025
    assert viewport._canard_meshes[2].center[2] < -.025
    assert viewport._length == pytest.approx(.6, abs=1e-6)
    assert viewport._canard_actors[0].user_matrix is not None
    assert viewport._canard_actors[0].user_matrix[1, 0] == pytest.approx(np.sin(np.radians(15)))


def test_viewport_uses_step_bore_pivot_in_world_si_coordinates():
    from types import SimpleNamespace
    from app.ui.cfd_viewport import CfdViewport
    viewport = SimpleNamespace(_step_hinges=[{"pivot_m": [.045, 0, .0385], "axis": [0, 0, 1]}],
                               _rotate=CfdViewport._rotate, _canard_meshes=[pv.Sphere()], _length=.902,
                               _canard_hinge_pivot=CfdViewport._canard_hinge_pivot)
    matrix = CfdViewport._canard_transform(viewport, 0, 15)
    pivot = np.array([.045, 0, .0385, 1])
    assert matrix @ pivot == pytest.approx(pivot)
    assert (matrix @ np.array([.065, 0, .0385, 1]))[:3] == pytest.approx([.06431851653, .00517638090, .0385])


def test_step_selection_keeps_source_and_reports_missing_preview(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.ui import cfd_tab
    from app.ui.cfd_viewport import CfdViewport
    from PySide6.QtWidgets import QFileDialog
    models = tmp_path / "data/models"
    models.mkdir(parents=True)
    original = models / "cohete_con_canards.step"
    original.write_bytes(b"original CAD")
    monkeypatch.setattr(cfd_tab, "application_root", lambda: tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(original), "STEP"))
    class Text:
        value = ""
        def text(self): return self.value
        def setText(self, value): self.value = value
    viewport = SimpleNamespace(_pv=pv, _plotter=SimpleNamespace(actors={}),
                               _canard_meshes=[], _canard_actors=[], _clear_result_actors=lambda: None)
    viewport.clear_rocket_model = lambda: CfdViewport.clear_rocket_model(viewport)
    viewport.clear_live_snapshots = lambda: CfdViewport.clear_live_snapshots(viewport)
    viewport.set_step_preview = lambda path, source: CfdViewport.set_step_preview(viewport, path, source)
    tab = SimpleNamespace(surface_stl_path=Text(), status=Text(), viewport=viewport)
    cfd_tab.CfdTab._choose_surface_stl(tab)
    assert tab.surface_stl_path.text() == str(original)
    assert "vista CAD no disponible" in tab.status.text()
    assert original.read_bytes() == b"original CAD"


def test_missing_step_preview_never_falls_back_to_unrelated_legacy_model(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.ui import cfd_viewport
    models = tmp_path / "data/models"
    models.mkdir(parents=True)
    (models / "cohete_con_canards.step").write_bytes(b"original CAD")
    pv.Cylinder(direction=(0, 0, 1)).triangulate().save(models / cfd_viewport.VISUAL_ROCKET_MODEL_STL)
    monkeypatch.setattr(cfd_viewport, "application_root", lambda: tmp_path)
    class Plotter:
        messages = []
        def add_text(self, text, **kwargs): self.messages.append(text)
        def add_mesh(self, mesh, **kwargs): pass
    viewport = SimpleNamespace(_pv=pv, _plotter=Plotter(), _stl_components=cfd_viewport.CfdViewport._stl_components)
    viewport.set_step_preview = lambda path, source: cfd_viewport.CfdViewport.set_step_preview(viewport, path, source)
    cfd_viewport.CfdViewport._load_model(viewport)
    assert any("vista CAD no disponible" in message for message in viewport._plotter.messages)


def viewport_state_without_renderer():
    from types import SimpleNamespace
    from app.ui.cfd_viewport import CfdViewport
    class Plotter:
        def __init__(self): self.actors = {"step-fixed-original": object(), "cfd-pressure-surface": object()}
        def remove_actor(self, name, **kwargs): self.actors.pop(name, None)
        def remove_scalar_bar(self, *args, **kwargs): pass
        def add_mesh(self, mesh, **kwargs):
            actor = SimpleNamespace(mesh=mesh.copy(), user_matrix=None)
            self.actors[kwargs["name"]] = actor
            return actor
        def add_text(self, *args, **kwargs): pass
    viewport = SimpleNamespace(_pv=pv, _plotter=Plotter(), _step_source_sha="original-hash",
                               _cfd_dataset=object(), _cfd_result=object(), _cfd_frames=(object(),),
                               _cfd_frame_index=0, _cfd_available_fields={"pressure": "p"},
                               _force_actor_names={}, _force_metrics={}, _canards=(0, 0, 0, 0),
                               _render_scene=lambda: None, set_camera_preset=lambda *args: None,
                               set_cfd_frame=lambda *args, **kwargs: None)
    for name in ("_flow_names", "_streamline_names", "_vortex_names", "_force_names",
                 "_flow_paths", "_vortex_meshes", "_vortex_actors", "_canard_meshes",
                 "_canard_actors", "_step_hinges", "_preview_names"):
        setattr(viewport, name, [])
    viewport._clear_result_actors = lambda: CfdViewport._clear_result_actors(viewport)
    viewport.clear_live_snapshots = lambda: CfdViewport.clear_live_snapshots(viewport)
    viewport.clear_rocket_model = lambda: CfdViewport.clear_rocket_model(viewport)
    return viewport


def test_changing_cad_clears_previous_fields_and_frames():
    viewport = viewport_state_without_renderer()
    viewport.clear_rocket_model()
    assert "cfd-pressure-surface" not in viewport._plotter.actors
    assert viewport._cfd_frames == () and viewport._cfd_result is None
    assert viewport._cfd_available_fields == {}


def test_loading_stl_result_replaces_unrelated_step_preview(tmp_path):
    from types import SimpleNamespace
    from app.ui.cfd_viewport import CfdViewport
    geometry = tmp_path / "geometry"
    geometry.mkdir()
    boundary = pv.Cube(bounds=(-.2, .2, -.03, .03, -.04, .04)).triangulate()
    boundary.save(geometry / "rocket.stl")
    (tmp_path / "laboratory.json").write_text(json.dumps({"geometry": {"custom_baked_angles": True, "sha256": "other"}}))
    vtk_path = tmp_path / "flow.vtp"
    boundary.save(vtk_path)
    result = SimpleNamespace(backend="SU2", converged=True, case_dir=tmp_path, vtk_path=vtk_path,
                             force_n=(1, 0, 0), moment_nm=(0, 0, 0), frames=())
    viewport = viewport_state_without_renderer()
    CfdViewport.show_cfd_result(viewport, result)
    assert "step-fixed-original" not in viewport._plotter.actors
    assert viewport._plotter.actors["step-case-boundary"].mesh.bounds == pytest.approx(boundary.bounds)
    assert viewport._cfd_result is result
