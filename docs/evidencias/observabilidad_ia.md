# Observabilidad de la IA

## Objetivo
Saber, con datos de uso real, cuánto tarda Gemini, cuánto consume, cuántas veces falla y por qué, sin guardar textos de los tickets ni claves.

## Requisitos cubiertos
| Pedido | Dónde se ve |
|---|---|
| Latencia media, P50, P95 y P99 | Panel «Rendimiento de Gemini» y `ai.latency_*_ms` |
| Pedidos a Gemini | `ai.requests` y `ai.measured_calls` |
| Clasificaciones correctas y fallidas | `ai.classifications` y `ai.fallbacks` |
| Tasa de respaldo | `ai.fallback_rate` |
| Tasa de éxito | Panel «Tasa de éxito» y `ai.success_rate` (= 1 − tasa de respaldo) |
| Errores por tiempo, respuesta inválida y cuota | `ai.fallbacks_by_reason` y `ai.quota_errors` |
| Consumo de tokens | `ai.input_tokens`, `ai.output_tokens`, `ai.total_tokens` |
| Modelo usado | `ai.models` |
| Identificadores de correlación | «Últimos errores de Gemini» y `ai.recent_errors` |

«Clasificación correcta» aquí significa que Gemini respondió algo que pasa el esquema. Si acertó o no se mide con la comparación de clasificadores (correcciones del administrador) y con `evaluacion_gemini.md`.

## Arquitectura de la solución
No hay tablas nuevas ni migración. La medición viaja en la bitácora, que ya es de solo inserción y ya lleva `correlation_id`.

1. `GeminiProvider` anota en `last_usage` los pedidos y tokens que informa la API.
2. `classification_service` mide el tiempo de la llamada y agrega el campo `ai` al evento `TICKET_CLASSIFIED`: proveedor, modelo, si respondió, milisegundos, pedidos y tokens.
3. Si Gemini falla, además queda `CLASSIFICATION_FALLBACK` con el motivo y `quota: true` si fue un 429.
4. `dashboard_repository` calcula los percentiles en PostgreSQL (`percentile_cont`) y `ai_metrics_service` arma las cifras.
5. El panel y `GET /api/dashboard/metrics` las muestran, solo al administrador.

Ejemplo del campo que se guarda (los valores son ilustrativos del formato):

```json
{"ai": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "ok": true,
        "latency_ms": 900, "requests": 1,
        "input_tokens": 400, "output_tokens": 60, "total_tokens": 460}}
```

## Funcionalidades implementadas
- Registro por llamada de tiempo, modelo, pedidos y tokens.
- Un aviso en el registro JSON por cada respuesta (tiempo y tokens) y otro por cada fallo (motivo y tipo de error).
- Cifras filtrables por fecha, prioridad y categoría del ticket.
- Comparación de clasificadores: cuántas clasificó cada uno, cuántas revisó el administrador y en cuántas cambió algo.
- Exportación de todas las cifras en el CSV del panel.

Protección de datos: no se guardan claves, textos del ticket ni el mensaje de error del proveedor (solo su tipo). Sentry sigue sin recibir datos personales (D-80).

## Sentry sin datos sensibles
`core/monitoring.py` inicia Sentry en la web, el worker y el bot solo si hay `SENTRY_DSN`. Antes de enviar, `scrub` quita el texto de cada excepción, las variables, la consulta y el cuerpo del pedido, el usuario, los extras, el rastro (breadcrumbs) y los mensajes de log. Las pruebas de `tests/unit/test_monitoring.py` capturan lo que se enviaría con un transporte falso y comprueban que no aparece:

| Prueba | Qué intenta filtrar |
|---|---|
| `test_el_error_del_worker_sale_sin_su_texto_ni_variables` | Correo y teléfono en el mensaje y en una variable |
| `test_el_error_de_la_web_sale_sin_lo_que_envio_el_usuario` | Cookie, parámetros de la URL y cuerpo del pedido |
| `test_c10_no_viajan_claves_del_entorno_ni_en_variables_ni_en_mensajes` | `GEMINI_API_KEY`, `SECRET_KEY`, el token de Telegram dentro de una URL y la contraseña de `DATABASE_URL` |
| `test_c10_una_excepcion_encadenada_tampoco_lleva_el_texto_del_ticket` | El texto del ticket en la excepción original y en la que la envuelve |
| `test_c10_un_log_de_error_no_envia_su_mensaje_ni_sus_argumentos` | `logger.error` con el texto del ticket |
| `test_c10_sentry_no_lleva_usuario_extra_ni_rastro` | `set_user`, `set_extra` y breadcrumbs con datos personales |

