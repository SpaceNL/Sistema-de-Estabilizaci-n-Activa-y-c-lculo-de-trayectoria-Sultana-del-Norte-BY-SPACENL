"""Supervised, mesh-only canard-root normal-layer pilot; no solver export."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import threading
import time

import numpy as np
from app.services import su2_runtime

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = ROOT/'out/cfd/precision-cad_local_v1-0-8-20261016'
SOURCE = ROOT/'data/models/cohete_cfd_cerrado.step'
SOURCE_HASH = '47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'


def child(output):
    import pyvista as pv
    from app.services.su2_wall_pilot import layered_patch, estimate_first_spacing
    with np.load(ORIGIN/'surface_frontier.npz', allow_pickle=False) as data:
        points, triangles = data['points_m'], data['triangles']
        markers, names = data['marker_ids'], data['marker_names'].tolist()
    resolution = json.loads((ORIGIN/'surface_resolution.json').read_text())
    diameter = resolution['diameter_m']
    centers = points[triangles].mean(axis=1)
    root = (markers == names.index('canard_1')) & (np.linalg.norm(centers[:, :2], axis=1) < diameter/2+.003)
    selection = np.flatnonzero(root)[:512]
    if not len(selection):
        raise ValueError('No se identifica parche de raíz de C1')
    wall = triangles[markers != names.index('farfield')]
    surface = pv.PolyData(points, np.column_stack((np.full(len(wall), 3), wall)).ravel())
    normal_surface = surface.compute_normals(point_normals=True, cell_normals=False,
        split_vertices=False, consistent_normals=True, auto_orient_normals=True)
    ids, local = np.unique(triangles[selection], return_inverse=True)
    patch, local = points[ids], local.reshape(-1, 3)
    normals = np.asarray(normal_surface.point_data['Normals'])[ids].astype(float)
    audit = json.loads((ORIGIN/'laboratory.json').read_text(encoding='utf-8'))
    viscosity = 1.716e-5*(audit['temperature_k']/273.15)**1.5*(273.15+110.4)/(audit['temperature_k']+110.4)
    spacing = estimate_first_spacing(speed_mps=20., length_m=audit['geometry']['body_length_m'],
        density=audit['air_density_kg_m3'], viscosity=viscosity)
    h = spacing['first_height_m']
    probe = pv.PolyData(patch+normals*h).select_enclosed_points(surface, tolerance=1e-8)
    flipped = np.asarray(probe.point_data['SelectedPoints']).astype(bool)
    normals[flipped] *= -1
    grid, report = layered_patch(patch, local, normals, first_height_m=h)
    # This is a real geometric collision check against all five closed walls,
    # not an assertion that positive cell volumes imply a collision-free layer.
    layer_points = pv.PolyData(grid.points[len(patch):]).select_enclosed_points(surface, tolerance=1e-8)
    cell_centers = grid.cell_centers().select_enclosed_points(surface, tolerance=1e-8)
    collisions = int(np.asarray(layer_points['SelectedPoints']).sum())+int(np.asarray(cell_centers['SelectedPoints']).sum())
    report.update(valid=bool(report['valid'] and collisions == 0), solid_collision_samples=collisions,
        first_spacing_estimate=spacing, source_sha256=sha256(SOURCE.read_bytes()).hexdigest(),
        source_unchanged=sha256(SOURCE.read_bytes()).hexdigest() == SOURCE_HASH,
        source_case=str(ORIGIN), patch_triangles=len(selection), flipped_outward_normals=int(flipped.sum()),
        full_volume_ready=False, solver_started=False,
        limitation='Collision checks sample nodes and centers, not a complete CAD intersection proof. Passing this pilot alone never authorizes a full solver mesh.')
    grid.save(output/'wall_layer_candidate.vtu')
    (output/'wall_layer_audit.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(report), flush=True)


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', type=Path)
    args = parser.parse_args()
    if args.child:
        child(args.child); return
    if sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError('Approved STEP changed')
    output = ROOT/'out/cfd/precision-wall-pilot-20261016'
    if output.exists():
        raise ValueError('Preserve existing pilot evidence')
    output.mkdir()
    started = time.monotonic()
    report = dict(diagnostic_only=True, solver_started=False)
    try:
        with (output/'run.log').open('w', encoding='utf-8') as log:
            su2_runtime.supervise([sys.executable, '-u', str(Path(__file__).resolve()), '--child', str(output)],
                output, 'wall-layer pilot', log, lambda _: None, threading.Event(), started+1800, 6)
        report['status'] = 'completed'
    except BaseException as exc:
        report.update(status=getattr(exc, 'status', 'failed'), error=str(exc))
    report['wall_time_s'] = time.monotonic()-started
    (output/'execution.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
