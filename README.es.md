<p align="right"><a href="README.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

<p align="center">
  <img src="assets/readme/sultana-hero.svg" alt="Sultana del Norte — sistema de estabilización y corrección activa de vuelo" width="100%">
</p>

# Sultana del Norte

## Descargar la aplicación

<p align="center"><a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe"><img src="assets/readme/download-windows.es.svg" alt="Descargar para Windows x64 · Sultana NAV v1.2.0-preview.1 · .exe" width="100%"></a></p>

<p align="center">
  <strong><a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe">Descargar .exe</a></strong> ·
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.2.0-preview.1/SHA256SUMS.txt">SHA-256</a> ·
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.2.0-preview.1">Notas de la versión</a> ·
  <a href="04-app-sultana/README.es.md">Guía de la aplicación</a>
</p>

La versión preliminar abre el laboratorio CFD con un campo SU2 guardado para diagnóstico. [Anexos revisados de ExpoCiencias](05-documentacion/ExpoCiencias-2026.es.md).

<details>
<summary>Versiones anteriores y verificación</summary>

La Release [`v1.1.0`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.1.0) contiene la versión estable anterior para Windows 10/11 x64:

| Descarga | Recomendación | Enlace |
|---|---|---|
| Ejecutable único | Aplicación completa; el primer inicio puede tardar mientras prepara sus recursos | [`Sultana-del-Norte-v1.1.0-Windows-x64.exe`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.1.0/Sultana-del-Norte-v1.1.0-Windows-x64.exe) |
| Portable anterior | Distribución portable estable de la versión 1.0.0 | [`Sultana-del-Norte-v1.0.0-Windows-x64-portable.zip`](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-v1.0.0-Windows-x64-portable.zip) |

La versión preliminar incluye SU2 para Windows. Las referencias a Docker y OpenFOAM pertenecen a la versión anterior.

> [!NOTE]
> Los binarios no tienen firma digital comercial. Windows SmartScreen puede mostrar una advertencia por editor desconocido. Compara el SHA-256 con `SHA256SUMS.txt` de la Release antes de ejecutar:
>
> ```powershell
> Get-FileHash .\Sultana-NAV-v1.2.0-preview.1-Windows-x64.exe -Algorithm SHA256
> ```

</details>

## Certificación de hardware abierto

<p align="center">
  <a href="https://www.oshwa.org/"><img src="assets/readme/oshwa-logo.png" width="220" alt="Open Source Hardware Association"></a>
  <a href="https://certification.oshwa.org/mx000042.html"><img src="assets/readme/oshwa-mx000042-stacked.png" width="220" alt="OSHW · SULTANA-NAV · MX000042"></a>
</p>

<p align="center"><strong><a href="https://certification.oshwa.org/mx000042.html">SULTANA-NAV · MX000042</a></strong> · <a href="OSHWA.es.md">Registro de certificación y licencias</a></p>

<p align="center">
  <a href="https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/tag/v1.1.0"><img alt="Release v1.1.0" src="https://img.shields.io/badge/release-v1.1.0-f57c00?style=flat-square"></a>
  <img alt="ESP32-S3" src="https://img.shields.io/badge/ESP32--S3-3.3.2-e7352c?style=flat-square&logo=espressif">
  <img alt="Arduino" src="https://img.shields.io/badge/Arduino-firmware-00878f?style=flat-square&logo=arduino">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="C++" src="https://img.shields.io/badge/C%2B%2B-20-00599c?style=flat-square&logo=cplusplus">
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-0078d4?style=flat-square&logo=windows11">
</p>

<p align="center">
  <strong>Aviónica · control PID · cuatro superficies activas · telemetría · simulación 6-DoF · CFD</strong>
</p>

<p align="center">
  <a href="#explorar-el-proyecto">Explorar el proyecto</a> ·
  <a href="OSHWA.es.md">Fuentes abiertas y OSHWA</a> ·
  <a href="#arquitectura">Arquitectura</a> ·
  <a href="#galería">Galería</a> ·
  <a href="05-documentacion/informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.pdf">Reporte técnico</a>
