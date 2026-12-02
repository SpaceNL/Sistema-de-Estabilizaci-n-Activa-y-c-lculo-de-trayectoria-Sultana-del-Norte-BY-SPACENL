"""Explicit CAD revision: fit four independent canard roots to the body tube.

Offline utility, not an automatic mesh repair. Never overwrite the source STEP
or change the CFD default. Only rigid canard translations and root cuts apply.
"""
from __future__ import annotations

from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import re
import tempfile

import numpy as np


ORIGINAL_SHA256 = "013ceaed162cedb11c41109f139563b94a8c377ffa857df33c347fd9cdb96bfe"
_ENTITY = re.compile(r"(?m)^#(\d+)\s*=\s*((?:'(?:[^']|'')*'|[^';])*);")
_TOKEN = re.compile(r"'(?:[^']|'')*'|#(\d+)")


def _keep_original_body_step(original: bytes, generated: bytes, volume_tags: list, canard_tags: list) -> bytes:
    """Graft only new canard shells into this fingerprinted original assembly.

    This specific STEP has identity placements for its four Componente9
    canards. Their newly cut OCC shapes also have identity placements. Other
    parts keep their original assembly transforms, curves and p-curves. Both
    STEP representation contexts use millimetres. Never apply these ID/placement
    assumptions to a different source document.
    """
    if sha256(original).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("Exact entity preservation is specific to the verified original STEP")
    original_text, generated_text = original.decode("latin-1"), generated.decode("latin-1")
    old = {int(m[1]): m[2] for m in _ENTITY.finditer(original_text)}
    new = {int(m[1]): m[2] for m in _ENTITY.finditer(generated_text)}
    if not re.search(r"SI_UNIT\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", generated_text):
        raise ValueError("Generated STEP does not use the expected millimetre units")
    refs = lambda text: [int(m[1]) for m in _TOKEN.finditer(text) if m[1] is not None]
    breps = [tag for tag, body in sorted(new.items()) if body.lstrip().startswith("MANIFOLD_SOLID_BREP(")]
    if len(breps) != 8 or len(volume_tags) != 8:
        raise ValueError("Exact entity graft requires the original eight closed solids")
    shells = {}
    for tag in canard_tags:
        new_shell = refs(new[breps[volume_tags.index(tag)]])[0]
        # Verified original OCC tags 2..5 correspond to B-reps #1942..1945.
        if tag not in (2, 3, 4, 5):
            raise ValueError("Canard tag changed; refusing an ambiguous STEP graft")
        old_shell = refs(old[1940+tag])[0]
        if not new[new_shell].lstrip().startswith("CLOSED_SHELL("):
            raise ValueError("Canard does not reference a closed shell")
        shells[new_shell] = old_shell
    pending, reachable = list(shells), set()
    while pending:
        entity = pending.pop()
        if entity in reachable:
            continue
        reachable.add(entity)
        pending.extend(refs(new[entity]))
    mapping = dict(shells)
    next_id = max(old)+1
    for entity in sorted(reachable-set(shells)):
        mapping[entity] = next_id
        next_id += 1
    def rebased(body):
        return _TOKEN.sub(lambda m: m[0] if m[1] is None else f"#{mapping[int(m[1])]}", body)
    replacements = {old_shell: f"#{old_shell}={rebased(new[new_shell])};"
                    for new_shell, old_shell in shells.items()}
    preserved = _ENTITY.sub(lambda m: replacements.get(int(m[1]), m[0]), original_text)
    additions = "\n".join(f"#{mapping[e]}={rebased(new[e])};" for e in sorted(reachable-set(shells)))
    end = preserved.index("ENDSEC;", preserved.index("DATA;")+5)
    return (preserved[:end]+additions+"\n"+preserved[end:]).encode("latin-1")


def _cylinders(tag):
    import gmsh
    result = []
    for _, face in gmsh.model.getBoundary([(3, tag)], oriented=False):
        if gmsh.model.getType(2, face) != "Cylinder":
            continue
        lo, hi = gmsh.model.getParametrizationBounds(2, face)
        u, v = ((lo+hi)/2).tolist()
        derivatives = np.asarray(gmsh.model.getDerivative(2, face, [u, v])).reshape(2, 3)
        axis = derivatives[1]/np.linalg.norm(derivatives[1])
        p = np.asarray(gmsh.model.getValue(2, face, [u, v]))
        q = np.asarray(gmsh.model.getValue(2, face, [u+math.pi, v]))
        result.append({"face": face, "radius": float(np.linalg.norm(derivatives[0])),
                       "axis": axis, "center": (p+q)/2,
                       "full": abs(float(hi[0]-lo[0])-2*math.pi) < 1e-5,
                       "area": gmsh.model.occ.getMass(2, face)})
    return result


