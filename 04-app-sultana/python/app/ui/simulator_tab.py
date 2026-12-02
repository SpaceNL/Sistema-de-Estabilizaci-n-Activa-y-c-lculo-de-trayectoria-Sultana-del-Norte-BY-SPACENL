from __future__ import annotations

from PySide6.QtCore import Qt, QDateTime, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QLabel,
    QPushButton,
    QScrollArea,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from .map_widget import MapWidget
from .rocket_viewport import RocketViewport
from .context_help import HelpButton, attach_help, help_label
from app.services.monte_carlo import ellipse_dimensions_label
from app.services.canard_comparison import VariantSelection
from app.services.openrocket_variants import OpenRocketVariantPair
from .canard_comparison_panel import CanardComparisonPanel
from .canard_results_dialog import CanardResultsDialog
from .collapsible_section import CollapsibleSection


class SimulatorTab(QWidget):
    launch_requested = Signal(float, float, float, bool)
    environment_requested = Signal(str, float, float, object)
    weather_input_changed = Signal()
    monte_carlo_requested = Signal(int)
    animation_requested = Signal(bool)
    animation_speed_requested = Signal(int)
    center_requested = Signal()
    motor_selected = Signal(str)
    openrocket_selected = Signal(str)
    default_rocket_requested = Signal()
    rocket_mode_changed = Signal(str)
    environment_source_changed = Signal(str)
    variant_mode_changed = Signal(str)
    with_openrocket_selected = Signal(str)
    without_openrocket_selected = Signal(str)
    detail_variant_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, filtered_display: bool = False) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)

        sidebar = QWidget(self)
        self.sidebar_widget = sidebar
        sidebar.setMinimumWidth(480)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(6)

        mode_group = QGroupBox("Modo de simulación", sidebar)
        mode_layout = QHBoxLayout(mode_group)
        self.normal_mode_button = QPushButton("Simulación normal")
        self.without_mode_button = QPushButton("Simular sin canards")
        self.mode_button_group = QButtonGroup(self)
        self.mode_button_group.setExclusive(True)
        for button in (self.normal_mode_button, self.without_mode_button):
            button.setCheckable(True)
            button.setMinimumHeight(38)
            button.setStyleSheet(
                "QPushButton { background: #2b2521; color: #fff8f1; "
                "border: 1px solid #765b49; border-radius: 5px; "
                "padding: 7px 10px; font-weight: 600; }"
                "QPushButton:hover { border-color: #e87924; }"
                "QPushButton:checked { background: #e87924; color: white; "
                "border-color: #ff9a52; }"
                "QPushButton:disabled { color: #897d75; border-color: #544840; }"
            )
            mode_layout.addWidget(button, 1)
            self.mode_button_group.addButton(button)
        self.normal_mode_button.setChecked(True)
        self.normal_mode_button.clicked.connect(
            lambda checked: checked and self._select_simulation_mode("normal")
        )
        self.without_mode_button.clicked.connect(
            lambda checked: checked
            and self._select_simulation_mode("without_canards")
        )
        sidebar_layout.addWidget(mode_group)

        self.sidebar_scroll = QScrollArea(sidebar)
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll_contents = QWidget(self.sidebar_scroll)
        controls = QVBoxLayout(scroll_contents)
        controls.setContentsMargins(0, 0, 2, 0)
        controls.setSpacing(6)

        form = QFormLayout()
        self.location_query = QLineEdit("Guadalupe, Nuevo León, México")
        now = QDateTime.currentDateTime()
        self.date = QDateEdit(now.date())
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.date.setCalendarPopup(True)
        self.time = QTimeEdit(now.time())
        self.time.setDisplayFormat("HH:mm")
        self.latitude, self.longitude, self.altitude = self._spin(25.681, -90, 90), self._spin(-100.311, -180, 180), self._spin(500.0, -500, 9000)
        self.rocket_mode_selector = QComboBox()
        self.rocket_mode_selector.addItem("Normal · Sultana del Norte", "normal")
        self.rocket_mode_selector.addItem("OpenRocket · núcleo 6-DoF", "openrocket")
        self.rocket_mode_selector.currentIndexChanged.connect(self._emit_rocket_mode_changed)
        self.environment_source_selector = QComboBox()
        self.environment_source_selector.addItem("Clima actual del mapa", "current")
        self.environment_source_selector.addItem("Condiciones de referencia OpenRocket", "openrocket")
        self.environment_source_selector.setEnabled(False)
        self.environment_source_selector.currentIndexChanged.connect(self._emit_environment_source_changed)
        self.configuration_mode_summary = QLabel("Configuración normal · clima actual del mapa.")
        self.configuration_mode_summary.setWordWrap(True)
        self.motor_selector = QComboBox()
        self.motor_selector.setEnabled(False)
        self.motor_selector.currentIndexChanged.connect(self._emit_motor_selected)
        self.motor_performance = QLabel("RocketCEA: pendiente de evaluar el motor seleccionado.")
        self.motor_performance.setWordWrap(True)
        self.rocket_model_button = QPushButton("Usar otro modelo de cohete…")
        self.rocket_model_button.setToolTip("Importa masa, CG, geometría, aerodinámica y recuperación desde un archivo .ork.")
        self.rocket_model_button.clicked.connect(self._choose_openrocket)
        self.default_rocket_button = QPushButton("Usar Sultana")
        self.default_rocket_button.setEnabled(False)
        self._has_custom_rocket = False
        self.default_rocket_button.clicked.connect(self.default_rocket_requested.emit)
        rocket_buttons = QWidget(); rocket_buttons_layout = QHBoxLayout(rocket_buttons)
        rocket_buttons_layout.setContentsMargins(0, 0, 0, 0)
        rocket_buttons_layout.addWidget(self.rocket_model_button, 1); rocket_buttons_layout.addWidget(self.default_rocket_button)
        self.rocket_model_summary = QLabel("Modelo activo: Sultana del Norte (predeterminado).")
        self.rocket_model_summary.setWordWrap(True)
        self.duration_result = QLabel("Se calcula de despegue a aterrizaje")
        form.addRow(help_label("Ubicación", "Lugar de lanzamiento usado para mapa, relieve y consulta meteorológica."), self.location_query)
        form.addRow(help_label("Fecha local", "Fecha local usada para solicitar las condiciones atmosféricas horarias."), self.date)
        form.addRow(help_label("Hora local", "Hora local del lanzamiento; modifica clima, viento y densidad del aire."), self.time)
        form.addRow(help_label("Latitud (°)", "Coordenada norte/sur del sitio de lanzamiento."), self.latitude)
        form.addRow(help_label("Longitud (°)", "Coordenada este/oeste del sitio de lanzamiento."), self.longitude)
        form.addRow(help_label("Altitud MSL (m)", "Altitud sobre el nivel medio del mar; influye en presión y densidad."), self.altitude)
        form.addRow(help_label("Duración de vuelo", "Resultado calculado desde despegue hasta aterrizaje."), self.duration_result)
        form.addRow(help_label("Modo del cohete", "Alterna entre el modelo Sultana y el fuselaje importado de OpenRocket usando el mismo núcleo 6-DoF."), self.rocket_mode_selector)
        form.addRow(help_label("Entorno", "Usa por defecto el clima actual del mapa; opcionalmente reproduce las condiciones guardadas en OpenRocket."), self.environment_source_selector)
        form.addRow(help_label("Motor", "Motor y curva de empuje utilizados por la simulación 6-DoF."), self.motor_selector)
        form.addRow(help_label("RocketCEA", "Rendimiento ideal estimado de cámara y tobera; no sustituye la curva de empuje medida."), self.motor_performance)
        if filtered_display:
            form.setRowVisible(self.motor_selector, False)
            form.setRowVisible(self.motor_performance, False)
        form.addRow(help_label("Modelo de cohete", "Opcional: usa el fuselaje y propiedades físicas de OpenRocket. El motor del .ork siempre se ignora."), rocket_buttons)
        form.addRow("", self.rocket_model_summary)
        form.addRow("", self.configuration_mode_summary)

        launch_content = QWidget(scroll_contents)
        launch_content.setLayout(form)
        self.launch_section = CollapsibleSection(
            "Lanzamiento y entorno", launch_content, expanded=True
        )
        controls.addWidget(self.launch_section)

        self.comparison_panel = CanardComparisonPanel(self)
        self.comparison_panel.variant_selection_changed.connect(
            self._variant_selection_changed
        )
        self.comparison_panel.with_model_requested.connect(
            lambda: self._choose_variant_openrocket("with_canards")
        )
        self.comparison_panel.without_model_requested.connect(
            lambda: self._choose_variant_openrocket("without_canards")
        )
        self.comparison_panel.detail_variant_changed.connect(
            self.detail_variant_changed.emit
        )
        self.results_dialog = CanardResultsDialog(self)
        self.comparison_panel.results_requested.connect(
            self.results_dialog.show_results
        )
        self.comparison_section = CollapsibleSection(
            "Comparación física de canards",
            self.comparison_panel,
            expanded=True,
        )
        self.comparison_section.hide()
        controls.addWidget(self.comparison_section)

        climate_content = QWidget(scroll_contents)
        climate_layout = QVBoxLayout(climate_content)
        climate_layout.setContentsMargins(8, 4, 8, 8)
        self.weather_button = QPushButton("Cargar mapa y clima")
        self.weather_button.clicked.connect(self._emit_environment_request)
        climate_layout.addWidget(self.weather_button)
        self.weather_summary = QLabel("Perfil local: sin consulta meteorológica todavía.")
        self.weather_summary.setWordWrap(True)
        climate_layout.addWidget(self.weather_summary)
        self.weather_context = QLabel("Clima aplicado: ninguno; carga mapa y clima antes de lanzar.")
        self.weather_context.setWordWrap(True)
        climate_layout.addWidget(self.weather_context)

        self.play_button = QPushButton("Reproducir animación 3D")
        self.play_button.setCheckable(True)
        self.play_button.setEnabled(False)
        self.play_button.toggled.connect(self.animation_requested.emit)
        self.playback_speed = QComboBox()
        for multiplier in (1, 2, 4):
            self.playback_speed.addItem(f"Velocidad {multiplier}×", multiplier)
        self.playback_speed.currentIndexChanged.connect(self._emit_animation_speed)
        self.playback_speed.setEnabled(False)
        play_controls = QHBoxLayout()
        play_controls.addWidget(self.play_button, 1)
        play_controls.addWidget(self.playback_speed)
        climate_layout.addLayout(play_controls)
        self.center_button = QPushButton("Centrar en cohete")
        self.center_button.setEnabled(False)
        self.center_button.clicked.connect(self.center_requested.emit)
        climate_layout.addWidget(self.center_button)

        self.calculate_dispersion = QCheckBox("Calcular dispersión de aterrizaje")
        self.calculate_dispersion.setChecked(True)
        dispersion_toggle = QHBoxLayout(); dispersion_toggle.addWidget(self.calculate_dispersion); dispersion_toggle.addWidget(HelpButton("Activa el análisis estadístico del punto de aterrizaje después de la trayectoria nominal.")); dispersion_toggle.addStretch(1)
        climate_layout.addLayout(dispersion_toggle)
        self.wind_sigma = self._spin(1.5, 0.0, 25.0); self.wind_sigma.setDecimals(2); self.wind_sigma.setSuffix(" m/s")
        climate_layout.addWidget(help_label("Incertidumbre de viento (σ)", "Desviación estándar aplicada al viento en Monte Carlo; aumenta la dispersión esperada.")); climate_layout.addWidget(self.wind_sigma)
        self.dispersion_warning_distance = self._spin(1000.0, 10.0, 20000.0); self.dispersion_warning_distance.setDecimals(0); self.dispersion_warning_distance.setSuffix(" m")
        climate_layout.addWidget(help_label("Advertir si semieje supera", "Umbral de seguridad para alertar cuando la elipse de aterrizaje es demasiado grande.")); climate_layout.addWidget(self.dispersion_warning_distance)
        monte_carlo_row = QHBoxLayout()
        self.monte_carlo_runs = QComboBox()
        for runs in (100, 250, 500, 1000):
            self.monte_carlo_runs.addItem(f"{runs} corridas", runs)
        self.monte_carlo_button = QPushButton("Recalcular dispersión")
        self.monte_carlo_button.setToolTip("Repite el análisis de dispersión con la última trayectoria nominal.")
        self.monte_carlo_button.setEnabled(False)
        self._has_nominal_result = False
        self.monte_carlo_button.clicked.connect(lambda: self.monte_carlo_requested.emit(self.selected_monte_carlo_runs()))
        monte_carlo_row.addWidget(self.monte_carlo_runs); monte_carlo_row.addWidget(HelpButton("Número de trayectorias aleatorias usadas para estimar incertidumbre y elipse de aterrizaje.")); monte_carlo_row.addWidget(self.monte_carlo_button)
        climate_layout.addLayout(monte_carlo_row)
        self.monte_carlo_summary = QLabel("Riesgo: ejecuta Monte Carlo para obtener intervalo y elipse de aterrizaje.")
        self.monte_carlo_summary.setWordWrap(True); climate_layout.addWidget(self.monte_carlo_summary)
        self.request_prediction = QPushButton("Solicitar predicción de vuelo")
        self.request_prediction.setCheckable(True); climate_layout.addWidget(self.request_prediction)

        self.climate_section = CollapsibleSection(
            "Clima, dispersión y reproducción",
            climate_content,
            expanded=True,
        )
        controls.addWidget(self.climate_section)
        controls.addStretch(1)
        self.sidebar_scroll.setWidget(scroll_contents)
        sidebar_layout.addWidget(self.sidebar_scroll, 1)

        self.status = QLabel("Listo: selecciona sitio, fecha/hora y carga el clima.")
        self.status.setWordWrap(True); sidebar_layout.addWidget(self.status)
        self.launch_button = QPushButton("Simular con canards")
        self.launch_button.setMinimumHeight(38)
        self._weather_ready = False
        self._base_motor_options: list[tuple[str, str]] = []
        self._openrocket_motor_option: tuple[str, str] | None = None
        self._openrocket_reference_available = False
        self.launch_button.setEnabled(False)
        self.launch_button.clicked.connect(self._emit_launch)
        sidebar_layout.addWidget(self.launch_button)
        root.addWidget(sidebar, 1)

        view = QVBoxLayout(); self.map = MapWidget(self); self.viewport = RocketViewport(self)
        attach_help(self.map, "Mapa interactivo para seleccionar el lugar de lanzamiento y actualizar coordenadas.")
        attach_help(self.viewport, "Vista 3D de la trayectoria, orientación y entorno del cohete.")
        self.map.location_selected.connect(self._set_map_location)
        self.latitude.valueChanged.connect(
            lambda _value: self.weather_input_changed.emit()
        )
        self.longitude.valueChanged.connect(
            lambda _value: self.weather_input_changed.emit()
        )
        self.date.dateChanged.connect(
            lambda _value: self.weather_input_changed.emit()
        )
        self.time.timeChanged.connect(
            lambda _value: self.weather_input_changed.emit()
        )
        view.addWidget(self.map, 1); view.addWidget(self.viewport, 2); root.addLayout(view, 3)
        self.map.set_launch_site(self.latitude.value(), self.longitude.value(), self.location_query.text())

    @staticmethod
    def _spin(value: float, minimum: float, maximum: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox(); box.setRange(minimum, maximum); box.setDecimals(6); box.setValue(value); return box

    def _set_map_location(self, latitude: float, longitude: float) -> None:
        self.latitude.setValue(latitude); self.longitude.setValue(longitude)
        self.location_query.setText(f"Punto seleccionado: {latitude:.5f}, {longitude:.5f}")
        self.status.setText("Ubicación tomada del mapa. La altitud se actualizará al cargar el relieve y clima.")
        self.map.set_launch_site(latitude, longitude, "sitio elegido en el mapa")

    def update_map_reference(self, latitude: float, longitude: float, altitude_msl: float) -> None:
        """Reflect a pan/zoom destination without recentering the interactive map."""
        self.latitude.setValue(latitude); self.longitude.setValue(longitude); self.altitude.setValue(altitude_msl)
        self.location_query.setText(f"Punto seleccionado: {latitude:.5f}, {longitude:.5f}")
        self.status.setText("Mapa 3D y altitud MSL actualizados para este punto. Vuelve a simular para recalcular la trayectoria.")

    def _emit_environment_request(self) -> None:
        selected_when = QDateTime(self.date.date(), self.time.time()).toPython()
        self.environment_requested.emit(
            self.location_query.text(), self.latitude.value(), self.longitude.value(), selected_when,
        )

    def set_motor_options(self, options: list[tuple[str, str]], selected_id: str) -> None:
        self._base_motor_options = [option for option in options if not option[0].startswith("openrocket:")]
        self._rebuild_motor_options(selected_id)

    def _rebuild_motor_options(self, selected_id: str | None = None) -> None:
        current_id = selected_id or self.motor_selector.currentData()
        blocker = QSignalBlocker(self.motor_selector)
        self.motor_selector.clear()
        options = list(self._base_motor_options)
        if self._openrocket_motor_option is not None:
            options.append(self._openrocket_motor_option)
        for identifier, label in options:
            self.motor_selector.addItem(label, identifier)
        selected_index = self.motor_selector.findData(current_id)
        self.motor_selector.setCurrentIndex(max(0, selected_index))
        self.motor_selector.setEnabled(bool(options))
        del blocker
        self._update_configuration_mode_summary()

    def _emit_motor_selected(self, _index: int) -> None:
        motor_id = self.motor_selector.currentData()
        if motor_id:
            self.motor_selected.emit(str(motor_id))
        self._update_configuration_mode_summary()

    def select_motor(self, motor_id: str) -> None:
        index = self.motor_selector.findData(motor_id)
        if index >= 0:
            with QSignalBlocker(self.motor_selector):
                self.motor_selector.setCurrentIndex(index)
        self._update_configuration_mode_summary()

    def _emit_rocket_mode_changed(self, _index: int) -> None:
        mode = str(self.rocket_mode_selector.currentData())
        self.rocket_mode_changed.emit(mode)
        self._update_configuration_mode_summary()

    def _emit_environment_source_changed(self, _index: int) -> None:
        source = str(self.environment_source_selector.currentData())
        self.environment_source_changed.emit(source)
        self.launch_button.setEnabled(self._environment_ready())
        self._update_configuration_mode_summary()

    def _environment_ready(self) -> bool:
        return self._weather_ready or self.environment_source_selector.currentData() == "openrocket"

    def set_openrocket_dependencies(
        self,
        *,
        reference_available: bool,
        motor_option: tuple[str, str] | None,
    ) -> None:
        self._openrocket_reference_available = bool(reference_available)
        self._openrocket_motor_option = motor_option
        self.environment_source_selector.setEnabled(bool(reference_available))
        if not reference_available:
            with QSignalBlocker(self.environment_source_selector):
                self.environment_source_selector.setCurrentIndex(0)
        self._rebuild_motor_options()

    def set_rocket_mode(self, mode: str) -> None:
        index = self.rocket_mode_selector.findData(mode)
        if index >= 0:
            with QSignalBlocker(self.rocket_mode_selector):
                self.rocket_mode_selector.setCurrentIndex(index)
        self._update_configuration_mode_summary()

    def set_environment_source(self, source: str) -> None:
        index = self.environment_source_selector.findData(source)
        if index >= 0:
            with QSignalBlocker(self.environment_source_selector):
                self.environment_source_selector.setCurrentIndex(index)
        self.launch_button.setEnabled(self._environment_ready())
        self._update_configuration_mode_summary()

    def _update_configuration_mode_summary(self) -> None:
        mode = self.rocket_mode_selector.currentData()
        motor = self.motor_selector.currentData()
        environment = self.environment_source_selector.currentData()
        if mode == "openrocket" and str(motor).startswith("openrocket:") and environment == "openrocket":
            text = "Reproducción OpenRocket: fuselaje ORK, curva .eng y condiciones de referencia."
        elif mode == "openrocket" and not str(motor).startswith("openrocket:"):
            text = "Configuración híbrida: fuselaje OpenRocket con motor local KNSB."
        elif mode == "openrocket":
            text = "OpenRocket con clima actual del mapa."
        else:
            text = "Configuración normal · clima actual del mapa."
        self.configuration_mode_summary.setText(text)

    def _choose_openrocket(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Usar otro modelo de cohete", "", "Proyectos OpenRocket (*.ork);;Todos los archivos (*)",
        )
        if path:
            self.openrocket_selected.emit(path)

    def _choose_variant_openrocket(self, variant: str) -> None:
        description = "con canards" if variant == "with_canards" else "sin canards"
        path, _selected = QFileDialog.getOpenFileName(
            self,
            f"Elegir modelo OpenRocket {description}",
            "",
            "Proyectos OpenRocket (*.ork);;Todos los archivos (*)",
        )
        if not path:
            return
        if variant == "with_canards":
            self.with_openrocket_selected.emit(path)
        else:
            self.without_openrocket_selected.emit(path)

    def _select_simulation_mode(self, mode: str) -> None:
        if mode not in {"normal", "without_canards"}:
            raise ValueError(f"Modo de simulación desconocido: {mode}")
        normal = mode == "normal"
        with QSignalBlocker(self.normal_mode_button), QSignalBlocker(
            self.without_mode_button
        ):
            self.normal_mode_button.setChecked(normal)
            self.without_mode_button.setChecked(not normal)
        self.comparison_section.setVisible(not normal)
        if not normal:
            self.launch_section.set_expanded(False)
            self.climate_section.set_expanded(False)
            self.comparison_section.set_expanded(True)
            self._variant_selection_changed(self.comparison_panel.mode())
        else:
            self.launch_section.set_expanded(True)
            self._apply_variant_mode("with_canards")

    def _variant_selection_changed(self, mode: str) -> None:
        if self.normal_mode_button.isChecked():
            return
        self._apply_variant_mode(mode)

    def _apply_variant_mode(self, mode: str) -> None:
        labels = {
            "with_canards": "Simular con canards",
            "without_canards": "Simular sin canards",
            "compare": "Comparar ambos vuelos",
        }
        self.launch_button.setText(labels[mode])
        self.variant_mode_changed.emit(mode)

    def variant_selection(self) -> VariantSelection:
        if self.normal_mode_button.isChecked():
            return VariantSelection(True, False)
        return self.comparison_panel.selection()

    def set_variant_pair(self, pair: OpenRocketVariantPair) -> None:
        self.comparison_panel.set_pair(pair)
        self.set_rocket_mode("openrocket")

    def set_comparison_bundle(self, bundle: object) -> None:
        self.comparison_panel.set_bundle(bundle)
        if self.results_dialog.set_bundle(bundle):
            self.results_dialog.show_results()

    def clear_comparison_results(self) -> None:
        self.comparison_panel.clear_results()
        self.results_dialog.clear_results()

    def set_rocket_model(self, summary: str | None) -> None:
        self._has_custom_rocket = bool(summary)
        if summary:
            self.rocket_model_summary.setText(f"Modelo OpenRocket activo: {summary}")
            self.default_rocket_button.setEnabled(True)
        else:
            self.rocket_model_summary.setText("Modelo activo: Sultana del Norte (predeterminado).")
            self.default_rocket_button.setEnabled(False)

    def set_motor_performance(self, report: object | None, error: str = "") -> None:
        """Show equilibrium performance separately from the measured thrust curve."""
        if report is None:
            self.motor_performance.setText(f"RocketCEA: {error or 'no disponible'}")
            return
        mass_summary = ""
        if report.total_mass_kg is not None and report.inert_mass_kg is not None:
            mass_summary = (
                f"Masa total {report.total_mass_kg:.3f} kg · "
                f"carcasa/inertes {report.inert_mass_kg:.3f} kg.\n"
            )
        self.motor_performance.setText(
            mass_summary + f"CEA ideal: Isp {report.ideal_isp_s:.1f} s · c* {report.cstar_m_s:.0f} m/s · "
            f"Tc {report.chamber_temperature_k:.0f} K (Pc {report.chamber_pressure_pa / 1e6:.2f} MPa, Ae/At {report.expansion_ratio:.1f}).\n"
            f"{report.status}"
        )

    def set_rasp_motor_performance(self, motor: object) -> None:
        inert_mass = max(0.0, float(motor.total_mass_kg) - float(motor.propellant_mass_kg))
        self.motor_performance.setText(
            f"Curva .eng: impulso {motor.total_impulse_ns:.1f} N·s · empuje medio {motor.average_thrust_n:.1f} N · "
            f"pico {motor.peak_thrust_n:.1f} N · combustión {motor.burn_time_s:.3f} s · "
            f"propelente {motor.propellant_mass_kg:.3f} kg · carcasa/inertes {inert_mass:.3f} kg."
        )

    def set_environment(self, name: str, latitude: float, longitude: float, altitude: float, weather: object) -> None:
        # This is an internal synchronization after a weather request, not a
        # user change that should invalidate the newly loaded weather profile.
        with QSignalBlocker(self.latitude), QSignalBlocker(self.longitude):
            self.latitude.setValue(latitude)
            self.longitude.setValue(longitude)
        self.altitude.setValue(altitude)
        self.map.set_launch_site(latitude, longitude, name)
        wind = weather.mean_wind_enu_mps
        self.weather_summary.setText(
            f"{name}\n{weather.source}: {weather.surface_temperature_k - 273.15:.1f} °C, "
            f"{weather.surface_pressure_pa:.0f} Pa, viento ENU ({wind[0]:.1f}, {wind[1]:.1f}, {wind[2]:.1f}) m/s, lluvia {weather.rain_rate_mm_h:.1f} mm/h"
        )
        self.status.setText("Clima cargado; la simulación usará estas condiciones horarias.")

    def _emit_launch(self) -> None:
        self.map.set_launch_site(self.latitude.value(), self.longitude.value(), self.location_query.text())
        self.launch_requested.emit(self.latitude.value(), self.longitude.value(), self.altitude.value(), self.request_prediction.isChecked())

    def set_busy(self, busy: bool, message: str | None = None) -> None:
        self.launch_button.setEnabled(not busy and self._environment_ready()); self.weather_button.setEnabled(not busy)
        self.normal_mode_button.setEnabled(not busy); self.without_mode_button.setEnabled(not busy)
        self.rocket_model_button.setEnabled(not busy); self.default_rocket_button.setEnabled(not busy and self._has_custom_rocket)
        self.monte_carlo_button.setEnabled(not busy and self._has_nominal_result)
        self.calculate_dispersion.setEnabled(not busy); self.monte_carlo_runs.setEnabled(not busy)
        self.wind_sigma.setEnabled(not busy); self.dispersion_warning_distance.setEnabled(not busy)
        self.comparison_panel.set_busy(busy)
        if message: self.status.setText(message)

    def set_weather_ready(self, ready: bool, description: str | None = None) -> None:
        self._weather_ready = ready
        self.launch_button.setEnabled(self._environment_ready())
        if description:
            self.weather_context.setText(description)

    def mark_weather_stale(self) -> None:
        self._weather_ready = False
        self.launch_button.setEnabled(False)
        self.weather_context.setText("Clima desactualizado: cambia de punto, fecha u hora; vuelve a cargar mapa y clima.")

    def current_selection(self) -> tuple[float, float, object]:
        return self.latitude.value(), self.longitude.value(), QDateTime(self.date.date(), self.time.time()).toPython()

    def wind_uncertainty_mps(self) -> float:
        return self.wind_sigma.value()

    def wide_dispersion_limit_m(self) -> float:
        return self.dispersion_warning_distance.value()

    def dispersion_requested(self) -> bool:
        return self.calculate_dispersion.isChecked()

    def selected_monte_carlo_runs(self) -> int:
        return int(self.monte_carlo_runs.currentData())

    def set_nominal_result_available(self, available: bool) -> None:
        self._has_nominal_result = available
        self.monte_carlo_button.setEnabled(available)

    def set_animation_available(self, available: bool) -> None:
        self.play_button.setEnabled(available)
        self.playback_speed.setEnabled(available)
        self.center_button.setEnabled(available)
        if not available:
            self.play_button.setChecked(False)

    def set_flight_duration(self, duration_s: float) -> None:
        self.duration_result.setText(f"{duration_s:.2f} s (despegue a aterrizaje)")

    def set_monte_carlo_summary(self, summary: object) -> None:
        east, north = summary.landing_center_enu_m
        major, minor, heading = summary.landing_semi_axes_95_m
        low, high = summary.apogee_p95_m
        descent_low, descent_high = summary.descent_time_p95_s
        self.monte_carlo_summary.setText(
            f"{summary.runs} corridas · apogeo 95%: {low:.0f}–{high:.0f} m · aterrizaje ENU: ({east:.0f}, {north:.0f}) m · "
            f"{ellipse_dimensions_label(summary.landing_semi_axes_95_m)}; {heading:.0f}° · "
            f"descenso: {descent_low:.0f}–{descent_high:.0f} s · causa principal: {summary.primary_dispersion_cause}."
        )

    def set_paired_monte_carlo_summary(self, summary: object) -> None:
        def line(label: str, item: object) -> str:
            east, north = item.landing_center_enu_m
            major, minor, heading = item.landing_semi_axes_95_m
            low, high = item.apogee_p95_m
            return (
                f"{label}: apogeo 95% {low:.0f}–{high:.0f} m · centro ENU "
                f"({east:.0f}, {north:.0f}) m · semiejes {major:.0f} × "
                f"{minor:.0f} m · {heading:.0f}°"
            )

        self.monte_carlo_summary.setText(
            f"{summary.valid_pairs}/{summary.requested_pairs} pares válidos · "
            f"misma perturbación por par\n"
            + line("🟠 Con canards", summary.with_canards)
            + "\n"
            + line("🔵 Sin canards", summary.without_canards)
        )

    def clear_monte_carlo_summary(self) -> None:
        self.monte_carlo_summary.setText("Riesgo: ejecuta Monte Carlo para obtener intervalo y elipse de aterrizaje.")

    def _emit_animation_speed(self) -> None:
        self.animation_speed_requested.emit(int(self.playback_speed.currentData()))

    def set_animation_speed(self, multiplier: int) -> None:
        index = self.playback_speed.findData(multiplier)
        if index >= 0 and index != self.playback_speed.currentIndex():
            self.playback_speed.blockSignals(True)
            self.playback_speed.setCurrentIndex(index)
            self.playback_speed.blockSignals(False)
