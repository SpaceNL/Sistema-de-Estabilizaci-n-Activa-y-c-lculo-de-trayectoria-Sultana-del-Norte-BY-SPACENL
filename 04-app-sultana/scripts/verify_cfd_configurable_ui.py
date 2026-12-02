"""Native Qt/VTK verification in a clean process, independent of offscreen tests."""
import os
os.environ.pop('QT_QPA_PLATFORM', None)
from pathlib import Path
import json
import sys
from dataclasses import replace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QScrollArea
from app.services.su2_case import parse_result
from app.services.config_loader import load_scenario
from app.ui.cfd_tab import CfdTab

root = Path(__file__).resolve().parents[1]
case = root / 'out/cfd' / sys.argv[1]
result = parse_result(case)
assert result.converged
app = QApplication([]); tab = CfdTab()
tab.set_scenario(load_scenario(root / 'configs/vehicle/sultana_4canard.yaml', root / 'configs/environments/guadalupe_example.yaml'))
tab.speed.setValue(20)
tab.viewport.set_step_preview(root / 'data/models/cohete_cfd_cerrado_preview.vtp', root / 'data/models/cohete_cfd_cerrado.step')
tab.experiments.add_cases([tab.experiments.manual_request(), replace(tab.experiments.manual_request(), case_name='ensayo-C1')])
tab.experiments.table.item(1, 0).setCheckState(Qt.Unchecked)
assert len(tab._requests()) == 1
configuration = root / 'out/cfd/configurable-ui-cases-20261011.json'
tab.experiments.save_to(configuration); tab.experiments.load_from(configuration)
assert tab.experiments.table.rowCount() == 2
tab.resize(1800, 1050); tab.show(); app.processEvents()
tab.set_active(True); app.processEvents()
tab.set_completed_snapshot_results((result,)); tab.set_run_finished(result, 'Caso real SU2 · geometría aprobada · cuatro canards a 0°')
index = tab.cfd_layer.findData('pressure_streamlines')
assert tab.cfd_layer.model().item(index).isEnabled()
tab.cfd_layer.setCurrentIndex(index); app.processEvents()
actors = tab.viewport._plotter.renderer.actors
assert 'cfd-pressure-surface' in actors and 'cfd-streamlines' in actors
render_image = root / 'out/cfd/configurable-pressure-streamlines-20261011.png'
pixels = tab.viewport._plotter.screenshot(str(render_image), return_img=True)
assert pixels.std() > 5, 'VTK produced an empty image'
assert all(tab.cfd_layer.model().item(tab.cfd_layer.findData(key)).isEnabled() for key in ('tke', 'omega', 'q_criterion'))
scroll = tab.findChildren(QScrollArea)[0]
scroll.verticalScrollBar().setValue(tab.experiments.y()); app.processEvents()
form_image = root / 'out/cfd/configurable-ui-form-20261011.png'
assert tab.grab().save(str(form_image))
scroll.verticalScrollBar().setValue(tab.experiments.y() + tab.experiments.table.y() - 50); app.processEvents()
table_image = root / 'out/cfd/configurable-ui-cases-20261011.png'
assert tab.grab().save(str(table_image))
for key in ('tke', 'omega', 'q_criterion', 'friction', 'pressure', 'velocity'):
    index = tab.cfd_layer.findData(key)
    if tab.cfd_layer.model().item(index).isEnabled():
        tab.cfd_layer.setCurrentIndex(index); app.processEvents()
        assert not any('No se pudo' in str(getattr(actor, 'input', '')) for actor in tab.viewport._plotter.renderer.actors.values())
report = dict(native_qt_vtk=True, manual_without_flight=True, free_case_selection=True,
              save_reload=True, pressure_and_real_streamlines=True, sst_k_omega_q=True,
              source_case=str(case), screenshots=[str(form_image), str(table_image), str(render_image)])
(root / 'out/cfd/configurable-ui-verification-20261011.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report), flush=True)
tab.viewport.shutdown(); tab.close()
