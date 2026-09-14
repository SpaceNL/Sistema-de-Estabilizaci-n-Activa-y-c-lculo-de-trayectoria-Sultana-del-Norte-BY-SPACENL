<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# CAD design and aerodynamics

Mechanical models, renders, and CFD evidence for the Sultana del Norte vehicle and its active control surfaces.

![Sultana del Norte assembly](renders/ensamble-v1a.png)

## Contents

| Path | Description |
|---|---|
| [`fuentes/`](fuentes/) | Editable Fusion validation assembly, provenance and license |
| [`modelos/`](modelos/) | STL model for inspection or manufacturing |
| [`renders/`](renders/) | Assembly, canard, comparison, and design-result images |
| [`simulacion-cfd/`](simulacion-cfd/) | Captures organized by condition and angle |
| [`material-complementario/`](material-complementario/) | Propulsion drawing separate from the control system |
| [`INVENTARIO.csv`](INVENTARIO.csv) | Source, destination, size, and SHA-256 for each file |

## 3D model

The editable [Fusion validation assembly](fuentes/ensamble-validacion.f3d) was supplied on September 13, 2026. It is published unchanged under CERN-OHL-W-2.0. See the [source guide](fuentes/) for opening instructions and verification limits. Its exact revision correspondence with the existing STL has not been confirmed.

The main file is [`sultana-del-norte-final-naca.stl`](modelos/sultana-del-norte-final-naca.stl). The original delivery contained a “corrected final” STL and a “validation” STL with identical SHA-256 hashes, so this repository retains one unambiguously named copy.

Models used by the application—OBJ, STL, and VTP—are stored in [`04-app-sultana/data/models/`](../04-app-sultana/data/models/).

## CFD evidence

The 72 captures were normalized into two 171 m/s families:

| Angle | Turbulence | Real conditions |
|---:|---:|---:|
| 0° | 7 | 5 |
| 5° | 8 | 6 |
| 10° | 5 | 7 |
| 15° | 9 | 7 |
| 20° | 11 | 7 |

The images support comparisons of fields and design trends, but do not include the mesh, solver case, or every parameter required to reproduce the calculation. They are visual iteration evidence, not definitive aerodynamic validation.

![Adverse-wind comparison](renders/comparativa-viento-adverso.png)

## Complementary material and manufacturing

[`plano-motor-knsb-snl-220-01.pdf`](material-complementario/plano-motor-knsb-snl-220-01.pdf) is an independent motor drawing, not a drawing of the active-stabilization mechanism.

Before manufacturing:

- Confirm units, scale, and tolerances in the CAD program.
- Verify canard clearances, axes, and mechanical limits.
- Perform unpowered, propulsion-free bench checks during assembly.
- Do not treat a CFD screenshot as structural or aerodynamic verification.
