# Evidencias de las pruebas de fallos

Qué hace TRAZA cuando algo de afuera falla. Cubre RNF-03 (la gestión de tickets no depende de la IA ni de Telegram) y RNF-10 (reintentos limitados y registrados). En el servidor se repite con fallos de verdad lo que piden CP-06, CP-10 y CP-11. Cada resultado indica el comando que lo produjo.

- **Parte A:** pruebas automáticas en la laptop el 07/12/2026
- **Parte B:** simulacro en el servidor el 08/12/2026 con la v2.0-rc (`main` en `20a9524`)
- **Base del código:** rama `feature/pruebas-fallos` con `main` al día en el commit `d084b60` (ya trae el proveedor de Gemini)
- **Entorno de la parte A:** Windows 11 con Docker Desktop, PostgreSQL 16 en Docker y la base de pruebas `traza_test`

## Qué se espera de cada fallo

| Fallo | Cómo se provoca | Qué debe pasar |
|---|---|---|
| Worker caído | `docker compose stop worker` | La solicitud se registra igual y espera en la cola. `/health` pasa a `degraded` después de 60 s sin latido y Kuma avisa por Telegram. Cuando vuelve el worker la cola se vacía |
| Telegram caído | El worker y el bot buscan `api.telegram.org` en 192.0.2.1 que nadie responde (D-76) | El ticket sigue su camino. Cada aviso se reintenta con esperas de 1, 2, 4 y 8 minutos sin figurar como enviado. Si Telegram vuelve el aviso sale solo. Si no vuelve en unos 15 minutos queda `FAILED` y se alerta al administrador |
| IA caída o sin cuota | El worker busca la API de Gemini en 192.0.2.1 | Se clasifica con reglas y queda `CLASSIFICATION_FALLBACK` con el motivo. Si Gemini no contesta el motivo es `timeout` |

## 1. Pruebas automáticas (parte A)

```powershell
python -m pytest tests/acceptance/test_providers_down.py tests/integration/test_telegram_failures.py tests/unit/test_telegram_client.py tests/unit/test_docker_files.py -v
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_rnf03_con_la_ia_telegram_y_el_worker_caidos_el_ticket_no_se_pierde` | Con todo caído la solicitud se registra por la web y `/health` marca `degraded`. Cuando vuelve el worker se clasifica con reglas por `timeout` y se asigna. Los 2 avisos quedan en reintento y ninguno figura como enviado. Cuando Telegram vuelve salen una sola vez y la cola queda vacía | Aprobada |
| `test_rnf10_reintentos_limitados_y_registrados` | Usa el cliente real de Telegram con respuestas 429, 500 y timeout. Cada intento queda en la bitácora y en el trabajo con su error y sin el token. Son 5 intentos con esperas de 1, 2, 4 y 8 minutos. En el quinto el aviso queda `FAILED` con una alerta al administrador y después no se le vuelve a pedir nada a Telegram | Aprobada (3 casos) |
| `test_rnf10_429_y_timeout_se_pueden_reintentar` | El cliente marca el 429 y el timeout como fallas que se pueden reintentar y el mensaje no trae el token | Aprobada (2 casos) |
| `test_sin_simulacro_ningun_servicio_cambia_direcciones` | El compose normal del servidor no tiene direcciones falsas | Aprobada |
| `test_el_corte_de_telegram_solo_toca_al_worker_y_al_bot` | El compose del corte solo cambia a dónde va `api.telegram.org` en el worker y el bot. Comando, variables y `.env` quedan iguales | Aprobada |
| `test_el_corte_de_gemini_solo_toca_al_worker` | Lo mismo con la API de Gemini y solo en el worker | Aprobada |
| `test_el_script_usa_los_mismos_cortes` | El script y los compose usan la misma IP y esa IP está reservada para documentación | Aprobada |

