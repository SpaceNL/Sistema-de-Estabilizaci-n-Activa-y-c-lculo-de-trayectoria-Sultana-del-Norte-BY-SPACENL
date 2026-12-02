<p align="right"><a href="OSHWA.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Open source hardware certification

<a href="https://certification.oshwa.org/mx000042.html"><img src="assets/readme/oshwa-mx000042-stacked.png" width="240" alt="OSHW · SULTANA-NAV · MX000042"></a>

**SULTANA-NAV · Space NL · Mexico · version 1 · October 29, 2026.** Version 1 identifies the project in the OSHWA registry. The simulator uses separate version tags.

The registry lists GPL-3.0-only for hardware and CC-BY-4.0 for software and documentation. The licenses published by this repository for those three areas are listed below and in [LICENSE](LICENSE).

Hardware revision SNL-HW-2026.09, documented below, was published on September 14, 2026.

## Source and license index

| Original contribution | Editable source and documentation | License |
|---|---|---|
| Mechanical design | [Native Fusion assembly, STL models, provenance and hashes](01-diseno-cad/) | [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt) |
| Electronics integration | [Native EasyEDA project, Altium exports, schematic, PCB, BOM and 3D models](02-electronica/) | CERN-OHL-W-2.0 |
| ESP32-S3 firmware | [Flight control, diagnostics, ground station and build instructions](03-firmware-esp32/) | [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt) |
| Desktop software | [Application sources, dependencies, tests and build instructions](04-app-sultana/) | GPL-3.0-or-later |
| Documentation and illustrations | [English and Spanish editable reports and PDFs](05-documentacion/) | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Kutta third-party component | [Upstream source and preserved license](04-app-sultana/kutta/) | [MIT, Cesar Gimenes](LICENSES/Kutta-MIT.txt) |

The [root license notice](LICENSE) defines the scope of each license and preserves third-party terms. Original hardware is released under CERN-OHL-W-2.0, matching the license selected in EasyEDA/OSHWLab. The hardware, software, and documentation licenses permit commercial use subject to their respective terms; no non-commercial or no-derivatives condition is added by the project.

## Published revision verification

- The native EasyEDA V3 archive contains the schematic and PCB documents and passes all ZIP CRC checks.
- The Altium/Protel schematic and PCB exports retain their original bytes; their SHA-256 values are recorded in the [electronics inventory](02-electronica/INVENTARIO.csv).
- The Fusion archive contains 53 entries; all 41 file payloads pass decompression and CRC verification. Its SHA-256 is recorded in the [CAD inventory](01-diseno-cad/INVENTARIO.csv).
- The published EasyEDA schematic, firmware, and documentation share the same pin assignments: I²C SDA/SCL on GPIO 8/9; GPS PPS/RX/TX on GPIO 16/18/17; servos 1–4 on GPIO 1/2/21/48.
- The current design uses ESP32-S3, BNO085, BMP390, MAX10S GPS, microSD, nRF24L01+ telemetry, four active canards, and a 200 Hz BNO085 report period.
- Automated repository checks validate source hashes, license texts, source links, firmware mapping, safety defaults, naming, and repository structure.

## Project scope

Sultana del Norte publishes the team's mechanical control-surface design, avionics integration and PCB, embedded firmware, desktop simulation/telemetry software, and technical documentation. Purchased sensors, processors, radios, servos, and other commercial components are identified as components, not claimed as original designs. Third-party libraries and assets retain their original licenses and attribution in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The original electronics project is available through the [public OSHWLab page](https://oshwlab.com/yeyozmtz/project_qgoirizd) and [EasyEDA Pro editor](https://pro.easyeda.com/editor#id=6a0903112fda4167889fad5f1827ac12). Its public description identifies revision SNL-HW-2026.09, links this complete repository, and states the applicable commercial-use permissions. OSHWLab's generic footer is platform text and does not modify the project's selected CERN-OHL-W-2.0 license.

## Earlier application record

- Project: **Sultana del Norte — Active Stabilization and Trajectory Correction**
- Hardware revision: **SNL-HW-2026.09**
- Release date: **September 14, 2026**
- Hardware license: **CERN-OHL-W-2.0**
- Source repository: this GitHub repository
- Original electronics project: OSHWLab/EasyEDA links above
- Contributors: Aurelio Salas González, Gael Sebastián García Azpeytia, and Sergio Axell Flores Obando
- Advisor: Fernando Alonso Villalobos

Official process references: [requirements](https://certification.oshwa.org/requirements.html), [hardware](https://certification.oshwa.org/process/hardware.html), [software](https://certification.oshwa.org/process/software.html), and [documentation](https://certification.oshwa.org/process/documentation.html).
