<p align="right"><a href="MANIFESTO_DE_CONTENIDO.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Manifiesto de contenido

## 13 de septiembre de 2026: fuentes editables y licencias

Se añadieron un ensamble nativo de validación Fusion, dos exportaciones Altium/Protel entregadas por el propietario y un proyecto nativo EasyEDA Pro V3 descargado del editor público. Su procedencia, tamaños y SHA-256 están en los inventarios de [CAD](01-diseno-cad/INVENTARIO.csv) y [electrónica](02-electronica/INVENTARIO.csv). Los archivos se conservan sin cambios; los conteos históricos siguientes describen la entrega anterior.

El [alcance de licencias](LICENSE) ahora concede CERN-OHL-W-2.0 al hardware propio, GPL-3.0-or-later al software propio y CC-BY-SA-4.0 a la documentación/ilustraciones propias. Kutta conserva MIT. Consulta el [registro bilingüe de publicación de hardware abierto](OSHWA.es.md). No se modificó ningún ejecutable ni paquete de versiones anteriores.

Este documento registra cómo se transforma la entrega original en la publicación curada de Sultana del Norte.

## Reglas de selección

- Se conserva una sola copia de cada archivo idéntico.
- Se priorizan modelos editables, archivos de fabricación y evidencias técnicas legibles.
- Los videos, fotografías completas y paquetes pesados se entregan mediante GitHub Releases.
- Se excluye material ajeno al sistema de estabilización y corrección activa de vuelo.
- La documentación vigente se distingue de borradores y revisiones históricas.
- No se publican entornos virtuales, cachés, resultados temporales ni binarios antiguos.

## Estado por área

| Área | Fuente | Destino | Estado |
| --- | --- | --- | --- |
| Diseño mecánico y CFD | Entrega técnica | `01-diseno-cad/` | Curado: 97 archivos en Git y 12 activos únicos reservados para Release |
| Electrónica | Entrega técnica | `02-electronica/` | Curado: 15 de 15 archivos incluidos |
| Firmware ESP32 | Área de trabajo local | `03-firmware-esp32/` | Completo: 3 sketches limpios y compilados |
| Aplicación | Área de trabajo local | `04-app-sultana/` | Completo: fuentes Python, C++, Go, configuraciones y datos |
| Documentación | Entrega técnica | `05-documentacion/` | Curada: 3 documentos en DOCX/PDF, arquitectura y manuales enlazados al código |
| Multimedia pesado | Entrega técnica | GitHub Release | Listo: 162 fotos/videos, 12 recursos CAD dinámicos y 1 BOM interactiva |

## Decisiones verificadas

### Diseño CAD y CFD

- La entrega contiene 126 archivos y 109 contenidos únicos por SHA-256.
- Se incluyeron en Git 97 contenidos únicos: modelo STL, plano complementario, renders y 72 resultados CFD.
- Doce contenidos dinámicos únicos —HTML, MP4 y ZIP— se reservaron para la Release.
- Se descartaron 17 copias exactas; entre ellas, los dos STL con nombres de revisión distintos resultaron idénticos.
- El detalle archivo por archivo se encuentra en [`01-diseno-cad/INVENTARIO.csv`](01-diseno-cad/INVENTARIO.csv).

### Electrónica

- Los 15 archivos entregados son distintos por SHA-256 y se conservaron.
- STEP, OBJ, MTL y BOM mantienen su formato original; las rutas públicas se normalizaron.
- El detalle se encuentra en [`02-electronica/INVENTARIO.csv`](02-electronica/INVENTARIO.csv).

### Software

- Se excluyeron entornos virtuales, cachés, resultados, compilaciones y ejecutables anteriores.
- La aplicación v1.1.0 conserva 70 archivos Python, 9 fuentes/cabeceras C++, el módulo Kutta, configuraciones reproducibles y dos modelos OpenRocket de referencia.
- La identidad anterior fue eliminada de rutas, interfaz, protocolo propio y textos públicos.
- Los binarios siguen fuera del historial Git y se publican como activos versionados de GitHub Releases.

## Actualización `v1.1.0`

- Se integró la comparación física con y sin canards, la importación OpenRocket/RASP y el Monte Carlo emparejado.
- Se añadieron pruebas de configuración, importación, visualización, exportación y regresión física.
- Firmware y núcleo nativo comparten el contrato de recorrido mecánico de ±20°.
- El ejecutable único de Windows y su SHA-256 se publican en la Release `v1.1.0`.
- Los paquetes multimedia y la distribución portable histórica permanecen en `v1.0.0`.

### Documentación

- El reporte técnico final de 84 páginas se conserva como referencia integral vigente en DOCX y PDF verificado.
- El informe CAD se conserva como material complementario en ambos formatos.
- El protocolo de mayo de 2026 se conserva como revisión histórica y se advierte que no define el hardware ni el firmware vigentes.
- Cinco manuales anteriores con identidad heredada no se publican; sus instrucciones útiles se consolidaron en los README de firmware, electrónica y aplicación.
- El detalle y los hashes se encuentran en [`05-documentacion/INVENTARIO.csv`](05-documentacion/INVENTARIO.csv).

### Licencias

- Se conserva el texto MIT original del componente Kutta en [`LICENSES/Kutta-MIT.txt`](LICENSES/Kutta-MIT.txt).
- Las atribuciones y el estado de licencia del código propio se explican en [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Paquetes cerrados para `v1.0.0`

| Activo | Tamaño aproximado | Estado |
|---|---:|---|
| Aplicación Windows portable | 413.15 MiB | ZIP verificado íntegramente |
| Aplicación Windows en un archivo | 410.27 MiB | Ejecutable abierto y revisado visualmente |
| Video principal ExpoCiencias 2026 | 686.29 MiB | Copia íntegra de la entrega seleccionada |
| Material técnico y multimedia | 876.62 MiB | ZIP verificado íntegramente; 175 archivos de material y 2 documentos guía |

Los cuatro activos están por debajo del límite de 2 GiB por archivo de GitHub Releases. Sus hashes finales se publican en `SHA256SUMS.txt` junto con la Release `v1.0.0`.
