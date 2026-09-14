<p align="right"><a href="MANIFESTO_DE_CONTENIDO.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Content manifest

## September 13, 2026: editable sources and licensing supplement

Added one native Fusion validation assembly, two owner-supplied Altium/Protel exports and one native EasyEDA Pro V3 project downloaded from the public editor. Their provenance, sizes and SHA-256 hashes are recorded in the [CAD](01-diseno-cad/INVENTARIO.csv) and [electronics](02-electronica/INVENTARIO.csv) inventories. Payloads are unchanged; historical counts below describe the earlier delivery.

The [root license mapping](LICENSE) now grants CERN-OHL-W-2.0 for original hardware, GPL-3.0-or-later for original software and CC-BY-SA-4.0 for original documentation/illustrations. Kutta remains MIT. See the bilingual [open-source hardware publication record](OSHWA.md). No executable or previous release archive was changed.

This document records how the original delivery was transformed into the curated Sultana del Norte publication.

## Selection rules

- Keep one copy of each identical file.
- Prioritize editable models, manufacturing files, and readable technical evidence.
- Distribute full videos, photographs, and large packages through GitHub Releases.
- Exclude material unrelated to the active flight-stabilization and correction system.
- Clearly separate current documentation from drafts and historical revisions.
- Do not publish virtual environments, caches, temporary results, or superseded binaries.

## Status by area

| Area | Source | Destination | Status |
|---|---|---|---|
| Mechanical design and CFD | Technical delivery | `01-diseno-cad/` | Curated: 97 files in Git and 12 unique large assets reserved for Releases |
| Electronics | Technical delivery | `02-electronica/` | Curated: all 15 delivered files included |
| ESP32 firmware | Local workspace | `03-firmware-esp32/` | Complete: three clean, buildable sketches |
| Application | Local workspace | `04-app-sultana/` | Complete: Python, C++, and Go sources, configurations, and data |
| Documentation | Technical delivery | `05-documentacion/` | Curated: bilingual technical report, architecture, and code-linked guides |
| Large multimedia | Technical delivery | GitHub Releases | Ready: 162 photos/videos, 12 dynamic CAD assets, and one interactive BOM |

## Verified decisions

### CAD and CFD

- The delivery contained 126 files and 109 unique SHA-256 contents.
- Git includes 97 unique items: the STL model, a complementary drawing, renders, and 72 CFD results.
- Twelve unique dynamic HTML, MP4, and ZIP assets were reserved for Releases.
- Seventeen exact duplicates were discarded; the two differently named review STL files had the same hash.
- File-level details are listed in [`01-diseno-cad/INVENTARIO.csv`](01-diseno-cad/INVENTARIO.csv).

### Electronics

- All 15 delivered files had distinct SHA-256 hashes and were retained.
- STEP, OBJ, MTL, and BOM files remain in their original formats; public paths were normalized.
- Details are listed in [`02-electronica/INVENTARIO.csv`](02-electronica/INVENTARIO.csv).

### Software

- Virtual environments, caches, results, builds, and older executables were excluded.
- Application v1.1.0 contains the Python, C++, and Go source, reproducible configuration, and reference OpenRocket models.
- Previous public-facing identity was removed from routes, UI, project protocol, and documentation.
- Versioned binaries remain outside Git history and are published as GitHub Release assets.

### Documentation

- The current technical report is published in English and Spanish as verified DOCX and PDF files.
- The CAD report remains complementary material in both formats.
- The May 2026 protocol remains a historical revision and does not define current hardware or firmware.
- Superseded manuals were omitted; useful instructions were consolidated into the current firmware, electronics, CAD, and application guides.
- File hashes are listed in [`05-documentacion/INVENTARIO.csv`](05-documentacion/INVENTARIO.csv).

### Licenses

- Kutta's original MIT text is preserved in [`LICENSES/Kutta-MIT.txt`](LICENSES/Kutta-MIT.txt).
- Attribution and the original-code licensing status are explained in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Closed v1.0.0 packages

| Asset | Approximate size | Status |
|---|---:|---|
| Portable Windows application | 413.15 MiB | ZIP fully verified |
| Single-file Windows application | 410.27 MiB | Executable opened and visually reviewed |
| Main ExpoCiencias 2026 video | 686.29 MiB | Complete selected-delivery copy |
| Technical and multimedia material | 876.62 MiB | ZIP fully verified; 175 assets and two guide documents |

All four assets are below GitHub Releases' 2 GiB per-file limit. Their hashes are published in the v1.0.0 `SHA256SUMS.txt`.
