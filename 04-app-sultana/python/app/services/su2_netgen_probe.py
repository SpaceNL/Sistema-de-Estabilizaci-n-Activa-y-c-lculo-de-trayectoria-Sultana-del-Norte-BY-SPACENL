"""Isolated Netgen feasibility helpers; NOT yet connected to the CFD backend.

Keep the original B-rep frame/units. Gmsh metadata enters as JSON, not an import:
the two OCCT versions must never be loaded into the same worker process.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import math
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time

import numpy as np


WALLS = ("rocket", "canard_1", "canard_2", "canard_3", "canard_4")


def prepare_domain(source: Path, metadata: dict, wall_size_m: float, farfield_size_m: float):
    if "gmsh" in sys.modules:
        raise RuntimeError("Netgen y Gmsh deben ejecutarse en procesos distintos")
    import netgen  # Loads its own OCCT DLLs before pyngcore.
    import pyngcore
    from netgen.occ import Axis, Box, Compound, OCCGeometry, Pnt, Vec

    pyngcore.SetNumThreads(1)
    source_shape = OCCGeometry(str(source)).shape
    solids = list(source_shape.solids)
    if len(solids) != int(metadata["components_closed"]) or len(solids) < 5:
        raise ValueError("Netgen: el STEP perdió sólidos o no contiene cuatro canards")
    native_bounds = np.asarray([tuple(p) for p in source_shape.bounding_box])
    native_length = float(native_bounds[1, 2]-native_bounds[0, 2])
    unit = min((.001, 1.), key=lambda s: abs(native_length*s-metadata["body_length_m"]))
    if not math.isclose(native_length*unit, metadata["body_length_m"], rel_tol=1e-4):
        raise ValueError("Netgen: no se pudieron comprobar las unidades STEP")
    centers = np.asarray([tuple(s.center) for s in solids])
    radial = np.argsort(np.linalg.norm(centers[:, :2], axis=1))[-4:]
    canards = [int(radial[np.argmin(centers[radial, 0])]),
               int(radial[np.argmax(centers[radial, 1])]),
               int(radial[np.argmax(centers[radial, 0])]),
               int(radial[np.argmin(centers[radial, 1])])]
    if len(set(canards)) != 4 or len(metadata["hinges"]) != 4:
        raise ValueError("Netgen: canards o bisagras ambiguos")
    before = [float(s.mass) for s in solids]
    for solid in solids:
        solid.faces.name = "rocket"
        solid.faces.maxh = wall_size_m/unit
    for k, index in enumerate(canards):
        solids[index].faces.name = f"canard_{k+1}"
        hinge = metadata["hinges"][k]
        angle = float(hinge["angle_deg"])
        if not math.isfinite(angle) or abs(angle) > 15:
            raise ValueError("Netgen: deflexión fuera de ±15°")
        # Invert ONLY the numerical hinge coordinates supplied by the analyzer.
        # The source B-rep is not globally scaled, moved or rotated.
        pivot = np.asarray(hinge["pivot_m"])
        axis = np.asarray(hinge["axis"])
        pivot_cad = np.array((-pivot[2], pivot[1], pivot[0]+metadata["longitudinal_origin_step_m"]))/unit
        axis_cad = np.array((-axis[2], axis[1], axis[0]))
        if angle:
            solids[index] = solids[index].Rotate(Axis(Pnt(*pivot_cad), Vec(*axis_cad)), angle)
    after = [float(s.mass) for s in solids]
    if not np.allclose(before, after, rtol=1e-7, atol=1e-5):
        raise ValueError("Netgen: una rotación alteró el volumen CAD original")
    source_bounds = np.asarray(metadata["source_bounds_m"])
    low_m = source_bounds[[0, 2, 4]]
    high_m = source_bounds[[1, 3, 5]]
    padding = max(3*metadata["body_length_m"], .5)
    box = Box(Pnt(*((low_m-padding)/unit)), Pnt(*((high_m+padding)/unit)))
    box.faces.name = "farfield"
    box.faces.maxh = farfield_size_m/unit
    print("CFD_NETGEN cutting exact external air, original units/frame", flush=True)
    air = box-Compound(solids)
    candidates = list(air.solids)
    external = [s for s in candidates if sum(f.name == "farfield" for f in s.faces) == 6]
    if len(external) != 1:
        raise ValueError("Netgen: no existe un único volumen conectado con las seis caras exteriores")
    fluid = external[0]
    counts = Counter(face.name for face in fluid.faces)
    unknown = sum(n for name, n in counts.items() if name not in (*WALLS, "farfield"))
    if unknown or any(counts[name] == 0 for name in (*WALLS, "farfield")):
        raise ValueError(f"Netgen: fronteras perdidas o ambiguas tras la sustracción CAD: {dict(counts)}")
    component_masses = [float(s.mass) for s in candidates]
    # OCCT can return reversed components: preserve the signed evidence instead
    # of silently clamping a negative subtraction to zero. This feasibility
    # audit does not certify the boolean result as a physically valid domain.
    isolated_mass = sum(abs(float(s.mass)) for s in candidates if s != fluid)
    audit = {
        "source_sha256": sha256(source.read_bytes()).hexdigest(),
        "source_solids": len(solids), "source_faces": len(source_shape.faces),
        "cad_unit_to_m": unit, "source_bounds_m": source_bounds.tolist(),
        "netgen_native_bounds": native_bounds.tolist(),
        "source_masses_before_mm3": (np.asarray(before)*(unit/.001)**3).tolist(),
        "source_masses_after_mm3": (np.asarray(after)*(unit/.001)**3).tolist(),
        "canard_centers_mm": (centers[canards]*unit/.001).tolist(),
        "boundary_face_counts": dict(counts), "unknown_boundary_faces": unknown,
        "isolated_air_cavities_excluded": len(candidates)-1,
        "isolated_air_volume_m3": isolated_mass*unit**3,
        "air_component_signed_volumes_m3": [v*unit**3 for v in component_masses],
        "negative_air_components": sum(v <= 0 for v in component_masses),
        "fluid_volume_m3": float(fluid.mass)*unit**3,
        "apertures_sealed": False, "geometry_simplified": False,
        "threads": pyngcore.GetNumThreads(),
        "wall_size_m": wall_size_m, "farfield_size_m": farfield_size_m,
        "longitudinal_origin_step_m": metadata["longitudinal_origin_step_m"],
        "hinges": metadata["hinges"],
        "marker_identity_method": "source names propagated by exact OCCT boolean history",
    }
    return fluid, audit


def _numeric_mesh(mesh):
    """Detach kernel-free arrays, using Netgen's explicitly 1-based point IDs."""
    points = np.asarray([tuple(p.p) for p in mesh.Points()], dtype=float)
    triangles, face_ids, marker_ids = [], [], []
    names = (*WALLS, "farfield")
    for element in mesh.Elements2D():
        if len(element.vertices) != 3:
            raise ValueError("Netgen: frontera con elementos no triangulares")
        descriptor = mesh.FaceDescriptor(element.index)
        name = descriptor.bcname
        if name not in names:
            raise ValueError(f"Netgen: elemento de frontera sin identidad comprobada: {name}")
        triangles.append([p.nr-1 for p in element.vertices])
        face_ids.append(descriptor.surfnr)
        marker_ids.append(names.index(name))
    tetrahedra = []
    for element in mesh.Elements3D():
        if len(element.vertices) != 4:
            raise ValueError("Netgen: se requieren tetraedros lineales")
        tetrahedra.append([p.nr-1 for p in element.vertices])
    return {"points_native": points,
            "triangles": np.asarray(triangles, dtype=np.int64).reshape(-1, 3),
            "tetrahedra": np.asarray(tetrahedra, dtype=np.int64).reshape(-1, 4),
            "face_ids": np.asarray(face_ids, dtype=np.int64),
            "marker_ids": np.asarray(marker_ids, dtype=np.int64),
            "marker_names": np.asarray(names)}


