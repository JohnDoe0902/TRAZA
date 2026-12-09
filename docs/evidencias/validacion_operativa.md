# Validación operativa en el servidor (Fabrizio con Johan)

Reúne en un solo lugar lo que falta comprobar en Azure. Cada paso remite a su procedimiento detallado, que no se repite acá. La columna «Resultado» se llena solo con lo que se observe en el servidor. Entre el 08/12 por la noche y el 09/12 de madrugada se cumplieron los pasos 1 a 6, 8b y 9. Falta el 7, que se corre sobre la versión final, y el 8 no está autorizado. Los avances previos están abajo.

## Reglas

- Solo con Johan presente y con su autorización para cada paso que provoque un fallo.
- Nada disruptivo en producción: los fallos se simulan con `simular_fallo.sh`, que se puede revertir, y con tickets sintéticos que se cierran al terminar.
- Sin escaneo activo ni pruebas de carga contra el servidor compartido sin autorización escrita del equipo. Los escaneos activos se hacen en una copia local (`zap/autenticado.md`).
- Ninguna captura con el `.env`, tokens, DSN, correos personales ni teléfonos.

## Pasos

| # | Qué se valida | Quién | Cómo | Se cumple si | Riesgo | Resultado |
|---|---|---|---|---|---|---|
| 1 | Gemini en Azure | Fabrizio | `prueba_observabilidad.md` B, pasos 1 a 3 | El ticket sintético queda clasificado por `gemini` | Ninguno | **Cumplido (08/12, 23:54)**: TRZ-0015, ver «Resultado de los pasos 1, 4 y 9» |
| 2 | Latencia y tokens reales | Johan | Mismo procedimiento, paso 4: la línea «La IA (gemini…) tardó N ms y usó M tokens» | Hay cifras reales; se anotan N y M | Ninguno | **Cumplido (08/12, 23:37)**: TRZ-0013, Gemini tardó 2511 ms y usó 491 tokens. Ver «Resultado de los pasos 2, 3, 5, 6 y 9» |
| 3 | ID de correlación | Johan | En esas líneas, el `correlation_id` coincide con el de la bitácora del ticket | Mismo UUID en log y bitácora | Ninguno | **Cumplido (08/12, 23:38)**: el mismo UUID en el registro y en toda la bitácora de TRZ-0013 y de TRZ-0014 |
| 4 | Exportación de métricas | Fabrizio | Paso 5: `/monitoreo` y «Exportar CSV» con la facultad elegida | `measured_calls` subió en 1 y el CSV coincide con el panel | Ninguno | **Cumplido (09/12, 00:03)**: de 8 a 9; panel y CSV coinciden |
| 5 | Respaldo | Johan | Paso 6: `simular_fallo.sh gemini on`, un ticket, `gemini off` | `CLASSIFICATION_FALLBACK` y el ticket no se pierde | Bajo, reversible. Hoy el ticket se asigna solo (D-89): cerrarlo al terminar | **Cumplido (08/12, 23:38)**: TRZ-0014 quedó con `CLASSIFICATION_FALLBACK` por tiempo agotado, se clasificó con reglas, se asignó y no se perdió. Se cerró en el paso 9 |
| 6 | Sentry del servidor | Johan | Poner `SENTRY_DSN` en el `.env` del servidor, recrear web, worker y bot, y correr `python scripts/sentry/validar.py --enviar` en un contenedor aparte: la imagen no trae `scripts/` (ver «Resultado de los pasos 2, 3, 5, 6 y 9») | Llegan los 3 eventos sin datos personales, como en la prueba local (`prueba_observabilidad.md` C) | Ninguno | **Cumplido (09/12, 00:18)**: llegaron los 3 eventos sin señuelos, ver «Comprobación de Sentry en el servidor» |
| 7 | Pruebas con Docker | Johan | `pruebas_omitidas.md`, «Para ejecutarlas todas», sobre la versión final | Las 9 de `test_backup_restore.py` aprobadas (las otras 35 ya pasan en la CI) | Ninguno, en su equipo | Pendiente |
| 8 | Carga autorizada | Johan, si el equipo lo aprueba | `scripts/carga/` con el perfil del panel y pocos usuarios, en horario sin uso | Sin errores 5xx; se anotan P95 y memoria | Medio: la VM tiene menos de 1 GB. Solo con aprobación escrita y monitoreo de `simular_fallo.sh vigilar` | No autorizado aún |
| 8b | Panel con datos reales | Fabrizio | Entrar como admin a `/monitoreo` en el servidor; revisar filtros, facultad y CSV, solo lectura | Las cifras del panel coinciden con el CSV y no hay errores en la consola | Ninguno | **Cumplido (08/12, 23:38–23:40)**, ver «Resultado del paso 8b» |
| 9 | Cierre | Fabrizio y Johan | `simular_fallo.sh estado`; cerrar los tickets sintéticos; anotar fecha y cifras acá | Todo restaurado | — | **Cumplido (09/12, 00:18)**: TRZ-0015 cerrado por el solicitante (00:06); TRZ-0013 y TRZ-0014 cerrados a las 00:17; `estado`: «Fallo activo: ninguno» |

