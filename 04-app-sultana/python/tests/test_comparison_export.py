from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.canard_comparison import (
    build_run_bundle,
    build_variant_configs,
    compose_variant_scenarios,
)
from app.services.config_loader import load_scenario
from app.services.exporter import export_comparison
from app.services.openrocket import default_variant_paths
from app.services.openrocket_variants import load_variant_pair
from app.services.weather import WeatherProfile
from app.main import SPACE_NL_STYLE
from app.ui.telemetry_tab import TelemetryTab
from PySide6.QtWidgets import QPushButton


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def comparison_bundle():
    import sultana_core

    pair = load_variant_pair(*default_variant_paths(ROOT))
    scenarios = compose_variant_scenarios(
        load_scenario(
            ROOT / "configs/vehicle/sultana_4canard.yaml",
            ROOT / "configs/environments/guadalupe_example.yaml",
        ),
        pair,
        selected_motor_id="knsb_20cm",
        rasp_motor=None,
    )
    configs = build_variant_configs(
        scenarios,
        duration_s=0.25,
        request_prediction=False,
        weather_profile=WeatherProfile(
            "test-current", 298.15, 95_400.0, 0.006, (2.0, -1.0, 0.0), 0.0, {}
        ),
        launch_site=(25.681, -100.311, 537.0),
        openrocket_profile=None,
    )
    return build_run_bundle(
        sultana_core.run_simulation(configs.with_canards),
        sultana_core.run_simulation(configs.without_canards),
        common_inputs={
            "common_fingerprint": configs.common_fingerprint,
            "flightdata_policy": "ignored",
        },
    )


def test_comparison_export_writes_two_telemetry_files_and_delta_table(
    tmp_path: Path, comparison_bundle
) -> None:
    outputs = export_comparison(
        comparison_bundle,
        tmp_path,
        {
            "flightdata_policy": "ignored",
            "common_inputs": comparison_bundle.common_inputs,
            "openrocket_import": {"reference_metrics": {"apogee_m": 872.0}},
        },
    )

    assert outputs["with_canards_csv"].is_file()
    assert outputs["without_canards_csv"].is_file()
    assert outputs["comparison_csv"].is_file()
    manifest = json.loads(outputs["manifest"].read_text(encoding="utf-8"))
    assert manifest["flightdata_policy"] == "ignored"
    assert manifest["flightdata_used"] is False
    assert "reference_metrics" not in manifest.get("openrocket_import", {})
    assert manifest["variants"] == ["with_canards", "without_canards"]
    assert len(manifest["metric_comparison"]) == 6


def test_without_canards_detail_labels_system_as_absent(
    qtbot, comparison_bundle
) -> None:
    tab = TelemetryTab()
    qtbot.addWidget(tab)

    tab.set_result(
        comparison_bundle.without_canards,
        variant="without_canards",
        canards_present=False,
    )

    assert "without canards" in tab.canard_plot.titleLabel.text.lower()
    assert "absent" in tab.current_values.text().lower()
    assert "not installed" in tab.math.toPlainText().lower()
    assert "PID: u =" not in tab.math.toPlainText()
    assert "Canard 1=" not in tab.math.toPlainText()


def test_telemetry_export_bar_fits_a_scaled_1080p_workspace(qtbot) -> None:
    tab = TelemetryTab()
    qtbot.addWidget(tab)
    tab.setStyleSheet(SPACE_NL_STYLE)
    tab.resize(1536, 824)
    tab.show()
    qtbot.wait(50)

    export_button = next(
        button
        for button in tab.findChildren(QPushButton)
        if button.text() == "Export CSV/Parquet"
    )
    bottom = export_button.mapTo(tab, export_button.rect().bottomRight()).y()

    assert tab.minimumSizeHint().height() <= 824
    assert tab.height() == 824
    assert bottom <= 824
