# Sultana Flight Simulator

Simulador 6-DoF determinista para una plataforma experimental de cuatro canards. El proyecto separa el núcleo de dinámica C++20 de la interfaz PySide6.

> **Seguridad:** esta aplicación es una herramienta de análisis. No controla hardware ni pirotecnia. Una corrida solo se etiqueta como `flight_prediction` cuando los datos de propulsión, masa/inercia y aerodinámica están marcados como calibrados.

## Preparación en Windows

Instale Python 3.11+ y Visual Studio Build Tools (C++). Después ejecute:

```powershell
python run_all.py
python run_all.py --launch
```

## Uso de modelos OpenRocket

En la pestaña principal, **Usar otro modelo de cohete…** acepta un proyecto
OpenRocket `.ork`. Antes de activarlo se muestra una tabla de cinco columnas
con cada decisión: valor OpenRocket, valor utilizado, estado y explicación. Los
estados posibles son `importado`, `derivado`, `sustituido`, `ignorado` y
`pendiente`.

El selector **Modo del cohete** ofrece:

- **Normal:** usa el modelo Sultana del Norte y sus motores KNSB de 10, 15 o
  20 cm.
- **OpenRocket:** usa el fuselaje, masa, CG, inercias, recuperación y
  contribuciones aerodinámicas separadas del `.ork`, pero siempre dentro del
  núcleo 6-DoF propio. No ejecuta OpenRocket ni Java.

El clima actual cargado desde el mapa es el entorno predeterminado en ambos
modos. Si el `.ork` incluye una `<simulation>`, el selector **Entorno** permite
usar voluntariamente su sitio, viento, atmósfera y riel como condiciones de
referencia. Cambiar a esa opción no borra el clima actual guardado y el mapa
sólo se recentra después de confirmarlo.

El motor del `.ork` sólo contiene identificación y digest, no la curva completa.
Para usarlo hay que cargar un archivo RASP `.eng`; se validan fabricante,
designación, diámetro y longitud antes de incorporarlo. El selector de motor
continúa permitiendo usar cualquiera de los tres KNSB con el fuselaje importado:

- **Configuración híbrida:** fuselaje OpenRocket con motor KNSB, o combinación
  de fuentes distinta de la referencia completa.
- **Reproducción OpenRocket:** fuselaje `.ork`, motor validado `.eng` y entorno
  de referencia del `.ork`.

Ambos modos producen el mismo tipo de resultado y trazan la trayectoria en el
mapa y en la escena 3D existentes. La exportación registra las fuentes, las
decisiones de importación y el SHA-256 del `.eng`. Los resultados guardados en
`<flightdata>` por OpenRocket se muestran únicamente por transparencia: no se
usan como referencia numérica, porque no representan necesariamente el clima
real aplicado por Sultana.

Una curva `.eng` externa y un modelo importado permanecen clasificados como
`preliminary_analysis`: no se convierten automáticamente en datos calibrados ni
en una predicción operativa.

## Comparación física con y sin canards

En **Simulador 3D y entorno** hay dos selectores principales: **Simulación
normal** y **Simular sin canards**. El segundo muestra exclusivamente su
submenú físico y pliega las demás tarjetas para dejarlo visible de inmediato.
Dentro de ese submenú, **Comparar también con la simulación normal** ejecuta
ambos vuelos de forma atómica con el mismo clima, punto de lanzamiento, riel y
motor. Para la variante sin canards se recalculan la masa, el CG y las inercias;
además, sus fuerzas, momentos, deflexiones y salida de control de canards son
cero exacto.

- Sin activar la comparación se ejecuta únicamente el cohete físicamente sin
  canards.
- **Elegir archivo con canards…** y **Elegir archivo sin canards…** permiten
  reemplazar cualquiera de los dos `.ork`. Antes de aceptar el par, **Ver
  informe…** muestra qué fue importado, sustituido o ignorado y comprueba que la
  diferencia física corresponda a los canards.
- Las tarjetas **Lanzamiento y entorno**, **Comparación física de canards** y
  **Clima, dispersión y reproducción** se pueden plegar. El panel lateral tiene
  desplazamiento vertical, mientras los selectores y el botón final permanecen
  siempre disponibles.

El clima actual del mapa es la opción predeterminada y el selector de motor es
común para los dos vuelos. En el mapa y la escena 3D, naranja significa **con
canards** y azul significa **sin canards**; la leyenda permite ocultar una
trayectoria sin borrar sus resultados. La animación mantiene ambos cohetes en
el mismo reloj físico. Las tarjetas de dispersión se agrupan en un panel
vertical fijo, con colores y controles de plegado independientes, de modo que
no se montan ni se tapan entre sí.

