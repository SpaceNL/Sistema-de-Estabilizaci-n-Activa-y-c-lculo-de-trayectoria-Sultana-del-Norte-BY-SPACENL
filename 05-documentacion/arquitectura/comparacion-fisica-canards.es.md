<p align="right"><a href="comparacion-fisica-canards.md"><img alt="View in English" src="https://img.shields.io/badge/View_in-English-1f6feb?style=for-the-badge"></a></p>

# Comparación física con y sin canards

La aplicación Sultana del Norte compara dos configuraciones físicas completas bajo las mismas condiciones de lanzamiento:

1. vehículo con cuatro canards y corrección activa;
2. vehículo sin canards ni sistema de corrección.

La segunda variante no es una copia visual con el PID apagado. Cada variante conserva su propia masa, centro de gravedad, inercias, centro de presión y modelo aerodinámico importados desde un proyecto OpenRocket.

## Contrato de configuración

El núcleo distingue dos propiedades:

| Variante | `canards_present` | `correction_enabled` |
| --- | ---: | ---: |
| Con canards | `true` | `true` |
| Sin canards | `false` | `false` |

No es válida una configuración con corrección activa y canards ausentes. En la variante sin canards, el núcleo exige conteo cero de actuadores y produce fuerza, momento, deflexión y orden de control de canards iguales a cero.

## Entradas comunes

Una comparación usa el mismo:

- sitio, altitud y riel de lanzamiento;
- fecha, hora y perfil meteorológico;
- motor y curva de empuje;
- duración e intervalo de integración;
- conjunto de perturbaciones para cada pareja Monte Carlo.

Esto permite atribuir las diferencias al modelo físico de cada variante y al sistema de corrección, no a cambios accidentales de entorno.

## Importación OpenRocket

Antes de aceptar una pareja `.ork`, la aplicación verifica geometría base, superficies, recuperación, montaje del motor y componentes estructurales comunes. Se permiten las diferencias asociadas al conjunto de canards y a su electrónica.

Cada decisión de importación se clasifica como `importado`, `derivado`, `sustituido`, `ignorado` o `pendiente`. Los elementos `<flightdata>` se registran como ignorados: no son entradas, objetivos de calibración ni criterios de aprobación.

## Resultados y trazabilidad

El mapa y la escena 3D dibujan ambas trayectorias con un reloj común. La exportación comparativa produce:

- una telemetría por variante;
- una tabla de diferencias;
- un manifiesto con huellas SHA-256 de las entradas;
- la declaración `flightdata_policy: ignored`.

El Monte Carlo emparejado reutiliza la misma perturbación aleatoria para cada par de vuelos y entrega dos elipses de aterrizaje comparables.

## Límites

La comparación sigue siendo `preliminary_analysis` mientras masa/inercia, propulsión o aerodinámica no estén calibradas. No sustituye ensayos de banco, CFD validado ni pruebas de vuelo.