Se suman a las pruebas que ya cubrían cada fallo por separado: CP-06 (IA con timeout), CP-24 (cuota de Gemini agotada), CP-10 (falla definitiva), CP-11 (falla temporal) y `/health` con el worker detenido o la base caída.

Batería completa en esta rama: **754 aprobadas, 0 fallidas** en 45,7 s con 97 % de cobertura en `backend/`. `ruff check .` y `ruff format --check .` sin observaciones. `shellcheck` sin observaciones en los 5 scripts.

### Cómo se comprobó el corte de red

Antes de usar el script se probó el corte en un proyecto de Docker desechable con el mismo `extra_hosts`:

| Paso | Resultado |
|---|---|
| Cómo guarda Docker el corte | `api.telegram.org:192.0.2.1` |
| Pedido a `https://api.telegram.org` con el corte y 5 s de espera | `wget: download timed out` a los 6 s |
| Recrear el contenedor sin el compose del corte | Queda sin `extra_hosts` |

### Fallas definitivas de Telegram (D-90)

Se agregaron el 07/12/2026 en la rama `feature/telegram-fallas-permanentes` con `main` al día en `b2be34e`. Si Telegram dice que el chat no existe o que la persona bloqueó al bot el aviso ya no espera 15 minutos de reintentos.

```powershell
python -m pytest tests/integration/test_telegram_failures.py tests/unit/test_telegram_client.py tests/unit/test_outbox_retry.py tests/unit/test_event_labels.py -v
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_d90_chat_inexistente_o_bot_bloqueado_falla_al_primer_intento_con_a6` | Telegram contesta 400 «chat not found» o 403 «bot was blocked by the user». El aviso queda `FAILED` en el primer intento con su error y sin el token. El administrador recibe el A6 por Telegram en la siguiente vuelta del worker y ese aviso no se vuelve a pedir | Aprobada (2 casos) |
| `test_rnf10_reintentos_limitados_y_registrados[401]` | Un 401 (token mal configurado) se reintenta 5 veces igual que el 429, el 500 y el timeout | Aprobada |
| `test_d90_sin_telegram_vinculado_el_aviso_falla_al_primer_intento` | Si el solicitante desvincula su Telegram antes del envío el aviso falla al primer intento sin llamar a Telegram | Aprobada |
| `test_d90_los_demas_rechazos_se_reintentan` | El cliente deja como reintentables el 401, el 404, otro 400 y otro 403 | Aprobada (4 casos) |
| `test_d90_un_error_desconocido_se_reintenta` | El outbox solo corta los reintentos con un `retryable = False` explícito. Un error sin esa marca se reintenta | Aprobada (5 casos) |
| `test_d90_una_falla_definitiva_no_dice_que_agoto_los_reintentos` | La bitácora no dice «agotó sus reintentos» cuando falló al primer intento | Aprobada |

Con el código anterior fallan 8 de estas pruebas: las 2 de fallas definitivas, la de Telegram sin vincular, la de la bitácora y los 4 rechazos que deben reintentarse. `test_outbox_retry.py` ni carga porque `is_permanent` no existía. El caso 401 del worker ya pasaba porque antes todo se reintentaba y queda para cuidar que siga así. Batería completa en esta rama: **841 aprobadas, 0 fallidas** en 69,3 s con 97 % de cobertura en `backend/`. `ruff check .` y `ruff format --check .` sin observaciones.

## 2. Simulacro en el servidor (parte B)

Antes de empezar:

- La v2.0-rc está desplegada con `NOTIFICATION_PROVIDER=telegram` y el bot encendido
- Hay una cuenta de solicitante con su Telegram vinculado
- Cada fallo es de verdad para quien use TRAZA en ese momento

Cada fallo se apaga antes de empezar el siguiente. En otra terminal deja corriendo esto que muestra `/health` con la hora UTC cada 15 segundos. Con eso se miden los tiempos:

```bash
bash scripts/servidor/simular_fallo.sh vigilar
```

