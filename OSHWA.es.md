<p align="right"><a href="OSHWA.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Hardware abierto: preparación de la solicitud

Estado: fuentes y alcance de licencias actualizados el 13 de septiembre de 2026. **No constituye una certificación OSHWA ni una solicitud enviada.**

## Índice público de fuentes y licencias

| Aportación | Fuente editable / documentación | Licencia |
|---|---|---|
| Diseño mecánico propio | [Ensamble Fusion de validación y procedencia](01-diseno-cad/fuentes/README.es.md) | [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt) |
| Integración electrónica propia | [Proyecto nativo EasyEDA, exportaciones Altium y editor público](02-electronica/fuentes/README.es.md) | CERN-OHL-W-2.0 |
| Firmware propio | [Tres programas ESP32-S3 y configuración](03-firmware-esp32/README.es.md) | [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt) |
| Software propio de estación/simulación | [Fuentes, dependencias y compilación](04-app-sultana/README.es.md) | GPL-3.0-or-later |
| Documentación e ilustraciones propias | [Informes editables y PDF en ambos idiomas](05-documentacion/README.es.md) | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Componente externo Kutta | [Fuentes y licencia original](04-app-sultana/kutta/) | [MIT, Cesar Gimenes](LICENSES/Kutta-MIT.txt) |

[LICENSE](LICENSE) concede permisos según el tipo de aportación. Estas licencias permiten uso comercial y modificaciones conforme a sus condiciones; no se añade ninguna cláusula NC o ND. CERN-OHL-W-2.0 conserva la licencia que ya mostraba el proyecto original EasyEDA.

## Alcance que describir en la solicitud

Las aportaciones propias del equipo son los diseños mecánicos/superficies de control publicados, la integración de aviónica/PCB, el firmware, el software de escritorio y su documentación. No se afirma abrir los diseños internos de sensores, procesadores, radios, servos u otros componentes comerciales comprados. Las bibliotecas, símbolos, huellas, modelos y obras citadas de terceros conservan sus derechos; consulta los [avisos de terceros](THIRD_PARTY_NOTICES.es.md).

El plano complementario de propulsión y los documentos históricos se identifican por separado en las guías. No deben confundirse con un sistema de propulsión completo y validado dentro de una solicitud del sistema de estabilización activa.

## Comprobaciones pendientes antes de declarar conformidad

1. Abrir el ensamble Fusion y el proyecto nativo EasyEDA descargado en sus herramientas de autoría. Comprobar que incluyen los componentes, bibliotecas y referencias necesarios para editar la aportación del equipo. Se verificaron los hashes y los CRC del ZIP EasyEDA; eso no demuestra integridad funcional ni fidelidad de conversión.
2. Identificar la revisión física y la instantánea de fuentes que le corresponde. El Fusion se denomina de validación; no se confirmó su equivalencia con el STL final. Conservar y resolver el [aviso de diferencias entre esquema y firmware](02-electronica/README.es.md).
3. Revisar autoría y permisos de recursos externos antes de declarar derechos en la solicitud. Esta actualización conserva avisos, pero no constituye una auditoría exhaustiva de dependencias o derechos.
4. Aclarar la página externa de OSHWLab: su etiqueta CERN-OHL-W-2.0 contradice un aviso general de la plataforma que prohíbe uso comercial. Su descripción también corresponde a hardware anterior. Se inspeccionaron el editor público y el archivo nativo descargado; no se editaron los campos privados del propietario en OSHWLab.
5. La persona responsable debe revisar el formulario y acuerdo vigentes de OSHWA, elegir el proyecto/versión real y enviar la solicitud. No añadir identificador ni marca de certificación antes de que se concedan.

Los Gerbers, archivos de colocación y más instrucciones de montaje pueden facilitar la reproducción; no sustituyen a las fuentes editables. Esta guía no presenta cada exportación auxiliar como un archivo obligatorio universal. OSHWA evalúa apertura, no seguridad de vuelo ni validación del rendimiento.

No se modificaron, recompilaron ni reempaquetaron los ejecutables publicados. Sus avisos incorporados y el cumplimiento completo de sus dependencias quedan fuera de esta actualización de fuentes.

## Referencias oficiales

- [Requisitos de certificación](https://certification.oshwa.org/requirements.html).
- [Licencias y fuentes de hardware](https://certification.oshwa.org/process/hardware.html).
- [Licencias de software](https://certification.oshwa.org/process/software.html).
- [Licencias de documentación](https://certification.oshwa.org/process/documentation.html).
- [Publicación oficial de las licencias CERN](https://ohwr.org/licences/).

El inglés es el idioma principal del repositorio; el enlace superior de cada guía permite cambiar a español. El idioma y la presentación visual por sí solos no establecen elegibilidad para OSHWA.
