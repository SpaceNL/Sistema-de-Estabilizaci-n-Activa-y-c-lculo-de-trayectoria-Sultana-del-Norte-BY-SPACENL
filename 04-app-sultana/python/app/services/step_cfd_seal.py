"""Offline, explicitly authorized cavity closure. Never overwrites source CAD."""
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np


def _axial_limits(face):
    import gmsh
    lo, hi = gmsh.model.getParametrizationBounds(2, face)
    u = float((lo[0]+hi[0])/2)
    def center(v):
        p = np.asarray(gmsh.model.getValue(2, face, [u, float(v)]))
        q = np.asarray(gmsh.model.getValue(2, face, [u+math.pi, float(v)]))
        return (p+q)/2
    return center(lo[1]), center(hi[1])


def seal_step_copy(source: Path, target: Path) -> dict:
    import gmsh
    from app.services.su2_step import load_step_geometry
    from app.services.step_canard_fit import _cylinders
    source, target = Path(source).resolve(), Path(target).resolve()
    sidecar = target.with_suffix(".hinges.json")
    if source == target:
        raise ValueError("El CAD original debe permanecer intacto")
    if target.exists() or sidecar.exists():
        raise FileExistsError("No se sobrescriben revisiones CAD ni sus ejes")
    original_hash = sha256(source.read_bytes()).hexdigest()
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 1)
        # Compare geometry bounds, not the union-wide maximum CAD tolerance
        # applied by OCCT's fast bounding boxes (e.g. inherited aft-fin tolerance).
        gmsh.option.setNumber("Geometry.OCCBoundsUseStl", 1)
        geom = load_step_geometry(source, (0, 0, 0, 0))
        if geom["apertures_sealed"]:
            raise ValueError("La copia ya está cerrada")
        original_bounds = np.asarray(gmsh.model.getBoundingBox(-1, -1))
        fixed = [t for _, t in geom["solids"] if t not in geom["canard_tags"]]
        physical, sealed_canards, closures = [], [], []
        for k, tag in enumerate(geom["canard_tags"]):
            hinge = geom["hinges"][k]
            p, a = np.asarray(hinge["pivot_m"]), np.asarray(hinge["axis"])
            pivot = np.array((-p[2], p[1], p[0]+geom["longitudinal_origin_step_m"]))
            axis = np.array((-a[2], a[1], a[0]))
            cylinders = _cylinders(tag)
            bores = [c for c in cylinders if c["full"] and abs(np.dot(c["axis"], axis)) > .999]
            if len(bores) != 1:
                raise ValueError("No se pudo identificar el agujero que se debe rellenar")
            bore = bores[0]
            start, end = _axial_limits(bore["face"])
            plug = gmsh.model.occ.addCylinder(*start, *(end-start), bore["radius"])
            # The inner bore end is trimmed by the existing curved root, not
            # a plane: cut the plug by that very same analytic cylinder.
            roots = [c for c in cylinders if abs(c["axis"][2]) > .999]
            if roots:
                root = roots[0]
                if any(not math.isclose(c["radius"], root["radius"], abs_tol=1e-9)
                       or not np.allclose(c["center"][:2], root["center"][:2], rtol=0, atol=1e-9)
                       for c in roots):
                    raise ValueError("Raíz cilíndrica ambigua")
                bb = gmsh.model.getBoundingBox(3, tag)
                cutter = gmsh.model.occ.addCylinder(root["center"][0], root["center"][1],
                                                    bb[2]-.01, 0, 0, bb[5]-bb[2]+.02, root["radius"])
                parts, _ = gmsh.model.occ.cut([(3, plug)], [(3, cutter)])
            else:
                parts = [(3, plug)]
            result, _ = gmsh.model.occ.fuse([(3, tag)], parts)
            if len(result) != 1 or result[0][0] != 3:
                raise ValueError("El relleno no produjo un canard sólido único")
            gmsh.model.occ.synchronize()
            filled = result[0][1]
            sealed_canards.append(filled)
            physical.append({"canard": k+1, "pivot_m": pivot.tolist(), "axis": axis.tolist(),
                             "sealed_center_m": list(gmsh.model.occ.getCenterOfMass(3, filled)),
                             "source_bore_radius_m": bore["radius"]})
        # Extrude the exact inner wire of each straight longitudinal cavity.
        # In particular the aft cavity has two different cylindrical patches:
        # replacing it with a guessed circle would change the outer envelope.
        fills = []
        for tag in fixed:
            cylinders = [c for c in _cylinders(tag) if abs(c["axis"][2]) > .999]
            if not cylinders:
                continue
            zmax = max(max(_axial_limits(c["face"])[0][2], _axial_limits(c["face"])[1][2]) for c in cylinders)
            candidates = []
            for _, face in gmsh.model.getBoundary([(3, tag)], oriented=False):
                if gmsh.model.getType(2, face) != "Plane":
                    continue
                lo, hi = gmsh.model.getParametrizationBounds(2, face)
                normal = np.asarray(gmsh.model.getNormal(face, ((lo+hi)/2).tolist()))
                wires, curves = gmsh.model.occ.getCurveLoops(face)
                if abs(normal[2]) > .999 and len(wires) > 1:
                    candidates.append((gmsh.model.occ.getCenterOfMass(2, face)[2], wires, curves))
            if not candidates:
                continue
            zmin, wires, curves = min(candidates, key=lambda item: item[0])
            # OCCT lists the outer wire first, then the actual internal wires.
            for wire in wires[1:]:
                cap = gmsh.model.occ.addPlaneSurface([int(wire)])
                extrusion = gmsh.model.occ.extrude([(2, cap)], 0, 0, zmax-zmin)
                fills.extend((d, t) for d, t in extrusion if d == 3)
            closures.append({"source_solid": tag, "base_z_m": zmin, "end_z_m": zmax,
                             "method": "exact inner-wire extrusion"})
        parts = [(3, t) for t in fixed] + fills
        result, _ = gmsh.model.occ.fuse(parts[:1], parts[1:]) if len(parts) > 1 else (parts, [])
        gmsh.model.occ.synchronize()
        if len(result) != 1 or result[0][0] != 3:
            raise ValueError("Las piezas fijas no forman un único sólido cerrado")
        if len(gmsh.model.getEntities(3)) != 5:
            raise ValueError("Se requieren exactamente cinco sólidos finales")
        final_boxes = np.asarray([gmsh.model.getBoundingBox(d, t) for d, t in gmsh.model.getEntities(3)])
        final_bounds = np.concatenate((final_boxes[:, :3].min(axis=0), final_boxes[:, 3:].max(axis=0)))
        if not np.allclose(original_bounds, final_bounds, rtol=0, atol=2e-7):
            raise ValueError(f"El cierre cambió los límites exteriores del cohete: delta_m={(final_bounds-original_bounds).tolist()}")
        if sha256(source.read_bytes()).hexdigest() != original_hash:
            raise ValueError("El CAD fuente cambió durante la preparación")
        target.parent.mkdir(parents=True, exist_ok=True)
        gmsh.write(str(target))
        report = {"schema": "sultana.sealed-step-hinges.v1", "source": str(source),
                  "source_sha256": original_hash, "step_sha256": sha256(target.read_bytes()).hexdigest(),
                  "apertures_sealed": True, "components_closed": 5, "canards_independent": True,
                  "cfd_validated": False, "motion_validated": False,
                  "modeling_assumption": "closed external envelope; motor off; no exhaust plume; servo bores occupied",
                  "hinges_native_m": physical, "fixed_cavity_closures": closures,
                  "bounds_method": "OCCBoundsUseStl=1; unchanged 2e-7 m comparison threshold",
                  "source_bounds_native_m": original_bounds.tolist(), "bounds_native_m": final_bounds.tolist()}
        sidecar.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print("CFD_SEALED_STEP "+json.dumps(report), flush=True)
        return report
    finally:
        gmsh.finalize()