### 2.1 Worker caído (10 min)

1. `bash scripts/servidor/simular_fallo.sh worker on`
2. Registra una solicitud desde la web y otra con `/nueva` en Telegram
3. Espera la alerta de Kuma en tu Telegram
4. `bash scripts/servidor/simular_fallo.sh worker off`
5. Revisa que las dos solicitudes se clasifiquen y que lleguen sus avisos

### 2.2 Telegram caído un rato corto (10 min)

1. `bash scripts/servidor/simular_fallo.sh telegram on`
2. Registra una solicitud desde la web
3. Mira los reintentos con `docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f worker`
4. Después de 2 o 3 reintentos y antes de los 15 minutos corre `bash scripts/servidor/simular_fallo.sh telegram off`
5. El aviso llega solo en el siguiente reintento a lo más 8 minutos después

### 2.3 Telegram caído más de 15 minutos (20 min)

Igual que el anterior pero se espera a que pasen los 5 intentos. El aviso queda `FAILED`, `/health` cuenta un trabajo fallido y aparece la alerta al administrador. El ticket sigue intacto. Al final `telegram off`.

### 2.4 Gemini sin respuesta (10 min)

Cuando el `.env` del servidor tenga `CLASSIFIER_PROVIDER=gemini` y su `GEMINI_API_KEY`:

1. `bash scripts/servidor/simular_fallo.sh gemini on`
2. Registra una solicitud
3. Revisa en la bitácora que se clasificó con reglas y que tiene `CLASSIFICATION_FALLBACK`
4. `bash scripts/servidor/simular_fallo.sh gemini off`

Una cuota agotada de verdad (429) no se puede provocar sin gastar la cuota. En el servidor se prueba Gemini sin respuesta y el 429 lo cubre la prueba automática `test_cp24_cuota_de_gemini_agotada`.

### Resultados

Se hizo el 08/12/2026 en https://traza-fisi.duckdns.org con `CLASSIFIER_PROVIDER=gemini` y `NOTIFICATION_PROVIDER=telegram`. Cada solicitud se registró con la cuenta `solicitante2@traza.test`, que tiene su Telegram vinculado. Lo hizo un script fuera del repositorio que inicia sesión y envía el mismo formulario de la web. Otro script encendió y apagó cada fallo con `simular_fallo.sh` y anotó la hora de cada cambio con las tablas `notifications` y `ticket_events`. Las horas son UTC.

| Fallo | Qué se mide | Resultado |
|---|---|---|
| Worker caído | Tiempo hasta `degraded` y hasta la alerta de Kuma | Detenido de 06:47:31 a 06:57:48 (10 min 17 s). `/health` marcó `degraded` a los 58 s. Kuma lo dio por caído a las 06:51:17, 3 min 46 s después, y lo vio arriba otra vez a las 06:58:17. Los dos avisos de Kuma llegaron al Telegram del administrador a las 06:51 y a las 06:58. `/health` volvió a `ok` 18 s después de encender el worker |
| Worker caído | Solicitudes registradas sin worker y sus avisos al volver | TRZ-0008 se registró a las 06:47:53 con el worker detenido. Quedó solo con `TICKET_CREATED` y su A1 en `PENDING` sin intentos. Al encender el worker la cola se vació en 18 s. A1 salió a las 06:57:53 y A2 a las 06:58:03, los dos al primer intento |
| Telegram caído corto | Reintentos en los registros y aviso entregado al volver | Corte de 19:53:21 a 19:57:00 (3 min 39 s). TRZ-0012 se registró a las 19:53:36. Durante el corte A1 llevaba 3 intentos y A2 llevaba 2, los dos en `RETRYING` y ninguno como enviado. La bitácora tiene un `NOTIFICATION_FAILED` por intento. Al volver Telegram A2 salió a los 10 s. A1 salió a los 3 min 47 s, cuando le tocaba su cuarto intento. No hubo alerta al administrador |
| Telegram caído largo | Aviso `FAILED`, un trabajo fallido en `/health` y alerta al administrador | Corte de 07:00:24 a 07:33:30 (33 min). TRZ-0010 y TRZ-0011 se registraron, se clasificaron y se asignaron igual. A los 12 min los avisos de TRZ-0010 llevaban 4 intentos. Los A1 y A2 de los dos tickets agotaron sus 5 intentos y quedaron `FAILED`. Las alertas al administrador (A6 y A10) también se reintentaron durante el corte. Dos agotaron sus intentos. Las otras 5 llegaron solas al chat del administrador al volver Telegram, la primera a los 16 s. `/health` siguió en `ok` y contó `failed: 6` en la cola |
| Gemini sin respuesta | Clasificación por reglas y `CLASSIFICATION_FALLBACK` | Corte de 06:59:25 a 07:00:19. TRZ-0009 se registró a las 06:59:40 y 16 s después quedó clasificado con reglas: `CLASSIFICATION_FALLBACK` con motivo `timeout` y después `TICKET_CLASSIFIED`. Se asignó y sus A1 y A2 salieron al primer intento |

