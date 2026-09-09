<p align="right"><a href="comparacion-fisica-canards.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# Physical comparison with and without canards

The Sultana del Norte application compares two complete physical configurations under identical launch conditions:

1. a vehicle with four canards and active correction;
2. a vehicle with neither canards nor a correction system.

The second variant is not a visual copy with PID disabled. Each variant retains its own mass, center of gravity, inertia, center of pressure, and aerodynamic model imported from an OpenRocket project.

## Configuration contract

| Variant | `canards_present` | `correction_enabled` |
|---|---:|---:|
| With canards | `true` | `true` |
| Without canards | `false` | `false` |

Active correction without physical canards is invalid. For the canardless variant, the core requires zero actuators and produces zero canard force, moment, deflection, and control command.

## Shared inputs

A comparison uses the same launch site, altitude, rail, date, time, weather profile, engine, thrust curve, integration interval, duration, and paired Monte Carlo perturbations. Differences can therefore be attributed to each physical model and the correction system rather than accidental environmental changes.

## OpenRocket import

Before accepting an `.ork` pair, the application checks base geometry, surfaces, recovery, motor mount, and common structural components. Differences associated with the canard assembly and its electronics are allowed.

Each import decision is classified as `imported`, `derived`, `substituted`, `ignored`, or `pending`. Saved `<flightdata>` elements are recorded as ignored: they are not inputs, calibration targets, or acceptance criteria.

## Results and traceability

The map and 3D scene draw both trajectories against a shared clock. Comparative export produces telemetry for each variant, a difference table, an input SHA-256 manifest, and `flightdata_policy: ignored`. Paired Monte Carlo reuses the same random perturbation for every flight pair and generates two comparable landing ellipses.

## Limitations

The comparison remains `preliminary_analysis` while mass/inertia, propulsion, or aerodynamics are uncalibrated. It does not replace bench tests, validated CFD, or flight testing.
