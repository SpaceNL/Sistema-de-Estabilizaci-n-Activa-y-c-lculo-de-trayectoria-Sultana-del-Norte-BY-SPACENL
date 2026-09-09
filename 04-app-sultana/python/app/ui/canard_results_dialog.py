from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.canard_comparison import CanardRunBundle


class CanardResultsDialog(QDialog):
    """Non-modal comparison results that keep the simulator map usable."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Results: with canards against canards")
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.resize(850, 390)

        root = QVBoxLayout(self)
        note = QLabel(
            "Both flights use the same climate, engine and site. "
            "are calculated only with the results of the Sultana simulator."
        )
        note.setWordWrap(True)
        root.addWidget(note)

        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(
            [
                "Metric",
                "With canards",
                "Without canards",
                "Diferencia",
                "Cambio relativo",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.verticalHeader().setVisible(False)
        root.addWidget(self.table, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.hide)
        actions.addWidget(close_button)
        root.addLayout(actions)

    def set_bundle(self, bundle: CanardRunBundle) -> bool:
        self.table.setRowCount(len(bundle.metrics))
        tooltip = "Difference = with canards − without canards"
        for row_index, metric in enumerate(bundle.metrics):
            relative = (
                "N/D"
                if metric.relative_percent is None
                else f"{metric.relative_percent:+.2f} %"
            )
            values = (
                metric.label,
                f"{metric.with_canards:.3f} {metric.unit}",
                f"{metric.without_canards:.3f} {metric.unit}",
                f"{metric.difference:+.3f} {metric.unit}",
                relative,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setToolTip(tooltip)
                self.table.setItem(row_index, column, item)
        self.table.resizeColumnsToContents()
        return bool(bundle.metrics)

    def clear_results(self) -> None:
        self.table.setRowCount(0)
        self.hide()

    def show_results(self) -> None:
        if self.table.rowCount() <= 0:
            return
        self.show()
        self.raise_()
        self.activateWindow()
