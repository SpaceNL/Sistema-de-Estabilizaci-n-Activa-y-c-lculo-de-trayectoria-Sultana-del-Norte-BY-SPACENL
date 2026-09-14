<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Editable electronics sources

## Native project and portable exports

| File | Format and provenance |
|---|---|
| [EasyEDA native project](easyeda/sultana-del-norte-2026-09-13.epro2) | Downloaded from the public original project using EasyEDA Pro V3.2.148, File → Save as → Project Save as (Local), V3 format, without a password |
| [PCB1.pcbdoc](altium/Board1/PCB1.pcbdoc) | Owner-supplied Altium/Protel ASCII PCB export; header identifies Protel_Advanced_PCB 5.01 |
| [P1.schdoc](altium/Board1/Schematic1/P1.schdoc) | Owner-supplied Altium/Protel ASCII schematic export; header identifies Schematic Capture ASCII 5.0 |

The native project was downloaded and the owner's exports were received on September 13, 2026. This date does not assert a new hardware revision. The export folder hierarchy is preserved. All four hardware-source payloads in this delivery, including the Fusion assembly in the CAD area, are published without internal edits.

## Original project

- [Public OSHWLab project](https://oshwlab.com/yeyozmtz/project_qgoirizd).
- [Original EasyEDA Pro editor](https://pro.easyeda.com/editor#id=6a0903112fda4167889fad5f1827ac12).

The editor was accessible without signing in and displayed Board1, Schematic1 and PCB1, with CERN-OHL-W-2.0. The archived EPRO2 contains `project2.json` and an EPRU document payload; all ZIP CRC checks passed. Reopening the downloaded archive in EasyEDA and conversion fidelity of the Altium exports have not been tested.

Use EasyEDA Pro's Open Project command for the EPRO2. The Altium/Protel exports are alternate editable files, not substitutes for the original EasyEDA format. Open/import them with a compatible EDA tool and verify connectivity, libraries and board geometry before manufacturing.

## License and historical metadata

Original designs are licensed under [CERN-OHL-W-2.0](../../LICENSES/CERN-OHL-W-2.0.txt), consistent with the public editor. See [LICENSE](../../LICENSE) and [third-party notices](../../THIRD_PARTY_NOTICES.md) for scope, vendor assets and commercial components. Hashes and sizes are in the [electronics inventory](../INVENTARIO.csv).

The native archive retains the original project's Spanish description, which refers to BNO055, two canards and a 100 Hz loop. That historical description differs from the current repository documentation. It was not rewritten inside the native source. The OSHWLab page also displayed a platform-level prohibition on commercial use, conflicting with its CERN license label; this remains an external clarification to resolve, not a restriction added by this repository.

The [documented firmware/schematic differences](../README.md#known-differences-from-current-firmware) still require physical revision reconciliation. Publishing sources does not resolve them or establish manufacturing/flight readiness.
