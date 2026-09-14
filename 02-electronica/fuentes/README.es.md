<p align="right"><a href="README.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Fuentes electrónicas editables

## Proyecto nativo y exportaciones

| Archivo | Formato y procedencia |
|---|---|
| [Proyecto nativo EasyEDA](easyeda/sultana-del-norte-2026-09-13.epro2) | Descargado del proyecto público original con EasyEDA Pro V3.2.148, File → Save as → Project Save as (Local), formato V3, sin contraseña |
| [PCB1.pcbdoc](altium/Board1/PCB1.pcbdoc) | Exportación ASCII Altium/Protel de PCB entregada por el propietario; encabezado Protel_Advanced_PCB 5.01 |
| [P1.schdoc](altium/Board1/Schematic1/P1.schdoc) | Exportación ASCII Altium/Protel del esquema entregada por el propietario; encabezado Schematic Capture ASCII 5.0 |

El proyecto nativo se descargó y las exportaciones se recibieron el 13 de septiembre de 2026. Esta fecha no declara una nueva revisión de hardware. Se conserva la estructura de carpetas de las exportaciones. Los cuatro archivos fuente de hardware de esta entrega, incluido el ensamble Fusion del área CAD, se publican sin cambios internos.

## Proyecto original

- [Proyecto público OSHWLab](https://oshwlab.com/yeyozmtz/project_qgoirizd).
- [Editor original EasyEDA Pro](https://pro.easyeda.com/editor#id=6a0903112fda4167889fad5f1827ac12).

El editor se pudo consultar sin iniciar sesión y mostró Board1, Schematic1 y PCB1 bajo CERN-OHL-W-2.0. El EPRO2 archivado contiene `project2.json` y documentos EPRU; todas las comprobaciones CRC del ZIP pasaron. No se ha probado reabrir la descarga en EasyEDA ni la fidelidad de conversión de los archivos Altium.

Usa Open Project de EasyEDA Pro para el EPRO2. Las exportaciones Altium/Protel son archivos editables alternativos, no sustituyen el formato original de EasyEDA. Ábrelas/impórtalas con una herramienta EDA compatible y verifica conectividad, bibliotecas y geometría antes de fabricar.

## Licencia y metadatos históricos

Los diseños propios se publican bajo [CERN-OHL-W-2.0](../../LICENSES/CERN-OHL-W-2.0.txt), igual que en el editor público. Consulta [LICENSE](../../LICENSE) y los [avisos de terceros](../../THIRD_PARTY_NOTICES.es.md) para el alcance, recursos de proveedores y componentes comerciales. Los hashes y tamaños están en el [inventario de electrónica](../INVENTARIO.csv).

El archivo nativo conserva la descripción original en español, que menciona BNO055, dos canards y un lazo de 100 Hz. Esa descripción histórica difiere de la documentación actual del repositorio. No se reescribió dentro de la fuente nativa. OSHWLab también mostró un aviso general de la plataforma que prohíbe el uso comercial y contradice su etiqueta CERN; queda pendiente aclararlo externamente, no es una restricción añadida por este repositorio.

Las [diferencias documentadas entre firmware y esquema](../README.es.md) aún requieren identificar la revisión física correspondiente. Publicar las fuentes no las resuelve ni acredita aptitud de fabricación o vuelo.