## Resultado de los pasos 1, 4 y 9 (08/12, 23:54 – 09/12, 00:06)

Un ticket sintético recorrió el ciclo completo en el servidor. Fabrizio inició sesión con cada cuenta de prueba y las acciones se hicieron desde el navegador.

| Hora | Cuenta | Qué pasó |
|---|---|---|
| 23:54:08 | `solicitante1` (Elena Quispe) | Registró TRZ-0015 «[Prueba de validación] Sin internet en el laboratorio 3» |
| 23:54:10 | Sistema | **Gemini** (`gemini-3.5-flash-lite`, confianza 0,95): Redes, área completa, urgencia alta → **crítica**. Por diferencia en el panel, unos 1,9 s y 497 tokens |
| 23:54:14 | Sistema | Asignación automática a Carla Ríos (`tecnico2`) por menor carga |
| 00:03 | `fabrizio.admin` | Paso 4: «Llamadas medidas» subió de 8 a 9 y Gemini de 6 a 7. Panel y CSV coinciden: 15 tickets, éxito 78 %, media 5367 ms, P50 · P95 · P99 5772 · 10207 · 10213 ms, tokens 2869 · 501 · 3370 |
| 00:04 | `tecnico2` (Carla Ríos) | Inició la atención y propuso la solución; el ticket pasó a «Pendiente de confirmación» |
| 00:06:47 | `solicitante1` | Respondió «Sí, se solucionó» por la web: **Cerrado** |

La bitácora registró cada paso con su autor (capturas `13_servidor_gemini_trz0015.jpg` y `14_servidor_trz0015_cerrado.jpg`). El `correlation_id` no se muestra en la web: compararlo con el registro es el paso 3, de Johan.

## Resultado de los pasos 2, 3, 5, 6 y 9 (08/12, 23:37 – 09/12, 00:18)

Johan, por SSH en el servidor, con la versión `354d66b`. Los dos tickets sintéticos se registraron como `solicitante3`, que no tiene Telegram y no recibe avisos, con un script dentro del contenedor web que llama a `ticket_service.create_ticket`, el mismo servicio que usa la página de registro. Las horas son de Lima; las del registro del worker están convertidas desde UTC.

| Hora | Qué pasó |
|---|---|
| 23:37:53 | Se registró TRZ-0013 «Proyector del aula de prueba sin imagen» |
| 23:37:57 | El worker escribió la línea del paso 2: Gemini tardó 2511 ms y usó 491 tokens. Clasificación: hardware, impacto de equipo, urgencia media → **alta** |
| 23:37:59 | Asignación automática a `tecnico2` por menor carga |
| 23:38:24 | `simular_fallo.sh gemini on` |
| 23:38:31 | Se registró TRZ-0014, con el mismo texto y «(respaldo)» al final del título |
| 23:38:43 | Gemini agotó el tiempo (10196 ms): `CLASSIFICATION_FALLBACK` y clasificación por reglas → impacto individual, prioridad **media** |
| 23:38:45 | Asignación automática a `tecnico1`; la cola quedó sin pendientes |
| 23:38 | `simular_fallo.sh gemini off`; `estado`: «Fallo activo: ninguno» y `/health` ok. Gemini estuvo cortado menos de un minuto |
| 00:07:53 | TRZ-0013 (alta) seguía sin atender y venció su plazo de primera atención de 30 min: `SLA_BREACHED`, `ADMIN_ALERT` y aviso A10 al Telegram del admin de pruebas, enviado 2 s después |
| 00:17:05 | Paso 9: TRZ-0013 y TRZ-0014 cerrados con el flujo normal |
| 00:17 | Paso 6: `SENTRY_DSN` en el `.env`; web, worker y bot recreados; `/health` ok |
| 00:18 | Paso 6: los 3 errores de `validar.py --enviar` |

