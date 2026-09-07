import importlib
from pathlib import Path
import sys

from PIL import Image

from app import bootstrap
from app import runtime


def test_openrocket_compatibility_modules_are_packaged_imports() -> None:
    from app.services import openrocket_compatibility, rasp_motor
    from app.ui import openrocket_import_dialog

    assert callable(openrocket_compatibility.compose_openrocket_scenario)
    assert callable(rasp_motor.load_rasp_motor)
    assert openrocket_import_dialog.OpenRocketImportDialog.__name__ == "OpenRocketImportDialog"


def test_canard_comparison_modules_and_default_ork_pair_are_packaged() -> None:
    for module in (
        "app.services.openrocket_variants",
        "app.services.canard_comparison",
        "app.ui.canard_comparison_panel",
        "app.ui.openrocket_variant_dialog",
    ):
        assert importlib.import_module(module) is not None

    root = bootstrap.application_root()
    assert (root / "data/openrocket/sultana_with_canards.ork").is_file()
    assert (root / "data/openrocket/sultana_without_canards.ork").is_file()


def test_splash_asset_is_resolved_inside_application_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(bootstrap, "application_root", lambda: tmp_path)

    assert bootstrap.splash_image_path() == tmp_path / "data/assets/space_nl_splash.png"
    assert bootstrap.app_icon_path() == tmp_path / "data/assets/space_nl.ico"
    assert bootstrap.SPLASH_MINIMUM_DURATION_MS == 3000
    assert bootstrap.SPLASH_FADE_DURATION_MS == 450
    assert bootstrap.WINDOW_FADE_DURATION_MS == 300


def test_frozen_writable_root_is_beside_executable_not_inside_meipass(
    monkeypatch, tmp_path: Path,
) -> None:
    executable = tmp_path / "portable" / "Sultana-del-Norte.exe"
    bundle = tmp_path / "_MEI123456"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(executable))

    assert runtime.writable_root() == executable.parent.resolve()


def test_boot_splash_has_binary_alpha_and_icon_has_windows_sizes() -> None:
    assets = Path(__file__).resolve().parents[2] / "data/assets"
    with Image.open(assets / "space_nl_boot_splash.png").convert("RGBA") as splash:
        populated_alpha_values = {
            value for value, count in enumerate(splash.getchannel("A").histogram()) if count
        }
    with Image.open(assets / "space_nl.ico") as icon:
        icon_sizes = icon.ico.sizes()

    assert populated_alpha_values == {0, 255}
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon_sizes
