<p align="right"><a href="OSHWA.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Open-source hardware: submission preparation

Status: sources and license scope updated September 13, 2026. **Not an OSHWA certification or a submitted application.**

## Public source and license index

| Contribution | Editable source / documentation | License |
|---|---|---|
| Original mechanical design | [Fusion validation assembly and provenance](01-diseno-cad/fuentes/) | [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt) |
| Original electronics integration | [Native EasyEDA project, Altium exports and public editor](02-electronica/fuentes/) | CERN-OHL-W-2.0 |
| Original firmware | [Three ESP32-S3 programs and setup](03-firmware-esp32/) | [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt) |
| Original ground-station/simulation software | [Application sources, dependencies and build instructions](04-app-sultana/) | GPL-3.0-or-later |
| Original documentation and illustrations | [English/Spanish PDF and editable reports](05-documentacion/) | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Third-party Kutta component | [Source and original license](04-app-sultana/kutta/) | [MIT, Cesar Gimenes](LICENSES/Kutta-MIT.txt) |

The [root LICENSE](LICENSE) grants rights by contribution type. These licenses allow commercial use and modification under their respective terms; no NC or ND condition is added. CERN-OHL-W-2.0 preserves the hardware license already displayed on the original EasyEDA project.

## Scope to describe in an application

The team's original contributions are the published mechanical/control-surface designs, avionics integration/PCB, firmware, desktop software and accompanying documentation. This is not a claim to open the internal designs of purchased sensors, processors, radio modules, servos or other commercial components. Third-party libraries, symbols, footprints, models and cited works retain their own rights; see [third-party notices](THIRD_PARTY_NOTICES.md).

The complementary propulsion drawing and historical documents are separately identified in the area guides; they must not be mistaken for a complete, validated propulsion system within an active-stabilization application.

## Remaining checks before declaring conformity

1. Open the Fusion archive and downloaded native EasyEDA project in their authoring tools. Check that the distributed sources include the necessary components/libraries and references to edit the team's contribution. The delivery hashes and EasyEDA ZIP CRCs are verified; that does not prove source completeness or conversion fidelity.
2. Identify the physical hardware revision and its corresponding source snapshot. The Fusion file is labelled validation; equivalence with the final STL is unconfirmed. Preserve and reconcile the [existing schematic/firmware discrepancy notice](02-electronica/README.md#known-differences-from-current-firmware).
3. Review contribution ownership and third-party asset permissions before attesting to rights in the application. This update preserves notices but is not a full dependency or rights audit.
4. Clarify the external OSHWLab page: its CERN-OHL-W-2.0 label conflicts with a platform-level non-commercial statement. Its description also refers to older hardware. The editable public project and downloaded native archive were inspected; no owner-only edits were made to OSHWLab.
5. Have the responsible applicant review the current OSHWA form and agreement, select the actual project/version and submit it. Do not add an OSHWA certification identifier or mark before one has been issued.

Gerbers, pick-and-place files and further assembly instructions can improve reproducibility; they are not replacements for editable sources. This guide does not present each auxiliary export as a universal mandatory submission file. OSHWA evaluates openness, not flight safety or performance validation.

Existing executable releases have not been changed, rebuilt or repackaged. Their bundled notices and complete dependency compliance are outside this source-only update.

## Official references

- [Certification requirements](https://certification.oshwa.org/requirements.html).
- [Hardware licensing and source checklist](https://certification.oshwa.org/process/hardware.html).
- [Software licensing](https://certification.oshwa.org/process/software.html).
- [Documentation licensing](https://certification.oshwa.org/process/documentation.html).
- [CERN license publisher](https://ohwr.org/licences/).

English is the repository's primary presentation language; the link at the top of each guide switches to Spanish. Language and visual presentation do not themselves establish OSHWA eligibility.