</p>

**Sultana del Norte** es un sistema integral de estabilización y corrección activa para un vehículo experimental de pequeño calibre, desarrollado por **Space NL** para ExpoCiencias Nuevo León 2026. El proyecto estudia cómo mitigar la desviación provocada por viento cruzado mediante estimación de actitud, control PID y cuatro canards accionados independientemente.

Este repositorio reúne el proyecto completo: diseño mecánico, evidencia CFD, esquemáticos y PCB, tres programas para ESP32-S3, código fuente de la aplicación Windows, simulación, telemetría, documentación técnica y descargas listas para usar.

> [!IMPORTANT]
> El firmware público calcula y registra las órdenes de control, pero mantiene la actuación física **bloqueada por defecto**. El sistema debe validarse en banco —cableado, sentidos, mezcla y límites— antes de habilitar cualquier movimiento.

## Explorar el proyecto

| Área | Qué contiene | Entrada principal |
|---|---|---|
| 🛰️ **Diseño CAD y aerodinámica** | STL del vehículo, integración del módulo, 21 renders y 72 capturas CFD organizadas por condición y ángulo | [`01-diseno-cad/`](01-diseno-cad/) |
| ⚡ **Electrónica y aviónica** | Esquemático, PCB, BOM interactiva y modelos STEP/OBJ/MTL | [`02-electronica/`](02-electronica/) |
| 🎛️ **Firmware ESP32-S3** | Diagnóstico, control de vuelo y estación terrestre, compilables con Arduino | [`03-firmware-esp32/`](03-firmware-esp32/) |
| 🖥️ **Aplicación Sultana** | Python/PySide6, núcleo C++, módulo Go, configuraciones, modelos, pruebas y compilador Windows | [`04-app-sultana/`](04-app-sultana/) |
| 📚 **Documentación** | Reporte final de 84 páginas, arquitectura, informe CAD y protocolo histórico claramente identificado | [`05-documentacion/`](05-documentacion/) |

## Qué hace el sistema

- Adquiere actitud, aceleración, presión barométrica y posición con BNO085, BMP390 y GPS.
- Ejecuta estimación de actitud y control a **200 Hz** en el ESP32-S3.
- Calcula órdenes limitadas para cuatro superficies activas en configuración cruciforme.
- Registra datos en microSD y transmite telemetría por nRF24L01.
- Recibe y rotula telemetría mediante una estación terrestre ESP32-S3.
- Simula trayectoria y dinámica de seis grados de libertad en la aplicación de escritorio.
- Compara con las mismas entradas el vehículo con canards activos y una variante física sin canards.
- Importa modelos OpenRocket y curvas RASP con trazabilidad de cada valor utilizado.
- Visualiza mapas, telemetría, canards, fuerzas, Monte Carlo y dispersión de aterrizaje.
- Incluye un laboratorio CFD con SU2 y un túnel de viento 2D cualitativo.
- Exporta resultados en CSV/Parquet y conserva escenarios configurables.

## Arquitectura

```mermaid
flowchart LR
    Sensors["BNO085 · BMP390 · GPS"] --> Flight["ESP32-S3<br/>estimación + PID a 200 Hz"]
    Flight --> Safety["interbloqueos<br/>límites ±20°"]
    Safety --> Actuators["4 canards"]
    Flight --> Storage["microSD"]
    Flight <--> AirRadio["nRF24L01<br/>telemetría v2"]
    AirRadio <--> Ground["estación terrestre<br/>ESP32-S3"]
    Ground --> App["app Sultana del Norte"]
    App --> Analysis["telemetría y análisis"]
    App --> SixDoF["simulación 6-DoF<br/>trayectoria"]
    App --> Aero["CFD / túnel 2D"]
```

La descripción de contratos, responsabilidades y límites entre componentes está en [arquitectura-del-sistema.md](05-documentacion/arquitectura/arquitectura-del-sistema.md).

## Galería

