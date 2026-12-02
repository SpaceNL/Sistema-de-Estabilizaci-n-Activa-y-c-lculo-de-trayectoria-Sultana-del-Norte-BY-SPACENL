<p align="right"><a href="OSHWA.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Certificación de hardware abierto

<a href="https://certification.oshwa.org/mx000042.html"><img src="assets/readme/oshwa-mx000042-stacked.png" width="240" alt="OSHW · SULTANA-NAV · MX000042"></a>

**SULTANA-NAV · Space NL · México · versión 1 · 29 de octubre de 2026.** La versión 1 identifica el proyecto en OSHWA. El simulador usa sus propias etiquetas.

La ficha registra GPL-3.0-only para hardware y CC-BY-4.0 para software y documentación. Las licencias que publica este repositorio para esas tres áreas se detallan abajo y en [LICENSE](LICENSE).

La revisión de hardware SNL-HW-2026.09 documentada a continuación se publicó el 14 de septiembre de 2026.

## Índice de fuentes y licencias

| Aportación propia | Fuentes editables y documentación | Licencia |
|---|---|---|
| Diseño mecánico | [Ensamble nativo Fusion, modelos STL, procedencia y hashes](01-diseno-cad/README.es.md) | [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt) |
| Integración electrónica | [Proyecto nativo EasyEDA, exportaciones Altium, esquema, PCB, BOM y modelos 3D](02-electronica/README.es.md) | CERN-OHL-W-2.0 |
| Firmware ESP32-S3 | [Control de vuelo, diagnóstico, estación terrena y compilación](03-firmware-esp32/README.es.md) | [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt) |
| Software de escritorio | [Fuentes, dependencias, pruebas y compilación](04-app-sultana/README.es.md) | GPL-3.0-or-later |
| Documentación e ilustraciones | [Informes editables y PDF en inglés y español](05-documentacion/README.es.md) | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Componente externo Kutta | [Fuente y licencia preservada](04-app-sultana/kutta/) | [MIT, Cesar Gimenes](LICENSES/Kutta-MIT.txt) |

El [aviso general de licencias](LICENSE) define el alcance de cada licencia y preserva las condiciones de terceros. El hardware propio se publica bajo CERN-OHL-W-2.0, igual que en EasyEDA/OSHWLab. Las licencias de hardware, software y documentación permiten uso comercial conforme a sus condiciones; el proyecto no añade restricciones de uso no comercial ni de obras derivadas.

## Verificación de la revisión publicada

- El archivo nativo EasyEDA V3 contiene los documentos de esquema y PCB y supera todas las comprobaciones CRC del ZIP.
- Las exportaciones Altium/Protel del esquema y PCB conservan sus bytes originales; sus SHA-256 están en el [inventario de electrónica](02-electronica/INVENTARIO.csv).
- El archivo Fusion contiene 53 entradas; los 41 archivos internos superan la descompresión y verificación CRC. Su SHA-256 está en el [inventario CAD](01-diseno-cad/INVENTARIO.csv).
- El esquema EasyEDA, el firmware y la documentación publicados comparten el mismo mapa: I²C SDA/SCL en GPIO 8/9; GPS PPS/RX/TX en GPIO 16/18/17; servos 1–4 en GPIO 1/2/21/48.
- El diseño vigente utiliza ESP32-S3, BNO085, BMP390, GPS MAX10S, microSD, telemetría nRF24L01+, cuatro canards activos y un periodo de reporte BNO085 de 200 Hz.
- Las comprobaciones automatizadas validan hashes, textos de licencia, enlaces de fuentes, mapa del firmware, bloqueos de seguridad, identidad y estructura del repositorio.

## Alcance del proyecto

Sultana del Norte publica el diseño mecánico propio de superficies de control, la integración de aviónica y PCB, el firmware, el software de simulación/telemetría y la documentación técnica. Los sensores, procesadores, radios, servos y demás componentes comerciales se identifican como componentes y no como diseños propios. Las bibliotecas y recursos externos conservan sus licencias y atribuciones en [THIRD_PARTY_NOTICES.es.md](THIRD_PARTY_NOTICES.es.md).

El proyecto electrónico original está disponible en la [página pública de OSHWLab](https://oshwlab.com/yeyozmtz/project_qgoirizd) y el [editor EasyEDA Pro](https://pro.easyeda.com/editor#id=6a0903112fda4167889fad5f1827ac12). Su descripción pública identifica la revisión SNL-HW-2026.09, enlaza este repositorio completo y declara los permisos de uso comercial correspondientes. El pie genérico de OSHWLab es texto de la plataforma y no modifica la licencia CERN-OHL-W-2.0 seleccionada para el proyecto.

## Referencia del expediente anterior

- Proyecto: **Sultana del Norte — Active Stabilization and Trajectory Correction**
- Revisión de hardware: **SNL-HW-2026.09**
- Fecha de publicación: **14 de septiembre de 2026**
- Licencia de hardware: **CERN-OHL-W-2.0**
- Repositorio de fuentes: este repositorio GitHub
- Proyecto electrónico original: enlaces OSHWLab/EasyEDA anteriores
- Autores: Aurelio Salas González, Gael Sebastián García Azpeytia y Sergio Axell Flores Obando
- Asesor: Fernando Alonso Villalobos

Referencias oficiales: [requisitos](https://certification.oshwa.org/requirements.html), [hardware](https://certification.oshwa.org/process/hardware.html), [software](https://certification.oshwa.org/process/software.html) y [documentación](https://certification.oshwa.org/process/documentation.html).
