"""A fitted CAD copy must have real cylindrical contacts, not overlapping fins."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from test_su2_step import cad_step


ROOT = Path(__file__).resolve().parents[2]


def fitting_module():
    name = "app.services.step_canard_fit"
    assert importlib.util.find_spec(name) is not None, "Missing independent STEP canard-root fitting utility"
    return __import__(name, fromlist=["fit_step"])


def inspect_copy(source):
    # Fresh OCCT process: inspect the exported file, not the fitter's report.
    result = subprocess.run([sys.executable, "-u", "-c", r'''
import gmsh, json, math, sys
gmsh.initialize()
gmsh.option.setNumber('General.Terminal', 0)
gmsh.option.setNumber('General.NumThreads', 1)
gmsh.option.setString('Geometry.OCCTargetUnit', 'M')
gmsh.model.occ.importShapes(sys.argv[1])
gmsh.model.occ.synchronize()
solids = gmsh.model.getEntities(3)
centers = {tag:gmsh.model.occ.getCenterOfMass(3, tag) for _,tag in solids}
radial = sorted(centers, key=lambda t:math.hypot(*centers[t][:2]), reverse=True)[:4]
tube = max((tag for _,tag in solids if tag not in radial),
           key=lambda t:gmsh.model.occ.getBoundingBox(3,t)[5]-gmsh.model.occ.getBoundingBox(3,t)[2])
contacts=[]
for tag in radial:
    distance=gmsh.model.occ.getDistance(3,tube,3,tag)[0]
    common,_=gmsh.model.occ.intersect([(3,tube)],[(3,tag)],removeObject=False,removeTool=False)
    volume=sum(gmsh.model.occ.getMass(d,t) for d,t in common if d==3)
    roots=[]
    bores=[]
    for _,face in gmsh.model.getBoundary([(3,tag)],oriented=False):
        if gmsh.model.getType(2,face)!='Cylinder': continue
        lo,hi=gmsh.model.getParametrizationBounds(2,face)
        u,v=((lo+hi)/2).tolist()
        derivatives=gmsh.model.getDerivative(2,face,[u,v])
        radius=math.sqrt(sum(x*x for x in derivatives[:3]))
        axis=derivatives[3:]
        if abs(axis[2])/math.sqrt(sum(x*x for x in axis))>.999:
            roots.append({'radius_m':radius,'area_m2':gmsh.model.occ.getMass(2,face)})
        elif abs(hi[0]-lo[0]-2*math.pi)<1e-5:
            bores.append(radius)
    contacts.append({'distance_m':distance,'overlap_m3':volume,'roots':roots,'bore_radii_m':bores,
                     'bounds_m':gmsh.model.occ.getBoundingBox(3,tag),
                     'center_m':gmsh.model.occ.getCenterOfMass(3,tag)})
print('INSPECTION '+json.dumps({'solids':len(solids),'contacts':contacts,
    'noncanard_volumes_m3':sorted(gmsh.model.occ.getMass(3,t) for _,t in solids if t not in radial)}))
gmsh.finalize()
''', str(source)], cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout+result.stderr
    return json.loads(next(line[11:] for line in result.stdout.splitlines() if line.startswith("INSPECTION ")))


def assert_contacts(inspection, radius, bore_radius):
    assert len(inspection["contacts"]) == 4
    for contact in inspection["contacts"]:
        assert 0 <= contact["distance_m"] <= 1e-7, "Canard still separated from the cylinder"
        assert abs(contact["overlap_m3"]) <= 1e-12, "Canard penetrates the cylinder"
        assert any(root["radius_m"] == pytest.approx(radius, abs=1e-7)
                   and root["area_m2"] > 5e-5 for root in contact["roots"]), "Missing finite-area cylindrical root contact"
        assert contact["bore_radii_m"] == pytest.approx([bore_radius], abs=1e-7)


def assert_original_body_entities_preserved(source, target):
    # Protect the actual B-rep graph, independent of the fitter and of the
    # different approximate mass integrations used by OCCT readers.
    original = {int(m[1]): m[2] for m in re.finditer(r"(?ms)^#(\d+)\s*=\s*(.*?);", source.read_text(encoding="latin-1"))}
    exported = {int(m[1]): m[2] for m in re.finditer(r"(?ms)^#(\d+)\s*=\s*(.*?);", target.read_text(encoding="latin-1"))}
    pending = [1941, 1946, 1947, 1948]  # Original tube, tail, cap, ogive B-reps.
    visited = set()
    while pending:
        entity = pending.pop()
        if entity in visited:
            continue
        visited.add(entity)
        assert exported.get(entity) == original[entity], f"Original body STEP entity #{entity} was rewritten"
        pending.extend(int(ref) for ref in re.findall(r"#(\d+)", original[entity]))


def test_fitted_fixture_has_four_cylindrical_contacts_without_body_penetration(tmp_path, cad_step):
    fitter = fitting_module()
    original = cad_step.read_bytes()
    target = tmp_path / "fitted.step"
    fitter.fit_step(cad_step, target)
    inspected = inspect_copy(target)
    assert inspected["solids"] == 5
    assert_contacts(inspected, .02, .002)
    assert inspected["noncanard_volumes_m3"] == pytest.approx([.0007539822368615504], rel=1e-7)
    assert cad_step.read_bytes() == original


def test_fitted_original_retains_eight_parts_and_untouched_body(tmp_path):
    fitter = fitting_module()
    source = ROOT / "data/models/cohete_con_canards.step"
    original = sha256(source.read_bytes()).hexdigest()
    target = tmp_path / "original_fitted.step"
    report = fitter.fit_step(source, target)
    assert_original_body_entities_preserved(source, target)
    inspected = inspect_copy(target)
    assert inspected["solids"] == 8
    assert_contacts(inspected, .0252, .0025)
    # Fresh Gmsh measurements of the original, not Netgen's different mass
    # quadrature. The exact entity-graph assertion above is authoritative.
    assert inspected["noncanard_volumes_m3"] == pytest.approx(
        [8.076410418273479e-6, 4.178434884804402e-5, 1.7923933249229453e-4, 2.12870234428891e-4], rel=1e-6)
    assert sha256(source.read_bytes()).hexdigest() == original
    assert report["source_sha256"] == original
    assert report["source_preserved"] and report["neutral_contact_verified"]
    assert report["cfd_validated"] is False
    assert json.loads(target.with_suffix(".fit.json").read_text())["output_sha256"] == sha256(target.read_bytes()).hexdigest()


def test_fitter_refuses_to_overwrite_source_or_existing_output(tmp_path):
    fitter = fitting_module()
    source = tmp_path / "protected.step"
    source.write_bytes(b"original CAD")
    with pytest.raises(ValueError):
        fitter.fit_step(source, source)
    target = tmp_path / "existing.step"
    target.write_bytes(b"previous CAD")
    with pytest.raises(FileExistsError):
        fitter.fit_step(source, target)
    assert source.read_bytes() == b"original CAD"
    assert target.read_bytes() == b"previous CAD"


def test_root_clearance_retains_curvature_and_clears_the_tube_in_all_radial_rotations(tmp_path):
    # Removing the extra root cut leaves curved corners inside radius 25.2 mm
    # during rotation. A fresh export must instead remain outside the radial
    # tangent plane; rotation about the radial bore cannot change that coordinate.
    fitter = fitting_module()
    source = ROOT / "data/models/cohete_con_canards.step"
    original = source.read_bytes()
    target = tmp_path / "free_canards.step"
    report = fitter.fit_step(source, target, root_clearance_mm=.33)
    assert_original_body_entities_preserved(source, target)
    inspected = inspect_copy(target)
    assert inspected["solids"] == 8
    for contact in inspected["contacts"]:
        assert contact["distance_m"] == pytest.approx(.00033, abs=1e-7)
        assert abs(contact["overlap_m3"]) <= 1e-12
        assert sum(root["area_m2"] for root in contact["roots"]) > 2e-4
        assert all(root["radius_m"] == pytest.approx(.02553, abs=1e-7)
                   for root in contact["roots"])
        assert contact["bore_radii_m"] == pytest.approx([.0025], abs=1e-7)
        bounds, center = contact["bounds_m"], contact["center_m"]
        axis = 0 if abs(center[0]) > abs(center[1]) else 1
        nearest = bounds[axis] if center[axis] > 0 else -bounds[axis+3]
        assert nearest >= .025205, "Root can still cross the tube's tangent plane during rotation"
    assert source.read_bytes() == original
    assert report["root_clearance_mm"] == pytest.approx(.33)
    assert report["neutral_contact_verified"] is False
    assert report["neutral_clearance_verified"] is True
    assert report["cfd_validated"] is False
    assert report["motion_validated"] is False  # Requires the independent motion audit.


@pytest.mark.parametrize("clearance", [-.01, float("nan"), float("inf")])
def test_root_clearance_rejects_invalid_offsets_before_creating_a_revision(tmp_path, clearance):
    source, target = tmp_path / "original.step", tmp_path / "revision.step"
    source.write_bytes(b"protected source")
    with pytest.raises(ValueError, match="clearance"):
        fitting_module().fit_step(source, target, root_clearance_mm=clearance)
    assert not target.exists()
    assert not target.with_suffix(".fit.json").exists()
    assert source.read_bytes() == b"protected source"