def _contact(tube, canard, radius, clearance=0.0):
    import gmsh
    distance = gmsh.model.occ.getDistance(3, tube, 3, canard)[0]
    common, _ = gmsh.model.occ.intersect([(3, tube)], [(3, canard)],
                                          removeObject=False, removeTool=False)
    volume = sum(abs(gmsh.model.occ.getMass(d, t)) for d, t in common if d == 3)
    if common:
        gmsh.model.occ.remove(common, recursive=True)
    gmsh.model.occ.synchronize()
    root_area = sum(c["area"] for c in _cylinders(canard)
                    if abs(c["axis"][2]) > .999 and abs(c["radius"]-(radius+clearance)) < 1e-8)
    return {"gap_mm": distance*1000, "overlap_mm3": volume*1e9,
            "cylindrical_root_area_mm2": root_area*1e6,
            "verified": bool(distance >= 0 and abs(distance-clearance) <= 1e-7
                             and volume <= 1e-12 and root_area > 1e-7)}


def fit_step(source: Path, target: Path, *, root_clearance_mm: float = 0.0) -> dict:
    """Export curved roots with contact or an explicitly requested neutral gap.

    A positive gap is not itself a motion certification. Validate the exported
    B-rep about its physical radial bores before using it for moving canards.
    """
    import gmsh
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target:
        raise ValueError("The source STEP must remain unchanged; choose a new output")
    report_path = target.with_suffix(".fit.json")
    if target.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite an existing CAD revision or audit")
    clearance = float(root_clearance_mm)/1000
    if not math.isfinite(clearance) or clearance < 0:
        raise ValueError("Root clearance must be finite and nonnegative")
    source_hash = sha256(source.read_bytes()).hexdigest()
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 1)
        gmsh.option.setString("Geometry.OCCTargetUnit", "M")
        gmsh.model.occ.importShapes(str(source))
        gmsh.model.occ.synchronize()
        solids = gmsh.model.getEntities(3)
        if len(solids) < 5:
            raise ValueError("Expected a body and four independent closed canards")
        centers = {tag: np.asarray(gmsh.model.occ.getCenterOfMass(3, tag)) for _, tag in solids}
        radial = sorted(centers, key=lambda t: np.linalg.norm(centers[t][:2]), reverse=True)[:4]
        canards = [min(radial, key=lambda t: centers[t][0]), max(radial, key=lambda t: centers[t][1]),
                   max(radial, key=lambda t: centers[t][0]), min(radial, key=lambda t: centers[t][1])]
        if len(set(canards)) != 4:
            raise ValueError("Four canards could not be uniquely identified")
        body_tags = [tag for _, tag in solids if tag not in canards]
        tube = max(body_tags, key=lambda t: gmsh.model.occ.getBoundingBox(3, t)[5]
                   - gmsh.model.occ.getBoundingBox(3, t)[2])
        tubes = [c for c in _cylinders(tube) if c["full"] and abs(c["axis"][2]) > .999]
        if not tubes:
            raise ValueError("The main body has no complete longitudinal cylinder")
        outer = max(tubes, key=lambda c: c["radius"])
        radius, origin = outer["radius"], outer["center"]
        body_before = {tag: (gmsh.model.occ.getMass(3, tag), centers[tag].copy()) for tag in body_tags}
        bounds = gmsh.model.occ.getBoundingBox(3, tube)
        cutter = gmsh.model.occ.addCylinder(float(origin[0]), float(origin[1]), bounds[2]-.01,
                                            0, 0, bounds[5]-bounds[2]+.02, radius+clearance)
        print("CAD_FIT original loaded; fitting independent roots", flush=True)
        revisions = []
        axes = [(-1, 0, 0), (0, 1, 0), (1, 0, 0), (0, -1, 0)]
        fitted_tags = []
        for k, (tag, direction) in enumerate(zip(canards, axes), 1):
            axis = np.asarray(direction, dtype=float)
            tangent = np.cross((0, 0, 1), axis)
            bores = [c for c in _cylinders(tag) if c["full"] and abs(np.dot(c["axis"], axis)) > .999]
            if len(bores) != 1:
                raise ValueError(f"C{k}: expected one unambiguous radial articulation bore")
            planes = []
            for _, face in gmsh.model.getBoundary([(3, tag)], oriented=False):
                if gmsh.model.getType(2, face) != "Plane":
                    continue
                lo, hi = gmsh.model.getParametrizationBounds(2, face)
                normal = np.asarray(gmsh.model.getNormal(face, ((lo+hi)/2).tolist()))
                if abs(np.dot(normal, axis)) > .999999:
                    center = np.asarray(gmsh.model.occ.getCenterOfMass(2, face))
                    planes.append((float(np.dot(center-origin, axis)), face, center))
            if not planes:
                raise ValueError(f"C{k}: the original planar root could not be identified")
            root_distance, root, root_center = min(planes, key=lambda item: item[0])
            root_bounds = gmsh.model.occ.getBoundingBox(2, root)
            corners = np.asarray(list(product(*zip(root_bounds[:3], root_bounds[3:]))))
            half_width = float(np.max(np.abs((corners-root_center) @ tangent)))
            if half_width >= radius:
                raise ValueError(f"C{k}: root width exceeds the main-cylinder radius")
            # Put the entire planar root inside the *supporting* outer cylinder
            # by just its sagitta, then subtract that cylinder. This produces a
            # curved root, not a point-only tangency or a hidden overlap.
            # The optional enlarged cutter changes only the root; the canard's
            # neutral placement, profile and physical bore axis remain the same.
            root_position = math.sqrt(radius*radius-half_width*half_width)-1e-7
            shift = (root_position-root_distance)*axis - float(np.dot(root_center-origin, tangent))*tangent
            before_volume = gmsh.model.occ.getMass(3, tag)
            before_gap = gmsh.model.occ.getDistance(3, tube, 3, tag)[0]
            gmsh.model.occ.translate([(3, tag)], *shift.tolist())
            parts, _ = gmsh.model.occ.cut([(3, tag)], [(3, cutter)], removeTool=False)
            parts = [(d, t) for d, t in parts if d == 3]
            if len(parts) != 1:
                raise ValueError(f"C{k}: root trimming did not preserve one closed solid")
            fitted = parts[0][1]
            after_volume = gmsh.model.occ.getMass(3, fitted)
            if not 0 < after_volume < before_volume or after_volume < .98*before_volume:
                raise ValueError(f"C{k}: unexpected material loss outside the root")
            fitted_tags.append(fitted)
            revisions.append({"canard": k, "original_tag": tag, "fitted_tag": fitted,
                              "translation_mm": (shift*1000).tolist(), "original_gap_mm": before_gap*1000,
                              "original_volume_mm3": before_volume*1e9, "fitted_volume_mm3": after_volume*1e9,
                              "root_removed_mm3": (before_volume-after_volume)*1e9,
                              "original_bore_radius_mm": bores[0]["radius"]*1000})
            print(f"CAD_FIT C{k}: cylindrical root cut completed", flush=True)
        gmsh.model.occ.remove([(3, cutter)], recursive=True)
        gmsh.model.occ.synchronize()
        if len(gmsh.model.getEntities(3)) != len(solids):
            raise ValueError("The CAD revision changed the independent-solid count")
        for tag, (volume, center) in body_before.items():
            if not math.isclose(gmsh.model.occ.getMass(3, tag), volume, rel_tol=1e-10, abs_tol=1e-15) or not np.allclose(
                    gmsh.model.occ.getCenterOfMass(3, tag), center, rtol=0, atol=1e-10):
                raise ValueError("A non-canard body changed during fitting")
        for revision, fitted in zip(revisions, fitted_tags):
            contact = _contact(tube, fitted, radius, clearance)
            if not contact["verified"]:
                raise ValueError(f"C{revision['canard']}: neutral root contact/clearance failed: {contact}")
            revision.update(contact)
            gmsh.model.setEntityName(3, fitted, f"canard_{revision['canard']}")
        if sha256(source.read_bytes()).hexdigest() != source_hash:
            raise RuntimeError("The original STEP changed during processing")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Do not rewrite the original non-canard B-reps just to export new
        # roots: a whole-model OCC STEP round trip changes their representation
        # and mass quadrature. Preserve their original entity graph verbatim.
        with tempfile.TemporaryDirectory(prefix="canard-fit-", dir=target.parent) as staging:
            raw = Path(staging)/"new_roots.step"
            gmsh.write(str(raw))
            exported = raw.read_bytes()
            exact_body = source_hash == ORIGINAL_SHA256
            if exact_body:
                exported = _keep_original_body_step(source.read_bytes(), exported,
                                                   [t for _, t in gmsh.model.getEntities(3)], fitted_tags)
            with target.open("xb") as output:
                output.write(exported)
        report = {"source": str(source), "output": str(target), "source_sha256": source_hash,
                  "output_sha256": sha256(target.read_bytes()).hexdigest(), "source_preserved": True,
                  "source_solids": len(solids), "output_solids": len(gmsh.model.getEntities(3)),
                  "body_preserved": True, "body_step_entities_preserved": exact_body,
                  "tube_radius_mm": radius*1000, "root_clearance_mm": clearance*1000,
                  "neutral_contact_verified": clearance == 0,
                  "neutral_clearance_verified": clearance > 0, "canards_independent": True,
                  "cfd_validated": False, "motion_validated": False,
                  "method": "rigid radial/tangential translations; exact cylindrical root subtraction"
                            + (" with explicit radial clearance" if clearance else ""),
                  "canards": revisions}
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        gmsh.finalize()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--root-clearance-mm", type=float, default=0.0,
                        help="Explicit neutral root gap in mm (default: exact static contact)")
    arguments = parser.parse_args()
    print(json.dumps(fit_step(arguments.source, arguments.target,
                             root_clearance_mm=arguments.root_clearance_mm), indent=2))
