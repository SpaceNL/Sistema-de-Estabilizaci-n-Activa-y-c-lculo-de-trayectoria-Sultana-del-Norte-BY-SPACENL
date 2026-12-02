<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

<p align="center">
  <img src="assets/readme/sultana-hero.svg" alt="Sultana del Norte — active flight stabilization and correction system" width="100%">
</p>

# Sultana del Norte

## Download the application

<p align="center"><a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe"><img src="assets/readme/download-windows.en.svg" alt="Download for Windows x64 · Sultana NAV v1.2.0-preview.1 · .exe" width="100%"></a></p>

<p align="center">
  <strong><a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe">Download .exe</a></strong> ·
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/SHA256SUMS.txt">SHA-256</a> ·
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.2.0-preview.1">Release notes</a> ·
  <a href="04-app-sultana/README.md">Application guide</a>
</p>

The preview opens the CFD lab with a saved SU2 field for diagnosis. [Reviewed ExpoCiencias materials](05-documentacion/ExpoCiencias-2026.md).

<details>
<summary>Previous releases and verification</summary>

Release [`v1.1.0`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.1.0) contains the previous stable application for Windows 10/11 x64:

| Download | Recommendation | Link |
|---|---|---|
| Single executable | Complete application; first launch may take longer while resources are prepared | [`Sultana-del-Norte-v1.1.0-Windows-x64.exe`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.1.0/Sultana-del-Norte-v1.1.0-Windows-x64.exe) |
| Previous portable build | Stable portable distribution of version 1.0.0 | [`Sultana-del-Norte-v1.0.0-Windows-x64-portable.zip`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-v1.0.0-Windows-x64-portable.zip) |

The preview bundles SU2 for Windows. Docker and OpenFOAM references apply to the previous release.

> [!NOTE]
> The binaries are not commercially code-signed. Windows SmartScreen may display an unknown-publisher warning. Compare the SHA-256 hash with the release's `SHA256SUMS.txt` before running the file:
>
> ```powershell
> Get-FileHash .\Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe -Algorithm SHA256
> ```

</details>

## Open hardware certification

<p align="center">
  <a href="https://www.oshwa.org/"><img src="assets/readme/oshwa-logo.png" width="220" alt="Open Source Hardware Association"></a>
  <a href="https://certification.oshwa.org/mx000042.html"><img src="assets/readme/oshwa-mx000042-stacked.png" width="220" alt="OSHW · SULTANA-NAV · MX000042"></a>
</p>

<p align="center"><strong><a href="https://certification.oshwa.org/mx000042.html">SULTANA-NAV · MX000042</a></strong> · <a href="OSHWA.md">Certification and licensing record</a></p>

<p align="center">
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.1.0"><img alt="Release v1.1.0" src="https://img.shields.io/badge/release-v1.1.0-f57c00?style=flat-square"></a>
  <img alt="ESP32-S3" src="https://img.shields.io/badge/ESP32--S3-3.3.2-e7352c?style=flat-square&logo=espressif">
  <img alt="Arduino" src="https://img.shields.io/badge/Arduino-firmware-00878f?style=flat-square&logo=arduino">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="C++" src="https://img.shields.io/badge/C%2B%2B-20-00599c?style=flat-square&logo=cplusplus">
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-0078d4?style=flat-square&logo=windows11">
</p>

<p align="center">
  <strong>Avionics · PID control · four active surfaces · telemetry · 6-DoF simulation · CFD</strong>
</p>

<p align="center">
  <a href="#explore-the-project">Explore the project</a> ·
  <a href="OSHWA.md">Open hardware sources and OSHWA</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#gallery">Gallery</a> ·
  <a href="05-documentacion/informe-tecnico/Sultana-del-Norte-Technical-Report-2026.pdf">Technical report</a>
</p>

**Sultana del Norte** is an integrated active stabilization and flight-correction system for a small experimental vehicle, developed by **Space NL** for ExpoCiencias Nuevo León 2026. The project studies how to mitigate crosswind-induced deviation through attitude estimation, PID control, and four independently actuated canards.

This repository contains the complete project: mechanical design, CFD evidence, schematics and PCB, three ESP32-S3 programs, Windows application source code, simulation, telemetry, technical documentation, and ready-to-use downloads.

> [!IMPORTANT]
> The public firmware calculates and records control commands, but physical actuation is **locked by default**. Validate wiring, directions, mixing, and limits on a test bench before enabling movement.

## Explore the project

