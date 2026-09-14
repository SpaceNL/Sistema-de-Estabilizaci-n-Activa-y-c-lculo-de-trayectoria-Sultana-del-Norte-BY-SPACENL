<p align="right"><a href="README.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Electrónica

Esquemáticos, PCB, lista de materiales y modelos tridimensionales de la aviónica de Sultana del Norte.

![PCB de Sultana del Norte](pcb/pcb-3d-vista-03.png)

## Contenido

| Ruta | Descripción |
| --- | --- |
| [`fuentes/`](fuentes/README.es.md) | Exportaciones editables Altium/Protel y enlaces al proyecto original EasyEDA |
| [`esquematicos/`](esquematicos/) | Esquema completo en SVG y PNG |
| [`pcb/`](pcb/) | Layout, vistas 2D/3D y captura del editor |
| [`bom/interactive-bom.html`](bom/interactive-bom.html) | Lista de materiales interactiva |
| [`modelos-3d/`](modelos-3d/) | PCB en STEP, OBJ y MTL |
| [`recursos/`](recursos/) | Identidad visual usada en el diseño |
| [`INVENTARIO.csv`](INVENTARIO.csv) | Origen, destino, tamaño y SHA-256 |

## Revisión disponible

La [entrega de fuentes editables](fuentes/README.es.md) se añadió el 13 de septiembre de 2026 bajo CERN-OHL-W-2.0. El esquemático se identifica como `Schematic1`, versión V1.0, e incluye ESP32-S3, BNO085, BMP390, GPS MAX10S, microSD, nRF24L01, cuatro conectores de servo y regulación de alimentación.

![Esquemático de la aviónica](esquematicos/esquematico-sultana.png)

## Revisión publicada de hardware y firmware

El proyecto nativo EasyEDA, las exportaciones Altium/Protel, el mapa de pines del firmware y la documentación ahora describen la misma revisión publicada:

| Señal | Asignación publicada |
| --- | ---: |
| I²C SDA / SCL | GPIO 8 / GPIO 9 |
| GPS PPS / RX del ESP32 / TX del ESP32 | GPIO 16 / GPIO 18 / GPIO 17 |
| Servos 1–4 | GPIO 1, GPIO 2, GPIO 21, GPIO 48 |

La guía distingue el proyecto nativo EasyEDA de sus exportaciones alternativas Altium/Protel. Las comprobaciones normales de continuidad y alimentación forman parte del procedimiento de montaje físico.

## Archivos para fabricación e inspección

- [`pcb-sultana.step`](modelos-3d/pcb-sultana.step): modelo mecánico de intercambio.
- [`pcb-sultana.obj`](modelos-3d/pcb-sultana.obj) y [`pcb-sultana.mtl`](modelos-3d/pcb-sultana.mtl): visualización de malla y materiales.
- [`interactive-bom.html`](bom/interactive-bom.html): localización y revisión de componentes.
- [`esquematico-sultana.svg`](esquematicos/esquematico-sultana.svg): versión vectorial del diagrama.

## Seguridad eléctrica

- No alimentes servos desde el regulador lógico de 3.3 V.
- Verifica tierra común, polaridad y corriente disponible antes de conectar cargas.
- No conectes directamente una carga de despliegue al GPIO de alerta.
- Valida la PCB y el firmware como una pareja de revisiones antes de cualquier ensayo dinámico.
