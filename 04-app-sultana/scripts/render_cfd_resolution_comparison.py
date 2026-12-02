"""Render actual retained numerical triangles; never smooth the CAD or mesh."""
from pathlib import Path
import json
import numpy as np
import pyvista as pv

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'out/cfd/precision-live-20261016'
CASES = ('precision-legacy-1-20261016', 'precision-cad_local_v1-0-8-20261016')


def main():
    target = OUTPUT/'mesh-ogive-before-after.png'
    if target.exists():
        raise ValueError('Keep existing rendering evidence')
    plotter = pv.Plotter(off_screen=True, shape=(2, 2), window_size=(1600, 1050))
    for column, name in enumerate(CASES):
        case = ROOT/'out/cfd'/name
        audit = json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
        report = json.loads((case/'surface_resolution.json').read_text())
        with np.load(case/'surface_frontier.npz', allow_pickle=False) as data:
            points = data['points_m'].copy(); triangles = data['triangles']; face_ids = data['face_ids']
            markers, names = data['marker_ids'], data['marker_names'].tolist()
        native = points.copy()
        points[:, 0] = native[:, 2]-audit['geometry']['longitudinal_origin_step_m']
        points[:, 1] = native[:, 1]; points[:, 2] = -native[:, 0]
        for row in range(2):
            plotter.subplot(row, column); plotter.set_background('white')
            selected = markers != names.index('farfield') if row == 0 else np.isin(face_ids, report['region_face_ids']['ogive'])
            cells = triangles[selected]
            mesh = pv.PolyData(points, np.column_stack((np.full(len(cells), 3), cells)).ravel())
            plotter.add_mesh(mesh, color='#cad7df', show_edges=True, edge_color='#25313c',
                             line_width=.5, lighting=False, smooth_shading=False)
            label = 'ANTES: política histórica' if column == 0 else 'DESPUÉS: perfil CAD local, factor 0.8'
            if row:
                metrics = report['regions']['ogive']
                label += f"\nOgiva: {metrics['triangles']} triángulos\nDesviación máxima muestreada: {metrics['cad_distance_max_m']*1000:.3f} mm"
            else:
                label += f'\n{len(cells)} triángulos de pared · mismo STEP'
            plotter.add_text(label, position='upper_left', font_size=10, color='#17212b')
            plotter.view_xz(); plotter.enable_parallel_projection(); plotter.reset_camera()
            plotter.add_text('Precisión geométrica ≠ validación aerodinámica', position='lower_left', font_size=9, color='#8a4a00')
    plotter.screenshot(str(target)); plotter.close()
    print(target)


if __name__ == '__main__':
    main()