| Area | Contents | Main entry point |
|---|---|---|
| 🛰️ **CAD design and aerodynamics** | Vehicle STL, module integration, 21 renders, and 72 CFD captures organized by condition and angle | [`01-diseno-cad/`](01-diseno-cad/) |
| ⚡ **Electronics and avionics** | Schematic, PCB, interactive BOM, and STEP/OBJ/MTL models | [`02-electronica/`](02-electronica/) |
| 🎛️ **ESP32-S3 firmware** | Diagnostics, flight control, and ground station, buildable with Arduino | [`03-firmware-esp32/`](03-firmware-esp32/) |
| 🖥️ **Sultana application** | Python/PySide6, C++ core, Go module, configurations, models, tests, and Windows builder | [`04-app-sultana/`](04-app-sultana/) |
| 📚 **Documentation** | English and Spanish technical reports, architecture, CAD report, and clearly identified historical protocol | [`05-documentacion/`](05-documentacion/) |

## What the system does

- Acquires attitude, acceleration, barometric pressure, and position from BNO085, BMP390, and GPS sensors.
- Runs attitude estimation and control at **200 Hz** on the ESP32-S3.
- Calculates bounded commands for four active surfaces in a cruciform arrangement.
- Logs data to microSD and transmits telemetry through nRF24L01.
- Receives and labels telemetry through an ESP32-S3 ground station.
- Simulates trajectory and six-degree-of-freedom dynamics in the desktop application.
- Compares the same scenario with active canards and with a physical canardless variant.
- Imports OpenRocket models and RASP curves while preserving the source of every value used.
- Displays maps, telemetry, canards, forces, Monte Carlo runs, and landing dispersion.
- Includes a SU2 CFD lab and a qualitative 2D wind tunnel.
- Exports CSV/Parquet results and stores configurable scenarios.

## Architecture

```mermaid
flowchart LR
    Sensors["BNO085 · BMP390 · GPS"] --> Flight["ESP32-S3<br/>estimation + PID at 200 Hz"]
    Flight --> Safety["interlocks<br/>±20° limits"]
    Safety --> Actuators["4 canards"]
    Flight --> Storage["microSD"]
    Flight <--> AirRadio["nRF24L01<br/>telemetry v2"]
    AirRadio <--> Ground["ground station<br/>ESP32-S3"]
    Ground --> App["Sultana del Norte app"]
    App --> Analysis["telemetry and analysis"]
    App --> SixDoF["6-DoF simulation<br/>trajectory"]
    App --> Aero["CFD / 2D tunnel"]
```

Component contracts, responsibilities, and boundaries are documented in [system architecture](05-documentacion/arquitectura/arquitectura-del-sistema.md).

## Gallery

<table>
  <tr>
    <td width="50%" align="center">
      <img src="01-diseno-cad/renders/ensamble-v1a.png" alt="Sultana del Norte CAD assembly" width="100%"><br>
      <strong>Mechanical integration</strong><br>
      Vehicle and four-surface active-control module.
    </td>
    <td width="50%" align="center">
      <img src="02-electronica/pcb/pcb-3d-vista-03.png" alt="Avionics PCB and modules" width="100%"><br>
      <strong>Integrated avionics</strong><br>
      ESP32-S3, sensors, radio, storage, and outputs.
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/app-simulador-3d-v1.1.jpg" alt="3D simulator and trajectory map" width="100%"><br>
      <strong>Simulation and trajectory</strong><br>
      Scenario, environment, map, and 3D playback.
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/app-laboratorio-cfd-v1.1.jpg" alt="Application CFD laboratory" width="100%"><br>
      <strong>Aerodynamics laboratory</strong><br>
      Historical screenshot of the CFD lab.
    </td>
  </tr>
</table>

<details>
<summary><strong>View additional telemetry and design evidence</strong></summary>

<br>

![Telemetry and analysis panel](assets/readme/app-telemetria-v1.1.jpg)

![Aerodynamic comparison of five iterations](01-diseno-cad/renders/comparativa-aletas-20-grados.png)

![CFD evidence under adverse wind](01-diseno-cad/renders/comparativa-viento-adverso.png)

</details>

## `v1.1.0` technical status

| Component | Reference verification |
|---|---|
| ESP32-S3 diagnostics | Builds with ESP32 core 3.3.2; 455,483 bytes of flash |
| ESP32-S3 flight control | Builds with ESP32 core 3.3.2; 429,243 bytes of flash |
| ESP32-S3 ground station | Builds with ESP32 core 3.3.2; 321,739 bytes of flash |
| Python application | 181 tests passed |
| C++ physics core | Release build and 1/1 CTest passed |
| Kutta/Go module | Package tests passed |
| Repository hygiene | 16 structure, identity, secret, and contract tests |

Exact commands and verified dependencies are listed in the [firmware](03-firmware-esp32/README.md) and [application](04-app-sultana/README.md) guides.

## Build from source

### Firmware

