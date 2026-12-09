# Validación operativa en el servidor (Fabrizio con Johan)

Reúne en un solo lugar lo que falta comprobar en Azure. Cada paso remite a su procedimiento detallado, que no se repite acá. La columna «Resultado» se llena solo con lo que se observe en el servidor. Al 08/12 por la noche solo se ejecutó el paso 8b; los demás siguen pendientes. Los avances previos están abajo.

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
| 8b | Panel con datos reales | Fabrizio | Entrar como admin a `/monitoreo` en el servidor; revisar filtros, facultad y CSV, solo lectura | Las cifras del panel coinciden con el CSV y no hay errores en la consola | Ninguno | **Cumplido (08/12, 23:38–23:40)**, ver «Resultado del paso 8b» |
| 9 | Cierre | Fabrizio | `simular_fallo.sh estado`; cerrar los tickets sintéticos; anotar fecha y cifras acá | Todo restaurado | — | Pendiente |

## Resultado del paso 8b (08/12, 23:38–23:40)

Fabrizio entró al servidor con su cuenta de administrador de la FISI (`fabrizio.admin`) y revisó `/monitoreo` solo con lecturas: no creó, cambió ni cerró nada.

| Comprobación | Resultado |
|---|---|
| Panel contra CSV, sin filtros | Las 15 cifras comparadas coinciden: 14 tickets, 14 abiertos, 12 con plazo vencido, 6 avisos y 6 trabajos fallidos, 0 en cola, primera atención 18,4 h (1106,8 min); Gemini 6 clasificaciones, 2 respaldos, éxito 75 %, 8 llamadas medidas, latencia media 5806 ms, P50 · P95 · P99 6112 · 10208 · 10213 ms, tokens 2445 · 428 · 2873; reglas 8 |
| Filtros, panel contra CSV | Prioridad alta 8 = 8; Software 4 = 4; 08/12 8 = 8; 07/12 6 = 6; desde 2030 0 = 0 con «No hay tickets con estos filtros.»; fechas invertidas 14 = 14 con el aviso «La fecha inicial es posterior a la final» |
| Facultad | El admin ve solo la FISI y no tiene selector. `?facultad=1` (la suya) da 200; `?facultad=2`, `3` y `99` dan **403** en el panel, el CSV y `/api/dashboard/metrics` |
| Gráficos | Los 5 gráficos de Chart.js se dibujaron |
| Consola | Sin errores de la página. Solo los 403 de las propias pruebas de facultad ajena |
| Capturas | `capturas_integrante_c/11_servidor_panel_fisi.jpg` y `12_servidor_ia_en_uso.jpg` |

Hubo una diferencia en la primera comparación: el panel mostraba 1 trabajo en cola y 1 respaldo, y el CSV de 10 s después, 0 en cola y 2 respaldos. En ese intervalo el worker clasificó TRZ-0014 (respaldo por tiempo agotado, 23:38). Al recargar, todo coincidió. No es un defecto: el panel es una foto del momento.

Lo que muestran las cifras reales, para el equipo:
- **Gemini en Azure tarda más que en la evaluación.** Media de 5,8 s contra 3,7 s, y 2 de 8 llamadas (25 %) agotaron los 10 s, contra 3,5 % de fallas en la evaluación. Son 8 llamadas, poca muestra; conviene vigilarlo antes de la exposición.
- **Plazos.** 12 de 14 tickets con el plazo vencido y 0 % de cumplimiento. Son tickets de prueba que nadie atendió, no un error del cálculo.
- **Avisos.** 6 avisos y 6 trabajos fallidos (TRZ-0008, TRZ-0010, TRZ-0011 y otros): los revisa Johan.

## Avances previos (08/12)

| Qué | Resultado |
|---|---|
| Despliegue | Johan desplegó `f51b31f` en el servidor; `/health` respondió ok (según su aviso; no lo midió Fabrizio) |
| Telegram de Fabrizio | Vinculado con la cuenta `tecnico2@traza.test` para la prueba conjunta |
| Proyecto de Sentry del servidor | Creado (`traza-servidor`, plataforma FastAPI, solo errores). El DSN no va en el repositorio: se entrega a Johan por privado |
| Lo mismo en local | Revisión del panel, Gemini real, respaldo y Sentry hechos en una copia local con datos sintéticos (`capturas_integrante_c/`). No reemplazan a esta tabla |

## Para coordinar

> Johan: para cerrar la observabilidad en Azure necesito unos 30 minutos contigo (pasos 1 a 6 y 8b de `docs/evidencias/validacion_operativa.md`). El único paso que provoca un fallo es el 5, con `simular_fallo.sh gemini on/off`. ¿Puedes además poner el `SENTRY_DSN` del servidor y correr las 9 pruebas de copias con Docker? La carga en el servidor solo si el equipo la aprueba.
