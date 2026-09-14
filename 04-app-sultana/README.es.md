<p align="right"><a href="README.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Aplicación Sultana del Norte

Aplicación de escritorio para simulación 6-DoF, cálculo de trayectoria, comparación física con y sin canards, telemetría, análisis CFD y visualización tridimensional.

> [!IMPORTANT]
> Es una herramienta experimental de análisis. No controla hardware ni pirotecnia. Una corrida solo se clasifica como `flight_prediction` cuando propulsión, masa/inercia y aerodinámica están marcadas como calibradas.

## Funciones principales

- Simulación 6-DoF determinista con núcleo C++20 y enlace Python.
- Comparación del vehículo con canards activos frente a una variante física sin canards.
- Importación trazable de proyectos OpenRocket `.ork` y curvas de motor RASP `.eng`.
- Monte Carlo emparejado, dos elipses de aterrizaje y exportación comparativa.
- Mapa y escena 3D sincronizados con ambas trayectorias.
- Telemetría serie, análisis de resultados y exportación CSV/Parquet.
- Laboratorio CFD con vista previa y preparación de casos OpenFOAM.
- Túnel de viento 2D Kutta integrado en la ventana de la aplicación.

## Organización

| Ruta | Contenido |
| --- | --- |
| [`python/`](python/) | Interfaz PySide6, servicios y 181 pruebas |
| [`cpp/`](cpp/) | Dinámica, aerodinámica, controlador y enlace `sultana_core` |
| [`kutta/`](kutta/) | Túnel de viento 2D en Go, bajo licencia MIT |
| [`configs/`](configs/) | Vehículo, entorno y escenarios reproducibles |
| [`data/`](data/) | Modelos 3D, calibración, tablas y pareja OpenRocket de referencia |
| [`run_all.py`](run_all.py) | Preparación, compilación y verificación integral |
| [`build_exe.py`](build_exe.py) | Construcción para Windows |

## Descargar la aplicación

La versión actual para Windows 10/11 x64 está en [GitHub Releases](https://github.com/aurelioasu/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/latest):

- `Sultana-del-Norte-v1.1.0-Windows-x64.exe`

El binario no cuenta con firma digital comercial. Windows SmartScreen puede mostrar una advertencia por editor desconocido; verifica su suma SHA-256 con el archivo publicado en la misma Release.

## Ejecutar desde el código fuente

Requisitos recomendados:

- Windows 10/11 x64;
- Python 3.11 o posterior;
- Visual Studio 2022 Build Tools con C++;
- CMake 3.24 o posterior;
- Docker Desktop solo para casos externos de OpenFOAM.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install cmake ninja
.\.venv\Scripts\python.exe -m pip install -e ".[3d,export,dev]"
.\.venv\Scripts\python.exe run_all.py --no-install
.\.venv\Scripts\python.exe -m app.bootstrap
```

La interfaz, los mapas, la telemetría, la simulación y las vistas previas funcionan sin Docker.

## OpenRocket y motores RASP

**Usar otro modelo de cohete…** acepta un proyecto `.ork`. Antes de activarlo, la aplicación muestra cada decisión como `importado`, `derivado`, `sustituido`, `ignorado` o `pendiente`.

El modo OpenRocket usa la geometría, masa, CG, inercias, recuperación y contribuciones aerodinámicas del archivo dentro del núcleo 6-DoF de Sultana. No ejecuta OpenRocket ni Java. Los valores `<flightdata>` se conservan solo como referencia documental y nunca se usan como objetivo de ajuste.

Cuando el proyecto declara un motor, debe cargarse la curva `.eng` correspondiente. La aplicación valida fabricante, designación, diámetro y longitud antes de incorporarla. También es posible combinar un fuselaje OpenRocket con uno de los motores KNSB locales; esa combinación queda identificada como configuración híbrida.

## Comparación física con y sin canards

La pestaña principal permite ejecutar tres variantes:

- Sultana con canards y corrección activa;
- vehículo físico sin canards ni controlador;
- comparación de ambos vuelos bajo las mismas condiciones.

La pareja de modelos `.ork` conserva masas, centros de gravedad, inercias, centros de presión y aerodinámica independientes. En la variante sin canards, su masa y geometría desaparecen y las fuerzas, momentos, deflexiones y salida del controlador son cero.

En mapa y escena 3D, naranja identifica la variante con canards y azul la variante sin canards. La animación usa un reloj común. El selector **Mostrar en detalle** define qué resultado alimenta telemetría y CFD.

El Monte Carlo comparativo reutiliza exactamente la misma perturbación para cada par de corridas. La exportación genera una telemetría por variante, una tabla de diferencias y un manifiesto con huellas de entrada y `flightdata_policy: ignored`.

## Modelo, datos y calibración

- `data/calibration/parameter_registry.yaml` registra unidad, fuente, fecha, incertidumbre y estado de cada parámetro crítico.
- Masa, CG e inercias se interpolan desde `data/mass_profiles/`.
- El empuje se obtiene de curvas dedicadas y la aerodinámica de tablas por Mach.
- El entorno admite ISA o perfiles de temperatura, presión, humedad y viento contra altitud.
- El modelo incluye riel, límites y retardo de servos, apogeo, paracaídas y telemetría simulada.

Los valores `pending` o `estimated` mantienen la clasificación `preliminary_analysis`. Sustituye los datos preliminares por mediciones de banco, CFD o túnel de viento antes de usar resultados con fines predictivos.

## Pruebas

Con el módulo nativo compilado y disponible en `PYTHONPATH`:

```powershell
$env:PYTHONPATH = "$PWD\build\windows-current\Release;$PWD\python"
.\.venv\Scripts\python.exe -m pytest python\tests -q
.\.venv\Scripts\ctest.exe --test-dir build\windows-current -C Release --output-on-failure
Push-Location kutta
..\tools\go\bin\go.exe test ./...
Pop-Location
```

Línea base de `v1.1.0`: 181 pruebas Python, 1/1 ejecutable CTest y todos los paquetes Go superados.

## Construir el ejecutable

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build_kutta.py
.\.venv\Scripts\python.exe build_exe.py --mode both
```

Resultados locales:

- `output/Sultana-del-Norte.exe`: ejecutable único;
- `output/Sultana-del-Norte/Sultana-del-Norte.exe`: carpeta portable.

Los binarios versionados y sus hashes se publican en GitHub Releases, fuera del historial Git.

## Licencia de terceros

El código propio de la aplicación se publica bajo **GPL-3.0-or-later**; el texto completo está en [LICENSE](LICENSE). El [alcance del repositorio](../LICENSE) distingue documentación propia, geometría del vehículo y excepciones de terceros. Esta actualización de fuentes no recompila ni reempaqueta los ejecutables existentes.

Kutta fue desarrollado por Cesar Gimenes y se distribuye bajo licencia MIT. Consulta [`kutta/LICENSE`](kutta/LICENSE) y [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md).
