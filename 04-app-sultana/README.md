# Sultana NAV simulator

[Español](README.es.md)

The [preview release](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.2.0-preview.1) includes the 6-DoF simulator, telemetry, the Kutta wind tunnel and the SU2 8.5.0 CFD lab. First launch can take a few moments while the executable unpacks its resources.

## Saved CFD field

The app opens in the CFD lab with **Pressure + streamlines** selected. The snapshot shows iteration 499 of a completed solver run that failed the convergence acceptance criterion. The field illustrates the interface and retains its diagnostic status.

## Download and verify

[Windows x64 executable](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe) · [SHA256SUMS.txt](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/SHA256SUMS.txt)

```powershell
Get-FileHash .\Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe -Algorithm SHA256
```

The executable has no Authenticode signature. The release manifest records dependency versions, the compiled core and the CFD example files.

## Build and test

Run these commands from this directory in PowerShell. Install Python 3.13 x64 and Visual Studio 2022 Build Tools with C++. Prepare SU2 from the upstream distribution before building the executable. Use CMake 3.24 or later and Git to resolve Eigen, Pybind11 and Catch2. [SU2 setup](third_party/su2-native/README.md).

```powershell
py -3.13 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[3d,cfd,export,dev,propulsion]" pyinstaller==6.21.0
cmake -S . -B build/windows-release -G "Visual Studio 17 2022" -A x64 -DPython_EXECUTABLE="$PWD/.venv/Scripts/python.exe"
cmake --build build/windows-release --config Release
.venv/Scripts/python.exe build_kutta.py
$env:PYTHONPATH = "$PWD/python;$PWD/build/windows-release/Release"
.venv/Scripts/python.exe -m pytest
ctest --test-dir build/windows-release -C Release --output-on-failure
.venv/Scripts/python.exe build_exe.py --output-dir output/preview-build --cfd-demo examples/cfd-demo
```

[Historical v1.1.0 notes](../docs/releases/v1.1.0.md)
