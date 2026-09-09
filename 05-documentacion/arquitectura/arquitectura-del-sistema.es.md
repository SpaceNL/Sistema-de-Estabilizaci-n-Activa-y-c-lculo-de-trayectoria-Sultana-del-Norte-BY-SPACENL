<p align="right"><a href="arquitectura-del-sistema.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Arquitectura del sistema

Sultana del Norte distribuye la adquisición, el control, la telemetría y el análisis entre la aviónica embarcada y una estación terrestre.

```mermaid
flowchart LR
    subgraph Vehiculo["Vehículo experimental"]
        Sensores["BNO085 · BMP390 · GPS"] --> ESP32["ESP32-S3<br/>estimación y control"]
        ESP32 --> Seguridad["Interbloqueos y límites"]
        Seguridad --> Canards["4 actuadores / canards"]
        ESP32 --> Registro["Registro microSD"]
        ESP32 <--> RadioV["Radio nRF24L01"]
    end

    RadioV <--> RadioT["Estación terrestre ESP32-S3"]
    RadioT --> App["Aplicación Sultana del Norte"]
    App --> Telemetria["Telemetría y análisis"]
    App --> Simulacion["Simulación 6-DoF<br/>y comparación física"]
    App --> CFD["Laboratorio CFD y túnel 2D"]
```

## Responsabilidades

| Componente | Responsabilidad principal | Fuente vigente |
|---|---|---|
| Firmware de vuelo | Leer sensores, estimar actitud, calcular órdenes, registrar y transmitir | [`03-firmware-esp32/control-de-vuelo/`](../../03-firmware-esp32/control-de-vuelo/) |
| Firmware de diagnóstico | Validar módulos y recorridos de actuadores en banco | [`03-firmware-esp32/diagnostico/`](../../03-firmware-esp32/diagnostico/) |
| Estación terrestre | Recibir radio y exponer telemetría rotulada | [`03-firmware-esp32/estacion-terrena/`](../../03-firmware-esp32/estacion-terrena/) |
| Aplicación Windows | Configurar escenarios, simular, visualizar y analizar | [`04-app-sultana/`](../../04-app-sultana/) |
| Electrónica | Interconexión física, alimentación, adquisición y actuación | [`02-electronica/`](../../02-electronica/) |
| Mecánica | Integración del módulo y geometría aerodinámica | [`01-diseno-cad/`](../../01-diseno-cad/) |

## Contratos importantes

- La dirección de radio propia del sistema es `SNL01` en ambos extremos.
- Los paquetes binarios de vuelo y las líneas de estación terrestre deben mantenerse compatibles.
- Los actuadores permanecen bloqueados por defecto hasta validar cableado, mezcla, sentidos y límites en banco.
- El límite mecánico común es ±20° y se comparte entre firmware y pruebas nativas mediante `03-firmware-esp32/CanardLimits.h`.
- La comparación con/sin canards mantiene entradas comunes y modelos físicos independientes; consulta [comparacion-fisica-canards.md](comparacion-fisica-canards.md).
- El pinout definido en firmware es la referencia de software. El esquema electrónico conserva discrepancias documentadas que requieren confirmación física antes de energizar actuadores.
- Los resultados CFD y HIL conservados son modelados o preliminares salvo que el documento indique explícitamente una medición experimental.
