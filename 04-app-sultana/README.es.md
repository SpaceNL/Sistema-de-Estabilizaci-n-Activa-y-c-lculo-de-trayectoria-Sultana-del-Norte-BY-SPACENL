# Simulador Sultana NAV

[English](README.md)

La [versión preliminar](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.2.0-preview.1) incluye el simulador 6-DoF, telemetría, túnel Kutta y laboratorio CFD con SU2 8.5.0. El primer inicio puede tardar mientras el ejecutable extrae sus recursos.

## Campo de ejemplo

La aplicación abre en **Laboratorio CFD** con **Presión + líneas de corriente**. La instantánea guardada corresponde a la iteración 499 de una corrida que terminó y cuyo resultado fue rechazado por el criterio de convergencia. El ejemplo ilustra la interfaz y conserva su estado diagnóstico.

## Descargar y comprobar

[Ejecutable Windows x64](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe) · [SHA256SUMS.txt](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/SHA256SUMS.txt)

```powershell
Get-FileHash .\Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe -Algorithm SHA256
```

El ejecutable carece de firma Authenticode. El manifiesto de la release identifica las versiones, el núcleo y los archivos del ejemplo CFD.

## Compilar y probar

Usa PowerShell desde esta carpeta. Instala Python 3.13 x64 y Visual Studio 2022 Build Tools con C++. Prepara SU2 con las instrucciones de su proveedor antes de construir el EXE. Usa CMake 3.24 o posterior y Git para resolver Eigen, Pybind11 y Catch2. [Preparación de SU2](third_party/su2-native/README.md).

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

[Notas históricas de v1.1.0](../docs/releases/v1.1.0.es.md)
