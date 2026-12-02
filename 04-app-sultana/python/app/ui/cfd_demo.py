"""Open an archived SU2 field in the normal CFD tab."""
from hashlib import sha256
import json
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.services.su2_live import snapshot_from_dict


def show_cfd_demo(window, root: Path) -> None:
    case = root / 'cfd-demo'
    manifest = json.loads((root / 'bundle-manifest.json').read_text(encoding='utf-8'))
    for name in ('execution.json', 'snapshot.json', 'volume.vtu', 'surface.vtu', 'geometry/rocket.stl'):
        if sha256((case / name).read_bytes()).hexdigest() != manifest['cfd_demo'][name]:
            raise ValueError('Los archivos CFD guardados no coinciden con el manifiesto.')
    execution = json.loads((case / 'execution.json').read_text(encoding='utf-8'))
    if execution['status'] != 'completed' or execution['solver_returncode'] != 0:
        raise ValueError('El registro del ejemplo no acredita que SU2 haya terminado.')
    data = json.loads((case / 'snapshot.json').read_text(encoding='utf-8'))
    data.update(case_dir=case, vtk_path=case / 'volume.vtu', surface_vtk_path=case / 'surface.vtu')
    snapshot = snapshot_from_dict(data)

    tab = window.cfd
    window.tabs.setCurrentWidget(tab)
    QApplication.processEvents()
    tab.begin_live_case(case)
    tab.show_live_snapshot(snapshot)
    tab.set_run_finished(None, 'Fase convergencia: campo histórico disponible para diagnóstico.')
    tab.cfd_layer.setCurrentIndex(tab.cfd_layer.findData('pressure_streamlines'))
    tab.viewport.set_camera_preset('side')
    tab.run_announcement.setText('Corrida SU2 terminada · campo de diagnóstico guardado')
    tab.status.setText(f'Campo guardado de SU2 · iteración {snapshot.iteration}')
    tab.readout.setText('Usa «Magnitud CFD destacada» para cambiar la visualización.')
    for widget in (tab.live_status, tab.live_follow, tab.live_iteration, tab.live_play):
        widget.hide()
