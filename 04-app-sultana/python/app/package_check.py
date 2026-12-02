"""Explicit, offline support diagnostic for the distributed executable.

    SultanaSimulator.exe --package-check OUTPUT [--request REQUEST.json] [--ui-case CASE]

No arbitrary Python execution; all outputs stay in the named fresh directory.
Numerical rejection is reported separately from software execution.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict, fields
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import threading
import time


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--ui-case', type=Path)
    parser.add_argument('--reload-cases', type=Path)
    args = parser.parse_args(argv)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    from app.worker_dispatch import restore_worker_streams
    restore_worker_streams(out/'worker.log')
    from app.runtime import application_root
    from app.services.su2_runtime import find_runtime, solver_command, child_environment
    runtime = find_runtime()
    if runtime is None:
        raise RuntimeError('No se encontró el solver integrado')
    command = [runtime.executable, '--help']
    probe = subprocess.run(command, capture_output=True, timeout=30,
                           env=child_environment(runtime, command))
    if probe.returncode != 0:
        raise RuntimeError('El solver no pudo arrancar')
    report = dict(runtime=asdict(runtime), help_returncode=probe.returncode,
                  physical_validation=False, clean_windows_verified=False,
                  geometry_sha256=sha256((application_root()/'data/models/cohete_cfd_cerrado.step').read_bytes()).hexdigest())
    from app.services.cfd_contract import CfdCaseRequest
    from app.services.cfd_experiments import save_cases, load_cases
    resource_request = CfdCaseRequest('package-resource-check','steady',20,0,0,0,(0,0,0,0),False,
        cores=2, rocket_stl_path=str(application_root()/'data/models/cohete_cfd_cerrado.step'))
    save_cases(out/'persistent-cases.json', [resource_request])
    if args.reload_cases:
        loaded, selected = load_cases(args.reload_cases)
        if not all(Path(case.rocket_stl_path).is_file() for case in loaded):
            raise RuntimeError('Geometría guardada no disponible tras reiniciar')
        report['reloaded_cases'] = len(loaded)
        report['reloaded_geometry'] = [case.rocket_stl_path for case in loaded]
    snapshots = []
    if args.request:
        from app.services.cfd_contract import CfdCaseRequest
        from app.services.su2_case import prepare_case, run_case
        values = json.loads(args.request.read_text(encoding='utf-8'))
        unknown = set(values)-{f.name for f in fields(CfdCaseRequest)}
        if unknown:
            raise ValueError(f'Campos de solicitud desconocidos: {sorted(unknown)}')
        if not values.get('rocket_stl_path'):
            values['rocket_stl_path'] = str(application_root()/'data/models/cohete_cfd_cerrado.step')
        request = CfdCaseRequest(**values)
        started = time.monotonic()
        case = prepare_case(out, request)
        report['case_dir'] = str(case)
        report['request'] = asdict(request)
        try:
            result = run_case(case, request, lambda line: print(line, flush=True),
                              threading.Event(), snapshot_ready=lambda value: snapshots.append(asdict(value)), started_at=started)
            report['accepted'] = result.converged
        except Exception as exc:
            report.update(accepted=False, detail=str(exc))
        report['execution'] = json.loads((case/'execution.json').read_text())
        report['snapshots'] = snapshots
        report['postprocess_completed'] = (case/'postprocessed_result.json').is_file()
        report['elapsed_s'] = time.monotonic()-started
    if args.ui_case:
        report['ui'] = inspect_ui(args.ui_case.resolve(), out)
    (out/'package-check.json').write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')
    print(json.dumps(report, default=str), flush=True)
    return 0


def inspect_ui(source: Path, out: Path) -> dict:
    """Support capture: actual bundled Qt/VTK and copied native CFD fields."""
    from PySide6.QtWidgets import QApplication
    from app.main import MainWindow
    from app.services.su2_live import LiveSnapshotMonitor, numbered_pairs
    from app.ui.cfd_viewport import CFD_VISUAL_MODES
    from app.services.cfd_visualization import display_quantity_audit
    pairs = numbered_pairs(source)
    if len(pairs) < 2:
        raise ValueError('Se necesitan dos campos SU2 distintos para comprobar reproducción')
    case = out/'ui-case'
    case.mkdir()
    for name in ('laboratory.json','mesh_audit.json','surface_frontier_audit.json','history.csv'):
        if (source/name).is_file():
            shutil.copy2(source/name, case/name)
    shutil.copytree(source/'geometry', case/'geometry')
    monitor = LiveSnapshotMonitor(case, stage='main', started=time.monotonic())
    ordered = sorted(pairs, key=lambda pair: pair[0])
    selected = [ordered[0], ordered[-1]]
    preview = []
    for iteration, volume, surface in selected:
        shutil.copy2(volume, case/volume.name); shutil.copy2(surface, case/surface.name)
        snapshot = monitor.poll(final=True)
        if snapshot is None:
            raise RuntimeError(monitor.last_error or 'No se pudo leer el campo nativo')
        preview.append(snapshot)
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.resize(1500, 950)
    window.show()
    tab = window.cfd
    window.tabs.setCurrentWidget(tab)
    app.processEvents()
    tab.set_active(True); tab.begin_live_case(case)
    try:
        for snapshot in preview:
            tab.show_live_snapshot(snapshot)
        tab.viewport.set_camera_preset('side')
        import pyvista as pv
        quantities = display_quantity_audit(pv.read(preview[-1].vtk_path), pv.read(preview[-1].surface_vtk_path), preview[-1])
        (out/'magnitudes.json').write_text(json.dumps(quantities, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        for layer in CFD_VISUAL_MODES:
            tab.viewport.set_cfd_layer(layer); app.processEvents()
            if tab.viewport._plotter is None:
                raise RuntimeError('Visor VTK nativo no disponible')
            if layer in ('velocity', 'pressure_streamlines'):
                actors = tab.viewport._plotter.actors
                if 'cfd-streamlines' not in actors or 'cfd-live-particles' not in actors:
                    raise RuntimeError('Faltan trayectorias o trazadores del campo U real')
            pixels = tab.viewport._plotter.screenshot(str(out/f'{layer}.png'), return_img=True)
            if pixels.std() <= 5:
                raise RuntimeError('Render vacío')
        tab.air_nodes.setChecked(True); app.processEvents()
        if 'cfd-air-nodes' not in tab.viewport._plotter.actors:
            raise RuntimeError('No se mostraron nodos volumétricos reales')
        tab.viewport._plotter.screenshot(str(out/'air-nodes.png'))
        tab.live_cut.setChecked(True); app.processEvents()
        tab.viewport._plotter.screenshot(str(out/'air-nodes-cut.png'))
        tab.live_cut.setChecked(False); tab.air_nodes.setChecked(False)
        tab.live_follow.setChecked(False); tab.live_iteration.setValue(0)
        if tab.viewport._live_snapshot.iteration != preview[0].iteration:
            raise RuntimeError('Reproducción no selecciona el primer campo')
        tab.live_follow.setChecked(True)
        if tab.viewport._live_snapshot.iteration != preview[-1].iteration or tab.download_button.isEnabled():
            raise RuntimeError('Vista provisional inconsistente o exportación habilitada')
        window.grab().save(str(out/'application.png'))
        return dict(native_qt_vtk=True, tabs=window.tabs.count(),
                    iterations=[s.iteration for s in preview], provisional_export_disabled=True,
                    magnitudes=quantities, air_nodes_verified=True)
    finally:
        monitor.stop()
        for item in (window.simulator, window.telemetry, window.cfd):
            viewport = getattr(item, 'viewport', None)
            if viewport is not None and hasattr(viewport, 'shutdown'):
                viewport.shutdown()
        window.close(); app.processEvents()
