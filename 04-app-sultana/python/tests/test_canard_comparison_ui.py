from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QScrollArea, QWidget

from app.services.canard_comparison import VariantSelection
from app.services.openrocket import default_variant_paths
from app.services.openrocket_variants import (
    build_variant_pair_report,
    load_variant_pair,
)
from app.ui.canard_comparison_panel import CanardComparisonPanel
from app.ui.openrocket_variant_dialog import OpenRocketVariantDialog
from app.ui import simulator_tab


ROOT = Path(__file__).resolve().parents[2]


class _MapStub(QWidget):
    location_selected = Signal(float, float)

    def set_launch_site(self, latitude: float, longitude: float, name: str = "") -> None:
        self.launch_site = (latitude, longitude, name)


class _ViewportStub(QWidget):
    pass


def _make_tab(monkeypatch) -> simulator_tab.SimulatorTab:
    monkeypatch.setattr(simulator_tab, "MapWidget", _MapStub)
    monkeypatch.setattr(simulator_tab, "RocketViewport", _ViewportStub)
    return simulator_tab.SimulatorTab()


def test_without_canards_panel_offers_single_or_comparison_mode(qtbot) -> None:
    panel = CanardComparisonPanel()
    qtbot.addWidget(panel)

    assert panel.selection() == VariantSelection(False, True)
    assert panel.mode() == "without_canards"
    panel.compare_checkbox.setChecked(True)
    assert panel.mode() == "compare"
    panel.compare_checkbox.setChecked(False)
    assert panel.selection() == VariantSelection(False, True)


def test_mode_selectors_hide_and_reveal_without_canards_options(
    monkeypatch, qtbot
) -> None:
    tab = _make_tab(monkeypatch)
    qtbot.addWidget(tab)

    assert tab.normal_mode_button.isChecked()
    assert tab.comparison_section.isHidden()
    assert tab.variant_selection() == VariantSelection(True, False)

    qtbot.mouseClick(tab.without_mode_button, Qt.MouseButton.LeftButton)
    assert tab.without_mode_button.isChecked()
    assert not tab.comparison_section.isHidden()
    assert tab.launch_section.content_widget.isHidden()
    assert tab.climate_section.content_widget.isHidden()
    assert tab.variant_selection() == VariantSelection(False, True)
    assert tab.launch_button.text() == "Simulate without canards"

    tab.comparison_panel.compare_checkbox.setChecked(True)
    assert tab.variant_selection() == VariantSelection(True, True)
    assert tab.launch_button.text() == "Compare both flights"

    qtbot.mouseClick(tab.normal_mode_button, Qt.MouseButton.LeftButton)
    assert tab.comparison_section.isHidden()
    assert not tab.launch_section.content_widget.isHidden()
    assert tab.variant_selection() == VariantSelection(True, False)
    assert tab.launch_button.text() == "Simulate with canards"


def test_sidebar_scrolls_and_each_card_can_be_folded(monkeypatch, qtbot) -> None:
    tab = _make_tab(monkeypatch)
    qtbot.addWidget(tab)

    assert isinstance(tab.sidebar_scroll, QScrollArea)
    assert tab.sidebar_widget.minimumWidth() >= 460
    for section in (tab.launch_section, tab.climate_section):
        assert not section.content_widget.isHidden()
        qtbot.mouseClick(section.toggle_button, Qt.MouseButton.LeftButton)
        assert section.content_widget.isHidden()
        qtbot.mouseClick(section.toggle_button, Qt.MouseButton.LeftButton)
        assert not section.content_widget.isHidden()


def test_pair_dialog_has_five_columns_and_ignored_flightdata(qtbot) -> None:
    pair = load_variant_pair(*default_variant_paths(ROOT))
    dialog = OpenRocketVariantDialog(pair, build_variant_pair_report(pair))
    qtbot.addWidget(dialog)

    assert dialog.table.columnCount() == 5
    assert dialog.table.horizontalHeaderItem(4).text() == "Uso en Sultana"
    assert any(
        dialog.table.item(row, 3).text() == "ignorado"
        for row in range(dialog.table.rowCount())
    )
    assert pair.with_sha256[:12] in dialog.file_summary.text()
    assert pair.without_sha256[:12] in dialog.file_summary.text()


def test_comparison_results_open_in_a_reusable_floating_window(
    monkeypatch, qtbot
) -> None:
    from app.services.canard_comparison import build_run_bundle
    from test_canard_comparison import fake_result

    pair = load_variant_pair(*default_variant_paths(ROOT))
    tab = _make_tab(monkeypatch)
    qtbot.addWidget(tab)
    tab.show()
    tab.set_variant_pair(pair)
    tab.set_comparison_bundle(
        build_run_bundle(fake_result(120.0), fake_result(100.0), common_inputs={})
    )

    assert "sultana_with_canards.ork" in tab.comparison_panel.with_summary.text()
    assert "sultana_without_canards.ork" in tab.comparison_panel.without_summary.text()
    assert not tab.results_dialog.isModal()
    assert not tab.results_dialog.isHidden()
    assert tab.results_dialog.table.rowCount() == 6
    assert tab.results_dialog.table.columnCount() == 5
    assert (
        tab.results_dialog.table.item(0, 3).toolTip()
        == "Difference = with canards − without canards"
    )

    tab.results_dialog.hide()
    qtbot.mouseClick(tab.without_mode_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(
        tab.comparison_panel.results_button, Qt.MouseButton.LeftButton
    )
    assert not tab.results_dialog.isHidden()


def test_single_flight_does_not_open_comparison_results(monkeypatch, qtbot) -> None:
    from app.services.canard_comparison import build_run_bundle
    from test_canard_comparison import fake_result

    tab = _make_tab(monkeypatch)
    qtbot.addWidget(tab)
    tab.set_comparison_bundle(
        build_run_bundle(fake_result(120.0), None, common_inputs={})
    )

    assert tab.results_dialog.isHidden()
    assert not tab.comparison_panel.results_button.isEnabled()
