from __future__ import annotations

import sys
import math

import numpy as np
from PySide6.QtCore import QSignalBlocker, QThread, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow, QMessageBox, QTabWidget

from app.services.config_loader import ConfigValidationError, build_core_config, load_scenario, motor_options
from app.services.rocketcea_motor import rocketcea_motor_report
from app.services.openrocket import (
    OpenRocketImportError,
    default_variant_paths,
    load_openrocket_project,
)
from app.services.openrocket_compatibility import (
    apply_openrocket_reference_environment,
    build_import_report,
    compose_openrocket_scenario,
)
from app.services.rasp_motor import RaspMotor
from app.services.canard_comparison import (
    CanardRunBundle,
    VariantConfigSet,
    VariantKey,
    VariantSelection,
    VariantScenarioSet,
    build_run_bundle,
    build_variant_configs,
    compose_variant_scenarios,
)
from app.services.openrocket_variants import (
    OpenRocketVariantPair,
    VariantPairError,
    build_variant_pair_report,
    load_variant_pair,
)
from app.services.exporter import export_comparison, export_result
from app.services.validation import compare_result_to_telemetry
from app.services.weather_application import apply_weather_profile, local_weather_profile
from app.services.weather import WeatherProfile
from app.services.cfd import su2_status
from app.services.scenario_store import save_laboratory_scenario
from app.runtime import application_root, writable_root
from app.ui.cfd_tab import CfdTab
from app.ui.kutta_tab import KuttaTab
from app.ui.simulator_tab import SimulatorTab
from app.ui.openrocket_import_dialog import OpenRocketImportDialog
from app.ui.openrocket_variant_dialog import OpenRocketVariantDialog
from app.ui.telemetry_tab import TelemetryTab
from app.workers import (
    CfdWorker,
    EnvironmentWorker,
    MapTerrainWorker,
    MonteCarloWorker,
    PairedMonteCarloWorker,
    VariantSimulationWorker,
)


SPACE_NL_STYLE = """
QMainWindow, QWidget { background: #171513; color: #f4ede5; font-family: 'Segoe UI'; font-size: 12px; }
QTabWidget::pane { border: 1px solid #443b34; background: #201d1a; }
QTabBar::tab { background: #2b2723; color: #dccfc2; padding: 10px 18px; margin-right: 2px; border-top-left-radius: 5px; border-top-right-radius: 5px; }
QTabBar::tab:selected { background: #e2772c; color: #ffffff; font-weight: 700; }
QGroupBox { border: 1px solid #52473e; border-radius: 8px; margin-top: 10px; padding: 12px 8px 8px 8px; font-weight: 700; color: #ffae65; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
QLineEdit, QDoubleSpinBox, QSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit, QComboBox { background: #292521; border: 1px solid #5a4c40; border-radius: 5px; padding: 6px; color: #fff8f1; selection-background-color: #e2772c; selection-color: #ffffff; }
QPushButton { background: #e2772c; color: #ffffff; border: 0; border-radius: 6px; padding: 8px; font-weight: 700; }
QPushButton:hover { background: #f08b42; }
QPushButton:checked { background: #5a321f; color: #ffd8b7; border: 1px solid #e2772c; }
QPushButton:disabled { background: #3a3530; color: #8b8279; }
QLabel { color: #f4ede5; }
QTextEdit, QTableWidget, QListWidget { background: #24201d; border: 1px solid #52473e; border-radius: 5px; color: #f4ede5; gridline-color: #403831; }
QHeaderView::section { background: #342d28; color: #ffb476; border: 0; padding: 5px; font-weight: 700; }
QTableWidget::item:selected, QListWidget::item:selected { background: #5a321f; color: #ffffff; }
QSlider::groove:horizontal { height: 6px; background: #4b423a; border-radius: 3px; }
QSlider::handle:horizontal { width: 16px; margin: -5px 0; border-radius: 8px; background: #e2772c; }
QScrollBar:vertical { background: #211d1a; width: 10px; } QScrollBar::handle:vertical { background: #66584c; border-radius: 5px; }
"""


