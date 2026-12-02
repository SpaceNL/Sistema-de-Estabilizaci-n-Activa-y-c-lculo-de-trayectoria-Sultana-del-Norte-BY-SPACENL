"""CAD-only presentation using the project's verified STEP preview."""
from hashlib import sha256
import json
from pathlib import Path

import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.runtime import application_root


def verified_preview(models: Path) -> Path:
    source = models / "cohete_cfd_macizo.step"
    preview = models / "cohete_cfd_macizo_preview.vtp"
    receipt = json.loads(preview.with_suffix(".json").read_text(encoding="utf-8"))
    for path, field in ((source, "source_sha256"), (preview, "preview_sha256")):
        if sha256(path.read_bytes()).hexdigest() != receipt[field]:
            raise ValueError("La vista CAD no coincide con su registro de verificación.")
    return preview


class PresentationWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Sultana · Presentación del modelo CAD")
        self.resize(1100, 680)
        self.setStyleSheet("background: #1e1c19; color: #f3eee7;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)
        title = QLabel("Sultana del Norte")
        title.setStyleSheet("font-size: 26px; font-weight: 700;")
        layout.addWidget(title)
        subtitle = QLabel("Modelo CAD del proyecto")
        subtitle.setStyleSheet("font-size: 14px; color: #e9a164;")
        layout.addWidget(subtitle)

        mesh = pv.read(verified_preview(application_root() / "data/models"))
        self.viewport = QtInteractor(self, auto_update=False)
        layout.addWidget(self.viewport.interactor, 1)
        self.viewport.set_background("#eef2f5", top="#ffffff")
        self.viewport.enable_trackball_style()
        self.viewport.add_mesh(mesh, color="#93a9b9", scalars=None, show_scalar_bar=False,
                               smooth_shading=True)
        self.viewport.view_isometric()

    def closeEvent(self, event) -> None:
        self.viewport.close()
        super().closeEvent(event)
