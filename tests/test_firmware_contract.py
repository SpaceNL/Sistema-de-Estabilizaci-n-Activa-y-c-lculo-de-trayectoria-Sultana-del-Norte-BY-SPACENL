from __future__ import annotations

import re
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_ROOT = REPOSITORY_ROOT / "03-firmware-esp32"
SKETCHES = tuple(sorted(FIRMWARE_ROOT.rglob("*.ino")))
FLIGHT_SKETCH = FIRMWARE_ROOT / "control-de-vuelo" / "Control_Vuelo_Sultana" / "Control_Vuelo_Sultana.ino"
DIAGNOSTIC_SKETCH = FIRMWARE_ROOT / "diagnostico" / "Diagnostico_Sultana" / "Diagnostico_Sultana.ino"
SCHEMATIC_SOURCE = (
    REPOSITORY_ROOT
    / "02-electronica"
    / "fuentes"
    / "altium"
    / "Board1"
    / "Schematic1"
    / "P1.schdoc"
)


def radio_address(sketch: Path) -> str:
    source = sketch.read_text(encoding="utf-8")
    match = re.search(r'(?:RADIO_DIRECCION|DIRECCION_RADIO)\[6\]\s*=\s*"([A-Z0-9]{5})"', source)
    assert match is not None, f"{sketch.name} no declara una dirección de radio de cinco caracteres"
    return match.group(1)


def test_all_radio_endpoints_use_sultana_address() -> None:
    assert len(SKETCHES) == 3

    addresses = {radio_address(sketch) for sketch in SKETCHES}

    assert addresses == {"SNL01"}


def test_flight_safety_interlocks_remain_disabled_by_default() -> None:
    source = FLIGHT_SKETCH.read_text(encoding="utf-8")
    required_interlocks = (
        "PERMITIR_MOVIMIENTO_CANARDS",
        "MEZCLA_Y_SENTIDOS_VALIDADOS",
        "HABILITAR_SALIDA_PARACAIDAS",
    )

    for interlock in required_interlocks:
        declaration = re.search(rf"const bool {interlock}\s*=\s*(true|false)\s*;", source)
        assert declaration is not None, f"Falta el bloqueo de seguridad {interlock}"
        assert declaration.group(1) == "false", f"{interlock} debe iniciar deshabilitado"


def test_flight_arming_command_names_sultana() -> None:
    source = FLIGHT_SKETCH.read_text(encoding="utf-8")

    assert 'strcmp(comando,"ARMAR SULTANA")' in source


def test_onboard_firmware_uses_published_hardware_pin_map() -> None:
    expected_scalars = {
        "PIN_BNO_RST": "4",
        "PIN_BNO_INT": "5",
        "PIN_SD_CS": "6",
        "PIN_NRF_IRQ": "7",
        "PIN_I2C_SDA": "8",
        "PIN_I2C_SCL": "9",
        "PIN_NRF_CSN": "10",
        "PIN_SPI_MOSI": "11",
        "PIN_SPI_MISO": "12",
        "PIN_SPI_SCK": "13",
        "PIN_NRF_CE": "14",
        "PIN_GPS_PPS": "16",
        "PIN_GPS_RX": "18",
        "PIN_GPS_TX": "17",
    }
    for sketch in (FLIGHT_SKETCH, DIAGNOSTIC_SKETCH):
        source = sketch.read_text(encoding="utf-8")
        for constant, gpio in expected_scalars.items():
            assert re.search(rf"const int {constant}\s*=\s*{gpio}\s*;", source)
        assert re.search(
            r"const int PIN_SERVO\[4\]\s*=\s*\{\s*1,\s*2,\s*21,\s*48\s*\}\s*;",
            source,
        )


def test_published_schematic_labels_resolve_to_documented_gpio() -> None:
    source = SCHEMATIC_SOURCE.read_text(encoding="utf-8")
    pin_pattern = re.compile(
        r"\|RECORD=2\|OWNERINDEX=278\|.*?\|NAME=(GPIO\d+)\|.*?"
        r"\|LOCATION\.X=(\d+)\|.*?\|LOCATION\.Y=(\d+)\|"
    )
    label_pattern = re.compile(
        r"\|RECORD=25\|.*?\|LOCATION\.X=(195|305)\|.*?"
        r"\|LOCATION\.Y=(\d+)\|.*?\|TEXT=([A-Z0-9_]+)\|"
    )
    pins = {(int(x), int(y)): name for name, x, y in pin_pattern.findall(source)}
    labels = {
        text: pins[(205 if x == "195" else 295, int(y))]
        for x, y, text in label_pattern.findall(source)
        if (205 if x == "195" else 295, int(y)) in pins
    }
    assert {key: labels[key] for key in (
        "SDA", "SCL", "PPS", "TX1", "RX1",
        "SERVO1", "SERVO2", "SERVO3", "SERVO4",
    )} == {
        "SDA": "GPIO8",
        "SCL": "GPIO9",
        "PPS": "GPIO16",
        "TX1": "GPIO18",
        "RX1": "GPIO17",
        "SERVO1": "GPIO1",
        "SERVO2": "GPIO2",
        "SERVO3": "GPIO21",
        "SERVO4": "GPIO48",
    }
