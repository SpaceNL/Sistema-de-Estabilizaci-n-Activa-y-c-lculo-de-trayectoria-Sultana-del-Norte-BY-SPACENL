# Canards ajustados al cilindro: encaje estático a 0°

Archivo para abrir/importar en Fusion 360: `cohete_canards_ajustados.step`.
Es una copia nueva. El STEP original y el archivo nativo F3D no se modificaron.
Esta revisión NO está validada todavía para canards móviles ni para CFD SU2.

## Cambio autorizado

Se recolocaron los cuatro canards, centrando sus raíces respecto al tubo y
recortando únicamente esas raíces con el cilindro exterior de radio 25.2 mm.
Cada raíz tiene una superficie curva de contacto de aproximadamente 226.55 mm².
Se mantienen los cuatro canards como sólidos independientes y los agujeros
radiales de articulación de radio 2.5 mm. No se añadieron soportes/ejes ni se
rellenaron agujeros. Se retiraron aproximadamente 60.95 mm³ de cada raíz (0.90%
del volumen de cada canard); el resto de sus perfiles se conserva.

| Canard, dirección CAD | Traslación X, Y, Z (mm) |
| --- | --- |
| C1, −X | +8.619849, 0, 0 |
| C2, +Y | +5.352247, −3.267602, 0 |
| C3, +X | +2.084646, 0, 0 |
| C4, −Y | +5.352247, +3.267602, 0 |

## Verificación de la copia exportada

- Ocho sólidos independientes reimportados en un proceso CAD nuevo.
- Cuatro contactos: distancia geométrica cero dentro de tolerancia de 0.0001 mm.
- Volumen de intersección canard/tubo: 0 mm³ en posición neutra.
- Tubo, cola, tapa y ojiva: entidades geométricas STEP originales conservadas
  literalmente. No se adoptó el primer intento de reexportación completa de OCC,
  que reescribía la representación de la cola.
- Tres pruebas CAD pasan; suite completa: 211 pruebas pasan, con 1264 avisos
  preexistentes de dependencias, en 365.36 s. Registro:
  `out/cfd/canard-fit-suite.log`.

## Limitación comprobada al girar

La prueba utiliza los ejes radiales reales de los agujeros, no pivotes visuales.
Un encaje curvo exacto al cilindro en neutro no garantiza libertad de giro.

| Deflexión comprobada de los cuatro canards | Interferencia por canard (mm³) |
| --- | --- |
| 0° | 0 |
| +5° / −5° | 2.8681–2.9550 |
| +15° / −15° | 2.4235–2.4236 |

Por eso `motion_validated` y `cfd_validated` siguen siendo falsos. Antes de
simular el movimiento hay que decidir una holgura o revisar la unión de
articulación; eso cambia el requisito de contacto curvo exacto sin separación.
No se hizo ese cambio adicional sin consultarlo. Estas son poses muestreadas,
no una certificación mecánica ni una comprobación de todo el recorrido continuo.

## Evidencia y reproducción

- `cohete_canards_ajustados.fit.json`: operaciones, volúmenes y contactos neutros.
- `cohete_canards_ajustados.motion.json`: interferencias de las poses comprobadas.
- `cohete_canards_ajustados_preview.vtp` y `.json`: vista CAD, no resultado CFD.
- `cohete_canards_ajustados_comparacion.png`: comparación visual a 0°; el recorte
  del tubo se usa sólo en la imagen para mostrar la zona de las raíces.
- Utilidad: `python/app/services/step_canard_fit.py`; rechaza sobrescribir origen
  o revisiones existentes. Para repetirla hay que elegir otro nombre de destino.

SHA256 del STEP original:
`013ceaed162cedb11c41109f139563b94a8c377ffa857df33c347fd9cdb96bfe`.

SHA256 de la revisión:
`0db3784a1773996b496fa73b8693d5f38ce0e692bc628af0d8d5b4bb7f9687a5`.

No se cambió el modelo por defecto de la aplicación, no se ejecutó SU2 con esta
revisión y no se afirmó que su malla volumétrica esté aceptada.
