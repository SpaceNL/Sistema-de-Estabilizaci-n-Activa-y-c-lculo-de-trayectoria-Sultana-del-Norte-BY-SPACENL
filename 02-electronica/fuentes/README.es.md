<p align="right"><a href="README.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Fuentes electrónicas editables · SNL-HW-2026.09

## Proyecto nativo y exportaciones

| Archivo | Formato y procedencia |
|---|---|
| [Proyecto nativo EasyEDA](easyeda/sultana-del-norte-2026-09-13.epro2) | Descargado del proyecto público original con EasyEDA Pro V3.2.148, File → Save as → Project Save as (Local), formato V3, sin contraseña |
| [PCB1.pcbdoc](altium/Board1/PCB1.pcbdoc) | Exportación ASCII Altium/Protel de PCB entregada por el propietario; encabezado Protel_Advanced_PCB 5.01 |
| [P1.schdoc](altium/Board1/Schematic1/P1.schdoc) | Exportación ASCII Altium/Protel del esquema entregada por el propietario; encabezado Schematic Capture ASCII 5.0 |

El proyecto nativo se descargó y las exportaciones se recibieron el 13 de septiembre de 2026. Se conserva la estructura de carpetas y todos los archivos fuente de hardware se publican sin cambios internos como revisión SNL-HW-2026.09.

## Proyecto original

- [Proyecto público OSHWLab](https://oshwlab.com/yeyozmtz/project_qgoirizd).
- [Editor original EasyEDA Pro](https://pro.easyeda.com/editor#id=6a0903112fda4167889fad5f1827ac12).

El editor público muestra Board1, Schematic1 y PCB1 bajo CERN-OHL-W-2.0. El EPRO2 archivado contiene `project2.json` y el diseño nativo EPRU; todas las comprobaciones CRC del ZIP pasaron. Los archivos Altium/Protel son las exportaciones editables alternativas entregadas por el propietario.

Usa Open Project de EasyEDA Pro para el EPRO2. Las exportaciones Altium/Protel son archivos editables alternativos, no sustituyen el formato original de EasyEDA. Ábrelas/impórtalas con una herramienta EDA compatible y verifica conectividad, bibliotecas y geometría antes de fabricar.

## Licencia y metadatos históricos

Los diseños propios se publican bajo [CERN-OHL-W-2.0](../../LICENSES/CERN-OHL-W-2.0.txt), igual que en el editor público. Consulta [LICENSE](../../LICENSE) y los [avisos de terceros](../../THIRD_PARTY_NOTICES.es.md) para el alcance, recursos de proveedores y componentes comerciales. Los hashes y tamaños están en el [inventario de electrónica](../INVENTARIO.csv).

La descripción pública de OSHWLab identifica la revisión vigente con BNO085, cuatro canards y 200 Hz, y enlaza el paquete completo de fuentes en GitHub. La licencia CERN-OHL-W-2.0 del proyecto permite uso comercial conforme a sus términos; el pie genérico de OSHWLab no modifica la licencia seleccionada.

El [mapa publicado de hardware y firmware](../README.es.md#revisión-publicada-de-hardware-y-firmware) está sincronizado entre la fuente nativa, las exportaciones, el firmware y la documentación.
