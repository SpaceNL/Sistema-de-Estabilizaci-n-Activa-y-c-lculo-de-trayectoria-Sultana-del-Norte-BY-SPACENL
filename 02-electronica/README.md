<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Electronics

Schematics, PCB files, bill of materials, and 3D avionics models for Sultana del Norte.

![Sultana del Norte PCB](pcb/pcb-3d-vista-03.png)

## Contents

| Path | Description |
|---|---|
| [`fuentes/`](fuentes/) | Editable Altium/Protel exports and original EasyEDA project links |
| [`esquematicos/`](esquematicos/) | Complete schematic in SVG and PNG |
| [`pcb/`](pcb/) | Layout, 2D/3D views, and editor capture |
| [`bom/interactive-bom.html`](bom/interactive-bom.html) | Interactive bill of materials |
| [`modelos-3d/`](modelos-3d/) | PCB in STEP, OBJ, and MTL formats |
| [`recursos/`](recursos/) | Visual identity used in the design |
| [`INVENTARIO.csv`](INVENTARIO.csv) | Source, destination, size, and SHA-256 |

The schematic is identified as `Schematic1`, revision V1.0, updated August 10, 2026. It includes the ESP32-S3, BNO085, BMP390, MAX10S GPS, microSD, nRF24L01, four servo connectors, and power regulation.

![Avionics schematic](esquematicos/esquematico-sultana.svg)

## Known differences from current firmware

The [editable source delivery](fuentes/) was added on September 13, 2026, under CERN-OHL-W-2.0. That delivery date is not a new board revision and does not resolve the discrepancies below. The source guide distinguishes the exported Altium/Protel files from the original EasyEDA project.

| Signal | Schematic V1.0 | Firmware `v1.0.0` |
|---|---:|---:|
| I²C SDA | GPIO 8 | GPIO 18 |
| Servo 1 | GPIO 1 | GPIO 41 |
| Servo 2 | GPIO 2 | GPIO 2 |
| Servo 3 | GPIO 47 | GPIO 21 |
| Servo 4 | GPIO 48 | GPIO 47 |

> [!CAUTION]
> This table records a discrepancy; it does not determine which revision matches the manufactured PCB. Check continuity and the physical harness before applying power. Keep firmware movement interlocks set to `false` until that validation is complete.

## Electrical safety

- Do not power servos from the 3.3 V logic regulator.
- Verify common ground, polarity, and available current before connecting loads.
- Never connect a deployment load directly to the alert GPIO.
- Validate the PCB and firmware as a matched revision pair before dynamic testing.
