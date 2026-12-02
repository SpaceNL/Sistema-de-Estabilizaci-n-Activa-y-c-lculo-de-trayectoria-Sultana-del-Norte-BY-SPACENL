<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

[Reviewed materials from ExpoCiencias Nacional 2026](ExpoCiencias-2026.md)

# Sultana del Norte documentation

Original report text, editable documents, translations and illustrations are licensed under [CC-BY-SA-4.0](../LICENSES/CC-BY-SA-4.0.txt). See [LICENSE](../LICENSE) for technical-design/software exceptions and [third-party notices](../THIRD_PARTY_NOTICES.md) for credited external material. This directory notice covers the existing reports without altering their payloads. See the [open-source hardware publication record](../OSHWA.md).

This directory contains the curated technical documentation for the **Sultana del Norte active flight-stabilization and correction system**. Current and historical documents are separated so an earlier revision is not mistaken for the present hardware or software definition.

## Current technical report

| Language | Status | Formats |
|---|---|---|
| English | **Current international reference** | [PDF](informe-tecnico/Sultana-del-Norte-Technical-Report-2026.pdf) · [Editable DOCX](informe-tecnico/Sultana-del-Norte-Technical-Report-2026.docx) |
| Spanish | **Current original-language reference** | [PDF](informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.pdf) · [Editable DOCX](informe-tecnico/Reporte-tecnico-Sultana-del-Norte-2026.docx) |

The 26-page report covers the problem statement, architecture, electronics, physical model, control, firmware, CAD, CFD, desktop application, stated validation, limitations, and appendices. Application v1.1.0 was produced after the report's editorial cutoff; for the canard/no-canard comparison, OpenRocket import, and current limits, the versioned code and area guides take precedence.

## Complementary material

| Document | Status | Recommended use | Formats |
|---|---|---|---|
| CAD design report | Complementary | Geometry, mechanical integration, four-surface configuration, and preliminary CFD | [PDF](material-complementario/Informe-diseno-CAD-Sultana-del-Norte.pdf) · [DOCX](material-complementario/Informe-diseno-CAD-Sultana-del-Norte.docx) |
| ExpoCiencias NL protocol, May 2026 | **Historical** | Development traceability and initial proposal | [PDF](material-complementario/Protocolo-ExpoCiencias-NL-mayo-2026.pdf) · [DOCX](material-complementario/Protocolo-ExpoCiencias-NL-mayo-2026.docx) |

> [!CAUTION]
> The May protocol describes an earlier stage—including a BNO055, two canards, and preliminary frequencies. Do not use it as a wiring map, component list, or current firmware specification.

## Current operational guides

- [Sultana desktop application](../04-app-sultana/README.md)
- [ESP32-S3 firmware](../03-firmware-esp32/README.md)
- [Electronics and avionics](../02-electronica/README.md)
- [CAD design and CFD](../01-diseno-cad/README.md)

## Architecture and curation

See [system architecture](arquitectura/arquitectura-del-sistema.md) and the [physical canard comparison contract](arquitectura/comparacion-fisica-canards.md). Included documents were reviewed textually and visually; the PDFs are verified exports of their DOCX sources. File sizes and hashes are in [INVENTARIO.csv](INVENTARIO.csv).