**Pasos 2 y 3.** Las líneas del registro, copiadas tal cual. El worker se recreó a las 00:17 para cargar Sentry, así que ya no aparecen en `docker compose logs`.

```json
{"time": "2026-12-09T04:37:57.747+00:00", "level": "INFO", "logger": "traza.classification", "message": "La IA (gemini, modelo gemini-3.5-flash-lite) tardó 2511 ms y usó 491 tokens", "ticket_code": "TRZ-0013", "correlation_id": "9ad2d949-dd68-4ab0-b952-ce99976896f9"}
{"time": "2026-12-09T04:38:43.180+00:00", "level": "WARNING", "logger": "traza.classification", "message": "La IA (gemini) falló por timeout (TimeoutError); se clasifica con reglas", "ticket_code": "TRZ-0014", "correlation_id": "e1cffb97-cf04-40c8-b4ce-8fea6b0aa7d6"}
```

El `correlation_id` de la primera línea es el mismo de los 4 eventos de la bitácora de TRZ-0013 (`TICKET_CREATED`, `TICKET_CLASSIFIED`, `TICKET_ASSIGNED` y `TICKET_STATUS_CHANGED`). El de la segunda es el mismo de los 5 eventos de TRZ-0014: los mismos más `CLASSIFICATION_FALLBACK`.

La bitácora guarda la hora en que empieza la transacción del worker, no la del final. Por eso el `CLASSIFICATION_FALLBACK` de TRZ-0014 figura a las 23:38:32, aunque el tiempo límite venció a las 23:38:43. Las horas de la tabla de arriba salen del registro.

**Paso 5.** TRZ-0014 no se perdió: `CLASSIFICATION_FALLBACK` con `{"reason": "timeout", "failed_provider": "gemini"}`, clasificado por reglas y asignado. Con el mismo texto, Gemini dio prioridad alta (TRZ-0013) y las reglas, media (TRZ-0014).

**Paso 6.** El procedimiento de la tabla no funcionaba tal cual: la imagen del contenedor web no copia `scripts/`, y con `APP_ENV=production` el script se niega a provocar errores. Se hizo así:

