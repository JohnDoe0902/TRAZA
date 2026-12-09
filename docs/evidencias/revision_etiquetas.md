# Revisión humana de las etiquetas (C-8)

> **08/12/2026: fuera de alcance.** Fabrizio decidió no hacer esta revisión. Las métricas del informe usan las etiquetas tal como se redactaron, con ayuda de IA y sin revisión humana, y así hay que decirlo al presentarlas. La herramienta y este procedimiento quedan por si alguien quiere hacerla después.

La hoja de ruta pide 200 solicitudes «etiquetadas y **revisadas por el equipo**». Las etiquetas se redactaron con ayuda de IA. **Al 07/12/2026 nadie ha revisado ninguna: 0 de 200** (`python -m ml.review_dataset estado`). Este es el procedimiento para hacerlo.

## Qué se revisa

| Tanda | Casos | Cuándo salen |
|---|---|---|
| 1 | 41 marcados: señales contradictorias o Gemini no coincide en la categoría | `revisar` |
| 2 | Los 159 restantes | `revisar --todas`, después de los marcados |

Con solo la primera tanda, C-8 sigue **parcial**: la hoja de ruta habla del dataset completo.

## Cómo

```powershell
python -m ml.review_dataset revisar --revisor FH
```

Por cada solicitud se ve el texto, la etiqueta actual, lo que dijeron las reglas y Gemini (también v2 y con ejemplos en las filas 101 a 200) y por qué está marcada. Se responde:

| Opción | Efecto | Justificación |
|---|---|---|
| `c` confirmar | Cuenta como revisada | Obligatoria si el caso está marcado |
| `m` modificar | Propone nuevas categoría, impacto o urgencia | Obligatoria |
| `d` dudosa | **Sigue pendiente**, para decidir en equipo | Obligatoria |
| `s` saltar / `q` salir | No guarda nada de ese caso | — |

Cada decisión se guarda al momento en `ml/data/decisiones_revision.csv` con quién, cuándo, la etiqueta anterior, la final y el porqué. La prioridad no se edita: sale de la matriz.

Conviene decidir mirando primero el texto y la etiqueta: la sugerencia de Gemini es lo que se está evaluando, y copiarla inflaría sus resultados.

## Aplicar y recalcular

```powershell
python -m ml.review_dataset estado
```

```powershell
python -m ml.review_dataset aplicar
```

```powershell
python -m ml.review_dataset aplicar --confirmar
```

```powershell
python -m ml.recalculate
```

`aplicar` sin `--confirmar` solo lista los cambios. `recalculate` usa las predicciones guardadas, **no llama a Gemini** y regenera `modelo_v2.md`, `modelo_v2_validacion.md` y `ml/results/`, indicando cuántas etiquetas se revisaron. Después hay que:

1. Correr `python -m ml.audit_dataset` y `pytest`.
2. Actualizar a mano las cifras y la prueba de McNemar de `evaluacion_gemini.md`, y revisar D-87 (instrucciones v2).
3. No volver a correr `python -m ml.evaluate --gemini` sobre las etiquetas corregidas para «actualizar»: ordena por categoría y cambiaría qué filas caen en desarrollo y en validación.

Comprobado el 07/12/2026: sin cambios de etiquetas, `recalculate` reproduce exactamente las métricas publicadas de las dos evaluaciones (193 y 88 solicitudes comparadas).

## Criterio pendiente del equipo (TRZ-0004)

«Varias personas sin acceso a un sistema»: la especificación (sección 19) lo etiqueta SOFTWARE y el dataset lo etiqueta ACCESOS en tres casos. Hay que decidirlo **antes** de revisar esos tres y dejar el mismo criterio en los dos sitios. Cambiar la especificación necesita el visto bueno del equipo.
