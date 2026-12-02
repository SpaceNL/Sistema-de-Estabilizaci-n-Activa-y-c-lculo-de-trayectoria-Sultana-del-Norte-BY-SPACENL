"""Configuration/selection UI separated from flight playback and solver workers."""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import sys
import time
import uuid
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget)
from app.services.cfd_contract import CfdCaseRequest
from app.runtime import application_root
from app.services.cfd_experiments import (SWEEP_FIELDS, comparison_rows, export_comparison,
    copy_to_manual, load_cases, manual_inlet, save_cases, sweep_cases, validate_case)


class CfdExperimentsPanel(QGroupBox):
    def __init__(self, owner):
        super().__init__('Experimentos CFD configurables', owner)
        self.owner = owner
        closed_step = application_root() / 'data/models/cohete_cfd_cerrado.step'
        if closed_step.is_file() and not owner.surface_stl_path.text():
            owner.surface_stl_path.setText(str(closed_step))
        if not owner._environment:
            for key, value in (('surface_temperature_k', 288.15), ('surface_pressure_pa', 101325.),
                               ('humidity_ratio', 0.), ('turbulence_intensity_mps', 0.)):
                owner._controls[f'weather.{key}'].setValue(value)
        self.cases: list[CfdCaseRequest] = []
        self._runtime_rows = {}
        self._started = {}
        self._case_results = {}
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        for label, key in (('Caso manual', 'manual'), ('Estados del vuelo', 'flight'), ('Barrido', 'sweep')):
            self.mode.addItem(label, key)
        layout.addWidget(self.mode)
        flight_row = QHBoxLayout()
        self.flight_time = owner._spin(0, 0, 100000, decimals=3, step=.1)
        flight_row.addWidget(QLabel('Instante del vuelo (s)')); flight_row.addWidget(self.flight_time)
        instant = QPushButton('Agregar muestra más cercana')
        instant.clicked.connect(lambda: self._guard(self.add_flight_instant)); flight_row.addWidget(instant)
        self.flight_widget = QWidget(); self.flight_widget.setLayout(flight_row); layout.addWidget(self.flight_widget)
        axes = QLabel('SST · SI · nariz +X · entrada −X a α=β=0. α>0: aire hacia +Z; β>0: hacia −Y.')
        axes.setWordWrap(True); layout.addWidget(axes)
        form = QFormLayout()
        self.air_fields = {}
        for key, label, default, low, high, decimals in (
            ('temperature_k', 'Temperatura (K)', 288.15, 150, 350, 2),
            ('pressure_pa', 'Presión (Pa)', 101325, 1000, 120000, 1),
            ('humidity_ratio', 'Humedad relativa (0–1)', 0, 0, 1, 3),
            ('turbulence_intensity_mps', 'Turbulencia entrada (m/s)', 0, 0, 100, 3),
        ):
            box = owner._spin(default, low, high, decimals=decimals)
            self.air_fields[key] = box; form.addRow(label, box)
        self.order = QComboBox(); self.order.addItem('Segundo orden (predeterminado)', 2)
        self.order.addItem('Primer orden (ensayo preliminar)', 1)
        form.addRow('Esquema de flujo', self.order)
        self.turbulence_order = QComboBox()
        self.turbulence_order.addItem('Primer orden (valor histórico efectivo)', 1)
        self.turbulence_order.addItem('Segundo orden (ensayo explícito)', 2)
        form.addRow('Reconstrucción de turbulencia SST', self.turbulence_order)
        self.resolution = QComboBox()
        self.resolution.addItem('Histórica (sin cambiar escenarios anteriores)', 'legacy')
        self.resolution.addItem('CAD local: ogiva y aletas', 'cad_local_v1')
        self.resolution.addItem('CAD v2: contornos de la punta (experimental)', 'cad_local_v2')
        self.resolution_scale = owner._spin(1., .1, 1., decimals=3, step=.1)
        form.addRow('Resolución superficial', self.resolution)
        form.addRow('Factor local de tamaño', self.resolution_scale)
        self.live_preview = QCheckBox('Seguimiento 3D provisional durante SU2')
        self.live_preview.setChecked(True)
        self.live_interval = owner._spin(250, 1, 100000, decimals=0, step=50)
        form.addRow(self.live_preview)
        form.addRow('Salida 3D cada N iteraciones', self.live_interval)
        if owner.filtered_display:
            self.live_preview.setChecked(False)
            form.setRowVisible(self.live_preview, False)
            form.setRowVisible(self.live_interval, False)
        self.stabilize = QCheckBox('Estabilización SST (opcional; primer orden)')
        self.stabilize.setToolTip('Tras estabilizar todos los residuos de flujo ≤1e-6, continúa con MAX_UPDATE_SST=1e10. Guarda evidencia de ambas etapas; no cambia de orden ni suaviza la aceptación.')
        self.warmup_iterations = owner._spin(750, 5, 99995, decimals=0, step=50)
        form.addRow(self.stabilize); form.addRow('Calentamiento (iter. dentro del total)', self.warmup_iterations)
        self.order.currentIndexChanged.connect(lambda: self.stabilize.setEnabled(self.order.currentData() == 1))
        self.stabilize.setEnabled(False)
        self.fields = {}
        specs = (
            ('cores', 'CPU: hilos OpenMP' if getattr(sys, 'frozen', False) else 'CPU (procesos)', 2, 1, 64, 0), ('memory_gb', 'Memoria máxima (GB)', 6, 1, 128, 0),
            ('solver_iterations', 'Iteraciones máximas', 1500, 5, 100000, 0),
            ('wall_time_limit_s', 'Tiempo máximo (s)', 1800, 1, 1800, 0),
            ('mesh_size_m', 'Malla cerca del cohete (m)', .02, .0001, 1, 4),
            ('farfield_size_m', 'Malla lejana (m)', .3, .001, 5, 4),
            ('ref_area_m2', 'Área de referencia (m²)', .00636172512352, .000001, 20, 10),
            ('ref_length_m', 'Longitud de referencia (m)', .902, .001, 20, 6),
        )
        for key, label, default, low, high, decimals in specs:
            box = owner._spin(default, low, high, decimals=decimals, step=1 if decimals == 0 else .001)
            self.fields[key] = box; form.addRow(label, box)
        self.cg = [owner._spin(0, -20, 20, decimals=6, step=.001) for _ in range(3)]
        for axis, box in zip('XYZ', self.cg):
            box.setToolTip('Punto de referencia para momentos en ejes corporales. Introduce el CG transformado si deseas momentos sobre el CG; cero no acredita un CG medido.')
            form.addRow(f'Origen de momentos {axis} (m)', box)
        layout.addLayout(form)
        note = QLabel('Hasta 30 minutos POR CASO: incluye mallado y solver. CPU en serie; no movimiento continuo.\n'
                      'Clima del caso editable aquí; en estados de vuelo, vector/clima/CG vienen del historial.\n'
                      'Cambiar un ángulo exige auditar y mallar su copia; el STEP original no se modifica.')
        note.setWordWrap(True); layout.addWidget(note)
        sweep_form = QFormLayout()
        self.sweep_variable = QComboBox()
        for key, label in SWEEP_FIELDS.items(): self.sweep_variable.addItem(label, key)
        self.sweep_values = QLineEdit('-5, 0, 5')
        self.sweep_values.setToolTip('Lista explícita separada por comas; decimal con punto. Máximo 100 casos.')
        self.sweep_count = QLabel()
        sweep_form.addRow('Variable del barrido', self.sweep_variable)
        sweep_form.addRow('Valores', self.sweep_values); sweep_form.addRow('Casos a generar', self.sweep_count)
        self.sweep_group = QGroupBox('Barrido de una variable'); self.sweep_group.setLayout(sweep_form)
        layout.addWidget(self.sweep_group)
        self.sweep_values.textChanged.connect(self._update_sweep_count)
        self._update_sweep_count()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['Elegir', 'Caso / condiciones', 'C1–C4 (°)', 'Estado', 'Tiempo (s)', 'Motivo / evidencia'])
        if owner.filtered_display:
            self.table.setColumnHidden(3, True)
            self.table.setColumnHidden(5, True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setMinimumHeight(180); layout.addWidget(self.table)
        self.buttons = []
        for entries in (
            (('Agregar desde formulario / vuelo', self.add_from_form), ('Generar barrido', self.generate_sweep)),
            (('Editar seleccionado', self.edit_selected), ('Aplicar edición', self.apply_selected), ('Duplicar', self.duplicate_selected)),
            (('Guardar casos…', self._save_dialog), ('Cargar casos…', self._load_dialog), ('Quitar seleccionado', self.remove_selected)),
        ):
            row = QHBoxLayout()
            for label, callback in entries:
                button = QPushButton(label); button.clicked.connect(lambda _checked=False, fn=callback: self._guard(fn))
                row.addWidget(button); self.buttons.append(button)
            layout.addLayout(row)
        self.mode.currentIndexChanged.connect(self._mode_changed); self._mode_changed()
        self.comparison = QTableWidget(0, 0); self.comparison.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.comparison.setMinimumHeight(140); layout.addWidget(QLabel('Comparación de resultados CFD' if owner.filtered_display else 'Comparación: sólo casos aceptados; campos ausentes = no disponible'))
        layout.addWidget(self.comparison)
        export = QPushButton('Exportar comparación CSV…'); export.clicked.connect(self._export_dialog); layout.addWidget(export)

    def _guard(self, callback):
        try: callback()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.owner.status.setText(f'Configuración CFD: {exc}')

    def _mode_changed(self):
        self.flight_widget.setVisible(self.mode.currentData() == 'flight')
        self.sweep_group.setVisible(self.mode.currentData() == 'sweep')
        self.owner.snapshot_list.setVisible(self.mode.currentData() == 'flight')

    def angle_limit(self):
        control = self.owner._controls.get('actuators.max_canard_deflection_deg')
        return min(15., max(.1, control.value())) if control and self.owner._vehicle else 15.

    def _options(self):
        values = {key: (int(box.value()) if box.decimals() == 0 else box.value()) for key, box in self.fields.items()}
        values.update(flow_order=int(self.order.currentData()), center_of_gravity_body_m=tuple(box.value() for box in self.cg))
        values.update(turbulence_order=int(self.turbulence_order.currentData()),
                      surface_resolution=str(self.resolution.currentData()),
                      surface_refinement_scale=self.resolution_scale.value(),
                      live_preview=self.live_preview.isChecked(), live_write_interval=int(self.live_interval.value()))
        values['sst_warmup_iterations'] = int(self.warmup_iterations.value()) if self.order.currentData() == 1 and self.stabilize.isChecked() else 0
        return values

    def manual_request(self):
        owner = self.owner
        request = CfdCaseRequest(
            case_name=owner.case_name.text().strip(), mode='steady', speed_mps=owner.speed.value(),
            alpha_deg=owner.alpha.value(), beta_deg=owner.beta.value(), rain_rate_mm_h=owner.rain.value(),
            canard_deg=tuple(box.value() for box in owner.canards), use_multiphase=False,
            inlet_velocity_schedule=((0., *manual_inlet(owner.speed.value(), owner.alpha.value(), owner.beta.value())),),
            rocket_stl_path=owner.surface_stl_path.text().strip(), execution_scope='steady',
            **{key: box.value() for key, box in self.air_fields.items()},
            weather_source='formulario CFD manual', **self._options())
        validate_case(request, self.angle_limit()); return request

    def add_cases(self, cases, selected=None):
        cases = tuple(cases)
        for case in cases: validate_case(case, self.angle_limit())
        for i, case in enumerate(cases):
            row = self.table.rowCount(); self.cases.append(case); self.table.insertRow(row)
            check = QTableWidgetItem(); check.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            check.setCheckState(Qt.Checked if selected is None or selected[i] else Qt.Unchecked)
            self.table.setItem(row, 0, check)
            for column in range(1, 6): self.table.setItem(row, column, QTableWidgetItem(''))
            self._refresh_row(row)
        self.table.resizeColumnsToContents()

    def _refresh_row(self, row):
        case = self.cases[row]
        source = f't={case.snapshot_source_time_s:g}s' if case.snapshot_source_time_s is not None else f'α={case.alpha_deg:g} β={case.beta_deg:g}'
        self.table.item(row, 1).setText(f'{case.case_name} · {case.speed_mps:g} m/s · {source} · orden {case.flow_order}')
        self.table.item(row, 1).setToolTip(str(case))
        self.table.item(row, 2).setText(', '.join(f'{angle:g}' for angle in case.canard_deg))
        self.table.item(row, 3).setText('pendiente'); self.table.item(row, 4).setText('0'); self.table.item(row, 5).setText('')

    def add_from_form(self):
        if self.mode.currentData() == 'flight':
            self.add_cases(self.owner._flight_requests())
        else: self.add_cases([self.manual_request()])

    def add_flight_instant(self):
        if not self.owner._flight_details: raise ValueError('Ejecuta primero el vuelo 6-DoF')
        detail = min(self.owner._flight_details, key=lambda r: abs(float(r['time_s']) - self.flight_time.value()))
        request = self.owner._request(case_name=f'{self.owner.case_name.text()}-t-{detail["time_s"]:g}',
                                      snapshot_time_s=float(detail['time_s']), snapshot_reason='instante elegido')
        # Flight CG/weather/vector remain authoritative; numerical controls local.
        options = self._options(); options.pop('center_of_gravity_body_m')
        self.add_cases([replace(request, **options)])

    def _values(self):
        return [float(value.strip()) for value in self.sweep_values.text().split(',') if value.strip()]

    def _update_sweep_count(self):
        try:
            values = self._values()
            self.sweep_count.setText(f'{len(values)} (máximo 100)' if values else '0 — indica valores')
        except ValueError: self.sweep_count.setText('Lista inválida')

    def generate_sweep(self):
        self.add_cases(sweep_cases(self.manual_request(), str(self.sweep_variable.currentData()), self._values(), angle_limit=self.angle_limit()))

    def duplicate_selected(self):
        row = self.table.currentRow()
        if row < 0: raise ValueError('Selecciona una fila')
        case = self.cases[row]
        self.add_cases([copy_to_manual(case) if case.mode == 'snapshot' else replace(case, case_name=case.case_name + '-copia')])

    def edit_selected(self):
        row = self.table.currentRow()
        if row < 0: raise ValueError('Selecciona una fila')
        case = self.cases[row]
        if case.mode == 'snapshot': raise ValueError('Estado de vuelo inmutable: duplica condiciones en modo manual para modificarlas')
        owner = self.owner
        owner.case_name.setText(case.case_name); owner.surface_stl_path.setText(case.rocket_stl_path)
        for box, value in ((owner.speed, case.speed_mps), (owner.alpha, case.alpha_deg), (owner.beta, case.beta_deg), (owner.rain, case.rain_rate_mm_h)):
            box.setValue(value)
        for box, value in zip(owner.canards, case.canard_deg): box.setValue(value)
        for key, box in self.fields.items(): box.setValue(getattr(case, key))
        for box, value in zip(self.cg, case.center_of_gravity_body_m): box.setValue(value)
        for key, value in (('surface_temperature_k', case.temperature_k), ('surface_pressure_pa', case.pressure_pa),
                           ('humidity_ratio', case.humidity_ratio), ('turbulence_intensity_mps', case.turbulence_intensity_mps)):
            owner._controls[f'weather.{key}'].setValue(value)
        for key, box in self.air_fields.items(): box.setValue(getattr(case, key))
        self.order.setCurrentIndex(self.order.findData(case.flow_order)); self.mode.setCurrentIndex(0)
        self.turbulence_order.setCurrentIndex(self.turbulence_order.findData(case.turbulence_order))
        self.resolution.setCurrentIndex(self.resolution.findData(case.surface_resolution))
        self.resolution_scale.setValue(case.surface_refinement_scale)
        self.live_preview.setChecked(case.live_preview); self.live_interval.setValue(case.live_write_interval)
        self.stabilize.setChecked(case.sst_warmup_iterations > 0)
        if case.sst_warmup_iterations: self.warmup_iterations.setValue(case.sst_warmup_iterations)

    def apply_selected(self):
        row = self.table.currentRow()
        if row < 0: raise ValueError('Selecciona una fila')
        self.cases[row] = self.manual_request(); self._refresh_row(row)
        self._case_results.pop(row, None)

    def remove_selected(self):
        row = self.table.currentRow()
        if row < 0: return
        self.cases.pop(row); self.table.removeRow(row)
        self._case_results = {i if i < row else i - 1: r for i, r in self._case_results.items() if i != row}

    def requests(self):
        if not self.cases:
            self.add_from_form() if self.mode.currentData() != 'sweep' else self.generate_sweep()
        selected = [i for i in range(len(self.cases)) if self.table.item(i, 0).checkState() == Qt.Checked]
        if not selected: raise ValueError('No hay casos seleccionados')
        batch = uuid.uuid4().hex[:12]
        requests = []
        self._runtime_rows = {}
        for i in selected:
            case = self.cases[i]; validate_case(case, self.angle_limit())
            if case.rocket_stl_path:
                path = Path(case.rocket_stl_path)
                if path.suffix.lower() not in ('.step', '.stp', '.stl') or not path.is_file():
                    raise ValueError(f'Geometría STEP/STL inexistente o inválida: {case.rocket_stl_path}')
            request = replace(case, case_name=f'{case.case_name}-{batch}-{i + 1}',
                              live_preview=case.live_preview and not self.owner.filtered_display)
            self._runtime_rows[request.case_name] = i; self._refresh_row(i); requests.append(request)
        return tuple(requests)

    def update_state(self, request, state, detail='', result=None):
        row = self._runtime_rows.get(request.case_name)
        if row is None: return
        if state == 'mallando': self._started.setdefault(request.case_name, time.monotonic())
        elapsed = time.monotonic() - self._started.get(request.case_name, time.monotonic())
        self.table.item(row, 3).setText(state); self.table.item(row, 4).setText(f'{elapsed:.1f}')
        self.table.item(row, 5).setText(detail)
        if result is not None and result.converged: self._case_results[row] = result

    def set_busy(self, busy):
        for button in self.buttons: button.setEnabled(not busy)
        self.mode.setEnabled(not busy); self.table.setEnabled(not busy)
        self.flight_widget.setEnabled(not busy)
        self.owner.snapshot_result_selector.setEnabled(not busy)
        self.owner.show_snapshot_button.setEnabled(not busy)
        self.owner.load_result_button.setEnabled(not busy)
        self.owner.load_case_button.setEnabled(not busy)

    def save_to(self, path):
        save_cases(path, self.cases, selected=[self.table.item(i, 0).checkState() == Qt.Checked for i in range(len(self.cases))])

    def load_from(self, path):
        cases, selected = load_cases(path)
        for case in cases: validate_case(case, self.angle_limit())
        self.cases.clear(); self.table.setRowCount(0); self._case_results.clear(); self._runtime_rows.clear()
        self.add_cases(cases, selected)

    def _save_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Guardar experimentos CFD', 'casos-cfd.json', 'JSON (*.json)')
        if path: self.save_to(Path(path))

    def _load_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Cargar experimentos CFD', '', 'JSON (*.json)')
        if path: self.load_from(Path(path))

    def show_comparison(self, results):
        self._results = tuple(results)
        rows = comparison_rows(results)
        self.comparison.setRowCount(len(rows)); self.comparison.setColumnCount(len(rows[0]) if rows else 0)
        if rows:
            self.comparison.setHorizontalHeaderLabels(list(rows[0]))
            for i, row in enumerate(rows):
                for j, value in enumerate(row.values()):
                    self.comparison.setItem(i, j, QTableWidgetItem(str(value) if value is not None else 'no disponible'))
            self.comparison.resizeColumnsToContents()

    def seed_weather(self, weather):
        for key, box in self.air_fields.items():
            source_key = {'temperature_k': 'surface_temperature_k', 'pressure_pa': 'surface_pressure_pa'}.get(key, key)
            if source_key in weather: box.setValue(float(weather[source_key]))

    def _export_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Comparación CFD', 'comparacion-cfd.csv', 'CSV (*.csv)')
        if path: self._guard(lambda: export_comparison(Path(path), getattr(self, '_results', ())))
