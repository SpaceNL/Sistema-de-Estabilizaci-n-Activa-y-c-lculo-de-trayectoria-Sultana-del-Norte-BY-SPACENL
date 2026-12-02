from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QWidget

from app.services.openrocket import load_openrocket_project
from app.services.openrocket_compatibility import build_import_report
from app.ui.openrocket_import_dialog import OpenRocketImportDialog
from app.ui import simulator_tab
from app import main as main_module


FIXTURES = Path(__file__).parent / "fixtures"


class _MapStub(QWidget):
    location_selected = Signal(float, float)

    def set_launch_site(self, latitude: float, longitude: float, name: str = "") -> None:
        self.launch_site = (latitude, longitude, name)


class _ViewportStub(QWidget):
    pass


def _make_tab(monkeypatch) -> simulator_tab.SimulatorTab:
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(simulator_tab, "MapWidget", _MapStub)
    monkeypatch.setattr(simulator_tab, "RocketViewport", _ViewportStub)
    return simulator_tab.SimulatorTab()


def test_openrocket_controls_default_to_current_weather(monkeypatch) -> None:
    tab = _make_tab(monkeypatch)

    assert tab.rocket_mode_selector.currentData() == "normal"
    assert tab.environment_source_selector.currentData() == "current"
    assert not tab.environment_source_selector.isEnabled()


def test_openrocket_dependencies_enable_reference_and_motor(monkeypatch) -> None:
    tab = _make_tab(monkeypatch)
    tab.set_motor_options([("knsb_20cm", "KNSB 20 cm")], "knsb_20cm")
    tab.set_openrocket_dependencies(
        reference_available=True,
        motor_option=("openrocket:h115dm", "AeroTech H115DM · .eng"),
    )

    assert tab.environment_source_selector.isEnabled()
    assert tab.motor_selector.findData("openrocket:h115dm") >= 0


def test_import_dialog_renders_all_five_report_columns() -> None:
    QApplication.instance() or QApplication([])
    project = load_openrocket_project(FIXTURES / "aefcsefef.ork")
    rows = build_import_report(
        project,
        rasp_motor=None,
        motor_id="knsb_20cm",
        environment_source="current",
    )
    dialog = OpenRocketImportDialog(project, rows, None)

    assert dialog.table.columnCount() == 5
    assert [dialog.table.horizontalHeaderItem(index).text() for index in range(5)] == [
        "Parámetro",
        "OpenRocket",
        "Valor utilizado",
        "Estado",
        "Explicación",
    ]


def test_mode_motor_and_environment_transitions_invalidate_result(monkeypatch) -> None:
    invalidations: list[str] = []

    class _Status:
        def setText(self, _text: str) -> None:
            pass

    simulator = SimpleNamespace(
        status=_Status(),
        motor_selector=SimpleNamespace(currentText=lambda: "KNSB 20 cm"),
        select_motor=lambda _identifier: None,
        set_motor_performance=lambda _report, *_args: None,
        set_rasp_motor_performance=lambda _motor: None,
        set_rocket_mode=lambda _mode: None,
        set_environment_source=lambda _source: None,
        set_weather_ready=lambda *_args: None,
    )
    window = SimpleNamespace(
        _selected_motor_id="knsb_20cm",
        _rocket_mode="normal",
        _environment_source="current",
        _openrocket_project=None,
        _openrocket_motor=None,
        _weather_context=None,
        _weather_profile=None,
        simulator=simulator,
        cfd=SimpleNamespace(set_scenario=lambda _scenario: None),
        _load_active_scenario=lambda: object(),
        _invalidate_vehicle_result=lambda: invalidations.append("invalidated"),
    )
    monkeypatch.setattr(
        main_module,
        "rocketcea_motor_report",
        lambda *_args: SimpleNamespace(ideal_isp_s=220.0),
    )

    main_module.MainWindow._select_motor(window, "knsb_20cm")
    main_module.MainWindow._select_rocket_mode(window, "normal")
    main_module.MainWindow._select_environment_source(window, "current")

    assert invalidations == ["invalidated", "invalidated", "invalidated"]
