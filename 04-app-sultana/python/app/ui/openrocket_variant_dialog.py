from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.services.openrocket_variants import (
    OpenRocketVariantPair,
    VariantReportRow,
)


class OpenRocketVariantDialog(QDialog):
    """Confirm the physical ORK pair and every consequential import decision."""

    def __init__(
        self,
        pair: OpenRocketVariantPair,
        rows: tuple[VariantReportRow, ...],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Confirm comparison with and without canards")
        self.resize(1120, 600)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Both flights will use the same climate, site, rail and engine. "
            "it retains its own mass, CG, inertia and aerodynamic."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.file_summary = QLabel(
            f"With canards: {pair.with_canards.model.source_path} · "
            f"SHA-256 {pair.with_sha256[:12]}…\n"
            f"No canards: {pair.without_canards.model.source_path} · "
            f"SHA-256 {pair.without_sha256[:12]}…"
        )
        self.file_summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.file_summary.setWordWrap(True)
        layout.addWidget(self.file_summary)
        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(
            [
                "Elemento",
                "With canards",
                "Without canards",
                "State",
                "Uso en Sultana",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )
        for column in range(4):
            self.table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        layout.addWidget(self.table, 1)
        self.set_report_rows(rows)
        note = QLabel(
            "The results saved in <flightdata> se muestran por transparencia, "
            "but they are never used as a numerical reference."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Confirmar pareja")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def set_report_rows(self, rows: tuple[VariantReportRow, ...]) -> None:
        self.table.setRowCount(len(rows))
        status_colors = {
            "eliminado": QColor("#c9832b"),
            "modificado": QColor("#c9832b"),
            "ignorado": QColor("#777777"),
        }
        for row_index, row in enumerate(rows):
            values = (
                row.element,
                row.with_canards,
                row.without_canards,
                row.status,
                row.used_by_sultana,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    color = status_colors.get(row.status)
                    if color is not None:
                        item.setForeground(color)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()