def generate_probe(source: Path, metadata: dict, output: Path, wall_size_m: float, farfield_size_m: float):
    """Stage and retain a real mesh; success here is NOT a CFD acceptance claim."""
    started = time.monotonic()
    report = {"valid": False, "stage": "domain", "integration_enabled": False}
    path = output / "netgen_probe_audit.json"
    try:
        fluid, domain_audit = prepare_domain(source, metadata, wall_size_m, farfield_size_m)
        from netgen.occ import OCCGeometry
        from netgen.meshing import MeshingStep
        report.update(domain_audit)
        report.update(netgen_version=importlib.metadata.version("netgen-mesher"),
                      occt_version=importlib.metadata.version("netgen-occt"), stage="surface")
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        geometry = OCCGeometry(fluid)
        print("CFD_NETGEN generating tagged original CAD surface", flush=True)
        mesh = geometry.GenerateMesh(maxh=farfield_size_m/report["cad_unit_to_m"],
                                     perfstepsend=MeshingStep.MESHSURFACE)
        surface = _numeric_mesh(mesh)
        np.savez_compressed(output / "netgen_frontier.npz", **surface)
        mesh.Save(str(output / "netgen_frontier.vol"))
        report.update(stage="volume", surface_nodes=len(surface["points_native"]),
                      surface_triangles=len(surface["triangles"]))
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("CFD_NETGEN frontier retained; generating volume", flush=True)
        # In 6.2.2608 MeshingStep.MESHVOLUME names the *optimization* endpoint,
        # not the volume-generation start. This API explicitly calls MeshVolume
        # then OptimizeVolume on the retained frontier (official python_mesh.cpp).
        mesh.GenerateVolumeMesh(maxh=farfield_size_m/report["cad_unit_to_m"])
        volume = _numeric_mesh(mesh)
        if not 0 < len(volume["tetrahedra"]) <= 1_000_000:
            raise ValueError("Netgen: volumen vacío o supera un millón de tetraedros")
        np.savez_compressed(output / "netgen_volume.npz", **volume)
        mesh.Save(str(output / "netgen_volume.vol"))
        report.update(stage="mesh_generated_unvalidated", volume_nodes=len(volume["points_native"]),
                      tetrahedra=len(volume["tetrahedra"]))
        return report
    except Exception as error:
        report.update(stage="failed", error=f"{type(error).__name__}: {error}")
        raise
    finally:
        import psutil
        memory = psutil.Process(os.getpid()).memory_info()
        report.update(elapsed_s=time.monotonic()-started, worker_rss_bytes=memory.rss,
                      worker_peak_rss_bytes=getattr(memory, "peak_wset", memory.rss))
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
