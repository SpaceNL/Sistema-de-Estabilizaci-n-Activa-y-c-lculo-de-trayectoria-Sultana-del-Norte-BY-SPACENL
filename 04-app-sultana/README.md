<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Sultana del Norte application

Desktop application for 6-DoF simulation, trajectory calculation, physical comparison with and without canards, telemetry, CFD analysis, and 3D visualization.

> [!IMPORTANT]
> This is an experimental analysis tool. It does not control hardware or pyrotechnics. A run is classified as `flight_prediction` only when propulsion, mass/inertia, and aerodynamics are marked as calibrated.

## Main features

- Deterministic 6-DoF simulation using a C++20 core with Python bindings.
- Physical comparison between the active-canard vehicle and an independent canardless variant.
- Traceable import of OpenRocket `.ork` projects and RASP `.eng` motor curves.
- Paired Monte Carlo analysis, two landing ellipses, and comparative export.
- Synchronized map and 3D scene for both trajectories.
- Serial telemetry, result analysis, and CSV/Parquet export.
- CFD laboratory with previews and OpenFOAM case preparation.
- Kutta 2D wind tunnel integrated into the application window.

## Layout

| Path | Contents |
|---|---|
| [`python/`](python/) | PySide6 interface, services, and 181 tests |
| [`cpp/`](cpp/) | Dynamics, aerodynamics, controller, and `sultana_core` binding |
| [`kutta/`](kutta/) | Go-based 2D wind tunnel under the MIT License |
| [`configs/`](configs/) | Vehicle, environment, and reproducible scenarios |
| [`data/`](data/) | 3D models, calibration, tables, and a reference OpenRocket pair |
| [`run_all.py`](run_all.py) | Integrated preparation, build, and verification |
| [`build_exe.py`](build_exe.py) | Windows packaging |

## Download

The current Windows 10/11 x64 build is available from [GitHub Releases](https://github.com/aurelioasu/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/latest):

- `Sultana-del-Norte-v1.1.0-Windows-x64.exe`

The binary is not commercially code-signed. Windows SmartScreen may show an unknown-publisher warning; verify its SHA-256 checksum against the file in the same Release.

## Run from source

Recommended requirements: Windows 10/11 x64, Python 3.11+, Visual Studio 2022 Build Tools with C++, CMake 3.24+, and Docker Desktop only for external OpenFOAM cases.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install cmake ninja
.\.venv\Scripts\python.exe -m pip install -e ".[3d,export,dev]"
.\.venv\Scripts\python.exe run_all.py --no-install
.\.venv\Scripts\python.exe -m app.bootstrap
```

The interface, maps, telemetry, simulation, and previews work without Docker.

## OpenRocket and RASP motors

**Use another rocket model…** accepts an `.ork` project. Before activation, every decision is labeled `imported`, `derived`, `substituted`, `ignored`, or `pending`.

The mode uses geometry, mass, CG, inertia, recovery, and aerodynamic contributions from the file inside Sultana's 6-DoF core. It does not launch OpenRocket or Java. Saved `<flightdata>` values remain documentary references and are never used as fitting targets.

When the project declares a motor, load its corresponding `.eng` curve. The application validates manufacturer, designation, diameter, and length. An OpenRocket airframe can also be paired with a local KNSB motor; the result is labeled as a hybrid configuration.

## Physical comparison

The main tab supports three variants:

- Sultana with canards and active correction;
- a physical vehicle without canards or controller;
- a comparison of both flights under identical conditions.

The paired `.ork` models retain independent masses, centers of gravity, inertia, centers of pressure, and aerodynamics. In the canardless model, canard mass and geometry are absent, and canard forces, moments, deflections, and controller output remain zero.

Orange identifies the canard variant and blue the canardless variant. Animation uses a shared clock. **Show in detail** selects the result sent to telemetry and CFD. Comparative Monte Carlo reuses the same perturbation for each flight pair, while export writes telemetry per variant, a difference table, and an input manifest with `flightdata_policy: ignored`.

## Model, data, and calibration

- `data/calibration/parameter_registry.yaml` records unit, source, date, uncertainty, and status for every critical parameter.
- Mass, CG, and inertia are interpolated from `data/mass_profiles/`.
- Thrust comes from dedicated curves and aerodynamics from Mach-indexed tables.
- The environment supports ISA or altitude profiles for temperature, pressure, humidity, and wind.
- The model includes the rail, servo delay and limits, apogee, parachutes, and simulated telemetry.

`pending` or `estimated` values keep the classification at `preliminary_analysis`. Replace preliminary data with bench measurements, CFD, or wind-tunnel evidence before predictive use.

## Tests

```powershell
$env:PYTHONPATH = "$PWD\build\windows-current\Release;$PWD\python"
.\.venv\Scripts\python.exe -m pytest python\tests -q
.\.venv\Scripts\ctest.exe --test-dir build\windows-current -C Release --output-on-failure
Push-Location kutta
..\tools\go\bin\go.exe test ./...
Pop-Location
```

The v1.1.0 baseline is 181 Python tests, 1/1 CTest executable, and all Go packages passing.

## Build the executable

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build_kutta.py
.\.venv\Scripts\python.exe build_exe.py --mode both
```

Local outputs are `output/Sultana-del-Norte.exe` and the portable folder `output/Sultana-del-Norte/`. Versioned binaries and checksums are published through GitHub Releases, outside Git history.

## Third-party license

Original application code is licensed under **GPL-3.0-or-later**; the full text is in [LICENSE](LICENSE). See the [repository license scope](../LICENSE) for original documentation, vehicle geometry and third-party exceptions. This source update does not rebuild or repackage existing executable releases.

Kutta was developed by Cesar Gimenes and is distributed under the MIT License. See [`kutta/LICENSE`](kutta/LICENSE) and [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md).
