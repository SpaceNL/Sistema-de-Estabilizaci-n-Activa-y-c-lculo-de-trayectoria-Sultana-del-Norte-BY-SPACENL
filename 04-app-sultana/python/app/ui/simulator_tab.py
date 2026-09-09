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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)

        sidebar = QWidget(self)
        self.sidebar_widget = sidebar
        sidebar.setMinimumWidth(480)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(6)

        mode_group = QGroupBox("Simulation mode", sidebar)
        mode_layout = QHBoxLayout(mode_group)
        self.normal_mode_button = QPushButton("Normal simulation")
        self.without_mode_button = QPushButton("Simulate without canards")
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
        self.location_query = QLineEdit("Guadalupe, Nuevo León, Mexico")
        now = QDateTime.currentDateTime()
        self.date = QDateEdit(now.date())
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.date.setCalendarPopup(True)
        self.time = QTimeEdit(now.time())
        self.time.setDisplayFormat("HH:mm")
        self.latitude, self.longitude, self.altitude = self._spin(25.681, -90, 90), self._spin(-100.311, -180, 180), self._spin(500.0, -500, 9000)
        self.rocket_mode_selector = QComboBox()
        self.rocket_mode_selector.addItem("Normal · Sultana del Norte", "normal")
        self.rocket_mode_selector.addItem("OpenRocket · 6-DoF core", "openrocket")
        self.rocket_mode_selector.currentIndexChanged.connect(self._emit_rocket_mode_changed)
        self.environment_source_selector = QComboBox()
        self.environment_source_selector.addItem("Current climate of the map", "current")
        self.environment_source_selector.addItem("Condiciones de referencia OpenRocket", "openrocket")
        self.environment_source_selector.setEnabled(False)
        self.environment_source_selector.currentIndexChanged.connect(self._emit_environment_source_changed)
        self.configuration_mode_summary = QLabel("Normal configuration · current climate of the map.")
        self.configuration_mode_summary.setWordWrap(True)
        self.motor_selector = QComboBox()
        self.motor_selector.setEnabled(False)
        self.motor_selector.currentIndexChanged.connect(self._emit_motor_selected)
        self.motor_performance = QLabel("Rocket CEA: to be evaluated by the selected engine.")
        self.motor_performance.setWordWrap(True)
        self.rocket_model_button = QPushButton("Using another rocket model...")
        self.rocket_model_button.setToolTip("It imports mass, CG, geometry, aerodynamic and recovery from a .ork. file.")
        self.rocket_model_button.clicked.connect(self._choose_openrocket)
        self.default_rocket_button = QPushButton("Usar Sultana")
        self.default_rocket_button.setEnabled(False)
        self._has_custom_rocket = False
        self.default_rocket_button.clicked.connect(self.default_rocket_requested.emit)
        rocket_buttons = QWidget(); rocket_buttons_layout = QHBoxLayout(rocket_buttons)
        rocket_buttons_layout.setContentsMargins(0, 0, 0, 0)
        rocket_buttons_layout.addWidget(self.rocket_model_button, 1); rocket_buttons_layout.addWidget(self.default_rocket_button)
        self.rocket_model_summary = QLabel("Active model: Northern Sultana (default).")
        self.rocket_model_summary.setWordWrap(True)
        self.duration_result = QLabel("Calculated from liftoff to landing")
        form.addRow(help_label("Location", "Launch site used for map, relief and weather consultation."), self.location_query)
        form.addRow(help_label("Fecha local", "Local date used to request the weather conditions."), self.date)
        form.addRow(help_label("Hora local", "Local time of launch; changes climate, wind and air density."), self.time)
        form.addRow(help_label("Latitud (°)", "Coordenada norte/sur del sitio de lanzamiento."), self.latitude)
        form.addRow(help_label("Longitud (°)", "Coordenada este/oeste del sitio de lanzamiento."), self.longitude)
        form.addRow(help_label("MSL altitude (m)", "Altitude above mean sea level; it influences pressure and density."), self.altitude)
        form.addRow(help_label("Flight duration", "Calculated from liftoff to landing."), self.duration_result)
        form.addRow(help_label("Rocket mode", "Alterna between the Sultana model and the imported fuselage of OpenRocket using the same 6-DoF core."), self.rocket_mode_selector)
        form.addRow(help_label("Environment", "Use the current climate of the map by default; optionally reproduces the conditions saved in OpenRocket."), self.environment_source_selector)
        form.addRow(help_label("Engine", "Engine and push curve used by the 6-DoF simulation."), self.motor_selector)
        form.addRow(help_label("RocketCEA", "Estimated ideal performance of the camera and nozzle; does not replace the measured push curve."), self.motor_performance)
        form.addRow(help_label("Rocket model", "Optional: use the OpenRocket fuselage and physical properties. The .ork engine is always ignored."), rocket_buttons)
        form.addRow("", self.rocket_model_summary)
        form.addRow("", self.configuration_mode_summary)

        launch_content = QWidget(scroll_contents)
        launch_content.setLayout(form)
        self.launch_section = CollapsibleSection(
            "Launch and environment", launch_content, expanded=True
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
            "Physical comparison of canards",
            self.comparison_panel,
            expanded=True,
        )
        self.comparison_section.hide()
        controls.addWidget(self.comparison_section)

        climate_content = QWidget(scroll_contents)
        climate_layout = QVBoxLayout(climate_content)
        climate_layout.setContentsMargins(8, 4, 8, 8)
        self.weather_button = QPushButton("Load map and climate")
        self.weather_button.clicked.connect(self._emit_environment_request)
        climate_layout.addWidget(self.weather_button)
        self.weather_summary = QLabel("Local profile: no weather consultation yet.")
        self.weather_summary.setWordWrap(True)
        climate_layout.addWidget(self.weather_summary)
        self.weather_context = QLabel("Applied climate: none; load map and climate before launching.")
        self.weather_context.setWordWrap(True)
        climate_layout.addWidget(self.weather_context)

        self.play_button = QPushButton("Play 3D animation")
        self.play_button.setCheckable(True)
        self.play_button.setEnabled(False)
        self.play_button.toggled.connect(self.animation_requested.emit)
        self.playback_speed = QComboBox()
        for multiplier in (1, 2, 4):
            self.playback_speed.addItem(f"Velocity {multiplier}×", multiplier)
        self.playback_speed.currentIndexChanged.connect(self._emit_animation_speed)
        self.playback_speed.setEnabled(False)
        play_controls = QHBoxLayout()
        play_controls.addWidget(self.play_button, 1)
        play_controls.addWidget(self.playback_speed)
        climate_layout.addLayout(play_controls)
        self.center_button = QPushButton("Focus on rocket")
        self.center_button.setEnabled(False)
        self.center_button.clicked.connect(self.center_requested.emit)
        climate_layout.addWidget(self.center_button)

        self.calculate_dispersion = QCheckBox("Calculate landing dispersion")
        self.calculate_dispersion.setChecked(True)
        dispersion_toggle = QHBoxLayout(); dispersion_toggle.addWidget(self.calculate_dispersion); dispersion_toggle.addWidget(HelpButton("It activates the statistical analysis of the landing point after the nominal trajectory.")); dispersion_toggle.addStretch(1)
        climate_layout.addLayout(dispersion_toggle)
        self.wind_sigma = self._spin(1.5, 0.0, 25.0); self.wind_sigma.setDecimals(2); self.wind_sigma.setSuffix(" m/s")
        climate_layout.addWidget(help_label("Wind uncertainty (h2)", "Standard wind deviation in Monte Carlo; increased expected dispersion.")); climate_layout.addWidget(self.wind_sigma)
        self.dispersion_warning_distance = self._spin(1000.0, 10.0, 20000.0); self.dispersion_warning_distance.setDecimals(0); self.dispersion_warning_distance.setSuffix(" m")
        climate_layout.addWidget(help_label("Warn if semiaxis exceeds", "Safety threshold for warning when the landing ellipse is too large.")); climate_layout.addWidget(self.dispersion_warning_distance)
        monte_carlo_row = QHBoxLayout()
        self.monte_carlo_runs = QComboBox()
        for runs in (100, 250, 500, 1000):
            self.monte_carlo_runs.addItem(f"{runs} corridas", runs)
        self.monte_carlo_button = QPushButton("Recalculating dispersion")
        self.monte_carlo_button.setToolTip("Repeat the dispersion analysis with the last nominal path.")
        self.monte_carlo_button.setEnabled(False)
        self._has_nominal_result = False
        self.monte_carlo_button.clicked.connect(lambda: self.monte_carlo_requested.emit(self.selected_monte_carlo_runs()))
        monte_carlo_row.addWidget(self.monte_carlo_runs); monte_carlo_row.addWidget(HelpButton("Number of random trajectories used to estimate uncertainty and landing ellipse.")); monte_carlo_row.addWidget(self.monte_carlo_button)
        climate_layout.addLayout(monte_carlo_row)
        self.monte_carlo_summary = QLabel("Risk: run Monte Carlo to obtain the landing interval and ellipse.")
        self.monte_carlo_summary.setWordWrap(True); climate_layout.addWidget(self.monte_carlo_summary)
        self.request_prediction = QPushButton("Request flight prediction")
        self.request_prediction.setCheckable(True); climate_layout.addWidget(self.request_prediction)

        self.climate_section = CollapsibleSection(
            "Climate, dispersion and reproduction",
            climate_content,
            expanded=True,
        )
        controls.addWidget(self.climate_section)
        controls.addStretch(1)
        self.sidebar_scroll.setWidget(scroll_contents)
        sidebar_layout.addWidget(self.sidebar_scroll, 1)

        self.status = QLabel("Ready: select site, date / time and load the climate.")
        self.status.setWordWrap(True); sidebar_layout.addWidget(self.status)
        self.launch_button = QPushButton("Simulate with canards")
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
        attach_help(self.map, "Interactive map to select the launch site and update coordinates.")
        attach_help(self.viewport, "3D view of the rocket's trajectory, orientation and environment.")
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
        self.location_query.setText(f"Point selected: {latitude:.5f}, {longitude:.5f}")
        self.status.setText("Location taken from the map. The altitude will be updated when loading the relief and climate.")
        self.map.set_launch_site(latitude, longitude, "site chosen on the map")

    def update_map_reference(self, latitude: float, longitude: float, altitude_msl: float) -> None:
        """Reflect a pan/zoom destination without recentering the interactive map."""
        self.latitude.setValue(latitude); self.longitude.setValue(longitude); self.altitude.setValue(altitude_msl)
        self.location_query.setText(f"Point selected: {latitude:.5f}, {longitude:.5f}")
        self.status.setText("3D map and altitude MSL updated for this point. Resimulate to recalculate the path.")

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
            text = "OpenRocket Reproduction: fuselage ORK, curva .eng y condiciones de referencia."
        elif mode == "openrocket" and not str(motor).startswith("openrocket:"):
            text = "Hybrid configuration: OpenRocket fuselage with local engine KNSB."
        elif mode == "openrocket":
            text = "OpenRocket with current climate of the map."
        else:
            text = "Normal configuration · current climate of the map."
        self.configuration_mode_summary.setText(text)

    def _choose_openrocket(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Use another rocket model", "", "OpenRocket projects (* .ork); All files (*)",
        )
        if path:
            self.openrocket_selected.emit(path)

    def _choose_variant_openrocket(self, variant: str) -> None:
        description = "with canards" if variant == "with_canards" else "without canards"
        path, _selected = QFileDialog.getOpenFileName(
            self,
            f"Choose OpenRocket model {description}",
            "",
            "OpenRocket projects (* .ork); All files (*)",
        )
        if not path:
            return
        if variant == "with_canards":
            self.with_openrocket_selected.emit(path)
        else:
            self.without_openrocket_selected.emit(path)

    def _select_simulation_mode(self, mode: str) -> None:
        if mode not in {"normal", "without_canards"}:
            raise ValueError(f"Unknown simulation mode: {mode}")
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
            "with_canards": "Simulate with canards",
            "without_canards": "Simulate without canards",
            "compare": "Compare both flights",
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
            self.rocket_model_summary.setText(f"Active OpenRocket model: {summary}")
            self.default_rocket_button.setEnabled(True)
        else:
            self.rocket_model_summary.setText("Active model: Northern Sultana (default).")
            self.default_rocket_button.setEnabled(False)

    def set_motor_performance(self, report: object | None, error: str = "") -> None:
        """Show equilibrium performance separately from the measured thrust curve."""
        if report is None:
            self.motor_performance.setText(f"RocketCEA: {error or 'not available'}")
            return
        self.motor_performance.setText(
            f"CEA ideal: Isp {report.ideal_isp_s:.1f} s · c* {report.cstar_m_s:.0f} m/s · "
            f"Tc {report.chamber_temperature_k:.0f} K (Pc {report.chamber_pressure_pa / 1e6:.2f} MPa, Ae/At {report.expansion_ratio:.1f}).\n"
            f"{report.status}"
        )

    def set_rasp_motor_performance(self, motor: object) -> None:
        inert_mass = max(0.0, float(motor.total_mass_kg) - float(motor.propellant_mass_kg))
        self.motor_performance.setText(
            f"Curva .eng: impulso {motor.total_impulse_ns:.1f} N·s · empuje medio {motor.average_thrust_n:.1f} N · "
            f"pico {motor.peak_thrust_n:.1f} N · combustion {motor.burn_time_s:.3f} s · "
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
            f"{weather.surface_pressure_pa:.0f} Pa, wind ENU ({wind[0]:.1f}, {wind[1]:.1f}, {wind[2]:.1f}) m / s, rain {weather.rain_rate_mm_h:.1f} mm/h"
        )
        self.status.setText("A loaded climate; the simulation will use these time conditions.")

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
        self.weather_context.setText("Unupdated climate: change point, date or time; reload map and climate.")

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
        self.duration_result.setText(f"{duration_s:.2f} s (liftoff to landing)")

    def set_monte_carlo_summary(self, summary: object) -> None:
        east, north = summary.landing_center_enu_m
        major, minor, heading = summary.landing_semi_axes_95_m
        low, high = summary.apogee_p95_m
        descent_low, descent_high = summary.descent_time_p95_s
        self.monte_carlo_summary.setText(
            f"{summary.runs} runs · 95% apogee: {low:.0f}–{high:.0f} m · ENU landing: ({east:.0f}, {north:.0f}) m · "
            f"{ellipse_dimensions_label(summary.landing_semi_axes_95_m)}; {heading:.0f}° · "
            f"decrease: {descent_low:.0f}–{descent_high:.0f} s · causa principal: {summary.primary_dispersion_cause}."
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
            f"{summary.valid_pairs}/{summary.requested_pairs} valid pairs · "
            f"same torque disturbance\n"
            + line("- With canards", summary.with_canards)
            + "\n"
            + line("- No canards.", summary.without_canards)
        )

    def clear_monte_carlo_summary(self) -> None:
        self.monte_carlo_summary.setText("Risk: run Monte Carlo to obtain the landing interval and ellipse.")

    def _emit_animation_speed(self) -> None:
        self.animation_speed_requested.emit(int(self.playback_speed.currentData()))

    def set_animation_speed(self, multiplier: int) -> None:
        index = self.playback_speed.findData(multiplier)
        if index >= 0 and index != self.playback_speed.currentIndex():
            self.playback_speed.blockSignals(True)
            self.playback_speed.setCurrentIndex(index)
            self.playback_speed.blockSignals(False)