With Arduino CLI, ESP32 core 3.3.2, and the libraries listed in [`03-firmware-esp32/README.md`](03-firmware-esp32/README.md):

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/diagnostico/Diagnostico_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/control-de-vuelo/Control_Vuelo_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/estacion-terrena/Estacion_Terrena_Sultana
```

### Application

The Windows x64 preview was built with Python 3.13, CMake and Visual Studio 2022 Build Tools. The app guide covers dependency setup, the native core and Kutta builds, and packaging SU2 with the saved CFD field. [Build guide](04-app-sultana/README.md).

## Repository layout

```text
.
├── 01-diseno-cad/          # STL, renders, and CFD evidence
├── 02-electronica/         # schematics, PCB, BOM, and 3D models
├── 03-firmware-esp32/      # diagnostics, flight, and ground station
├── 04-app-sultana/         # Python, C++, Go, data, and tests
├── 05-documentacion/       # final report, architecture, and curated material
├── assets/readme/          # cover and GitHub-optimized screenshots
├── LICENSES/               # third-party licenses
├── MANIFESTO_DE_CONTENIDO.md
└── THIRD_PARTY_NOTICES.md
```

The CAD, electronics, and documentation CSV inventories record origin, size, and SHA-256. The [content manifest](MANIFESTO_DE_CONTENIDO.md) explains duplicates, exclusions, and material reserved for Releases.

## Validation, limitations, and safety

> [!CAUTION]
> This repository documents an experimental system. It is not an airworthiness certification or launch authorization.

- The deviation reduction reported in the technical document applies to the stated criterion in modeled/HIL scenarios up to 25 km/h; this package does not include the raw active/passive series required to reproduce that figure.
- The 72 CFD captures are visual iteration evidence. They do not replace a mesh, solver case, convergence record, or physical test.
- At the August 17, 2026 documentation cutoff, the final flight campaign was still pending.
- Electronics schematic V1.0, the native EasyEDA/Altium sources, and both onboard firmware programs use the synchronized SNL-HW-2026.09 pin map documented in the [electronics guide](02-electronica/README.md#published-hardwarefirmware-revision).
- The `PERMITIR_MOVIMIENTO_CANARDS`, `MEZCLA_Y_SENTIDOS_VALIDADOS`, and `HABILITAR_SALIDA_PARACAIDAS` safety switches ship as `false`.
- Never connect a deployment load directly to a GPIO. Restrain the vehicle and work without propulsion during bench testing.

## Documentation and large assets

- [Technical report — English PDF](05-documentacion/informe-tecnico/Sultana-del-Norte-Technical-Report-2026.pdf)
- [Technical report — English editable DOCX](05-documentacion/informe-tecnico/Sultana-del-Norte-Technical-Report-2026.docx)
- [Technical report — Spanish PDF](05-documentacion/informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.pdf)
- [Technical report — Spanish editable DOCX](05-documentacion/informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.docx)
- [Curated documentation and review status](05-documentacion/README.md)
- [Preview release notes](docs/releases/v1.2.0-preview.1.md)
- [Reviewed ExpoCiencias materials](05-documentacion/ExpoCiencias-2026.md)
- [Release notes v1.1.0](docs/releases/v1.1.0.md)
- [Release notes v1.0.0](docs/releases/v1.0.0.md)
- [Main project video](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-ExpoCiencias-2026.mp4)
- [Technical and multimedia package](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-v1.0.0-material-tecnico-y-multimedia.zip)
- [SHA-256 checksums](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/SHA256SUMS.txt)

Full videos, photographs, interactive viewers, and large packages are distributed through GitHub Releases to keep Git history lightweight.

## Team

Project developed by the **Space NL** community:

- Aurelio Salas González
- Gael Sebastián García Azpeytia
- [Sergio Axell Flores Obando](https://github.com/Hir0qwq) · co-author and contributor
- Advisor: Fernando Alonso Villalobos

<p align="center">
  <img src="assets/readme/space-nl-logo-negro.jpeg" alt="Space NL" width="150"><br>
  <sub>Monterrey, Nuevo León · 2026</sub>
</p>

## Licenses and attribution

The [Kutta](04-app-sultana/kutta/) component was developed by Cesar Gimenes and remains under the MIT License. See [`LICENSES/Kutta-MIT.txt`](LICENSES/Kutta-MIT.txt) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Original hardware is licensed under [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt), original software under [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt), and original documentation and illustrations under [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt). Commercial use is permitted subject to each license's terms. See [LICENSE](LICENSE) for scope and third-party exceptions.

Editable [Fusion assembly](01-diseno-cad/fuentes/) and [schematic/PCB sources](02-electronica/fuentes/) are included. See the [open-source hardware publication record](OSHWA.md) for revision SNL-HW-2026.09, source verification, licensing and certification MX000042.