Lo que cambió respecto del plan:

- En 2.1 solo se registró la solicitud de la web. La de `/nueva` en Telegram no se hizo
- 2.2 y 2.3 iban a salir de un solo corte. El script esperó a que fallaran también las alertas al administrador y el corte duró 33 min. Por eso el corte corto se repitió aparte a las 19:53
- Los 6 trabajos fallidos son el A1, el A2 y el A6 de TRZ-0010, el A1 y el A2 de TRZ-0011 y el A10 de TRZ-0008 por su plazo vencido. Quedan en la cola como evidencia y `/health` los seguirá contando

El A6 de TRZ-0008 se creó a las 07:33:24, 6 s antes de recrear el worker para quitar el corte. Salió a las 07:43:32 sin intentos fallidos. Esos 10 min son el plazo con que el worker recupera un trabajo que quedó a medias (CP-18). Los registros de ese worker ya no están porque el contenedor se recreó después. TRZ-0011 se registró con el asunto «Telegram caído corto» porque la primera corrida iba a usar un solo corte para 2.2 y 2.3, pero quedó dentro del corte largo.

### Repetición del worker caído con el monitor nuevo (09/12)

El 09/12 el monitor «TRAZA web» de Kuma pasó de 60 s de intervalo y 2 reintentos a 30 s y 1 reintento a los 20 s (`docs/servidor.md`, sección 7). Para medir el cambio se repitió solo el worker caído, a las 07:21 UTC, sin nadie usando el sistema y con la cola vacía. Un script fuera del repositorio apagó el worker con `simular_fallo.sh`, leyó `/health` cada 5 s y los latidos del monitor en la base de Kuma, y encendió el worker apenas Kuma lo dio por caído. No se registró ninguna solicitud porque eso ya lo probó el simulacro del 08/12.

| Hora UTC | Qué pasó |
|---|---|
| 07:21:39 | El worker queda detenido |
| 07:22:37 | `/health` pasa a `degraded` (58 s) |
| 07:23:01 | Kuma ve la falla y la deja pendiente (1 min 22 s) |
| 07:23:21 | Kuma lo da por caído y manda la alerta (1 min 42 s) |
| 07:23:24 | Se enciende el worker |
| 07:23:38 | `/health` vuelve a `ok` (14 s después de encenderlo) |
| 07:23:51 | Kuma lo ve arriba y manda el aviso de vuelta (27 s después de encenderlo) |

Los dos avisos llegaron al Telegram del administrador a las 02:23 de Lima, como se ve en el panel de Kuma y en el chat. La alerta pasó de 3 min 46 s a 1 min 42 s. Al final no quedó ningún fallo activo, la cola siguió vacía y `/health` volvió a `ok` con la versión `eeb8265`.