<table>
  <tr>
    <td width="50%" align="center">
      <img src="01-diseno-cad/renders/ensamble-v1a.png" alt="Ensamble CAD de Sultana del Norte" width="100%"><br>
      <strong>Integración mecánica</strong><br>
      Vehículo y módulo de cuatro superficies activas.
    </td>
    <td width="50%" align="center">
      <img src="02-electronica/pcb/pcb-3d-vista-03.png" alt="PCB y módulos de aviónica" width="100%"><br>
      <strong>Aviónica integrada</strong><br>
      ESP32-S3, sensores, radio, almacenamiento y salidas.
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/app-simulador-3d-v1.1.jpg" alt="Simulador 3D y mapa de trayectoria" width="100%"><br>
      <strong>Simulación y trayectoria</strong><br>
      Escenario, entorno, mapa y reproducción tridimensional.
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/app-laboratorio-cfd-v1.1.jpg" alt="Laboratorio CFD de la aplicación" width="100%"><br>
      <strong>Laboratorio aerodinámico</strong><br>
      Captura histórica del laboratorio CFD.
    </td>
  </tr>
</table>

<details>
<summary><strong>Ver telemetría y evidencia de diseño adicionales</strong></summary>

<br>

![Panel de telemetría y análisis](assets/readme/app-telemetria-v1.1.jpg)

![Comparativa aerodinámica de cinco iteraciones](01-diseno-cad/renders/comparativa-aletas-20-grados.png)

![Evidencia CFD con viento adverso](01-diseno-cad/renders/comparativa-viento-adverso.png)

</details>

## Estado técnico de `v1.1.0`

| Componente | Verificación de referencia |
|---|---|
| Diagnóstico ESP32-S3 | Compila con ESP32 core 3.3.2; 455 483 bytes de flash |
| Control de vuelo ESP32-S3 | Compila con ESP32 core 3.3.2; 429 243 bytes de flash |
| Estación terrestre ESP32-S3 | Compila con ESP32 core 3.3.2; 321 739 bytes de flash |
| Aplicación Python | 181 pruebas superadas |
| Núcleo físico C++ | Compilación Release y 1/1 prueba CTest superada |
| Módulo Kutta/Go | Pruebas superadas en sus paquetes |
| Higiene del repositorio | 16 pruebas de estructura, identidad, secretos y contratos |

Los comandos exactos y las dependencias verificadas están en los README de [firmware](03-firmware-esp32/README.md) y [aplicación](04-app-sultana/README.md).

## Compilar desde el código

### Firmware