class MainWindow(QMainWindow):
    def __init__(self, *, filtered_display: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("Sultana - Simulador 6-DoF")
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1200, 760)
        else:
            available = screen.availableGeometry()
            width = max(320, min(1450, int(available.width() * 0.94)))
            height = max(240, min(900, int(available.height() * 0.90)))
            self.resize(width, height)
            self.move(
                available.x() + max(0, (available.width() - width) // 2),
                available.y() + max(0, (available.height() - height) // 2),
            )
        self._root = application_root()
        self._writable_root = writable_root()
        self._active_vehicle_path = self._root / "configs/vehicle/sultana_4canard.yaml"
        self._active_environment_path = self._root / "configs/environments/guadalupe_example.yaml"
        self._result = None
        self._monte_carlo_summary = None
        self._paired_monte_carlo = None
        self._weather_profile = None
        self._weather_context = None
        self._applying_environment = False
        self._pending_weather_request = None
        self._terrain_raster = None
        self._location_name = "sitio seleccionado"
        self._selected_motor_id = ""
        self._openrocket_project = None
        self._openrocket_motor: RaspMotor | None = None
        self._variant_pair: OpenRocketVariantPair | None = None
        self._variant_selection = VariantSelection(True, False)
        self._run_bundle: CanardRunBundle | None = None
        self._detail_variant: VariantKey = "with_canards"
        self._variant_scenarios: VariantScenarioSet | None = None
        self._rocket_mode = "normal"
        self._environment_source = "current"
        self._active_run_weather_profile = None
        self._map_pending: tuple[float, float, float] | None = None
        self._map_refreshing = False
        self._map_timer = QTimer(self)
        self._map_timer.setSingleShot(True)
        self._map_timer.setInterval(650)
        self._map_timer.timeout.connect(self._refresh_map_reference)
        self.simulator = SimulatorTab(self, filtered_display=filtered_display)
        self.telemetry = TelemetryTab(self)
        self.cfd = CfdTab(self, filtered_display=filtered_display)
        self.wind_tunnel = KuttaTab(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.simulator, "Simulador 3D y entorno")
        self.tabs.addTab(self.telemetry, "Telemetria y analisis")
        self.tabs.addTab(self.cfd, "Laboratorio CFD del cohete")
        self.tabs.addTab(self.wind_tunnel, "Túnel de viento 2D")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.setCentralWidget(self.tabs)
        self.simulator.launch_requested.connect(self._launch)
        self.simulator.environment_requested.connect(self._load_environment)
        self.simulator.weather_input_changed.connect(self._weather_input_changed)
        self.simulator.monte_carlo_requested.connect(self._run_monte_carlo)
        self.simulator.animation_requested.connect(self._set_playback)
        self.simulator.animation_speed_requested.connect(self._set_playback_speed)
        self.simulator.center_requested.connect(self.simulator.viewport.center_on_rocket)
        self.simulator.motor_selected.connect(self._select_motor)
        self.simulator.rocket_mode_changed.connect(self._select_rocket_mode)
        self.simulator.environment_source_changed.connect(self._select_environment_source)
        self.simulator.openrocket_selected.connect(self._select_openrocket)
        self.simulator.with_openrocket_selected.connect(
            lambda path: self._select_variant_openrocket("with_canards", path)
        )
        self.simulator.without_openrocket_selected.connect(
            lambda path: self._select_variant_openrocket("without_canards", path)
        )
        self.simulator.variant_mode_changed.connect(self._select_variant_mode)
        self.simulator.detail_variant_changed.connect(self._select_detail_variant)
        self.simulator.comparison_panel.report_requested.connect(
            self._show_variant_report
        )
        self.simulator.default_rocket_requested.connect(self._use_default_rocket)
        self.telemetry.playback_speed_changed.connect(self._set_playback_speed)
        self.simulator.map.map_center_changed.connect(self._map_center_changed)
        self.telemetry.export_requested.connect(self._export)
        self.telemetry.comparison_requested.connect(self._compare_telemetry)
        self.telemetry.sample_selected.connect(self._select_sample)
        self.cfd.run_requested.connect(self._run_cfd)
        self.cfd.save_requested.connect(self._save_cfd_scenario)
        self.cfd.cancel_button.clicked.connect(self._cancel_cfd)
        try:
            self._variant_pair = load_variant_pair(*default_variant_paths(self._root))
            # The packaged pair has already passed the same validator.  Make it
            # available without silently changing the legacy rocket mode.
            self.simulator.comparison_panel.set_pair(self._variant_pair)
        except (OSError, OpenRocketImportError, VariantPairError) as exc:
            self.simulator.status.setText(
                f"La pareja inicial con/sin canards no está disponible: {exc}"
            )
        try:
            initial_scenario = self._load_active_scenario()
            self._selected_motor_id = str(initial_scenario.vehicle["propulsion"].get("selected_motor_id", ""))
            self.simulator.set_motor_options(motor_options(initial_scenario), self._selected_motor_id)
            self.simulator.set_openrocket_dependencies(reference_available=False, motor_option=None)
            parachute = initial_scenario.vehicle.get("physical_inventory", {}).get("parachute", {})
            self.simulator.viewport.set_parachute_line_count(int(parachute.get("lines", 10)))
            try:
                self.simulator.set_motor_performance(rocketcea_motor_report(initial_scenario))
            except (RuntimeError, ValueError) as exc:
                self.simulator.set_motor_performance(None, str(exc))
            self.cfd.set_scenario(initial_scenario)
        except ConfigValidationError as exc:
            self.cfd.status.setText(f"No se pudo cargar el escenario inicial: {exc}")
        self.cfd.set_su2_status(su2_status())
        self._tab_changed(self.tabs.currentIndex())

    def _tab_changed(self, index: int) -> None:
        active = self.tabs.widget(index)
        simulator = getattr(self, "simulator", None)
        if simulator is not None:
            viewport = getattr(simulator, "viewport", None)
            if viewport is not None and hasattr(viewport, "set_rendering_enabled"):
                viewport.set_rendering_enabled(active is simulator)
        cfd = getattr(self, "cfd", None)
        if cfd is not None:
            if hasattr(cfd, "set_active"):
                cfd.set_active(active is cfd)
            else:
                viewport = getattr(cfd, "viewport", None)
                if viewport is not None and hasattr(viewport, "set_rendering_enabled"):
                    viewport.set_rendering_enabled(active is cfd)
        if active is self.wind_tunnel:
            self.wind_tunnel.start()
        else:
            # Kutta owns a native GPU renderer. Do not leave it consuming
            # memory invisibly while the user works in another laboratory.
            self.wind_tunnel.stop()

    def closeEvent(self, event: object) -> None:
        thread = getattr(self, '_cfd_thread', None)
        try:
            running = thread is not None and thread.isRunning()
        except RuntimeError:
            # A completed QThread may already have processed deleteLater.
            running = False
        if running:
            event.ignore()
            if not getattr(self, '_cfd_closing', False):
                self._cfd_closing = True
                thread.finished.connect(self.close)
                self._cancel_cfd()
            return
        self.wind_tunnel.stop()
        for tab in (getattr(self, "simulator", None), getattr(self, "cfd", None)):
            viewport = getattr(tab, "viewport", None)
            if viewport is not None and hasattr(viewport, "shutdown"):
                viewport.shutdown()
        super().closeEvent(event)

    def _select_motor(self, motor_id: str) -> None:
        """Apply the selected catalogue motor to the next 6-DoF and CFD case."""
        previous_motor_id = self._selected_motor_id
        if motor_id.startswith("openrocket:") and (
            self._rocket_mode != "openrocket" or self._openrocket_motor is None
        ):
            self.simulator.select_motor(previous_motor_id)
            self.simulator.status.setText("Carga y confirma una curva .eng compatible antes de seleccionar el motor OpenRocket.")
            return
        self._selected_motor_id = motor_id
        try:
            scenario = self._load_active_scenario()
            # Reuse the selected curve and mass profile in the CFD laboratory.
            self.cfd.set_scenario(scenario)
        except (ConfigValidationError, OpenRocketImportError) as exc:
            self._selected_motor_id = previous_motor_id
            self.simulator.select_motor(previous_motor_id)
            self.simulator.status.setText(f"No se pudo seleccionar el motor: {exc}")
            return
        label = self.simulator.motor_selector.currentText()
        if motor_id.startswith("openrocket:") and self._openrocket_motor is not None:
            self.simulator.set_rasp_motor_performance(self._openrocket_motor)
            cea_note = " Curva RASP enlazada; permanece como análisis preliminar."
        else:
            try:
                report = rocketcea_motor_report(scenario, motor_id)
                self.simulator.set_motor_performance(report)
                cea_note = f" RocketCEA ideal: Isp {report.ideal_isp_s:.1f} s."
            except (RuntimeError, ValueError) as exc:
                self.simulator.set_motor_performance(None, str(exc))
                cea_note = " RocketCEA no disponible."
        self._invalidate_vehicle_result()
        self.simulator.status.setText(f"Motor seleccionado: {label}.{cea_note}")

    def _load_active_scenario(self) -> object:
        scenario = load_scenario(self._active_vehicle_path, self._active_environment_path)
        local_motor_ids = {identifier for identifier, _label in motor_options(scenario)}
        if self._selected_motor_id in local_motor_ids:
            scenario.vehicle["propulsion"]["selected_motor_id"] = self._selected_motor_id
        if self._rocket_mode == "openrocket":
            if self._openrocket_project is None:
                raise OpenRocketImportError("Selecciona y confirma primero un proyecto OpenRocket")
            selected_motor_id = self._selected_motor_id or str(
                scenario.vehicle["propulsion"].get("selected_motor_id", "")
            )
            scenario = compose_openrocket_scenario(
                scenario,
                self._openrocket_project,
                selected_motor_id=selected_motor_id,
                rasp_motor=self._openrocket_motor,
            )
            if self._environment_source == "openrocket":
                profile = self._openrocket_project.simulation
                if profile is None:
                    raise OpenRocketImportError("El proyecto no contiene condiciones de simulación de referencia")
                wind = (
                    -profile.wind_speed_mps * math.sin(profile.wind_direction_rad),
                    -profile.wind_speed_mps * math.cos(profile.wind_direction_rad),
                    0.0,
                )
                scenario.environment["launch_site"].update({
                    "latitude_deg": profile.launch_latitude_deg,
                    "longitude_deg": profile.launch_longitude_deg,
                    "altitude_msl_m": profile.launch_altitude_msl_m,
                })
                scenario.environment.setdefault("rail", {}).update({
                    "length_m": profile.rail_length_m,
                    "elevation_deg": profile.rail_elevation_deg,
                    "azimuth_deg": profile.rail_azimuth_deg,
                })
                scenario.environment["weather"].update({
                    "surface_temperature_k": 288.15,
                    "surface_pressure_pa": 101325.0,
                    "humidity_ratio": 0.0,
                    "mean_wind_enu_mps": list(wind),
                    "turbulence_intensity_mps": profile.wind_turbulence_mps,
                    "rain_rate_mm_h": 0.0,
                    "rain_cd_delta": 0.0,
                })
                scenario.environment["weather"].pop("profile_csv", None)
        return scenario

    def _select_openrocket(self, path: str) -> None:
        try:
            project = load_openrocket_project(path)
            rows = build_import_report(
                project,
                rasp_motor=self._openrocket_motor,
                motor_id=self._selected_motor_id or "knsb_20cm",
                environment_source="current",
            )
        except (OSError, OpenRocketImportError, ConfigValidationError) as exc:
            QMessageBox.warning(self, "No se pudo importar OpenRocket", str(exc))
            return
        dialog = OpenRocketImportDialog(project, rows, self._openrocket_motor, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        motor = dialog.selected_motor()
        previous_state = (
            self._openrocket_project,
            self._openrocket_motor,
            self._rocket_mode,
            self._selected_motor_id,
        )
        self._openrocket_project = project
        self._openrocket_motor = motor
        self._rocket_mode = "openrocket"
        if motor is not None:
            self._selected_motor_id = f"openrocket:{motor.normalized_designation.lower()}"
        try:
            scenario = self._load_active_scenario()
        except (ConfigValidationError, OpenRocketImportError) as exc:
            (
                self._openrocket_project,
                self._openrocket_motor,
                self._rocket_mode,
                self._selected_motor_id,
            ) = previous_state
            QMessageBox.warning(self, "No se pudo activar OpenRocket", str(exc))
            return
        self._invalidate_vehicle_result()
        self.cfd.set_scenario(scenario)
        parachute = scenario.vehicle.get("physical_inventory", {}).get("parachute", {})
        self.simulator.viewport.set_parachute_line_count(int(parachute.get("lines", 10)))
        motor_option = None if motor is None else (
            self._selected_motor_id,
            f"{motor.manufacturer} {motor.designation} · OpenRocket/.eng",
        )
        self.simulator.set_openrocket_dependencies(
            reference_available=project.simulation is not None,
            motor_option=motor_option,
        )
        self.simulator.set_rocket_mode("openrocket")
        self.simulator.set_environment_source(self._environment_source)
        self.simulator.select_motor(self._selected_motor_id)
        model_summary = project.model.summary()
        if motor is not None:
            model_summary = model_summary.replace(
                "requiere curva .eng para utilizarse.",
                f"curva .eng validada y activa ({motor.designation}).",
            )
        self.simulator.set_rocket_model(model_summary)
        if motor is not None:
            self.simulator.set_rasp_motor_performance(motor)
        self.simulator.status.setText(
            "Proyecto OpenRocket confirmado. Se usa el núcleo 6-DoF corregido; "
            "el clima actual del mapa continúa como entorno predeterminado."
        )

    def _select_variant_openrocket(self, variant: VariantKey, path: str) -> None:
        """Replace one ORK in the pair only after the complete pair validates."""
        if self._variant_pair is None:
            self.simulator.status.setText(
                "No existe todavía una pareja base válida para sustituir un archivo."
            )
            return
        with_path = (
            path
            if variant == "with_canards"
            else str(self._variant_pair.with_canards.model.source_path)
        )
        without_path = (
            path
            if variant == "without_canards"
            else str(self._variant_pair.without_canards.model.source_path)
        )
        try:
            candidate = load_variant_pair(with_path, without_path)
            rows = build_variant_pair_report(candidate)
        except (OSError, OpenRocketImportError, VariantPairError) as exc:
            QMessageBox.warning(self, "Pareja OpenRocket incompatible", str(exc))
            return
        dialog = OpenRocketVariantDialog(candidate, rows, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._variant_pair = candidate
        self._variant_scenarios = None
        self._openrocket_project = candidate.with_canards
        self._rocket_mode = "openrocket"
        self.simulator.set_variant_pair(candidate)
        self.simulator.set_openrocket_dependencies(
            reference_available=candidate.with_canards.simulation is not None,
            motor_option=(
                None
                if self._openrocket_motor is None
                else (
                    self._selected_motor_id,
                    f"{self._openrocket_motor.manufacturer} "
                    f"{self._openrocket_motor.designation} · OpenRocket/.eng",
                )
            ),
        )
        self._invalidate_vehicle_result()
        self.simulator.status.setText(
            "Pareja con/sin canards confirmada. El clima actual y el motor "
            "seleccionado se aplicarán por igual a ambos vuelos."
        )

    def _show_variant_report(self) -> None:
        if self._variant_pair is None:
            return
        OpenRocketVariantDialog(
            self._variant_pair,
            build_variant_pair_report(self._variant_pair),
            self,
        ).exec()

    def _select_variant_mode(self, mode: str) -> None:
        self._variant_selection = self.simulator.variant_selection()
        if mode == "with_canards":
            self._detail_variant = "with_canards"
        elif mode == "without_canards":
            self._detail_variant = "without_canards"
        self._invalidate_vehicle_result()
        descriptions = {
            "with_canards": "Se simulará únicamente el cohete con canards.",
            "without_canards": "Se simulará el cohete físicamente sin canards ni corrección.",
            "compare": "Se ejecutarán ambos vuelos con idéntico clima y motor.",
        }
        self.simulator.status.setText(descriptions[mode])

    def _use_default_rocket(self) -> None:
        self._openrocket_project = None
        self._openrocket_motor = None
        self._rocket_mode = "normal"
        self._environment_source = "current"
        if self._selected_motor_id.startswith("openrocket:"):
            self._selected_motor_id = "knsb_20cm"
        self._active_vehicle_path = self._root / "configs/vehicle/sultana_4canard.yaml"
        try:
            scenario = self._load_active_scenario()
        except ConfigValidationError as exc:
            QMessageBox.warning(self, "No se pudo restaurar Sultana", str(exc))
            return
        self._invalidate_vehicle_result()
        self.cfd.set_scenario(scenario)
        parachute = scenario.vehicle.get("physical_inventory", {}).get("parachute", {})
        self.simulator.viewport.set_parachute_line_count(int(parachute.get("lines", 10)))
        self.simulator.set_openrocket_dependencies(reference_available=False, motor_option=None)
        self.simulator.set_rocket_mode("normal")
        self.simulator.set_environment_source("current")
        self.simulator.select_motor(self._selected_motor_id)
        self.simulator.set_rocket_model(None)
        self.simulator.status.setText("Modelo Sultana del Norte restaurado; se conservan el sitio, el clima y el motor KNSB seleccionado.")

    def _select_rocket_mode(self, mode: str) -> None:
        if mode == "openrocket" and self._openrocket_project is None:
            self.simulator.set_rocket_mode("normal")
            self.simulator.status.setText("Importa y confirma primero un archivo .ork para activar el modo OpenRocket.")
            return
        if mode == "normal" and self._selected_motor_id.startswith("openrocket:"):
            self._selected_motor_id = "knsb_20cm"
            self.simulator.select_motor(self._selected_motor_id)
        if mode == "normal" and self._environment_source == "openrocket":
            self._environment_source = "current"
            self.simulator.set_environment_source("current")
        self._rocket_mode = mode
        try:
            scenario = self._load_active_scenario()
        except (ConfigValidationError, OpenRocketImportError) as exc:
            self.simulator.status.setText(f"No se pudo cambiar el modo: {exc}")
            return
        self.cfd.set_scenario(scenario)
        self._invalidate_vehicle_result()
        self.simulator.status.setText(
            "Modo OpenRocket activo con el clima actual del mapa."
            if mode == "openrocket"
            else "Modo normal Sultana del Norte activo."
        )

    def _select_environment_source(self, source: str) -> None:
        if source == "openrocket" and (
            self._openrocket_project is None or self._openrocket_project.simulation is None
        ):
            self.simulator.set_environment_source("current")
            self.simulator.status.setText("El proyecto no contiene un entorno OpenRocket de referencia.")
            return
        self._environment_source = source
        try:
            scenario = self._load_active_scenario()
        except (ConfigValidationError, OpenRocketImportError) as exc:
            self.simulator.status.setText(f"No se pudo cambiar el entorno: {exc}")
            return
        self.cfd.set_scenario(scenario)
        self._invalidate_vehicle_result()
        if source == "openrocket":
            profile = self._openrocket_project.simulation
            self.simulator.weather_context.setText(
                f"Condiciones OpenRocket: sitio ({profile.launch_latitude_deg:.5f}, {profile.launch_longitude_deg:.5f}), "
                f"viento {profile.wind_speed_mps:.1f} m/s, riel {profile.rail_length_m:.2f} m."
            )
            answer = QMessageBox.question(
                self,
                "Recentrar mapa",
                "¿Deseas recentrar el mapa 3D en el sitio guardado por OpenRocket? "
                "La selección de clima actual se conservará para cuando regreses a ese entorno.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                with QSignalBlocker(self.simulator.latitude), QSignalBlocker(self.simulator.longitude):
                    self.simulator.latitude.setValue(profile.launch_latitude_deg)
                    self.simulator.longitude.setValue(profile.launch_longitude_deg)
                self.simulator.altitude.setValue(profile.launch_altitude_msl_m)
                self.simulator.location_query.setText("Sitio de referencia OpenRocket")
                self.simulator.map.set_launch_site(
                    profile.launch_latitude_deg,
                    profile.launch_longitude_deg,
                    "OpenRocket",
                )
                self._map_pending = (profile.launch_latitude_deg, profile.launch_longitude_deg, 14.0)
                self._map_timer.start()
        else:
            description = None
            if self._weather_context:
                when = self._weather_context["requested_when"]
                description = f"Clima aplicado: {self._weather_context['source']} · {self._location_name} · {when:%Y-%m-%d %H:%M}"
            self.simulator.set_weather_ready(self._weather_profile is not None, description)
            self.simulator.status.setText("Entorno restaurado al clima actual del mapa.")

    def _invalidate_vehicle_result(self) -> None:
        self._result = None
        self._run_bundle = None
        self._paired_monte_carlo = None
        self._monte_carlo_summary = None
        self.simulator.set_nominal_result_available(False)
        self.simulator.set_animation_available(False)
        self.simulator.clear_monte_carlo_summary()
        self.simulator.clear_comparison_results()
        if hasattr(self.simulator.map, "clear_variant_flights"):
            self.simulator.map.clear_variant_flights()
        self.simulator.map.clear_dispersion()
        if hasattr(self.simulator.viewport, "clear_bundle"):
            self.simulator.viewport.clear_bundle()
        if hasattr(self.telemetry, "clear_result"):
            self.telemetry.clear_result()
        elif hasattr(self.telemetry, "_result"):
            self.telemetry._result = None
        self.cfd.clear_flight_result()

    def _load_environment(self, name: str, latitude: float, longitude: float, when: object) -> None:
        self._pending_weather_request = (name, latitude, longitude, when)
        self.simulator.set_busy(True, "Cargando relieve y clima horario para el punto seleccionado...")
        self._environment_thread = QThread(self)
        self._environment_worker = EnvironmentWorker()
        self._environment_worker.moveToThread(self._environment_thread)
        self._environment_thread.started.connect(lambda: self._environment_worker.load(name, latitude, longitude, when))
        self._environment_worker.completed.connect(self._environment_loaded)
        self._environment_worker.failed.connect(self._environment_failed)
        self._environment_worker.completed.connect(self._environment_thread.quit)
        self._environment_worker.failed.connect(self._environment_thread.quit)
        self._environment_thread.finished.connect(self._environment_worker.deleteLater)
        self._environment_thread.finished.connect(self._environment_thread.deleteLater)
        self._environment_thread.start()

    def _environment_loaded(self, location: object, weather: object, terrain: object) -> None:
        if not self._pending_weather_request or not self._selection_matches(*self._pending_weather_request[1:]):
            self.simulator.set_busy(False)
            self.simulator.mark_weather_stale()
            return
        self._weather_profile = weather
        self._terrain_raster = terrain
        self._location_name = location.name
        self.simulator.set_busy(False)
        self.simulator.viewport.set_terrain(terrain)
        _, _, _, when = self._pending_weather_request
        self._applying_environment = True
        try:
            self.simulator.set_environment(location.name, location.latitude_deg, location.longitude_deg, location.elevation_m, weather)
        finally:
            self._applying_environment = False
        latitude, longitude, selected_when = self.simulator.current_selection()
        self._weather_context = {
            "source": weather.source,
            "latitude_deg": latitude,
            "longitude_deg": longitude,
            "requested_when": selected_when,
        }
        self.simulator.set_weather_ready(True, f"Clima aplicado: {weather.source} · {location.name} · {when:%Y-%m-%d %H:%M}")
        try:
            self.cfd.apply_weather_profile(weather)
        except Exception as exc:  # The optional CFD preview must never block the 6-DoF launch.
            self.cfd.status.setText(f"No se pudo sincronizar el clima con la vista CFD: {exc}")

    def _environment_failed(self, message: str) -> None:
        if not self._pending_weather_request or not self._selection_matches(*self._pending_weather_request[1:]):
            self.simulator.set_busy(False)
            self.simulator.mark_weather_stale()
            return
        name, latitude, longitude, when = self._pending_weather_request
        try:
            scenario = self._load_active_scenario()
            fallback = local_weather_profile(scenario.environment["weather"])
        except (ConfigValidationError, RuntimeError) as exc:
            self.simulator.set_busy(False, f"No se pudo obtener el perfil local: {exc}")
            return
        self._weather_profile = fallback
        self.simulator.set_busy(False)
        self._applying_environment = True
        try:
            self.simulator.set_environment(name, latitude, longitude, self.simulator.altitude.value(), fallback)
        finally:
            self._applying_environment = False
        current_latitude, current_longitude, selected_when = self.simulator.current_selection()
        self._weather_context = {
            "source": fallback.source,
            "latitude_deg": current_latitude,
            "longitude_deg": current_longitude,
            "requested_when": selected_when,
        }
        self.simulator.set_weather_ready(True, f"Clima aplicado: perfil local · {name} · {when:%Y-%m-%d %H:%M}")
        try:
            self.cfd.apply_weather_profile(fallback)
        except Exception as exc:  # The optional CFD preview must never block the 6-DoF launch.
            self.cfd.status.setText(f"No se pudo sincronizar el clima con la vista CFD: {exc}")
        self.simulator.status.setText(f"Open-Meteo falló: {message}. Monte Carlo usa perfil local; carga mapa y clima para usar Open-Meteo.")

    def _selection_matches(self, latitude: float, longitude: float, when: object) -> bool:
        current_lat, current_lon, current_when = self.simulator.current_selection()
        return abs(current_lat - latitude) < 1e-6 and abs(current_lon - longitude) < 1e-6 and current_when == when

    def _weather_input_changed(self) -> None:
        if self._applying_environment:
            return
        if not self._weather_context:
            self.simulator.mark_weather_stale()
            return
        if not self._selection_matches(
            self._weather_context["latitude_deg"], self._weather_context["longitude_deg"], self._weather_context["requested_when"],
        ):
            self._weather_profile = None
            self._weather_context = None
            self.simulator.mark_weather_stale()

    def _map_center_changed(self, latitude: float, longitude: float, zoom: float) -> None:
        # MapLibre fires frequently during a pan. Debounce network work until the map settles.
        self._map_pending = (latitude, longitude, zoom)
        self._map_timer.start()

    def _refresh_map_reference(self) -> None:
        if self._map_refreshing or self._map_pending is None:
            return
        latitude, longitude, zoom = self._map_pending
        self._map_pending = None
        self._map_refreshing = True
        self._map_thread = QThread(self)
        self._map_worker = MapTerrainWorker()
        self._map_worker.moveToThread(self._map_thread)
        self._map_thread.started.connect(lambda: self._map_worker.load(latitude, longitude, zoom))
        self._map_worker.completed.connect(self._map_reference_loaded)
        self._map_worker.failed.connect(self._map_reference_failed)
        self._map_worker.completed.connect(self._map_thread.quit)
        self._map_worker.failed.connect(self._map_thread.quit)
        self._map_thread.finished.connect(self._map_worker.deleteLater)
        self._map_thread.finished.connect(self._map_thread.deleteLater)
        self._map_thread.start()

    def _map_reference_loaded(self, latitude: float, longitude: float, elevation: float, terrain: object) -> None:
        self._map_refreshing = False
        self._terrain_raster = terrain
        self.simulator.viewport.set_terrain(terrain)
        # Moving the map is only a camera/terrain action.  It must not silently
        # overwrite the selected launch site or invalidate its loaded weather.
        # A deliberate map click still goes through location_selected.
        self.simulator.status.setText("Mapa 3D actualizado. El sitio de lanzamiento y el clima cargado se conservan.")
        if self._run_bundle:
            self.simulator.viewport.show_bundle(
                self._run_bundle, self._detail_variant
            )
        elif self._result:
            self.simulator.viewport.show_result(self._result)
        if self._map_pending is not None:
            self._map_timer.start()

    def _map_reference_failed(self, message: str) -> None:
        self._map_refreshing = False
        self.simulator.status.setText(f"No se pudo actualizar la textura/elevacion del mapa: {message}")
        if self._map_pending is not None:
            self._map_timer.start()

    def _launch(self, latitude: float, longitude: float, altitude: float, prediction_requested: bool) -> None:
        if self._environment_source == "current" and (
            not self._weather_profile or not self._weather_context or not self._selection_matches(
                self._weather_context["latitude_deg"], self._weather_context["longitude_deg"], self._weather_context["requested_when"],
            )
        ):
            self.simulator.mark_weather_stale()
            self.simulator.status.setText("Carga mapa y clima para el punto, fecha y hora seleccionados antes de lanzar.")
            return
        try:
            selection = self.simulator.variant_selection()
            self._variant_selection = selection
            pair_required = selection.without_canards
            if not pair_required:
                scenario = self._load_active_scenario()
                self._scenario = scenario
                self._variant_scenarios = None
                if self._environment_source == "current":
                    scenario.environment["launch_site"].update({
                        "latitude_deg": latitude,
                        "longitude_deg": longitude,
                        "altitude_msl_m": altitude,
                    })
                config = build_core_config(scenario, 180.0, prediction_requested)
                if self._environment_source == "openrocket":
                    profile = (
                        None
                        if self._openrocket_project is None
                        else self._openrocket_project.simulation
                    )
                    if profile is None:
                        raise OpenRocketImportError(
                            "No hay condiciones OpenRocket de referencia disponibles"
                        )
                    apply_openrocket_reference_environment(config, profile)
                else:
                    apply_weather_profile(config, self._weather_profile)
                configs = VariantConfigSet(config, config, "single-native-config")
            else:
                if self._variant_pair is None:
                    raise VariantPairError(
                        "Carga y confirma la pareja OpenRocket con y sin canards"
                    )
                base = load_scenario(
                    self._active_vehicle_path, self._active_environment_path
                )
                selected_motor_id = self._selected_motor_id or str(
                    base.vehicle["propulsion"].get("selected_motor_id", "")
                )
                scenarios = compose_variant_scenarios(
                    base,
                    self._variant_pair,
                    selected_motor_id=selected_motor_id,
                    rasp_motor=self._openrocket_motor,
                )
                self._variant_scenarios = scenarios
                profile = (
                    self._variant_pair.with_canards.simulation
                    if self._environment_source == "openrocket"
                    else None
                )
                if self._environment_source == "openrocket" and profile is None:
                    raise OpenRocketImportError(
                        "La pareja no contiene condiciones OpenRocket de referencia"
                    )
                if profile is not None:
                    reference_wind = [
                        -profile.wind_speed_mps
                        * math.sin(profile.wind_direction_rad),
                        -profile.wind_speed_mps
                        * math.cos(profile.wind_direction_rad),
                        0.0,
                    ]
                    for paired_scenario in (
                        scenarios.with_canards,
                        scenarios.without_canards,
                    ):
                        paired_scenario.environment.setdefault("rail", {}).update({
                            "length_m": profile.rail_length_m,
                            "elevation_deg": profile.rail_elevation_deg,
                            "azimuth_deg": profile.rail_azimuth_deg,
                        })
                        paired_scenario.environment["weather"].update({
                            "surface_temperature_k": 288.15,
                            "surface_pressure_pa": 101325.0,
                            "humidity_ratio": 0.0,
                            "mean_wind_enu_mps": reference_wind,
                            "turbulence_intensity_mps": profile.wind_turbulence_mps,
                            "rain_rate_mm_h": 0.0,
                            "rain_cd_delta": 0.0,
                        })
                        paired_scenario.environment["weather"].pop(
                            "profile_csv", None
                        )
                configs = build_variant_configs(
                    scenarios,
                    duration_s=180.0,
                    request_prediction=prediction_requested,
                    weather_profile=(
                        self._weather_profile
                        if self._environment_source == "current"
                        else None
                    ),
                    launch_site=(latitude, longitude, altitude),
                    openrocket_profile=profile,
                )
                self._scenario = getattr(scenarios, selection.keys()[0])
            site_config = getattr(configs, selection.keys()[0])
            if self._environment_source == "openrocket":
                profile = (
                    self._variant_pair.with_canards.simulation
                    if pair_required and self._variant_pair is not None
                    else self._openrocket_project.simulation
                )
                wind = tuple(
                    float(value) for value in site_config.environment.mean_wind_enu_mps
                )
                self._active_run_weather_profile = WeatherProfile(
                    source="openrocket_reference",
                    surface_temperature_k=288.15,
                    surface_pressure_pa=101325.0,
                    humidity_ratio=0.0,
                    mean_wind_enu_mps=wind,
                    rain_rate_mm_h=0.0,
                    raw={
                        "simulation": profile.name,
                        "atmosphere": profile.atmosphere_model,
                    },
                )
            else:
                self._active_run_weather_profile = self._weather_profile
            self._launch_site = (
                float(site_config.launch_site.latitude_deg),
                float(site_config.launch_site.longitude_deg),
                float(site_config.launch_site.altitude_msl_m),
            )
            common_inputs = {
                "flightdata_policy": "ignored",
                "environment_source": self._environment_source,
                "selected_motor_id": self._selected_motor_id,
                "variant_mode": (
                    "compare"
                    if selection.with_canards and selection.without_canards
                    else selection.keys()[0]
                ),
            }
        except (
            ConfigValidationError,
            OpenRocketImportError,
            VariantPairError,
            RuntimeError,
            ValueError,
        ) as exc:
            QMessageBox.critical(self, "Configuracion invalida", str(exc))
            return
        self._monte_carlo_summary = None
        self.simulator.set_nominal_result_available(False)
        self.simulator.clear_monte_carlo_summary()
        self.simulator.map.clear_dispersion()
        self.simulator.set_busy(True, "Calculando trayectoria nominal con las condiciones seleccionadas...")
        self._thread = QThread(self)
        self._worker = VariantSimulationWorker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(
            lambda: self._worker.run(configs, selection, common_inputs)
        )
        self._worker.completed.connect(self._completed_bundle)
        self._worker.failed.connect(self._failed)
        self._worker.completed.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _run_monte_carlo(self, runs: int) -> None:
        if not self._result or not hasattr(self, "_scenario"):
            QMessageBox.information(self, "Sin trayectoria nominal", "Lanza primero la trayectoria nominal para recalcular su dispersión.")
            return
        try:
            scenario = self._scenario
            launch_site = self._launch_site
        except (ConfigValidationError, RuntimeError) as exc:
            QMessageBox.critical(self, "Configuración inválida", str(exc))
            return
        wind_sigma = self.simulator.wind_uncertainty_mps()
        weather_profile = self._active_run_weather_profile
        if weather_profile is None:
            QMessageBox.information(self, "Entorno no disponible", "Lanza primero una trayectoria nominal con un entorno válido.")
            return
        self.simulator.set_busy(True, f"Calculando dispersión: 0/{runs} corridas")
        if weather_profile.source == "local_profile":
            self.simulator.status.setText("Monte Carlo usa perfil local; carga mapa y clima para usar Open-Meteo.")
        self._monte_carlo_thread = QThread(self)
        paired = bool(
            self._run_bundle
            and self._run_bundle.with_canards is not None
            and self._run_bundle.without_canards is not None
            and self._variant_scenarios is not None
        )
        self._monte_carlo_worker = (
            PairedMonteCarloWorker() if paired else MonteCarloWorker()
        )
        self._monte_carlo_worker.moveToThread(self._monte_carlo_thread)
        if paired:
            self.simulator.status.setText(
                f"Calculando dispersión pareada: 0/{runs} pares"
            )
            self._monte_carlo_thread.started.connect(
                lambda: self._monte_carlo_worker.run(
                    self._variant_scenarios,
                    weather_profile,
                    runs,
                    launch_site,
                    wind_sigma,
                )
            )
            self._monte_carlo_worker.completed.connect(
                self._paired_monte_carlo_completed
            )
        else:
            self._monte_carlo_thread.started.connect(
                lambda: self._monte_carlo_worker.run(
                    scenario, weather_profile, runs, launch_site, wind_sigma,
                )
            )
            self._monte_carlo_worker.completed.connect(self._monte_carlo_completed)
        self._monte_carlo_worker.progress.connect(self._monte_carlo_progress)
        self._monte_carlo_worker.failed.connect(self._monte_carlo_failed)
        self._monte_carlo_worker.completed.connect(self._monte_carlo_thread.quit)
        self._monte_carlo_worker.failed.connect(self._monte_carlo_thread.quit)
        self._monte_carlo_thread.finished.connect(self._monte_carlo_worker.deleteLater)
        self._monte_carlo_thread.finished.connect(self._monte_carlo_thread.deleteLater)
        self._monte_carlo_thread.start()

    def _monte_carlo_progress(self, completed: int, total: int) -> None:
        unit = (
            "pares"
            if isinstance(self._monte_carlo_worker, PairedMonteCarloWorker)
            else "corridas"
        )
        self.simulator.status.setText(
            f"Calculando dispersión: {completed}/{total} {unit}"
        )

    def _monte_carlo_completed(self, summary: object) -> None:
        self._monte_carlo_summary = summary
        self.simulator.set_monte_carlo_summary(summary)
        label_status = "análisis preliminar" if not self._scenario.calibration_complete else "modelo calibrado"
        low, high = summary.apogee_p95_m
        major, minor, heading = summary.landing_semi_axes_95_m
        wind = self._active_run_weather_profile.mean_wind_enu_mps
        wind_sigma = summary.uncertainties["wind_east_std_mps"]
        descent_low, descent_high = summary.descent_time_p95_s
        warning = ""
        if max(major, minor) > self.simulator.wide_dispersion_limit_m():
            warning = " Zona de caída amplia: no usar como predicción operativa sin medir mejor el viento y validar el modelo."
        self.simulator.map.set_dispersion(
            self._launch_site[0], self._launch_site[1], summary.landing_center_enu_m, summary.landing_semi_axes_95_m,
            f"Dispersión 95% · {label_status}\n{summary.runs} corridas · apogeo {low:.0f}–{high:.0f} m\n"
            f"Semiejes {major:.0f} × {minor:.0f} m; extensión total {2 * major:.0f} × {2 * minor:.0f} m · {heading:.0f}°\n"
            f"Viento base ENU ({wind[0]:.1f}, {wind[1]:.1f}, {wind[2]:.1f}) m/s · σ={wind_sigma:.2f} m/s · descenso {descent_low:.0f}–{descent_high:.0f} s\n"
            f"Causa principal: {summary.primary_dispersion_cause}. El área sombreada contiene aproximadamente 95% de las corridas simuladas.{warning}",
        )
        self.simulator.set_busy(False, f"Dispersión terminada: trayectoria nominal y zona probable actualizadas.{warning}")

    def _paired_monte_carlo_completed(self, summary: object) -> None:
        self._paired_monte_carlo = summary
        self._monte_carlo_summary = getattr(summary, self._detail_variant)
        self.simulator.set_paired_monte_carlo_summary(summary)
        wind = self._active_run_weather_profile.mean_wind_enu_mps
        warnings: list[str] = []
        for key, label in (
            ("with_canards", "Con canards"),
            ("without_canards", "Sin canards"),
        ):
            item = getattr(summary, key)
            low, high = item.apogee_p95_m
            major, minor, heading = item.landing_semi_axes_95_m
            descent_low, descent_high = item.descent_time_p95_s
            if max(major, minor) > self.simulator.wide_dispersion_limit_m():
                warnings.append(label)
            self.simulator.map.set_variant_dispersion(
                key,
                self._launch_site[0],
                self._launch_site[1],
                item.landing_center_enu_m,
                item.landing_semi_axes_95_m,
                f"{label} · dispersión 95% pareada\n"
                f"{summary.valid_pairs}/{summary.requested_pairs} pares válidos · "
                f"apogeo {low:.0f}–{high:.0f} m\n"
                f"Semiejes {major:.0f} × {minor:.0f} m · {heading:.0f}° · "
                f"descenso {descent_low:.0f}–{descent_high:.0f} s\n"
                f"Viento base ENU ({wind[0]:.1f}, {wind[1]:.1f}, {wind[2]:.1f}) m/s · "
                "cada par recibió exactamente la misma perturbación.",
            )
        warning = (
            " Zona de caída amplia en: " + ", ".join(warnings) + "."
            if warnings
            else ""
        )
        self.simulator.set_busy(
            False,
            "Dispersión pareada terminada; ambas zonas se muestran sobre el mapa."
            + warning,
        )

    def _monte_carlo_failed(self, message: str) -> None:
        self.simulator.set_busy(False, f"La trayectoria nominal se conserva. No se pudo calcular dispersión: {message}")
        QMessageBox.warning(self, "Error de dispersión", f"La trayectoria nominal sigue disponible.\n\n{message}")

    @staticmethod
    def _map_path_for_result(result: object) -> tuple[list[list[float]], list[float] | None]:
        stride = max(1, len(result.samples) // 500)
        path = [[float(sample.longitude_deg), float(sample.latitude_deg)] for sample in result.samples[::stride]]
        last = result.samples[-1]
        last_point = [float(last.longitude_deg), float(last.latitude_deg)]
        if path[-1] != last_point:
            path.append(last_point)
        parachute_sample = next((sample for sample in result.samples if sample.parachute_deployed), None)
        parachute_point = None if parachute_sample is None else [float(parachute_sample.longitude_deg), float(parachute_sample.latitude_deg)]
        return path, parachute_point

    def _completed_bundle(self, bundle: CanardRunBundle) -> None:
        self._run_bundle = bundle
        if hasattr(self.simulator, "set_comparison_bundle"):
            self.simulator.set_comparison_bundle(bundle)
        available = [
            key
            for key in ("with_canards", "without_canards")
            if bundle.result_for(key) is not None
        ]
        if not available:
            self._failed("La simulación terminó sin resultados")
            return
        detail = (
            getattr(self, "_detail_variant", "with_canards")
            if getattr(self, "_detail_variant", "with_canards") in available
            else available[0]
        )
        detail_result = bundle.result_for(detail)
        first = detail_result.samples[0]
        self.simulator.map.set_launch_site(
            float(first.latitude_deg),
            float(first.longitude_deg),
            self._location_name,
        )
        if hasattr(self.simulator.map, "set_variant_flight"):
            labels = {
                "with_canards": "Con canards",
                "without_canards": "Sin canards",
            }
            for key in available:
                result = bundle.result_for(key)
                path, parachute_point = MainWindow._map_path_for_result(result)
                self.simulator.map.set_variant_flight(
                    key, path, parachute_point, labels[key]
                )
        else:
            path, parachute_point = MainWindow._map_path_for_result(detail_result)
            self.simulator.map.set_flight_path(path, parachute_point)
        if hasattr(self.simulator.viewport, "show_bundle"):
            self.simulator.viewport.show_bundle(bundle, detail)
        MainWindow._select_detail_variant(self, detail)
        self.simulator.set_nominal_result_available(True)
        self.simulator.set_animation_available(True)
        if self.simulator.dispersion_requested():
            self._run_monte_carlo(self.simulator.selected_monte_carlo_runs())
        else:
            self.simulator.set_busy(
                False,
                "Predicción habilitada"
                if detail_result.flight_prediction_allowed
                else "Trayectoria nominal lista: análisis preliminar por calibraciones pendientes.",
            )

    def _select_detail_variant(self, key: str) -> None:
        if key not in {"with_canards", "without_canards"}:
            return
        bundle = getattr(self, "_run_bundle", None)
        if bundle is None:
            self._detail_variant = key
            return
        result = bundle.result_for(key)
        if result is None:
            return
        self._detail_variant = key
        self._result = result
        scenarios = getattr(self, "_variant_scenarios", None)
        if scenarios is not None:
            self._scenario = getattr(scenarios, key)
        viewport = self.simulator.viewport
        if hasattr(viewport, "set_detail_variant"):
            viewport.set_detail_variant(key)
        else:
            viewport.show_result(result)
        canards_present = key == "with_canards"
        try:
            self.telemetry.set_result(
                result, variant=key, canards_present=canards_present
            )
        except TypeError:
            # Compatibility with lightweight integrations that still expose
            # the historical positional-only boundary.
            self.telemetry.set_result(result)
        scenario = getattr(self, "_scenario", None)
        if scenario is not None and hasattr(self.cfd, "set_flight_variant"):
            self.cfd.set_flight_variant(
                result, scenario, key, canards_present
            )
        else:
            self.cfd.set_flight_result(result)
        self.simulator.set_flight_duration(result.samples[-1].time_s)

    def _completed(self, result: object) -> None:
        """Compatibility wrapper for legacy callers that publish one result."""
        MainWindow._completed_bundle(
            self,
            build_run_bundle(
                result,
                None,
                common_inputs={"compatibility_path": "legacy_single_result"},
            )
        )

    def _set_playback(self, playing: bool) -> None:
        if self.telemetry.play_button.isChecked() != playing:
            self.telemetry.play_button.setChecked(playing)

    def _set_playback_speed(self, multiplier: int) -> None:
        self.simulator.set_animation_speed(multiplier)
        self.telemetry.set_playback_speed(multiplier)

    def _run_cfd(self, requests: object, vehicle: object, environment: object, tables: object, viewport: object) -> None:
        """Run any selected static SU2 experiments serially on the CPU."""
        if getattr(self, '_cfd_running', False):
            return
        self._cfd_running = True
        self._cfd_queue = list(requests) if isinstance(requests, (tuple, list)) else [requests]
        self._cfd_queue_total = len(self._cfd_queue)
        self._cfd_results: list[object] = []
        self._cfd_failures: list[str] = []
        self._cfd_cancelled = False
        self._cfd_case_dirs = {}
        if not self._cfd_queue:
            self._cfd_running = False
            self.cfd.set_run_finished(None, 'No hay casos seleccionados')
            return
        self._start_next_cfd()

    def _start_next_cfd(self) -> None:
        if not self._cfd_queue:
            return
        request = self._cfd_queue.pop(0)
        self._active_cfd_request = request
        if hasattr(self.cfd, 'set_active_case_request'): self.cfd.set_active_case_request(request)
        if hasattr(self.cfd, 'experiments'):
            self.cfd.experiments.update_state(request, 'mallando', 'Preparando copia y auditoría')
        completed = len(self._cfd_results) + len(self._cfd_failures)
        if self._cfd_queue_total > 1:
            phase = getattr(request, "snapshot_reason", "snapshot")
            source_time = getattr(request, "snapshot_source_time_s", None)
            time_label = "" if source_time is None else f" · t={float(source_time):.2f} s"
            self.cfd.status.setText(
                f"Snapshot CFD {completed + 1}/{self._cfd_queue_total}: {phase}{time_label} · preparando…"
            )
        self._cfd_thread = QThread(self)
        self._cfd_worker = CfdWorker()
        self._cfd_worker.set_job(self._writable_root, request)
        self._cfd_worker.moveToThread(self._cfd_thread)
        self._cfd_thread.started.connect(self._cfd_worker.run)
        self._cfd_worker.progress.connect(self._cfd_progress)
        self._cfd_worker.snapshot_ready.connect(self.cfd.enqueue_live_snapshot)
        self._cfd_worker.completed.connect(self._cfd_completed)
        self._cfd_worker.failed.connect(self._cfd_failed)
        self._cfd_worker.completed.connect(self._cfd_thread.quit)
        self._cfd_worker.failed.connect(self._cfd_thread.quit)
        self._cfd_thread.finished.connect(self._cfd_worker.deleteLater)
        self._cfd_thread.finished.connect(self._cfd_thread.deleteLater)
        self._cfd_thread.start()

    def _cancel_cfd(self) -> None:
        self._cfd_cancelled = True
        if hasattr(self.cfd, 'experiments'):
            for request in self._cfd_queue:
                self.cfd.experiments.update_state(request, 'cancelado', 'Cancelado antes de iniciar')
        self._cfd_queue = []
        if hasattr(self, "_cfd_worker"):
            # threading.Event is safe to set from the GUI thread; it is checked
            # between SU2 log lines by the worker.
            self._cfd_worker.cancel()
            self.cfd.status.setText("Solicitando cancelación del caso CFD…")

    def _cfd_progress(self, line: str) -> None:
        if line:
            current = len(getattr(self, "_cfd_results", ())) + len(getattr(self, "_cfd_failures", ())) + 1
            request = getattr(self, "_active_cfd_request", None)
            if request is not None and hasattr(self.cfd, 'experiments'):
                if line.startswith('CFD_CASE_DIR:'):
                    self._cfd_case_dirs[request.case_name] = line.split(':', 1)[1].strip()
                    if getattr(request, 'live_preview', False):
                        self.cfd.begin_live_case(self._cfd_case_dirs[request.case_name])
                state = 'calculando' if 'solver SU2' in line else None
                if state:
                    self.cfd.experiments.update_state(request, state, self._cfd_case_dirs.get(request.case_name, ''))
            phase = getattr(request, "snapshot_reason", "snapshot")
            source_time = getattr(request, "snapshot_source_time_s", None)
            time_label = "" if source_time is None else f" · t={float(source_time):.2f} s"
            if getattr(self.cfd, 'filtered_display', False):
                self.cfd.status.setText(f"Procesando CFD {current}/{getattr(self, '_cfd_queue_total', 1)}…")
            else:
                self.cfd.status.setText(
                    f"Snapshot CFD {current}/{getattr(self, '_cfd_queue_total', 1)}: {phase}{time_label} · {line[-180:]}"
                )
            self.cfd.set_run_progress(line)

    def _cfd_completed(self, result: object) -> None:
        request = getattr(self, '_active_cfd_request', None)
        if not bool(getattr(result, 'converged', False)):
            self._cfd_failed(getattr(result, 'convergence_reason', 'Caso no aceptado'))
            return
        if request is not None and hasattr(self.cfd, 'experiments'):
            self.cfd.experiments.update_state(request, 'convergido', str(result.case_dir), result=result)
        self._cfd_results.append(result)
        self.cfd.set_completed_snapshot_results(tuple(self._cfd_results))
        if self._cfd_queue:
            self.cfd.status.setText(
                f"Snapshot CFD {len(self._cfd_results)}/{self._cfd_queue_total} terminado; iniciando el siguiente."
            )
            self._start_next_cfd()
            return
        backend = getattr(result, "backend", "SU2")
        note = getattr(result, "note", "")
        suffix = "" if not note else f" · {note[:180]}"
        failures = f" · {len(self._cfd_failures)} fallido(s)" if self._cfd_failures else ""
        self._cfd_running = False
        self.cfd.set_completed_snapshot_results(tuple(self._cfd_results))
        self.cfd.set_run_finished(result, f"Cola CFD terminada: {len(self._cfd_results)} válido(s){failures}. Último caso ({backend}): {result.case_dir}{suffix}")

    def _cfd_failed(self, message: str) -> None:
        request = getattr(self, '_active_cfd_request', None)
        if request is not None and hasattr(self.cfd, 'experiments'):
            case_dir = getattr(self, '_cfd_case_dirs', {}).get(request.case_name, '')
            self.cfd.experiments.update_state(request, 'cancelado' if self._cfd_cancelled else 'rechazado',
                                            f'{message} · {case_dir}')
        if getattr(self, "_cfd_cancelled", False):
            self._cfd_running = False
            self.cfd.set_completed_snapshot_results(tuple(self._cfd_results))
            self.cfd.set_run_finished(self._cfd_results[-1] if self._cfd_results else None, f"CFD cancelado: {message}")
            return
        self._cfd_failures.append(message)
        if self._cfd_queue:
            if not getattr(self.cfd, 'filtered_display', False):
                self.cfd.status.setText(f"Caso CFD falló; continúa el siguiente ({len(self._cfd_results) + len(self._cfd_failures) + 1}/{self._cfd_queue_total}).")
            self._start_next_cfd()
            return
        if self._cfd_results:
            self._cfd_running = False
            result = self._cfd_results[-1]
            self.cfd.set_completed_snapshot_results(tuple(self._cfd_results))
            self.cfd.set_run_finished(result, f"Cola CFD finalizada: {len(self._cfd_results)} válido(s), {len(self._cfd_failures)} fallido(s).")
        else:
            self._cfd_running = False
            self.cfd.set_run_finished(
                None,
                f"Cola CFD finalizada: 0 válido(s), {len(self._cfd_failures)} fallido(s). Último error: {message}",
            )

    def _save_cfd_scenario(self, name: str, vehicle: object, environment: object, tables: object) -> None:
        try:
            scenario = save_laboratory_scenario(
                self._root, name, vehicle, environment, tables["thrust"], tables["mass"], tables["aero"],
            )
        except (OSError, ValueError, ConfigValidationError) as exc:
            self.cfd.status.setText(f"No se pudo guardar el escenario: {exc}")
            return
        self._active_vehicle_path, self._active_environment_path = scenario.vehicle_path, scenario.environment_path
        self._scenario = scenario
        self.cfd.set_scenario(scenario)
        self.cfd.status.setText(f"Escenario activo guardado: {scenario.vehicle_path.parent}")

    def _failed(self, message: str) -> None:
        self.simulator.set_busy(False)
        QMessageBox.critical(self, "Error de simulacion", message)

    def _select_sample(self, index: int) -> None:
        if self._result and 0 <= index < len(self._result.samples):
            sample = self._result.samples[index]
            self.simulator.viewport.set_sample_index(index)
            angles = [round(float(np.degrees(value)), 1) for value in sample.canard_deflection_rad]
            self.simulator.status.setText(f"t={sample.time_s:.2f}s - canards {angles} grados")

    def _result_manifest(self) -> dict[str, object]:
        motor_source = (
            "openrocket_rasp"
            if self._selected_motor_id.startswith("openrocket:")
            else "local_knsb"
        )
        manifest: dict[str, object] = {
            "vehicle_config": str(self._active_vehicle_path),
            "environment_config": str(self._active_environment_path),
            "selected_motor_id": self._selected_motor_id,
            "rocket_mode": self._rocket_mode,
            "environment_source": self._environment_source,
            "motor_source": motor_source,
            "flightdata_policy": "ignored",
            "flightdata_used": False,
        }
        project = self._openrocket_project
        motor = self._openrocket_motor
        if project is not None:
            profile = project.simulation
            manifest["openrocket_import"] = {
                "source": str(project.model.source_path),
                "name": project.model.name,
                "reference_simulation": None if profile is None else profile.name,
                "flightdata_policy": "ignored",
            }
            rows = build_import_report(
                project,
                rasp_motor=motor,
                motor_id=self._selected_motor_id,
                environment_source=self._environment_source,
            )
            manifest["import_report"] = [
                {
                    "parameter": row.parameter,
                    "openrocket_value": row.openrocket_value,
                    "applied_value": row.applied_value,
                    "status": row.status,
                    "explanation": row.explanation,
                }
                for row in rows
            ]
        pair = getattr(self, "_variant_pair", None)
        if pair is not None:
            manifest["openrocket_variant_pair"] = {
                "with_canards": {
                    "source": str(pair.with_canards.model.source_path),
                    "sha256": pair.with_sha256,
                },
                "without_canards": {
                    "source": str(pair.without_canards.model.source_path),
                    "sha256": pair.without_sha256,
                },
                "flightdata_policy": "ignored",
                "report": [
                    {
                        "element": row.element,
                        "with_canards": row.with_canards,
                        "without_canards": row.without_canards,
                        "status": row.status,
                        "used_by_sultana": row.used_by_sultana,
                    }
                    for row in build_variant_pair_report(pair)
                ],
            }
        bundle = getattr(self, "_run_bundle", None)
        if bundle is not None:
            manifest["common_inputs"] = bundle.common_inputs
            manifest["metric_comparison"] = [
                {
                    "key": metric.key,
                    "unit": metric.unit,
                    "with_canards": metric.with_canards,
                    "without_canards": metric.without_canards,
                    "difference": metric.difference,
                    "relative_percent": metric.relative_percent,
                }
                for metric in bundle.metrics
            ]
        if motor is not None:
            manifest["rasp_motor"] = {
                "source": str(motor.source_path),
                "sha256": motor.sha256,
                "designation": motor.designation,
                "manufacturer": motor.manufacturer,
                "total_impulse_ns": motor.total_impulse_ns,
                "average_thrust_n": motor.average_thrust_n,
                "peak_thrust_n": motor.peak_thrust_n,
                "burn_time_s": motor.burn_time_s,
                "propellant_mass_kg": motor.propellant_mass_kg,
                "total_mass_kg": motor.total_mass_kg,
            }
        scenario = getattr(self, "_scenario", None)
        if scenario is not None and scenario.parameter_registry:
            manifest["parameter_registry"] = scenario.parameter_registry
            manifest["parameter_registry_path"] = str(scenario.parameter_registry_path)
        if self._monte_carlo_summary:
            manifest["monte_carlo"] = self._monte_carlo_summary.to_manifest()
        paired_monte_carlo = getattr(self, "_paired_monte_carlo", None)
        if paired_monte_carlo is not None:
            manifest["paired_monte_carlo"] = paired_monte_carlo.to_manifest()
        if self._environment_source == "openrocket" and project is not None and project.simulation is not None:
            profile = project.simulation
            manifest["environment_applied"] = {
                "source": "openrocket_reference",
                "launch_site": [profile.launch_latitude_deg, profile.launch_longitude_deg, profile.launch_altitude_msl_m],
                "rail_length_m": profile.rail_length_m,
                "rail_elevation_deg": profile.rail_elevation_deg,
                "rail_azimuth_deg": profile.rail_azimuth_deg,
                "wind_speed_mps": profile.wind_speed_mps,
                "wind_direction_rad": profile.wind_direction_rad,
                "atmosphere_model": profile.atmosphere_model,
            }
        elif self._weather_context and self._weather_profile:
            manifest["environment_applied"] = {
                **self._weather_context,
                "requested_when": self._weather_context["requested_when"].isoformat(),
                "base_wind_enu_mps": list(self._weather_profile.mean_wind_enu_mps),
                "wind_uncertainty_mps": self.simulator.wind_uncertainty_mps(),
            }
        return manifest

    def _export(self) -> None:
        if not self._result:
            return
        bundle = getattr(self, "_run_bundle", None)
        if (
            bundle is not None
            and bundle.with_canards is not None
            and bundle.without_canards is not None
        ):
            outputs = export_comparison(
                bundle, self._writable_root / "out", self._result_manifest()
            )
        else:
            outputs = export_result(
                self._result, self._writable_root / "out", self._result_manifest()
            )
        QMessageBox.information(self, "Exportacion", "\n".join(f"{kind}: {path}" for kind, path in outputs.items()))

    def _compare_telemetry(self, telemetry_path: str) -> None:
        if not self._result:
            return
        try:
            self.telemetry.set_comparison(compare_result_to_telemetry(self._result, telemetry_path))
        except (OSError, ValueError, KeyError) as exc:
            QMessageBox.warning(self, "No se pudo comparar la telemetría", str(exc))


def main() -> int:
    from app.bootstrap import main as bootstrap_main

    return bootstrap_main()


if __name__ == "__main__":
    raise SystemExit(main())
