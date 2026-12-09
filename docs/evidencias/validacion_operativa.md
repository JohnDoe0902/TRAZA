# Validación operativa en el servidor (Fabrizio con Johan)

Reúne en un solo lugar lo que falta comprobar en Azure. Cada paso remite a su procedimiento detallado, que no se repite acá. La columna «Resultado» se llena solo con lo que se observe en el servidor. Al 08/12 por la noche **ningún paso de la tabla se ha ejecutado en el servidor**; los avances previos están abajo.

## Reglas

- Solo con Johan presente y con su autorización para cada paso que provoque un fallo.
- Nada disruptivo en producción: los fallos se simulan con `simular_fallo.sh`, que se puede revertir, y con tickets sintéticos que se cierran al terminar.
- Sin escaneo activo ni pruebas de carga contra el servidor compartido sin autorización escrita del equipo. Los escaneos activos se hacen en una copia local (`zap/autenticado.md`).
- Ninguna captura con el `.env`, tokens, DSN, correos personales ni teléfonos.

## Pasos

| # | Qué se valida | Quién | Cómo | Se cumple si | Riesgo | Resultado |
|---|---|---|---|---|---|---|
| 1 | Gemini en Azure | Fabrizio | `prueba_observabilidad.md` B, pasos 1 a 3 | El ticket sintético queda clasificado por `gemini` | Ninguno | Pendiente |
| 2 | Latencia y tokens reales | Johan | Mismo procedimiento, paso 4: la línea «La IA (gemini…) tardó N ms y usó M tokens» | Hay cifras reales; se anotan N y M | Ninguno | Pendiente |
| 3 | ID de correlación | Johan | En esas líneas, el `correlation_id` coincide con el de la bitácora del ticket | Mismo UUID en log y bitácora | Ninguno | Pendiente |
| 4 | Exportación de métricas | Fabrizio | Paso 5: `/monitoreo` y «Exportar CSV» con la facultad elegida | `measured_calls` subió en 1 y el CSV coincide con el panel | Ninguno | Pendiente |
| 5 | Respaldo | Johan | Paso 6: `simular_fallo.sh gemini on`, un ticket, `gemini off` | `CLASSIFICATION_FALLBACK` y el ticket no se pierde | Bajo, reversible. Hoy el ticket se asigna solo (D-89): cerrarlo al terminar | Pendiente |
| 6 | Sentry del servidor | Johan | Poner `SENTRY_DSN` en el `.env` del servidor y `python scripts/sentry/validar.py --enviar` desde el contenedor web | Llegan los 3 eventos sin datos personales, como en la prueba local (`prueba_observabilidad.md` C) | Ninguno | Pendiente: el proyecto `traza-servidor` ya existe (08/12); falta poner el DSN en el servidor |
| 7 | Pruebas con Docker | Johan | `pruebas_omitidas.md`, «Para ejecutarlas todas», sobre la versión final | Las 9 de `test_backup_restore.py` aprobadas (las otras 35 ya pasan en la CI) | Ninguno, en su equipo | Pendiente |
| 8 | Carga autorizada | Johan, si el equipo lo aprueba | `scripts/carga/` con el perfil del panel y pocos usuarios, en horario sin uso | Sin errores 5xx; se anotan P95 y memoria | Medio: la VM tiene menos de 1 GB. Solo con aprobación escrita y monitoreo de `simular_fallo.sh vigilar` | No autorizado aún |
| 8b | Panel con datos reales | Fabrizio | Entrar como admin a `/monitoreo` en el servidor; revisar filtros, facultad y CSV, solo lectura | Las cifras del panel coinciden con el CSV y no hay errores en la consola | Ninguno | Pendiente: falta una cuenta admin del servidor |
| 9 | Cierre | Fabrizio | `simular_fallo.sh estado`; cerrar los tickets sintéticos; anotar fecha y cifras acá | Todo restaurado | — | Pendiente |

## Avances previos (08/12)

| Qué | Resultado |
|---|---|
| Despliegue | Johan desplegó `f51b31f` en el servidor; `/health` respondió ok (según su aviso; no lo midió Fabrizio) |
| Telegram de Fabrizio | Vinculado con la cuenta `tecnico2@traza.test` para la prueba conjunta |
| Proyecto de Sentry del servidor | Creado (`traza-servidor`, plataforma FastAPI, solo errores). El DSN no va en el repositorio: se entrega a Johan por privado |
| Lo mismo en local | Revisión del panel, Gemini real, respaldo y Sentry hechos en una copia local con datos sintéticos (`capturas_integrante_c/`). No reemplazan a esta tabla |

## Para coordinar

> Johan: para cerrar la observabilidad en Azure necesito unos 30 minutos contigo (pasos 1 a 6 y 8b de `docs/evidencias/validacion_operativa.md`). El único paso que provoca un fallo es el 5, con `simular_fallo.sh gemini on/off`. ¿Puedes además poner el `SENTRY_DSN` del servidor y correr las 9 pruebas de copias con Docker? La carga en el servidor solo si el equipo la aprueba.