Con Arduino CLI, el núcleo ESP32 3.3.2 y las bibliotecas indicadas en [`03-firmware-esp32/README.md`](03-firmware-esp32/README.md):

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/diagnostico/Diagnostico_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/control-de-vuelo/Control_Vuelo_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/estacion-terrena/Estacion_Terrena_Sultana
```

### Aplicación

La versión preliminar para Windows x64 se compiló con Python 3.13, CMake y Visual Studio 2022 Build Tools. La guía de la aplicación reúne los pasos para preparar las dependencias, compilar el núcleo y Kutta, y empaquetar SU2 con el campo de ejemplo. [Guía de compilación](04-app-sultana/README.es.md).

## Estructura

```text
.
├── 01-diseno-cad/          # STL, renders y evidencia CFD
├── 02-electronica/         # esquemáticos, PCB, BOM y modelos 3D
├── 03-firmware-esp32/      # diagnóstico, vuelo y estación terrestre
├── 04-app-sultana/         # Python, C++, Go, datos y pruebas
├── 05-documentacion/       # informe final, arquitectura y material curado
├── assets/readme/          # portada y capturas optimizadas para GitHub
├── LICENSES/               # licencias de terceros
├── MANIFESTO_DE_CONTENIDO.md
└── THIRD_PARTY_NOTICES.md
```

Los inventarios CSV de CAD, electrónica y documentación registran origen, tamaño y SHA-256. El [manifiesto](MANIFESTO_DE_CONTENIDO.md) explica duplicados, exclusiones y material reservado para Releases.

## Validación, límites y seguridad

> [!CAUTION]
> Este repositorio documenta un sistema experimental. No constituye certificación de aeronavegabilidad ni autorización de lanzamiento.

- La reducción de desviación indicada en el informe corresponde al criterio declarado en escenarios HIL/modelados de hasta 25 km/h; el paquete no contiene series crudas activo/pasivo para reproducir esa cifra.
- Las 72 capturas CFD son evidencia visual de iteración. No sustituyen malla, caso de solver, convergencia ni ensayo físico.
- Al cierre documental del 17 de agosto de 2026, la campaña de vuelo final seguía pendiente.
- El esquema electrónico V1.0, las fuentes nativas EasyEDA/Altium y ambos programas de firmware embarcado utilizan el mapa sincronizado SNL-HW-2026.09 descrito en la [guía de electrónica](02-electronica/README.es.md#revisión-publicada-de-hardware-y-firmware).
- Los seguros `PERMITIR_MOVIMIENTO_CANARDS`, `MEZCLA_Y_SENTIDOS_VALIDADOS` y `HABILITAR_SALIDA_PARACAIDAS` se distribuyen en `false`.
- Nunca conectes una carga de despliegue directamente a un GPIO. Inmoviliza el vehículo y trabaja sin propulsión durante pruebas de banco.

## Documentación y material pesado

- [Reporte técnico final — PDF](05-documentacion/informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.pdf)
- [Reporte técnico final — DOCX editable](05-documentacion/informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.docx)
- [Documentación curada y estados de revisión](05-documentacion/README.md)
- [Notas de la versión preliminar](docs/releases/v1.2.0-preview.1.md)
- [Anexos revisados de ExpoCiencias](05-documentacion/ExpoCiencias-2026.es.md)
- [Notas de la versión v1.1.0](docs/releases/v1.1.0.md)
- [Notas de la versión v1.0.0](docs/releases/v1.0.0.md)
- [Video principal del proyecto](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-ExpoCiencias-2026.mp4)
- [Material técnico y multimedia](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/Sultana-del-Norte-v1.0.0-material-tecnico-y-multimedia.zip)
- [Sumas SHA-256](https://github.com/SpaceNL/Sistema-de-Estabilizaci-n-Activa-y-c-lculo-de-trayectoria-Sultana-del-Norte-BY-SPACENL/releases/download/v1.0.0/SHA256SUMS.txt)

Los videos, fotografías completas, visualizadores interactivos y paquetes pesados viven en GitHub Releases para mantener el historial Git ligero.

## Equipo

Proyecto desarrollado por la comunidad **Space NL**:

- Aurelio Salas González
- Gael Sebastián García Azpeytia
- [Sergio Axell Flores Obando](https://github.com/Hir0qwq) · coautor y colaborador
- Asesor: Fernando Alonso Villalobos

<p align="center">
  <img src="assets/readme/space-nl-logo-negro.jpeg" alt="Space NL" width="150"><br>
  <sub>Monterrey, Nuevo León · 2026</sub>
</p>

## Licencias y atribuciones

El componente [Kutta](04-app-sultana/kutta/) fue desarrollado por Cesar Gimenes y se conserva bajo licencia MIT. Consulta [`LICENSES/Kutta-MIT.txt`](LICENSES/Kutta-MIT.txt) y [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

El hardware propio se publica bajo [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt), el software propio bajo [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt) y la documentación e ilustraciones propias bajo [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt). Se permite el uso comercial conforme a las condiciones de cada licencia. Consulta [LICENSE](LICENSE) para conocer el alcance y las excepciones de terceros.

Se incluyen el [ensamble editable de Fusion](01-diseno-cad/fuentes/README.es.md) y las [fuentes del esquema y PCB](02-electronica/fuentes/README.es.md). Consulta el [registro de publicación de hardware abierto](OSHWA.es.md) para la revisión SNL-HW-2026.09, verificación de fuentes, licencias y certificación MX000042.
