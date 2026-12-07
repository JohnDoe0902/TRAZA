# Prueba de observabilidad y Sentry (con Johan)

Tres cosas distintas, que no se deben mezclar en el informe:

| Cifras | De dónde salen | Dónde están |
|---|---|---|
| Experimentales | Los 200 tickets del dataset contra Gemini | `evaluacion_gemini.md` |
| Flujo local | 2 tickets sintéticos en este equipo (07/12) | `flujo_observabilidad/resumen.md` |
| Operativas | Tickets del servidor | **Todavía no hay** |

## A. Local (hecho el 07/12/2026)

```powershell
python scripts/observabilidad/verificar_flujo.py --salida docs/evidencias/flujo_observabilidad
```

Las 7 comprobaciones pasaron: clasificación con Gemini, latencia y tokens, respaldo por tiempo agotado, `correlation_id` igual en bitácora y log, panel, API y CSV. Gasta un pedido de Gemini. La media y los percentiles de ese CSV incluyen el tiempo agotado de 1 ms, así que no describen la velocidad de Gemini.

## B. En el servidor (pendiente, propuesto para el jue 10/12)

Requisitos: `v2.0-rc` desplegada (Johan), acceso de administrador y 20 minutos juntos. El paso 6 provoca un fallo: **hacerlo solo si Johan lo autoriza y antes del piloto**.

| # | Quién | Paso | Se cumple si | Evidencia |
|---|---|---|---|---|
| 1 | Johan | `/health` y `docker compose ps` | Todo sano | Captura |
| 2 | Fabrizio | Registrar el ticket sintético «Proyector del aula de prueba sin imagen» | Código `TRZ-…` | Captura |
| 3 | Fabrizio | Esperar al worker y abrir el historial | Clasificado por `gemini` | Captura de la bitácora |
| 4 | Johan | `docker compose logs worker --since 5m` | Línea «La IA (gemini…) tardó N ms y usó M tokens» con `ticket_code` y `correlation_id` | Solo esas líneas |
| 5 | Fabrizio | `/monitoreo` y «Exportar CSV» | `measured_calls` subió en 1 y el CSV coincide con el panel | Captura y CSV |
| 6 | Johan | `bash scripts/servidor/simular_fallo.sh gemini on`, registrar otro ticket, y `… gemini off` | `CLASSIFICATION_FALLBACK`; el panel cuenta 1 respaldo; el ticket no se pierde | Capturas |
| 7 | Johan | `bash scripts/servidor/simular_fallo.sh estado` | Todo restaurado | Captura |
| 8 | Fabrizio | Anotar fecha, hora y cifras en esta página | — | — |

Recordar D-89: en el paso 6 el ticket sintético se asignará a un técnico. Cerrarlo o avisar antes.

Ninguna captura debe mostrar el `.env`, tokens, correos personales ni teléfonos.

## C. Sentry real (pendiente: no hay `SENTRY_DSN`)

Simulado y probado: `python scripts/sentry/validar.py` recorre la web, el worker y el bot, y ninguno filtra los señuelos (correo, teléfono, claves y texto de ticket inventados en cada corrida).

Para la prueba real:

1. Crear en sentry.io un proyecto **de pruebas** (lo hace Fabrizio: implica crear cuenta y aceptar sus términos).
2. Pegar el DSN en `.env` local como `SENTRY_DSN=…`. No se sube al repositorio ni se comparte por el chat del grupo.
3. Correr:

```powershell
python scripts/sentry/validar.py --enviar
```

4. En Sentry, entorno `pruebas`, abrir los tres eventos `ValidacionSentry` y llenar:

| Comprobación | web | worker | bot |
|---|---|---|---|
| Llegó | | | |
| Se ve el tipo, el archivo, la línea y el proceso (`server_name`) | | | |
| No aparece ningún señuelo (el script los imprime) | | | |
| No hay usuario, cookies, parámetros ni cuerpo del pedido | | | |

5. Guardar las capturas y borrar el DSN local si el proyecto no se va a usar.

El código fuente alrededor del error sí viaja a Sentry (es el del repositorio, no datos). Esta prueba comprueba la integración; que el **servidor** tenga su DSN configurado es un paso aparte de Johan.
