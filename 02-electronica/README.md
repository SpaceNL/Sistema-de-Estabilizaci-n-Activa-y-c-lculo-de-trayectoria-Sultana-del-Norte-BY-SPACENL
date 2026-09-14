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

## Published hardware/firmware revision

The [editable source delivery](fuentes/) was added on September 13, 2026, under CERN-OHL-W-2.0. The native EasyEDA project, Altium/Protel exports, firmware pin map and documentation now describe the same published wiring revision:

| Signal | Published assignment |
|---|---:|
| I²C SDA / SCL | GPIO 8 / GPIO 9 |
| GPS PPS / ESP32 RX / ESP32 TX | GPIO 16 / GPIO 18 / GPIO 17 |
| Servos 1–4 | GPIO 1, GPIO 2, GPIO 21, GPIO 48 |

The source guide distinguishes the native EasyEDA project from its alternate Altium/Protel exports. Standard continuity and power checks remain part of any physical build procedure.

## Electrical safety

- Do not power servos from the 3.3 V logic regulator.
- Verify common ground, polarity, and available current before connecting loads.
- Never connect a deployment load directly to the alert GPIO.
- Validate the PCB and firmware as a matched revision pair before dynamic testing.
