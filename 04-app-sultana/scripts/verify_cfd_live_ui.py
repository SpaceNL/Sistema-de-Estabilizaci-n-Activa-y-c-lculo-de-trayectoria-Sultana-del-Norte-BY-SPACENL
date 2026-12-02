"""Native Qt/VTK live-preview verification using copied real SU2 checkpoints."""
import os
os.environ.pop('QT_QPA_PLATFORM', None)
from dataclasses import replace
from pathlib import Path
import json
import shutil
import sys
import time

from PySide6.QtWidgets import QApplication
from app.services.su2_live import LiveSnapshotMonitor
from app.ui.cfd_tab import CfdTab

ROOT = Path(__file__).resolve().parents[1]
label = sys.argv[1] if len(sys.argv) > 1 else 'final'
if not label.replace('-', '').isalnum():
    raise ValueError('Verification label must be alphanumeric with hyphens')
OUT = ROOT/'out/cfd/precision-live-20261016'/f'native-{label}'
ORIGIN = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT/'out/cfd/sufficiency-cold-1-20261012'
EARLIER = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
LATEST = int(sys.argv[4]) if len(sys.argv) > 4 else 5999
if not 0 <= EARLIER < LATEST:
    raise ValueError('Native verification requires two distinct ordered field iterations')


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    case = OUT/'ui-case'
    if case.exists():
        raise ValueError('Native UI evidence already exists; retain it and choose another directory')
    case.mkdir()
    for name in ('laboratory.json', 'history.csv', 'mesh_audit.json', 'surface_frontier_audit.json'):
        shutil.copy2(ORIGIN/name, case/name)
    (case/'geometry').mkdir()
    shutil.copy2(ORIGIN/'geometry/rocket.stl', case/'geometry/rocket.stl')
    for index in (EARLIER,):
        for prefix in ('flow', 'surface'):
            shutil.copy2(ORIGIN/f'{prefix}_{index:06d}.vtu', case/f'{prefix}_{index:06d}.vtu')
    monitor = LiveSnapshotMonitor(case, stage='main', started=time.monotonic())
    earlier = monitor.poll(final=True)
    assert earlier is not None, monitor.last_error
    for prefix in ('flow', 'surface'):
        shutil.copy2(ORIGIN/f'{prefix}_{LATEST:06d}.vtu', case/f'{prefix}_{LATEST:06d}.vtu')
    latest = monitor.poll(final=True)
    assert latest is not None, monitor.last_error
    app = QApplication([])
    tab = CfdTab()
    tab.resize(1750, 1000); tab.show(); app.processEvents()
    tab.set_active(True)
    tab.begin_live_case(case)
    tab.show_live_snapshot(earlier)
    assert tab.cfd_layer.currentData() == tab.viewport._cfd_layer
    tab.show_live_snapshot(latest)
    tab.viewport.set_camera_preset('side')
    app.processEvents()
    assert tab.viewport._plotter is not None
    assert 'cfd-live-field' in tab.viewport._plotter.renderer.actors
    assert tab._last_cfd_result is None and not tab.download_button.isEnabled()
    pictures = []
    for mode in ('pressure', 'pressure_streamlines', 'tke', 'omega', 'q_criterion', 'vorticity', 'friction', 'drag', 'moment'):
        tab.viewport.set_cfd_layer(mode); app.processEvents()
        titles = set(tab.viewport._plotter.scalar_bars.keys())
        if mode == 'pressure_streamlines':
            assert titles == {'Presión manométrica (Pa)', 'Velocidad (m/s)'}, titles
        else:
            assert len(titles) <= 1, titles
        if mode == 'friction':
            assert titles == {'Esfuerzo cortante (Pa)'}, titles
        if mode == 'drag':
            assert latest.force_n is not None
            assert 'su2-selected-drag' in tab.viewport._plotter.renderer.actors
        if mode == 'moment':
            assert latest.moment_nm is not None
            assert 'cfd-moment' in tab.viewport._plotter.renderer.actors
        name = OUT/f'live-native-{mode}.png'
        pixels = tab.viewport._plotter.screenshot(str(name), return_img=True)
        assert pixels.std() > 5
        pictures.append(str(name))
        assert 'cfd-live-notice' in tab.viewport._plotter.renderer.actors
        if mode == 'pressure_streamlines':
            assert tab.viewport._live_particles is not None, 'No exported-velocity tracers'
            initial = tab.viewport._live_particles.points.copy()
            for _ in range(5):
                tab.viewport._animate_flow()
            assert (initial != tab.viewport._live_particles.points).any()
            from PIL import Image
            frames = []
            for _ in range(24):
                tab.viewport._animate_flow()
                frames.append(Image.fromarray(tab.viewport._plotter.screenshot(return_img=True)))
            frames[0].save(OUT/'live-steady-tracers.gif', save_all=True, append_images=frames[1:], duration=67, loop=0)
    assert len(tab.viewport._live_cache) <= 2
    tab.live_follow.setChecked(False); tab.live_iteration.setValue(0)
    assert tab.viewport._live_snapshot.iteration == EARLIER
    tab.live_follow.setChecked(True)
    assert tab.viewport._live_snapshot.iteration == LATEST
    report = dict(native_qt_vtk=True, provisional=True, legacy_acceptance_changed=False,
        real_su2_fields=True, physical_time_animation=False, exported_velocity_tracers=True,
        source_case=str(ORIGIN), screenshots=pictures, cache_limit=2,
        actual_field_iterations=[EARLIER, LATEST], native_loads_present=latest.force_n is not None,
        native_residuals_present=bool(latest.residuals), scalar_bar_lifecycle_verified=True)
    (OUT/'native-ui.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    assert tab.grab().save(str(OUT/'live-native-tab.png'))
    print(json.dumps(report), flush=True)
    tab.viewport.shutdown(); tab.close(); app.processEvents()


if __name__ == '__main__':
    main()