Sí viajan el tipo de la excepción, el archivo, la línea y el código fuente alrededor del error (el código del repositorio, no datos). El 08/12/2026 se comprobó con un proyecto real de Sentry: llegaron los 3 eventos sin ningún señuelo (`prueba_observabilidad.md`, sección C). `python scripts/sentry/validar.py` recorre los tres procesos sin enviar nada y con `--enviar` hace la prueba real (`prueba_observabilidad.md`).

## Procedimiento de ejecución
1. En `.env`: `CLASSIFIER_PROVIDER=gemini` y la clave de Gemini.
2. Reiniciar la web y el worker (el registro de la medición está en el código nuevo).
3. Registrar un ticket y esperar a que el worker lo clasifique.
4. Entrar como administrador a `/monitoreo`, sección «Inteligencia artificial en uso».

Pruebas automáticas, sin gastar cuota:

```bash
pytest tests/integration/test_ai_observability.py
```

## Resultados reales obtenidos
- Las pruebas automáticas pasan con un cliente de Gemini simulado: registran tiempo y tokens, cuentan respaldos por motivo, marcan la cuota y no guardan el texto del ticket.
- **Revisión final (08/12, copia local, no es uso real).** En una base desechable se registraron 3 tickets sintéticos y el worker los clasificó con `CLASSIFIER_PROVIDER=gemini`:
  - TRZ-0048 y TRZ-0049: respondió Gemini (`gemini-3.5-flash-lite`) en 1830 ms (575 tokens) y 1435 ms (546 tokens).
  - TRZ-0050: con una clave inválida a propósito, Gemini rechazó el pedido (`BadRequestError`), quedó `CLASSIFICATION_FALLBACK` con motivo «el proveedor devolvió un error» y el ticket se clasificó con reglas y se asignó.
  - El panel mostró 3 llamadas medidas, éxito 67 %, respaldo 1 (33 %), P50 · P95 · P99 = 1435 · 1790 · 1822 ms y el error con su correlación (capturas 05, 06 y 07 de `capturas_integrante_c/`).
  - Son 3 llamadas: sirven para comprobar que la medición funciona de punta a punta, no como estadística.
- **Uso real en el servidor:** leído el 08/12 (`validacion_operativa.md`, paso 8b): 8 llamadas medidas y 2 respaldos por tiempo agotado, que son simulacros de falla (TRZ-0009 y TRZ-0014). Sin ellos, las llamadas reales no agotaron el tiempo: media 3985 ms y unos 481 tokens. Panel y CSV coinciden. La exposición reemplazó al piloto (D-104), así que no habrá cifras de un piloto.
- 07/12 (histórico): el flujo completo con 2 tickets sintéticos y un pedido real a Gemini (`flujo_observabilidad/resumen.md`).
- La latencia de la evaluación controlada está en `evaluacion_gemini.md`. Es otra medición: 200 solicitudes del dataset, no tickets del sistema.

## Evidencias disponibles
- `tests/integration/test_ai_observability.py`
- Código: `backend/services/ai_metrics_service.py`, `backend/services/classification_service.py`, `backend/integrations/gemini_provider.py`
- Panel `/monitoreo` y `GET /api/dashboard/metrics`
- Captura de Sentry con los 3 eventos de la prueba del 08/12, sin texto de error (`capturas_integrante_c/08_sentry_tres_eventos_sin_datos.png`)

## Limitaciones
- Solo se miden las clasificaciones. La redacción de mensajes con `MESSAGE_COMPOSER=gemini` no deja medición.
- Los tickets clasificados antes de este cambio cuentan como respuestas o respaldos, pero sin tiempo ni tokens.
- Las llamadas fallidas entran en la latencia: un tiempo agotado sube el P95 y el P99.
- Los tokens son los que informa la API; si no los informa, no se estiman.
- Si el worker cae entre la llamada y el guardado, esa llamada no queda registrada.
- No hay alertas automáticas por tasa de respaldo alta.

## Interpretación de resultados
- Tasa de respaldo alta con motivo «cuota agotada»: el plan gratuito no alcanza para ese volumen; los tickets igual se clasifican con reglas.
- P99 muy por encima del P50: hay llamadas lentas aisladas; revisar `GEMINI_TIMEOUT_SECONDS`.
- Muchas correcciones del administrador sobre un clasificador: su calidad es el problema, no su disponibilidad.
- Con pocas llamadas los percentiles dicen poco: mirar siempre «Llamadas medidas».
