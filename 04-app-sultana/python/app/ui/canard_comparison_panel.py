from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.services.canard_comparison import (
    CanardRunBundle,
    VariantSelection,
)
from app.services.openrocket_variants import OpenRocketVariantPair


class CanardComparisonPanel(QGroupBox):
    variant_selection_changed = Signal(str)
    with_model_requested = Signal()
    without_model_requested = Signal()
    report_requested = Signal()
    results_requested = Signal()
    detail_variant_changed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__("", parent)
        self.setFlat(True)
        root = QVBoxLayout(self)
        explanation = QLabel(
            "El cohete sin canards se recalcula físicamente sin sus superficies, "
            "servos ni corrección. Activa la comparación para ejecutar también "
            "la simulación normal con el mismo clima, motor y sitio."
        )
        explanation.setWordWrap(True)
        root.addWidget(explanation)

        self.compare_checkbox = QCheckBox(
            "Comparar también con la simulación normal"
        )
        root.addWidget(self.compare_checkbox)

        files = QGridLayout()
        self.with_file_button = QPushButton("Elegir archivo con canards…")
        self.without_file_button = QPushButton("Elegir archivo sin canards…")
        self.with_summary = QLabel("Con canards: archivo pendiente")
        self.without_summary = QLabel("Sin canards: archivo pendiente")
        self.with_summary.setWordWrap(True)
        self.without_summary.setWordWrap(True)
        files.addWidget(self.with_file_button, 0, 0)
        files.addWidget(self.with_summary, 0, 1)
        files.addWidget(self.without_file_button, 1, 0)
        files.addWidget(self.without_summary, 1, 1)
        files.setColumnStretch(1, 1)
        root.addLayout(files)

        detail_row = QHBoxLayout()
        self.report_button = QPushButton("Ver informe…")
        self.report_button.setEnabled(False)
        self.results_button = QPushButton("Ver resultados…")
        self.results_button.setEnabled(False)
        self.detail_selector = QComboBox()
        self.detail_selector.addItem("Detalle: con canards", "with_canards")
        self.detail_selector.addItem("Detalle: sin canards", "without_canards")
        detail_row.addWidget(self.report_button)
        detail_row.addWidget(self.results_button)
        detail_row.addStretch(1)
        detail_row.addWidget(QLabel("Mostrar en detalle"))
        detail_row.addWidget(self.detail_selector)
        root.addLayout(detail_row)

        self._pair: OpenRocketVariantPair | None = None
        self._has_results = False
        self.compare_checkbox.toggled.connect(self._selection_toggled)
        self.with_file_button.clicked.connect(self.with_model_requested.emit)
        self.without_file_button.clicked.connect(self.without_model_requested.emit)
        self.report_button.clicked.connect(self.report_requested.emit)
        self.results_button.clicked.connect(self.results_requested.emit)
        self.detail_selector.currentIndexChanged.connect(
            self._emit_detail_variant_changed
        )

    def selection(self) -> VariantSelection:
        return VariantSelection(self.compare_checkbox.isChecked(), True)

    def mode(self) -> str:
        selection = self.selection()
        if selection.with_canards and selection.without_canards:
            return "compare"
        return "with_canards" if selection.with_canards else "without_canards"

    def set_selection(self, selection: VariantSelection) -> None:
        selection.keys()
        with QSignalBlocker(self.compare_checkbox):
            self.compare_checkbox.setChecked(
                selection.with_canards and selection.without_canards
            )
        self.variant_selection_changed.emit(self.mode())

    def _selection_toggled(self, _checked: bool) -> None:
        self.variant_selection_changed.emit(self.mode())

    def _emit_detail_variant_changed(self, _index: int) -> None:
        key = self.detail_selector.currentData()
        if key:
            self.detail_variant_changed.emit(str(key))

    def set_pair(self, pair: OpenRocketVariantPair) -> None:
        self._pair = pair
        with_model = pair.with_canards.model
        without_model = pair.without_canards.model
        self.with_summary.setText(
            f"{with_model.source_path.name} · masa seca {with_model.dry_mass_kg:.3f} kg · "
            f"CG {with_model.cg_dry_m:.3f} m"
        )
        self.without_summary.setText(
            f"{without_model.source_path.name} · masa seca {without_model.dry_mass_kg:.3f} kg · "
            f"CG {without_model.cg_dry_m:.3f} m"
        )
        self.report_button.setEnabled(True)

    def set_bundle(self, bundle: CanardRunBundle) -> None:
        self._has_results = bool(bundle.metrics)
        self.results_button.setEnabled(self._has_results)

    def clear_results(self) -> None:
        self._has_results = False
        self.results_button.setEnabled(False)

    def set_busy(self, busy: bool) -> None:
        for widget in (
            self.compare_checkbox,
            self.with_file_button,
            self.without_file_button,
            self.detail_selector,
        ):
            widget.setEnabled(not busy)
        self.report_button.setEnabled(not busy and self._pair is not None)
        self.results_button.setEnabled(not busy and self._has_results)
