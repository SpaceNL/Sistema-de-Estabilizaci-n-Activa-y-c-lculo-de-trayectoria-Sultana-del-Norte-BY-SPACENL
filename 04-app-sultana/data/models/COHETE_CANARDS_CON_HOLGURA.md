# Canards con holgura: geometría comprobada para ±15°

Abre/importa `cohete_canards_con_holgura.step` en Fusion 360. Es una copia nueva;
el documento que ya tenías abierto en Fusion no se modificó. Los originales
STEP y F3D, y la copia anterior `cohete_canards_ajustados.step`, siguen intactos.
La copia anterior sirve para encaje estático; esta revisión añade la holgura
que autorizaste para evitar interferencias al girar.

## Modificación limitada a las raíces

- Holgura neutra seleccionada: **0.33 mm**. Medida: 0.329991–0.330000 mm.
- Raíces curvas coaxiales al tubo: radio 25.53 mm frente a 25.20 mm del tubo.
- Se mantienen las posiciones y ejes de la copia estática: no se movieron
  otra vez los canards para crear la holgura; se recortaron solamente las raíces.
- Perfiles fuera del recorte conservados; ocho sólidos y cuatro canards
  independientes. Taladros abiertos de diámetro 5 mm y mismos ejes radiales.
  La entrada de cada taladro se recorta junto con la raíz; no se añadió eje,
  soporte ni material para cerrar agujeros.
- Retiro total por raíz respecto al original: aproximadamente 135.714 mm³
  (1.9995% de su volumen). Sólo 74.760 mm³ más que en la copia estática.
- Tubo, cola, tapa y ojiva conservan literalmente las entidades de sus B-reps
  originales, incluidas curvas y transformaciones de ensamble.

Se seleccionó una holgura uniforme conservadora: el ancho tangencial acotado
de 4.023903 mm a cada lado exige 0.329119 mm para garantizar una cota radial
de 0.01 mm frente al tubo; se redondeó a pasos de 0.01 mm. Es una elección
geométrica mediante cotas, no un mínimo exacto optimizado punto por punto,
ni una tolerancia de fabricación certificada.

## Comprobaciones sobre el STEP exportado

El archivo se reimportó en otro proceso CAD. Se usaron los taladros físicos,
no pivotes visuales. La auditoría `cohete_canards_con_holgura.motion.json`
comprueba:

- 31 posiciones desde −15° hasta +15°, en pasos de 1°.
- Ocho posiciones con un solo canard a ±15° y los otros tres neutros.
- Dos combinaciones independientes: (+15, −15, +5, −5) y (−10, +7, −3, +12)°.
- **Cero volumen de intersección canard/tubo en las 41 posiciones.**
- Separación mínima entre posiciones muestreadas: **0.153127 mm**, cerca de ±12°.
- Conservación del volumen de los canards durante sus rotaciones rígidas.

Además del muestreo, hay una comprobación continua conservadora: cada canard
queda más allá del plano tangente radial del tubo, con cota de separación
mayor que 0.009698 mm, incluyendo el error medido de alineación del eje.
La rotación sobre ese eje no puede cruzar el plano. Los límites del barrido
de ±15° también excluyen los otros canards y cuerpos; su menor separación
conservadora por cajas envolventes es 13.420 mm. La cifra 0.153127 mm es
el mínimo **muestreado**, no el mínimo exacto certificado de todo el recorrido.

El alcance es la geometría del archivo identificado por su hash, dentro de
±15°, el rango actual de la pestaña CFD. No prueba servos, apoyos, montaje,
deformación, resistencia, impresión ni holguras reales tras fabricar.

## Pruebas y evidencia

- Siete pruebas CAD pasan, incluida reimportación, radios, separación, taladros,
  preservación literal de los demás cuerpos y rechazo de offsets inválidos.
- Suite completa: **215 pruebas pasan**, 1264 avisos preexistentes de
  dependencias, en 413.05 s. Registro: `out/cfd/canard-clearance-suite-retry.log`.
  El primer intento sin avance fue detenido sólo en sus procesos de pruebas;
  su registro quedó conservado. El diagnóstico del reintento imprimió trazas
  al superar 60 s en exportación/reimportación CAD; esas pruebas terminaron
  correctamente: fueron trazas de diagnóstico, no fallos de las pruebas.
- `.fit.json`: modificación y separación neutra; `.motion.json`: giro y cotas.
- `_preview.vtp` y `_preview.json`: tessellation CAD, no malla volumétrica CFD.
- `cohete_canards_con_holgura_vista.png`: vista de la zona de canards en neutro
  y con giro independiente. El tubo se recorta sólo en la imagen para ver las
  raíces; el STEP completo conserva su longitud original.
- Auditor reproducible puntual: `out/cfd/audit_canard_clearance.py`.

Para generar otra revisión (elige un destino que no exista):

```text
.venv/Scripts/python.exe -m app.services.step_canard_fit data/models/cohete_con_canards.step data/models/otra_revision.step --root-clearance-mm 0.33
```

La utilidad por sí sola deja `motion_validated=false`; la revisión publicada
lo tiene verdadero sólo tras su auditoría independiente, con alcance geométrico.

## Lo que falta para SU2

Esta revisión elimina la interferencia de las raíces. **No se ejecutó SU2 ni
se aceptó una malla volumétrica de esta revisión.** `cfd_validated=false` y
`mechanism_or_fabrication_validated=false` permanecen explícitos.
Falta mallar el aire exterior con las cinco paredes identificadas, resolver
correctamente las holguras y aperturas, comprobar calidad y convergencia SU2.
No se cambió el modelo por defecto, las variables de configuración, el backend
ni el ejecutable del proyecto en este ajuste CAD.

SHA256 de esta revisión:
`06f7fb3e57b7550e04de328565b6d1e9a0dab255b9d9660e4d8238e923ac62ca`.

SHA256 del STEP original:
`013ceaed162cedb11c41109f139563b94a8c377ffa857df33c347fd9cdb96bfe`.

SHA256 del F3D original:
`de3089901cef8b2c4487cb4cb4bf6be6d1b48962c54a7a9861cf90d8a7cb0906`.
