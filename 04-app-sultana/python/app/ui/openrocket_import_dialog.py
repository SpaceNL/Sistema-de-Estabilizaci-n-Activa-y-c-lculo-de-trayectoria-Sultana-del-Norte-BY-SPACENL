from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.services.openrocket import OpenRocketProject
from app.services.openrocket_compatibility import ImportReportRow, build_import_report
from app.services.rasp_motor import RaspMotor, RaspMotorError, load_rasp_motor, validate_motor_match


class OpenRocketImportDialog(QDialog):
    """Review OpenRocket substitutions and optionally link a RASP motor curve."""

    def __init__(
        self,
        project: OpenRocketProject,
        rows: tuple[ImportReportRow, ...],
        motor: RaspMotor | None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Revisar importación OpenRocket")
        self.resize(1050, 560)
        self._project = project
        self._motor = motor
        layout = QVBoxLayout(self)
        summary = QLabel(
            "Revisa qué valores se importarán, cuáles se derivaron y cuáles serán "
            "sustituidos antes de activar el modelo."
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)
        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(
            ["Parámetro", "OpenRocket", "Valor utilizado", "Estado", "Explicación"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for column in range(4):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)
        self.motor_status = QLabel()
        self.motor_status.setWordWrap(True)
        layout.addWidget(self.motor_status)
        self.eng_button = QPushButton("Cargar curva de motor .eng…")
        self.eng_button.clicked.connect(self._choose_motor)
        layout.addWidget(self.eng_button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Confirmar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.set_report_rows(rows)
        self._update_motor_status()

    def selected_motor(self) -> RaspMotor | None:
        return self._motor

    def set_report_rows(self, rows: tuple[ImportReportRow, ...]) -> None:
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = (
                row.parameter,
                row.openrocket_value,
                row.applied_value,
                row.status,
                row.explanation,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()

    def _update_motor_status(self) -> None:
        if self._motor is None:
            self.motor_status.setText(
                "Motor OpenRocket pendiente: el .ork sólo contiene identificación; "
                "puedes confirmar usando un motor KNSB o cargar la curva .eng."
            )
            return
        self.motor_status.setText(
            f"Curva válida: {self._motor.manufacturer} {self._motor.designation} · "
            f"{self._motor.total_impulse_ns:.1f} N·s · {self._motor.burn_time_s:.3f} s · "
            f"SHA-256 {self._motor.sha256[:12]}…"
        )

    def _choose_motor(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Cargar curva RASP",
            "",
            "Motores RASP (*.eng);;Todos los archivos (*)",
        )
        if not path:
            return
        try:
            candidate = load_rasp_motor(path)
            profile = self._project.simulation
            reference = None if profile is None else profile.motor
            if reference is None:
                raise RaspMotorError("La simulación OpenRocket no declara un motor para validar la curva")
            validate_motor_match(
                candidate,
                manufacturer=reference.manufacturer,
                designation=reference.designation,
                diameter_m=reference.diameter_m,
                length_m=reference.length_m,
            )
        except (OSError, RaspMotorError) as exc:
            QMessageBox.warning(self, "Curva .eng incompatible", str(exc))
            return
        self._motor = candidate
        self.set_report_rows(
            build_import_report(
                self._project,
                rasp_motor=candidate,
                motor_id=f"openrocket:{candidate.normalized_designation.lower()}",
                environment_source="current",
            )
        )
        self._update_motor_status()