El selector **Mostrar en detalle** cambia qué variante alimenta las pestañas de
telemetría y CFD. En la variante sin canards, la telemetría identifica el
sistema como ausente y CFD prepara snapshots de cuerpo fijo, sin zonas móviles
de canards.

Si se activa **Calcular dispersión de aterrizaje**, la comparación usa Monte
Carlo emparejado: cada pareja recibe exactamente las mismas perturbaciones y se
dibujan dos elipses. **Exportar CSV/Parquet** guarda una telemetría por variante,
una tabla de diferencias calculadas por Sultana y un manifiesto trazable que
declara `flightdata_policy: ignored`. El ejecutable portátil conserva estos
archivos en la carpeta `out` situada junto al `.exe`; una ejecución desde el
código fuente usa `CANSAT/out`. Cuando termina una comparación, la tabla de
resultados se abre en una ventana flotante no bloqueante; **Ver resultados…**
permite volver a abrirla sin cubrir permanentemente el mapa.

El selector STL del laboratorio sólo cambia la superficie cerrada que se
malla en CFD; no aporta masa ni CG. Un STL personalizado debe estar en metros
y usar +X como eje longitudinal.

## Túnel de viento 2D integrado

La pestaña **Túnel de viento 2D** ejecuta la versión de escritorio de Kutta
directamente dentro de la ventana Qt. No usa WebAssembly, QtWebEngine, un
servidor local ni un navegador. El código Go editable vive en `kutta/` y el
binario interno compilado en `tools/kutta/kutta.exe`. Sultana lo inicia,
incrusta y cierra automáticamente: no hay que abrir una segunda aplicación.

La preparación normal instala Go 1.26.5 de forma local en `tools/go/` y compila
Kutta automáticamente, sin modificar la instalación global de Windows:

```powershell
python run_all.py --launch
```

Para preparar solamente el túnel de viento:

```powershell
python build_kutta.py
```

`run_all.py` crea `.venv`, instala dependencias Python, instala CMake/Ninja, descarga las dependencias C++ y ejecuta CTest y pytest. La UI funciona con una vista 2D de reserva cuando QtWebEngine no está instalado.

El comando Ãºnico para preparar y abrir todo es:

```powershell
python run_all.py --launch
```

La tercera pestaÃ±a, **Laboratorio CFD del cohete**, carga el OBJ real, articula los cuatro canards superiores y permite guardar escenarios completos bajo `configs/scenarios/`. Para ejecutar CFD necesita que Docker Desktop estÃ© iniciado; descarga bajo demanda `opencfd/openfoam-default:2512` y conserva cada caso y su log en `out/cfd/`.

## Datos

`configs/vehicle/sultana_4canard.yaml` contiene valores de ingeniería preliminar. Reemplace los datos por mediciones y marque cada bloque de calibración antes de confiar en el estado predictivo.

## Modelo y calibración

La configuración actual implementa un flujo de validación trazable:

- `data/calibration/parameter_registry.yaml` registra unidad, fuente, fecha, incertidumbre y estado de cada parámetro crítico. Los valores `pending` o `estimated` conservan la clasificación `preliminary_analysis`.
- La masa, CG e inercias se interpolan desde `data/mass_profiles/`; el empuje se lee de su propia curva y la aerodinámica de `data/aerodynamics/` por Mach. Sustituya los archivos preliminares por ensayos de banco, CFD o túnel de viento.
- El entorno usa ISA desde presión/temperatura de superficie o un `weather.profile_csv` con temperatura, presión, humedad y viento contra altitud.
- El modelo incluye riel, limitaciones/retardo de los cuatro servos, detección de apogeo, retardo e inflado gradual del paracaídas y telemetría simulada de IMU, barómetro y GPS.
- La pestaña de simulación puede ejecutar Monte Carlo reproducible para entregar intervalo de apogeo, elipse de aterrizaje al 95% y sensibilidades. La pestaña de telemetría permite comparar una corrida con un CSV de vuelo sin modificar el registro original.

Los CSV de perfil atmosférico, masa y aerodinámica se validan antes de llegar al núcleo. La predicción de vuelo queda bloqueada hasta que los tres bloques de calibración (empuje, masa/inercia y aerodinámica) se aprueben tras revisar sus fuentes e incertidumbres.
