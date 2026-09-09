<p align="right"><a href="arquitectura-del-sistema.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# System architecture

Sultana del Norte distributes acquisition, control, telemetry, and analysis between onboard avionics and a ground station.

```mermaid
flowchart LR
    subgraph Vehicle["Experimental vehicle"]
        Sensors["BNO085 · BMP390 · GPS"] --> ESP32["ESP32-S3<br/>estimation and control"]
        ESP32 --> Safety["Interlocks and limits"]
        Safety --> Canards["4 actuators / canards"]
        ESP32 --> Log["microSD logging"]
        ESP32 <--> AirRadio["nRF24L01 radio"]
    end
    AirRadio <--> Ground["ESP32-S3 ground station"]
    Ground --> App["Sultana del Norte application"]
    App --> Telemetry["Telemetry and analysis"]
    App --> Simulation["6-DoF simulation<br/>and physical comparison"]
    App --> CFD["CFD laboratory and 2D tunnel"]
```

## Responsibilities

| Component | Primary responsibility | Current source |
|---|---|---|
| Flight firmware | Read sensors, estimate attitude, calculate commands, log, and transmit | [`03-firmware-esp32/control-de-vuelo/`](../../03-firmware-esp32/control-de-vuelo/) |
| Diagnostic firmware | Bench-test modules and actuator travel | [`03-firmware-esp32/diagnostico/`](../../03-firmware-esp32/diagnostico/) |
| Ground station | Receive radio packets and expose labeled telemetry | [`03-firmware-esp32/estacion-terrena/`](../../03-firmware-esp32/estacion-terrena/) |
| Windows application | Configure scenarios, simulate, visualize, and analyze | [`04-app-sultana/`](../../04-app-sultana/) |
| Electronics | Physical interconnection, power, acquisition, and actuation | [`02-electronica/`](../../02-electronica/) |
| Mechanics | Module integration and aerodynamic geometry | [`01-diseno-cad/`](../../01-diseno-cad/) |

## Important contracts

- The project radio address is `SNL01` at both ends.
- Binary flight packets and ground-station output lines must remain compatible.
- Actuators are locked by default until bench validation confirms wiring, mixing, directions, and limits.
- The common mechanical limit is ±20° and is shared through `03-firmware-esp32/CanardLimits.h`.
- With/without-canard comparisons share inputs but retain independent physical models; see [the comparison contract](comparacion-fisica-canards.md).
- Firmware pin definitions are the software reference. Documented schematic discrepancies require physical confirmation before actuator power is applied.
- Preserved CFD and HIL results are modeled or preliminary unless a document explicitly identifies an experimental measurement.