1. `SENTRY_DSN` agregado al `.env` del servidor sin mostrarlo en pantalla, con copia previa del `.env` y permisos 600.
2. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-deps web worker bot`, para que los tres procesos carguen Sentry; `/health` ok. Desde ese momento, los errores reales del servidor van a `traza-servidor` con el entorno «production».
3. Los 3 errores de prueba, en un contenedor aparte con la misma imagen y el mismo `.env`, sin tocar los que atienden: `docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --no-deps -T -e APP_ENV=development -v "$PWD/scripts:/app/scripts:ro" web python scripts/sentry/validar.py --enviar`. El script cambia el entorno a «pruebas», no toca la base y no llama a Gemini ni a Telegram.

Lo que llegó a Sentry lo revisó Fabrizio: ver «Comprobación de Sentry en el servidor».

**Paso 9.** TRZ-0013 y TRZ-0014 se cerraron a las 00:17:05 con el flujo normal, con un script que usa las cuentas del técnico asignado y del solicitante: el técnico inició la atención y propuso la solución («Prueba de validación operativa, sin incidente real: no se intervino ningún equipo.») y el solicitante respondió Sí por la web. Después, `simular_fallo.sh estado` mostró «Fallo activo: ninguno» y `/health` ok, con 0 en cola y los 6 fallidos del simulacro de Telegram.

**Llamadas a Gemini en el servidor.** De la bitácora (evento `TICKET_CLASSIFIED`); son la fuente de las cifras del capítulo de IA.

| Ticket | Hora | Respondió | ms | Tokens | Nota |
|---|---|---|---|---|---|
| TRZ-0007 | 08/12, 01:44 | Sí | 5772 | 480 | |
| TRZ-0008 | 08/12, 01:57 | Sí | 1286 | 476 | |
| TRZ-0009 | 08/12, 01:59 | No | 10214 | 0 | Simulacro «Gemini sin respuesta» |
| TRZ-0010 | 08/12, 02:00 | Sí | 6999 | 478 | |
| TRZ-0011 | 08/12, 02:12 | Sí | 6451 | 474 | |
| TRZ-0012 | 08/12, 14:53 | Sí | 3022 | 474 | |
| TRZ-0013 | 08/12, 23:37 | Sí | 2511 | 491 | Paso 2 |
| TRZ-0014 | 08/12, 23:38 | No | 10196 | 0 | Simulacro del paso 5 |
| TRZ-0015 | 08/12, 23:54 | Sí | 1853 | 497 | Paso 1 |

Las 7 que respondieron: media 3985 ms, mediana 3022 ms, máxima 6999 ms y 481 tokens por llamada (3370 en total).

## Comprobación de Sentry en el servidor (paso 6, 09/12)

Johan puso el DSN y envió los 3 errores de `validar.py` (entorno «pruebas») a las 00:18. Fabrizio los revisó en `traza-servidor` con la API de Sentry:

| Evento | Proceso | Qué llegó |
|---|---|---|
| `8ecaf8f6` | web | `ValidacionSentry`, archivo y línea; la URL de prueba y el método, sin cuerpo, consulta, cookies ni cabeceras |
| `143dfa60` | worker | `ValidacionSentry`, archivo y línea |
| `773845d1` | bot | `ValidacionSentry`, archivo y línea |

En ninguno aparecen los señuelos buscados (`23d38b18b81b`, `c6291db54dc3`, `00f65264fefb`, «unmsm.edu.pe», «AIza», «mi jefa»). Ninguno tiene mensaje, variables, usuario ni IP. El evento de la web sí llegó, aunque el script muestra `null` como identificador, igual que en local.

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

Hubo una diferencia en la primera comparación: el panel mostraba 1 trabajo en cola y 1 respaldo, y el CSV de 10 s después, 0 en cola y 2 respaldos. En ese intervalo el worker clasificó TRZ-0014, el ticket del simulacro de Johan (paso 5), por reglas. Al recargar, todo coincidió. No es un defecto: el panel es una foto del momento.

Lo que muestran las cifras reales, para el equipo:
- **Los 2 tiempos agotados son simulacros, no lentitud de Gemini.** TRZ-0009 es del simulacro «Gemini sin respuesta» del 08/12 (`pruebas_de_fallos.md`) y TRZ-0014 es el paso 5. El panel cuenta esas llamadas fallidas en la latencia y en los tokens, por eso su media (5,8 s) y su P95 (10,2 s) salen altos. Las 7 llamadas reales: 0 tiempos agotados, media 3985 ms, mediana 3022 ms, máxima 6999 ms y unos 481 tokens por llamada (registro del servidor, Johan, 09/12). La media y los tokens cuadran con el panel al quitar los 2 simulacros.
- **Plazos.** 12 de 14 tickets con el plazo vencido y 0 % de cumplimiento. Son tickets de prueba que nadie atendió, no un error del cálculo.
- **Avisos.** Los 6 avisos y los 6 trabajos fallidos son del simulacro de corte de Telegram (08/12, de 02:00 a 02:17, `ConnectTimeout` tras 5 intentos; `pruebas_de_fallos.md`). Se dejan en la cola como evidencia de que el ticket no se pierde.

## Avances previos (08/12)

| Qué | Resultado |
|---|---|
| Despliegue | Johan desplegó `f51b31f` en el servidor; `/health` respondió ok (según su aviso; no lo midió Fabrizio) |
| Telegram de Fabrizio | Vinculado con la cuenta `tecnico2@traza.test` para la prueba conjunta |
| Proyecto de Sentry del servidor | Creado (`traza-servidor`, plataforma FastAPI, solo errores). El DSN no va en el repositorio: se entrega a Johan por privado |
| Lo mismo en local | Revisión del panel, Gemini real, respaldo y Sentry hechos en una copia local con datos sintéticos (`capturas_integrante_c/`). No reemplazan a esta tabla |

## Lo que queda

- Paso 7 (Johan): las 9 pruebas de copias con Docker, sobre la versión final (12/12).
- Paso 8: solo si el equipo lo aprueba por escrito.
