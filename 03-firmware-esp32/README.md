<p align="right"><a href="README.es.md"><img alt="Ver en español" src="https://img.shields.io/badge/Ver_en-Espa%C3%B1ol-f57c00?style=for-the-badge"></a></p>

# ESP32-S3 firmware

Original firmware is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE) for the full GPL text and the [repository scope notice](../LICENSE) for documentation and third-party exceptions.

This directory contains the three Sultana del Norte avionics programs. The sketches remain separate so each function can be bench-tested and uploaded from Arduino IDE without the desktop application.

## Programs

| Program | Function | Path |
|---|---|---|
| Diagnostics | Bench tests for sensors, storage, GPS, radio, and servos | [`diagnostico/Diagnostico_Sultana/`](diagnostico/Diagnostico_Sultana/) |
| Flight control | Attitude estimation, PID control, telemetry, and state machine | [`control-de-vuelo/Control_Vuelo_Sultana/`](control-de-vuelo/Control_Vuelo_Sultana/) |
| Ground station | nRF24 reception and serial telemetry output | [`estacion-terrena/Estacion_Terrena_Sultana/`](estacion-terrena/Estacion_Terrena_Sultana/) |

## Verified platform

- Board: ESP32-S3 Dev Module
- FQBN: `esp32:esp32:esp32s3`
- ESP32 core: 3.3.2
- Serial monitor: 115200 baud
- Radio: nRF24L01, channel 76, 250 kbps, 16-bit CRC
- Project address: `SNL01`
- Telemetry protocol: version 2, 32-byte packets
- Shared mechanical limit: ±20° through `CanardLimits.h`

Verified libraries: Adafruit BNO08x 1.2.5, Adafruit BMP3XX 2.1.6, Adafruit BusIO, Adafruit Unified Sensor, ESP32Servo 3.1.3, RF24 1.5.0, and TinyGPSPlus.

## Current firmware pin map

| Signal | GPIO |
|---|---:|
| BNO085 reset / interrupt | 4 / 5 |
| microSD CS | 6 |
| nRF24 IRQ / CSN / CE | 7 / 10 / 14 |
| I²C SCL / SDA | 9 / 18 |
| SPI MOSI / MISO / SCK | 11 / 12 / 13 |
| GPS PPS / RX / TX | 15 / 16 / 17 |
| Servos 1–4 | 41, 2, 21, 47 |
| Parachute alert | 40 |

> [!CAUTION]
> Some electronics images represent a different wiring revision. Compare this map with the manufactured PCB and physical harness before powering actuators.

## Safety interlocks

The public flight-control sketch ships with physical outputs disabled:

```cpp
const bool PERMITIR_MOVIMIENTO_CANARDS = false;
const bool MEZCLA_Y_SENTIDOS_VALIDADOS = false;
const bool HABILITAR_SALIDA_PARACAIDAS = false;
```

Do not change these values until mechanical calibration, servo direction, and the mixing matrix have been validated. Never connect the alert output directly to a deployment load.

## Build

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/diagnostico/Diagnostico_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/control-de-vuelo/Control_Vuelo_Sultana
arduino-cli compile --fqbn esp32:esp32:esp32s3 03-firmware-esp32/estacion-terrena/Estacion_Terrena_Sultana
```

The diagnostic sketch requires `ARMAR SERVOS X08` before generating PWM. Flight control accepts `ARMAR SULTANA`, `DESARMAR`, and `ESTADO`; commands remain in Spanish for backward compatibility with the existing serial protocol. Canards remain locked while either movement interlock is `false`.

Reference results from August 17, 2026, with ESP32 core 3.3.2:

| Program | Flash | Global RAM |
|---|---:|---:|
| Diagnostics | 455,483 bytes | 27,320 bytes |
| Flight control | 429,243 bytes | 27,808 bytes |
| Ground station | 321,739 bytes | 20,800 bytes |
