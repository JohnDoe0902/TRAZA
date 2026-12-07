# Decisiones de implementación

Decisiones que no estaban en `docs/especificacion.md`. Para cada una se eligió la opción más simple.

## Fase 1 — Núcleo

### D-01 · Control de versiones
El repositorio se inicializó con un commit en `main` (especificación y `CLAUDE.md`). El trabajo de la Fase 1 va en la rama `feature/nucleo`.

### D-02 · `created_at` en todas las tablas
La sección 12 dice que todas las tablas tienen `created_at`, pero `assignments` y `confirmations` solo listan `assigned_at` y `responded_at`. Se dejan ambas columnas: `created_at` (momento de inserción) y la fecha de negocio.

### D-03 · `ticket_events` protegida también en la base
Además de que la aplicación nunca actualiza ni borra eventos, la migración crea un trigger (`ticket_events_append_only`) que rechaza cualquier `UPDATE` o `DELETE` sobre la tabla. Así la regla 3 se cumple aunque alguien escriba SQL a mano.

### D-04 · Generación del código público
Se obtiene `nextval('ticket_code_seq')` y se formatea en Python con `f"TRZ-{n:04d}"`. No se usa `lpad` de PostgreSQL porque trunca los números de más de 4 dígitos (TRZ-10000 se convertiría en TRZ-1000).

### D-05 · Sesión web
`SessionMiddleware` de Starlette: cookie firmada con `SECRET_KEY`, `httponly`, `samesite=lax`, duración 8 horas. Solo guarda `user_id`; el usuario se vuelve a leer de la base en cada petición, de modo que un usuario desactivado pierde el acceso de inmediato. La cookie es `https_only` fuera de `APP_ENV=development`/`test`.

### D-06 · Sin sesión
Las rutas `/api/*` responden 401 sin sesión válida. Las páginas web redirigen a `/login`.

### D-07 · CSRF pendiente
En la Fase 1 no hay token CSRF en los formularios; la protección se apoya en `SameSite=Lax`. Queda pendiente para una fase posterior.

### D-08 · Ubicación de los errores de dominio
`backend/core/errors.py` define `DomainError` y sus subclases, más un único manejador que las traduce a HTTP (`NotAuthenticated` 401, `NotAuthorized` 403, `NotFound` 404, `InvalidTransition` y `ConcurrencyConflict` 409).

### D-09 · Trabajos del alta
El alta crea los trabajos `CLASSIFY_TICKET` y, si el solicitante aceptó WhatsApp, `SEND_NOTIFICATION` con `message_type = A1`. La fila de `notifications` la creará el worker al procesar el trabajo (Fase 2), no el alta.

### D-10 · Seed
Los tickets del seed se crean con el mismo `ticket_service` que usa la web, así que quedan en `PENDIENTE` y sin clasificar; la clasificación esperada de la sección 19 se obtendrá cuando el worker de la Fase 2 los procese. El seed no hace nada si ya existen usuarios.

### D-11 · Ticket inexistente
`GET /api/tickets/{code}` con un código que no existe responde 404. Responder 403 en ese caso no aporta privacidad adicional porque los códigos son secuenciales.

### D-12 · Usuario técnico de prueba inactivo
`tecnico3@traza.test` es el técnico inactivo del seed. No puede iniciar sesión (RF-01).

### D-13 · Tipos de mensaje A1–A8
La sección 12 dice que `notifications.message_type` va de A1 a A6, pero la sección 16 define también A7 (recordatorio) y A8 (aviso al técnico), que se envían como notificaciones. El CHECK admite A1–A8.

### D-14 · `httpx2` en lugar de `httpx`
Starlette 1.9 marca como obsoleto su `TestClient` con `httpx` y pide `httpx2` (la continuación de HTTPX). `requirements.txt` instala `httpx2`.

### D-15 · Correo sin `EmailStr`
`email-validator` rechaza el dominio reservado `.test` que exige la sección 19 para los datos de prueba. El login valida el correo como texto (3–254 caracteres) y lo compara sin distinguir mayúsculas.

### D-16 · Regla N818 de ruff desactivada
Los nombres `InvalidTransition`, `NotAuthorized`, etc. vienen de `CLAUDE.md`; ruff pediría el sufijo `Error`.

### D-17 · Mensajes de validación
El formulario web muestra los errores en español junto a cada campo. La API JSON devuelve el 422 estándar de FastAPI (detalle por campo, mensajes en inglés); traducirlos queda pendiente.

### D-18 · Base de pruebas
Cada corrida de `pytest` hace `alembic downgrade base` y `upgrade head` sobre `traza_test`, lo que además prueba la migración en ambos sentidos. Como protección, las pruebas se niegan a correr si `TEST_DATABASE_URL` apunta a la misma base que `DATABASE_URL`.

### D-19 · CP-04 sin datos confirmados
La prueba de altas concurrentes usa varias conexiones, cada una con su transacción, y las revierte al final. Así cumple "cada prueba se revierte" y aun así ejercita `nextval` y el índice único entre conexiones reales. Se comprobó que falla si el código se genera con `max()+1`.

## Fase 2 — Control

### D-20 · La notificación se crea al encolar (reemplaza D-09)
Al encolar un mensaje se crea en la misma transacción la fila de `notifications` (estado `PENDING`, cuerpo de la plantilla) y el trabajo `SEND_NOTIFICATION` con su `notification_id`. Así `CONFIRMATION_REQUESTED` guarda el id de la notificación (sección 10). La clave de idempotencia es `ticket:tipo:destinatario:correlation_id`.

### D-21 · Solo destinatarios con opt-in
Se notifica únicamente a usuarios con `whatsapp_opt_in` (RN-14), también por el simulador. En el seed, los técnicos activos y el admin aceptan WhatsApp con teléfonos ficticios para que el aviso A8 se vea en el simulador. Quien no aceptó confirma por la web.

### D-22 · Reasignación desde EN_PROCESO
Devuelve el ticket a `ASIGNADO` y registra `TICKET_ASSIGNED` y `TICKET_STATUS_CHANGED`. La tabla 8.2 solo menciona el primero, pero la regla 3 exige un evento por cada cambio de estado. `ASIGNADO → ASIGNADO` solo registra `TICKET_ASSIGNED`. La reapertura usa `TICKET_REOPENED` (con estados anterior y nuevo) como evento del cambio, como indica la tabla.

### D-23 · Cierre excepcional del administrador no implementado
Es deseable (D) y la sección 21 lo deja pendiente. **Reemplazada por D-68**: se implementó en la tarea A-5.

### D-24 · Detalles de `RuleProvider`
Analiza solo título y descripción (la ubicación "Oficina…" volvería AREA cualquier falla personal). Su confianza es nula, así que no dispara RN-04 por sí sola. Se agregaron palabras para `SOFTWARE` y "sospechoso" para `SEGURIDAD`; la seguridad se evalúa primero.

### D-25 · Simulador
`/simulador` solo existe con `APP_ENV` development o test. El admin ve los chats de todos los usuarios con WhatsApp; los demás, solo el suyo. La respuesta queda a nombre del destinatario del mensaje con `source = SIMULATOR` y `provider_event_id = sim-<notificación>-<respuesta>`, de modo que pulsar dos veces el mismo botón es un duplicado.

### D-26 · Mecanismo de fallback listo antes de OpenAI
`classification_service` ya cae a reglas ante excepción, timeout o salida inválida (probado con un proveedor falso). CP-06 se cierra formalmente en la Fase 3 con `OpenAIProvider`, que deberá convertir sus timeouts en `TimeoutError`.

### D-27 · `outbox_jobs.started_at`
Migración 0002. Marca cuándo el worker tomó el trabajo; con ella se detectan los `RUNNING` abandonados por más de 10 minutos (CP-18).

### D-28 · Versión del ticket en las operaciones
Cada operación compara la versión enviada por el cliente una sola vez, al inicio. Además, SQLAlchemy usa `tickets.version` como `version_id_col`: si otra transacción cambió el ticket entre la lectura y la escritura, el UPDATE falla y se responde 409.

### D-29 · Respuestas repetidas o tardías
Se distinguen en `DUPLICATE_ANSWER_IGNORED.reason`: `duplicate` (mismo `provider_event_id` o choque con otra respuesta del mismo ciclo) y `not_pending` (el ticket ya no espera confirmación). La API web responde 200 con `result = IGNORED`.

### D-30 · Ciclo de confirmación
`confirmation_round = reopen_count + 1`: la primera solución es la ronda 1 y cada reapertura abre una ronda nueva.

## Fase 3 — IA y mensajes

### D-31 · SDK oficial de OpenAI con salida estructurada
`openai==3.35.1`, API de Responses (`client.responses.parse`) con un modelo Pydantic propio (`OpenAIClassificationOutput`) que el SDK convierte en JSON Schema estricto: todos los campos obligatorios, sin campos extra y sin `priority`. La respuesta se vuelve a validar contra el esquema 13.1 (`ClassificationResult`). Se envía con `store=False` y un límite de 400 tokens de salida.

### D-32 · Sin reintentos dentro del cliente
`max_retries=0` y `timeout=OPENAI_TIMEOUT_SECONDS`. Si OpenAI falla, el respaldo por reglas es inmediato (RN-05); reintentar dentro del cliente solo alargaría la espera del worker.

### D-33 · Mapeo de fallas al motivo del fallback
`APITimeoutError` → `timeout`; respuesta vacía o rechazada (`ProviderOutputError`) o fuera de esquema (`ValidationError`) → `invalid_output`; cualquier otro error (HTTP, conexión, autenticación) → `provider_error`.

### D-34 · Datos personales enmascarados antes de enviar a GPT
Además de no enviar datos del usuario (RN-14), el texto que escribe el solicitante pasa por `redact_personal_data`: correos → `[correo]` y secuencias de 7 o más dígitos (teléfonos, DNI) → `[número]`. Los nombres propios escritos en la descripción no se pueden detectar con reglas simples; queda como riesgo conocido.

### D-35 · GPT nunca recibe nombres (conflicto 13.2 vs RN-14)
La sección 13.2 permite enviar el nombre de pila "si está autorizado"; RN-14 prohíbe enviar nombres a GPT. Se aplica la regla más estricta: el redactor recibe el propósito, el código, el estado y el mensaje base **sin** nombre. El saludo con nombre queda solo en las plantillas.

### D-36 · OpenAI mal configurado no arranca
Con `CLASSIFIER_PROVIDER=openai` o `MESSAGE_COMPOSER=openai` y sin `OPENAI_API_KEY` u `OPENAI_MODEL`, el worker termina con código 2 y un mensaje claro. No se cambia a reglas en silencio, para que un error de configuración no pase desapercibido en la demo.

### D-37 · Redacción en el worker, solo en el primer intento
El cuerpo guardado al encolar es la plantilla (sin llamadas externas en la transacción). Con `MESSAGE_COMPOSER=openai`, el worker redacta justo antes del primer envío; si el redactor falla o el texto no pasa `validate_message`, se envía la plantilla. Un reintento reenvía el texto ya guardado sin volver a llamar a GPT. `NOTIFICATION_SENT` registra `composer` y, si hubo respaldo, `composer_fallback` con el motivo.

### D-38 · Reglas del validador de mensajes (13.2)
Rechaza: vacío, más de 500 caracteres, sin el código del ticket, las palabras "cerrado/a" o "resuelto/a" si el ticket no está `CERRADO` (sin distinguir mayúsculas ni tildes), URLs (`http`, `www.` o dominios como `.com`, `.pe`, `.edu`), correos y secuencias de 7 o más dígitos. Las 8 plantillas pasan el validador en su estado natural.

### D-39 · Validación de la clasificación por el administrador
`POST /api/tickets/{code}/classification` (y el formulario del detalle) crea una fila `classifications` con `provider = manual` y `validated_by`, recalcula la prioridad con la matriz, deja `review_required = false` y registra `CLASSIFICATION_VALIDATED` con los valores anteriores y nuevos. Si el ticket sigue `PENDIENTE` y sin técnico, encola `AUTO_ASSIGN`. Se permite en cualquier estado salvo `CERRADO` (409, error `InvalidState`). Si el admin clasifica antes que el worker, el trabajo de clasificación pendiente ya no hace nada.

### D-40 · Prueba manual con la API real
`python -m backend.scripts.try_classifier` clasifica los 5 textos del seed con el proveedor configurado y los compara con la sección 19. Es la evidencia de la demo con GPT real; nunca corre en `pytest`, y `tests/conftest.py` bloquea cualquier llamada real a la API de OpenAI.

### D-41 · Telegram como canal y Gemini como IA
El equipo acordó usar un bot de Telegram para avisos y confirmación Sí/No, en lugar de WhatsApp Cloud API (exige RUC y cobra) y del correo de la guía. Para la IA se usará la API gratuita de Gemini en lugar de GPT. Telegram será un adaptador más (`NotificationProvider`), con el simulador como opción por defecto y en las pruebas. Pendiente: actualizar `docs/especificacion.md` y `CLAUDE.md` con acuerdo de los tres.

### D-42 · Cómo se mide el plazo de primera atención
El plazo (tabla 7.2) corre desde `tickets.created_at`, en minutos corridos, y solo para tickets que ya tienen prioridad. Se cumple con la primera atención (`first_response_at`, paso a `EN_PROCESO`). `SLA_BREACHED` se registra una sola vez por ticket (`sla_breached_at`); si el administrador cambia la prioridad después, no se vuelve a registrar. CRITICA y ALTA → `ADMIN_ALERT`. MEDIA y BAJA → recordatorio al técnico; si todavía no hay técnico, `ADMIN_ALERT`.

### D-43 · Recordatorio al técnico sin mensaje por ahora
No existe una plantilla de "recordatorio al técnico" y agregar un tipo de mensaje cambia el CHECK de `notifications.message_type` (migración de A). Mientras tanto, el recordatorio queda como `SLA_BREACHED` con `action = technician_reminder` y el `technician_id`, visible en la línea de tiempo. Cuando A agregue la plantilla A9, se enviará también el mensaje.

### D-44 · Recordatorio de confirmación una vez por ciclo
El ciclo vigente es `reopen_count + 1`, igual que en `confirmations.confirmation_round`. El recordatorio sale si pasaron `REMINDER_AFTER_MINUTES` desde el `CONFIRMATION_REQUESTED` de ese ciclo, no hay respuesta y no se registró ya un `CONFIRMATION_REMINDER` con ese `confirmation_round`. Envía A7 al solicitante y registra `CONFIRMATION_REMINDER` y `ADMIN_ALERT`. Nunca cambia el estado (regla 1). Cada ticket se revisa con su fila bloqueada (`FOR UPDATE SKIP LOCKED`), así dos workers no duplican avisos; si la revisión falla, el worker lo registra y sigue con la cola.

### D-45 · /health en dos partes
`/health` ahora lo arma `services/health_service.py` (el router ya no llama al repositorio directo). Devuelve el estado de la base y cuántos trabajos de `outbox_jobs` están `PENDING` y `FAILED`. Responde 200 si la base contesta y 503 con `"status": "degraded"` si no; en ese caso no muestra cifras de la cola. El latido del worker se suma cuando A cree la tabla `worker_heartbeats`.

### D-46 · Migración 0003 escrita por B, pendiente del visto bueno de A
La escribió el integrante B para no frenar su frente y A la revisa en el PR. Agrega a `users` el `telegram_chat_id` (BIGINT, único) y un token de vinculación de un solo uso con vencimiento (`telegram_link_token`, `telegram_link_expires_at`). Crea `worker_heartbeats` con una fila por worker (`worker_id` = equipo:pid). Amplía los CHECK para aceptar `TELEGRAM` en `notifications.channel` y `confirmations.source`, y `A9` en `notifications.message_type`. Plantilla A9: "Recordatorio: {codigo} superó su plazo de primera atención. Revísalo en tu bandeja." `whatsapp_opt_in` se mantiene por ahora; se decide su reemplazo al conectar Telegram.

### D-47 · Latido del worker en /health
En cada ciclo el worker hace un upsert en `worker_heartbeats` con su `worker_id` (equipo:pid). `/health` toma el latido más reciente: hasta 60 s → `ok`, más viejo → `down`, sin filas → `never_seen`. El código HTTP depende solo de la base (200 o 503): con el worker caído la web sigue registrando tickets (regla 5), así que responde 200 con `"status": "degraded"`. Si el latido falla, el worker lo registra en el log y sigue con la cola.

### D-48 · Canal de Telegram
`NOTIFICATION_PROVIDER=telegram` usa `TelegramChannel`, que cumple el mismo `NotificationProvider` que el simulador. La pregunta A3 lleva dos botones (`c:<id de notificación>:YES|NO`, bajo el límite de 64 bytes de Telegram). El estado queda `SENT` porque Telegram no avisa a los bots de la lectura (regla 9). Con Telegram solo se encola un aviso si el destinatario tiene `telegram_chat_id`; con el simulador se sigue usando `whatsapp_opt_in`. El registro de `httpx2` se sube a WARNING porque escribe la URL completa, y en Telegram la URL lleva el token.

### D-49 · Vinculación con /start y token de un solo uso
Un bot no puede escribirle primero a nadie. En `/telegram` la persona pide un enlace `t.me/<bot>?start=<token>` (32 caracteres, vence a los `TELEGRAM_LINK_MINUTES`). Al pulsar Iniciar llega `/start <token>`, se guarda el `chat_id` y se borra el token. Un enlace nuevo invalida el anterior. Un chat no puede vincularse a dos cuentas (único en la base). El bot solo atiende chats privados.

### D-50 · Respuestas por polling y no por webhook
`python -m backend.workers.telegram_bot` pide los mensajes con `getUpdates` y espera larga (25 s). Funciona en cualquier PC sin HTTPS ni túnel, que es lo que pide la demo. Va en un proceso aparte del worker de la cola. Cada botón pulsado trae un id propio de Telegram que se guarda como `provider_event_id = tg-<id>`, así el mismo update repetido produce un solo cambio (CP-14). Solo vale el botón de la última A3 del ticket: uno de una ronda anterior responde "ya no está vigente" sin tocar la ronda nueva. Si un update falla, se registra y se sigue con el siguiente. `--once` procesa lo pendiente y confirma el offset antes de terminar.

### D-51 · El recordatorio al técnico ya se envía (actualiza D-43)
Con la plantilla A9 de la migración 0003, un plazo vencido de prioridad MEDIA o BAJA con técnico asignado también encola el mensaje A9 al técnico, además del `SLA_BREACHED`. Si el técnico no puede recibir por el canal activo (por ejemplo, no vinculó Telegram), queda solo el evento.

### D-52 · Diseño de los avisos en Telegram
El texto base de cada aviso sigue siendo la plantilla de la sección 16 (la usan el simulador, el validador y la auditoría). Solo el canal de Telegram le da presentación en `integrations/telegram_format.py`: título con emoji según el tipo, ficha con ticket, asunto y estado, el texto base con el código en negrita, una indicación si hace falta (por ejemplo en A3) y un pie. Va en HTML de Telegram y todo lo que viene del usuario se escapa. Como el estado va en la ficha, se quita la frase "Estado: X." del texto base solo en Telegram. Las respuestas propias del bot (vincular, ayuda, botones) también se ordenaron.

### D-53 · A6 a los administradores cuando un aviso falla del todo
Cuando un `SEND_NOTIFICATION` agota sus intentos, la notificación queda `FAILED` y se encola A6 ("No se pudo enviar el mensaje del ticket {codigo}. Intento {n}.") para cada administrador activo, en la misma transacción. Si lo que falló ya era un A6 no se manda otro, para que una caída del canal no genere avisos sin fin. El ticket sigue su curso normal (CP-10). Las pruebas de la guía quedan con su nombre: `test_cp10_...` y `test_cp11_...`.

### D-54 · Plazos y recordatorios filtrados en la base
`run_checks` corre cada 5 s. Antes traía todos los tickets en espera y leía la bitácora de cada uno. Ahora la base devuelve solo los vencidos: `list_sla_due` arma un corte por prioridad (`now - plazo`) y `list_reminder_due` usa `EXISTS` sobre `ticket_events` (con el índice `ticket_id, created_at` que ya existe) y `confirmations` para la ronda actual. Si nada venció son 2 consultas, sin importar cuántos tickets haya; una prueba lo vigila. Cada ticket vencido se sigue revisando con su fila bloqueada antes de actuar.

### D-55 · Código QR para vincular y nombre del bot desde el token
La página `/telegram` muestra el enlace de vinculación como código QR para escanearlo con el celular, aunque la web esté abierta en otra PC (por ejemplo, la laptop de la demo). El QR lo dibuja `segno` en el mismo servidor, como SVG y sin servicios externos, con corrección de errores alta porque lleva el logo al centro. El nombre del bot ya no depende de escribirlo bien en el `.env`: si hay `TELEGRAM_BOT_TOKEN`, se pregunta a Telegram con `getMe` una vez por proceso, y solo si Telegram no responde se usa `TELEGRAM_BOT_USERNAME`. Así cualquier PC funciona con su propio bot poniendo solo su token. El token del bot nunca va en el QR: el QR solo lleva el código de vinculación de un solo uso.

### D-56 · Especificación 1.2 con Telegram y Gemini
La especificación, el README y `CLAUDE.md` pasan a describir el canal de Telegram y la IA con Gemini en lugar de WhatsApp y OpenAI. Se quitó el webhook de WhatsApp de la API y se agregó la página `/telegram`. CP-16 deja de ser «firma inválida del webhook» y pasa a ser «código de vinculación inválido, vencido o ya usado», con sus pruebas renombradas a `test_cp16_...`. Se agregaron a la tabla los casos CP-19 a CP-24 del plan. `WHATSAPP` se mantiene en los `CHECK` para no romper datos antiguos. Este cambio lo aprueban los tres integrantes en el pull request.

### D-57 · Cobertura medida en cada corrida
Se agregó `pytest-cov` y la configuración `[tool.coverage]` en `pyproject.toml`: mide líneas y ramas de `backend/` y excluye `backend/scripts/`, que se ejecutan a mano. Los reportes (`.coverage` y `htmlcov/`) no se suben. Los resultados reales del frente de automatización quedan en `docs/evidencias/automatizacion.md`.

### D-58 · Arranque de la demo con un clic
`iniciar_demo.cmd` llama a `scripts/iniciar_demo.ps1`, que revisa el `.env`, abre Docker Desktop si está cerrado, levanta la base, aplica migraciones, carga el seed y abre la web, el worker y el bot en ventanas separadas. `detener_demo.cmd` cierra solo los procesos de TRAZA. Los scripts se guardan en UTF-8 con BOM porque PowerShell 5.1 lee sin BOM como ANSI y rompe las tildes. La guía para quien presenta está en `docs/demo.md`.

### D-59 · Registro de solicitudes por Telegram con /nueva
El solicitante vinculado escribe `/nueva` y el bot le pide el título, la descripción y el lugar (que puede omitir). Al final muestra un resumen con los botones Registrar y Cancelar. El ticket se crea con `ticket_service.create_ticket`, el mismo de la web, así que valen las mismas validaciones, el evento `TICKET_CREATED` y el trabajo en la cola. Los límites de cada campo se leen de `TicketCreate` para no repetirlos. Solo los solicitantes activos con el Telegram vinculado pueden usarlo. El borrador vence a los 15 minutos sin respuesta y se borra recién con el ticket guardado, así un segundo toque de Registrar no duplica nada. La hoja de ruta guardaba el borrador en la tabla `telegram_sessions` de la migración 0005, que aún no existe. Mientras tanto vive en memoria del proceso del bot detrás de la interfaz `DraftStore`: si el bot se reinicia se pierde solo la conversación en curso. Cuando exista la tabla basta con otra implementación de `DraftStore`. Las pruebas son `test_cp26_...`; CP-25 queda reservado según la hoja de ruta.

### D-60 · Consulta de tickets por Telegram con /mis_tickets
`/mis_tickets` arma la lista con `ticket_service.list_tickets_for_user`, la misma de la web, así que respeta los permisos por objeto: el solicitante ve los suyos, el técnico los asignados y el administrador todos. Se muestran los 10 abiertos más recientes con estado y prioridad; de los cerrados solo se da la cantidad para que el mensaje no crezca sin límite. Si el solicitante tiene una solución esperando su respuesta se le recuerda usar los botones del aviso. Al arrancar, el bot carga el menú de comandos de Telegram (`setMyCommands`) con `/nueva`, `/mis_tickets` y `/cancelar`; si Telegram no responde el bot arranca igual.

### D-61 · Plazos en horario hábil y feriados
`calendar_service` ofrece dos calendarios con la misma interfaz: `AlwaysOpen` cuenta las 24 horas y `BusinessCalendar` solo el horario de atención en hora de Lima, sin fines de semana ni feriados. `sla_service` lo usa en dos lugares: en `due_at` para cada ticket y en `sla_cutoffs`, que calcula hacia atrás la hora de creación más reciente que ya venció. Así la consulta de vencidos sigue siendo una sola y no trae tickets que aún no vencen (por ejemplo, los del viernes de noche durante todo el fin de semana); una prueba compara ambos cálculos en 2 500 combinaciones. El horario hábil se enciende con `SLA_BUSINESS_HOURS=true` y viene apagado porque la demo se presenta a cualquier hora con plazos de 15 minutos. Por defecto: lunes a viernes de 8:00 a 18:00 y los 16 feriados nacionales de 2026 según gob.pe/feriados. La hoja de ruta guardaba el horario y los feriados en las tablas `business_hours` y `holidays` de la migración 0005 y los minutos en `rules_service.deadline_minutes`; ninguno existe aún. Mientras tanto salen del `.env` y, cuando existan, solo cambia cómo se arma el calendario de cada facultad. El recordatorio de confirmación (RN-12) sigue contando las 24 horas.

### D-62 · Migración 0004: contrato de la Etapa 1
La migración 0004 (tarea A-1 de la hoja de ruta V2) deja la base lista para lo que cada integrante hace en la Etapa 1: la columna `tickets.escalated_at` y los valores `TICKET_ESCALATED` y `ACCESS_DENIED` en `ticket_events.event_type` (A-2 y A-3), `gemini` en `classifications.provider` (C-2) y `A10` en `notifications.message_type` (B-1). Esa última columna nació como `VARCHAR(2)` y pasa a `VARCHAR(3)`, porque "A10" no cabía; el modelo reserva ese largo con `str_enum(..., min_length=3)`. Los enums de Python ya incluyen `TICKET_ESCALATED`, `ACCESS_DENIED` y `GEMINI`. `MessageType.A10` **no** se agrega aquí: tres pruebas recorren todos los tipos de aviso y exigen su plantilla (`message_service`), su propósito y su diseño de Telegram (`telegram_format`), que son archivos y trabajo de la tarea B-1. Quien haga B-1 agrega la línea `A10 = "A10"` en `backend/models/enums.py` junto con esa plantilla y ese diseño; la base ya la acepta. Como en la 0003, el downgrade falla si ya hay filas con los valores nuevos, para no perder historial.

### D-63 · Alertas al administrador con A10
Todas las alertas al administrador pasan por `alert_service.alert_admins`: guarda el evento `ADMIN_ALERT` y encola un A10 para cada administrador activo que puede recibir por el canal del momento, en la misma transacción que el cambio que la provoca. Antes las cuatro alertas (plazo vencido, solicitante sin responder, sin técnicos activos y trabajo fallido) solo quedaban en la bitácora. Los motivos son el enum `AlertReason` y el texto de cada uno sale de `message_service.ALERT_REASON_TEXTS`. El A10 no pasa por el redactor externo porque este no conoce el motivo y lo perdería. Cuando falla un envío el administrador ya recibe el A6, así que esa alerta queda solo como evento y no se manda un A10 repetido. El escalamiento (A-3) debe llamar a `alert_admins` con `AlertReason.TICKET_ESCALATED`. También se agregó el nombre de A9 en la bitácora, que faltaba y hacía fallar el detalle del ticket.

### D-64 · Registro de accesos indebidos (ACCESS_DENIED)
Tarea A-2 (RNF-11, CP-03). Cuando alguien pide un ticket que no puede ver, además del 403 se registra `ACCESS_DENIED` en la bitácora de ese ticket. Se hace en `ticket_service.get_ticket_for_user`, por donde pasan todas las rutas de la API y de la web que reciben un código de ticket, así que vale igual para ver, consultar la bitácora o intentar una acción. El evento guarda solo quién lo intentó (`actor_id`), cuándo y su rol (`{"actor_role": ...}`); nada del ticket ajeno. Se confirma en su propia transacción porque la petición termina en error y no hay otro cambio que confirmar; si guardarlo falla, se anota en el log sin datos personales y el usuario recibe igual el 403. Cada intento es un evento, sin agrupar. Un código que no existe sigue dando 404 sin evento, porque no hay ticket en cuya bitácora anotarlo. En la bitácora (API `/events` y página de detalle) estos eventos solo los ve el administrador: si los viera el dueño del ticket, vería el nombre de quien intentó entrar. El filtro vive en `audit_service.events_visible_to` y la lista `ADMIN_ONLY_EVENTS`. No se registran los 403 por rol (por ejemplo, un técnico que intenta asignar un ticket que sí puede ver), porque no son accesos a datos ajenos.

### D-65 · Escalamiento por reaperturas repetidas
Tarea A-3 (CP-19 de la especificación: "segunda reapertura → `TICKET_ESCALATED` y aviso al administrador"). Al pasar a `REABIERTO`, `ticket_service.transition` revisa si el ticket alcanzó `ESCALATE_AFTER_REOPENS` reaperturas (2 por defecto, mínimo 1). Si es así, guarda `tickets.escalated_at` y registra `TICKET_ESCALATED` con actor `SYSTEM` y `{"reopen_count", "threshold"}`, en la misma transacción y con el mismo `correlation_id` que la reapertura: si el escalamiento falla, tampoco queda la reapertura. Escalar **no es un estado nuevo**: la tabla de transiciones de la sección 8.2 no tiene uno, así que el ticket sigue en `REABIERTO` y el escalamiento es una marca más un evento. Se escala una sola vez por ticket: una tercera reapertura no repite el evento ni cambia la fecha. El evento lo ven todos los que pueden ver el ticket, porque no contiene datos de terceros. El aviso al administrador de CP-19 (tarea A-3b) usa `alert_service.alert_admins` de B-1 con el motivo `AlertReason.TICKET_ESCALATED`: deja `ADMIN_ALERT` (con `reopen_count` y `threshold`) y encola un A10 a cada administrador activo que puede recibir por el canal del momento. Va en la misma transacción y con el mismo `correlation_id` que la reapertura y el escalamiento: si el aviso falla, no queda ni la reapertura ni el escalamiento. Como el escalamiento ocurre una sola vez, el aviso también. La bandeja `/admin` muestra los escalados primero (A-4).

### D-66 · Bandeja del administrador
Tarea A-4. `/admin` (solo `ADMIN`; los demás reciben 403 sin `ACCESS_DENIED`, porque es un permiso por rol y no un ticket ajeno, D-64) muestra todos los tickets con filtros por estado, prioridad, categoría y técnico (incluido "Sin asignar"), más tres casillas: escalados, plazo vencido y requiere revisión. Los filtros se combinan y un valor inválido se ignora. El orden es por urgencia: abiertos antes que cerrados y, dentro de ellos, escalados, luego con plazo vencido, luego por prioridad (crítica primero, sin clasificar al final) y por fecha. Cada fila marca si está escalado, vencido o en revisión. Asignar y reasignar se hace desde la misma fila con `assignment_service` (técnico activo y motivo obligatorio si ya tenía técnico), y solo se ofrece en los tickets donde la transición es válida. El formulario reutiliza la ruta `/tickets/{code}/asignar` con un campo `volver`: tras guardar se vuelve a la bandeja con los mismos filtros. `volver` solo acepta rutas que empiezan por `/admin`; cualquier otra cosa vuelve al detalle del ticket, para que no sirva de redirección a otro sitio. La página vive en `backend/api/admin.py`, y las utilidades de páginas (redirección, avisos, filtros) pasaron de `web.py` a `backend/api/page_helpers.py` para compartirlas. El enlace "Bandeja" del menú en `base.html` solo aparece para el administrador.

### D-67 · Datos de demostración (seed --demo)
Tarea A-6. `python -m backend.scripts.seed --demo` agrega 35 tickets sintéticos (40 con los 5 del seed base, que crea si la base está vacía) definidos en `backend/scripts/seed_demo.py`. Cada uno recorre el flujo real con los servicios de siempre: alta, clasificación, asignación automática, inicio, solución, respuestas Sí/No (alternando web y simulador), reasignación del admin, validación de una clasificación de seguridad y escalamiento por dos reaperturas. Así su bitácora es auténtica y una prueba comprueba que el último cambio de estado de cada bitácora coincide con el estado del ticket. Para que haya plazos vencidos y al día se arma en dos fases: 20 tickets "antiguos", luego `sla_service.run_checks` como si hubiera pasado una semana (marca `SLA_BREACHED` en los que no tenían primera atención y envía recordatorios a los pendientes de confirmación) y al final 15 "recientes". Quedan tickets en los seis estados, 2 escalados, varios vencidos, 1 en revisión y 2 sin clasificar. Clasifica siempre con `MockProvider` y `RuleProvider`, sin importar `CLASSIFIER_PROVIDER`, para no gastar cuota de Gemini ni depender de la red. No entrega mensajes: los avisos quedan en la cola y los envía el worker por el canal configurado. Solo corre con `APP_ENV=development` o `test`, y si ya existe su primer ticket no hace nada. Limitación conocida: las fechas de creación, primera atención y cierre quedan a segundos de distancia, porque la base pone la hora real y la bitácora no se puede modificar; los tiempos medios del panel saldrán cercanos a cero con estos datos.

### D-68 · Cierre excepcional del administrador y exportar CSV
Tarea A-5 (deseables; reemplaza D-23). **Cierre excepcional:** la fila "PENDIENTE_CONFIRMACION → CERRADO · Admin (D)" de la sección 8.2 es una segunda regla para una transición que ya existe, con otro actor y otro evento. Se agregó en `EXCEPTIONAL_RULES`, junto a `TRANSITIONS`; `validate_transition` elige la regla que corresponde al actor, así que la tabla principal sigue siendo exactamente la de la especificación. El cierre del admin exige motivo (422 si falta), registra `TICKET_CLOSED_BY_ADMIN` con estados anterior y nuevo y el motivo, y **nunca** `CONFIRMATION_ACCEPTED` ni una fila en `confirmations`: el cierre confirmado por el solicitante y el del admin se distinguen en la bitácora y en las métricas. `close_by_admin` exige el rol de administrador antes de tocar la máquina de estados; sin ese control, el solicitante podría usar el mismo camino para cerrar sin responder Sí. Solo vale desde `PENDIENTE_CONFIRMACION` (409 desde cualquier otro estado). Una respuesta tardía del solicitante se ignora (`DUPLICATE_ANSWER_IGNORED`). No se envía aviso al solicitante porque la sección 16 no tiene plantilla para este caso; queda en la bitácora. En la web, el admin ve la tarjeta "Cierre excepcional" y ya no ve los botones Sí/No, que son del solicitante. Ruta de API nueva, no listada en la sección 14: `POST /api/tickets/{code}/close`. **Exportar CSV (RF-22):** `/admin/exportar.csv` exporta los tickets de la bandeja con los mismos filtros (una sola dependencia arma los filtros para la página y el CSV). Columnas: código, título, estado, prioridad, categoría, impacto, urgencia, revisión, técnico, reaperturas y fechas (registro, primera atención, plazo vencido, escalado, cierre) en hora de Lima. Sin datos personales del solicitante: no van su nombre, correo ni teléfono, ni la descripción, donde puede haber escrito datos propios. Las celdas que empiezan con `=`, `+`, `-`, `@`, tabulación o retorno se prefijan con `'` para que Excel no las ejecute como fórmula (inyección CSV). El archivo va en UTF-8 con BOM para que Excel muestre bien las tildes. Cada exportación se anota en el log con el id del admin y la cantidad, sin contenido.

### D-69 · TRAZA completo en Docker
Una sola imagen (`Dockerfile`, Python 3.13 slim) sirve para la web, el worker, el bot y las migraciones; cada servicio del `docker-compose.yml` solo cambia el comando. Corre con un usuario sin privilegios y el `.dockerignore` deja fuera el `.env`, el entorno virtual, las pruebas y la documentación, así que ningún token queda dentro de la imagen: llegan del `.env` al arrancar el contenedor. `migrate` aplica las migraciones y el seed y termina; `web`, `worker` y `bot` esperan a que termine bien y se reinician solos si caen. La web tiene chequeo de salud contra `/health`, que también muestra el latido del worker. El bot solo arranca con `COMPOSE_PROFILES=telegram`, porque Telegram no acepta dos lectores del mismo token. `init: true` hace que `docker compose stop` los cierre en menos de un segundo. La imagen instala todo `requirements.txt`, incluidas las herramientas de prueba, para no mantener dos listas de dependencias. `docker compose up -d db` sigue levantando solo la base para `iniciar_demo.cmd` y las pruebas. Se numera D-69 porque D-64 a D-68 quedan para la rama de Omar (accesos indebidos, escalamiento, bandeja, datos de demostración y cierre excepcional).

### D-70 · Servidor 24/7 con HTTPS
El servidor es una máquina Ubuntu con un subdominio de DuckDNS y Caddy delante. La hoja de ruta pedía Oracle Cloud Always Free pero al final se usó Azure (D-72). `docker-compose.prod.yml` se usa encima del compose normal: quita los puertos publicados de la base y de la web (con `!reset`), fija `APP_ENV=production` (cookie solo por HTTPS y sin simulador) y agrega `caddy`, el único servicio abierto a internet por 80 y 443, y `duckdns`, que cada 5 minutos mantiene el subdominio apuntando a la IP de la máquina. La web corre con `--proxy-headers` y confía en cualquier origen porque solo Caddy puede llegar a ella; sin eso las direcciones de los estáticos saldrían con `http` y el navegador las bloquearía. Caddy agrega HSTS y otros encabezados de seguridad. `scripts/servidor/preparar.sh` instala Docker, abre los puertos y agrega swap una vez; `desplegar.sh` revisa el `.env` (clave de 32 caracteres o más y contraseña de prueba de 12 o más, porque la web queda en internet), trae lo último de GitHub, levanta todo y espera a que `/health` responda por HTTPS. Se probó en local con Caddy y `DOMAIN=localhost`: `/health` ok, encabezados presentes, estáticos en `https` e inicio de sesión con cookie `secure`. Desde el 07/12/2026 corre en la máquina real de Azure (D-72).

### D-71 · Copias de seguridad y monitoreo
El compose del servidor agrega el servicio `backup` (`postgres:16-alpine` con `docker/backup.sh`): hace una copia con `pg_dump --format=custom` al arrancar y luego una cada 24 horas, y deja las últimas 7 en `backups/`, carpeta que no entra a git ni a la imagen porque tiene datos reales. Arranca solo cuando `migrate` terminó bien. En el primer despliegue del servidor la copia salió vacía porque se hizo mientras corrían las migraciones. Si una copia falla la intenta otra vez cada minuto hasta 10 veces. Eso pasa cuando la máquina se reinicia porque Docker levanta la base y la copia a la vez y la base tarda unos segundos en aceptar conexiones. Si fallan los 10 intentos no avisa a Kuma y Kuma da la alerta. Cada copia se escribe primero en un archivo temporal para que nunca quede una a medias con nombre válido, y las viejas se borran por orden de nombre, que lleva la fecha. Después de cada copia buena avisa a un monitor push de Uptime Kuma: si en 25 horas no llega el aviso, Kuma alerta por Telegram. Kuma (`louislam/uptime-kuma:2` con SQLite) no publica puertos; su panel sale por Caddy en `estado.DOMAIN`, nombre que DuckDNS ya resuelve. Para vigilar `https://DOMAIN/health` sin depender de que la nube deje a la máquina conectarse a su propia IP pública, el dominio es un alias de red de Caddy dentro de Docker. El monitor busca `"status":"ok"` porque `/health` responde 200 aunque el worker esté caído. El aviso de Kuma usa el mismo bot de TRAZA, porque solo envía mensajes y no compite con la lectura del bot; el token se escribe solo en el panel de Kuma del servidor. `scripts/servidor/restaurar.sh --probar` restaura la última copia en una base aparte y compara filas (CP-29); sin `--probar` reemplaza la base real después de pedir confirmación, guarda antes una copia de cómo estaba y apaga la app mientras carga. `tests/integration/test_backup_restore.py` corre el mismo `backup.sh` contra la base de Docker y restaura la copia; en CI se salta porque allí no está el compose. Se probó en local con el servicio real: copia, aviso registrado en Kuma, restauración en base aparte, restauración real en una base desechable y rotación.

### D-72 · Servidor en Azure for Students
Oracle Cloud no aceptó la tarjeta al crear la cuenta. Por eso el servidor quedó en Azure for Students, que da 100 US$ de crédito sin tarjeta y vence el 06/12/2027. Si el crédito se acaba la máquina se apaga y no llega ningún cobro. La máquina `traza-vm` es una Standard_B2ats_v2 (2 vCPU y 1 GiB) con Ubuntu 24.04 y un disco P6 de 64 GiB. Las dos entran en los servicios gratis del plan y solo la IP pública fija puede descontar unos 3 o 4 US$ al mes del crédito. Está en Chile Central porque el plan solo deja algunas regiones y en East US no había cupo para B1s ni B2ats_v2. Además es la región más cercana a Lima. El grupo de seguridad de red solo abre 22, 80 y 443. `preparar.sh` agregó 2 GB de swap porque con todo encendido quedan menos de 500 MB de memoria disponible. El apagado automático y la copia de Azure quedan desactivados porque el servidor debe estar arriba día y noche y las copias ya las hace el servicio `backup` (D-71). El clasificador del servidor es `rules` hasta que el proveedor de Gemini esté en el código. El `.env` se arma fuera del repositorio y se sube por scp con permisos 600 para que ningún token pase por git. La web queda en https://traza-fisi.duckdns.org y Kuma en https://estado.traza-fisi.duckdns.org. Al terminar el curso se borra el grupo de recursos `traza-rg` y no queda nada gastando.

### D-73 · Proveedor de Gemini
Tareas C-1 y C-2 (RF-21, RN-05, CP-06 y CP-24). `GeminiProvider` usa la librería `openai` apuntando a la API compatible de Gemini. Esa API se consume con `chat.completions` y no con la API de respuestas que usa `OpenAIProvider`, así que es un adaptador aparte que comparte con él las instrucciones, el esquema de salida, el enmascarado de datos y la conversión del resultado. Pide salida estructurada con el esquema y, si Gemini rechaza la petición con un error 400, la repite una vez en modo JSON con el esquema escrito en las instrucciones; la respuesta se valida igual con Pydantic. Usa `reasoning_effort=low` porque en Gemini 3 el razonamiento no se puede apagar, y no fija un máximo de tokens de salida para que el razonamiento no corte la respuesta. Sin reintentos: la cuota agotada (429) y los errores del servidor pasan directo a las reglas. El evento `CLASSIFICATION_FALLBACK` conserva los tres motivos de la especificación (`timeout`, `invalid_output`, `provider_error`), así que la cuota agotada queda como `provider_error`; la hoja de ruta V2 menciona además un motivo `quota`, que no se agrega sin cambiar antes la especificación.

### D-74 · Panel de monitoreo
Tareas C-4 y C-5 (RF-18, CP-17). `dashboard_service` calcula los indicadores de la sección 15 con consultas de `dashboard_repository`, sin valores fijos; una tasa o un promedio sin datos queda vacío y no en cero. **Tasa de reapertura:** tickets con `reopen_count > 0` entre los que pidieron confirmación (`CONFIRMATION_REQUESTED`). **Cierre confirmado:** ticket cerrado con `CONFIRMATION_ACCEPTED`, así que el cierre excepcional del administrador (D-68) no cuenta. **Clasificaciones por proveedor:** cuenta cada clasificación, incluida la corrección manual, no solo la vigente. Escalados, plazos vencidos y avisos fallidos son totales; las alertas activas solo consideran tickets sin cerrar. La página `/monitoreo` se arma en el servidor, se recarga cada 30 segundos y dibuja con Chart.js desde CDN con verificación de integridad; si no carga, las cifras siguen visibles. El filtro por facultad (`unit_id`) llega con la tarea C-10, después de la migración 0005.

### D-75 · Logs en JSON
Tarea C-6 (RNF-02, RNF-05). `core/logging.py` escribe cada línea como JSON con `time`, `level`, `logger`, `message`, `ticket_code` y `correlation_id`, para la web (incluidas las líneas de uvicorn), el worker y el bot. El worker abre un contexto por trabajo, así que lo que registren los servicios mientras lo procesa lleva el ticket y el `correlation_id`; fuera de un trabajo, el código se toma del mensaje si lo menciona y el `correlation_id` queda nulo. Antes de escribir se enmascaran tokens de Telegram, claves de Google y OpenAI, contraseñas dentro de URL, correos y celulares, y de una excepción solo sale su tipo. Cuando la IA falla queda además una línea de aviso con el motivo.

### D-76 · Simulacro de fallos sin tocar los tokens
Las pruebas de fallos del 11/12 se hacen en el servidor con `scripts/servidor/simular_fallo.sh`. El worker caído es `docker compose stop worker`. Para Telegram y Gemini caídos un compose aparte en `docker/fallos/` hace que el contenedor busque `api.telegram.org` o la API de Gemini en 192.0.2.1. Esa IP está reservada para documentación (RFC 5737) y nadie la responde así que se ve igual que un servicio que no contesta. No hay que borrar ni cambiar el token del `.env` y para volver basta recrear los contenedores sin ese compose. Se simula un fallo a la vez y el script sabe cuál está activo mirando los contenedores así que no guarda nada aparte. Una cuota agotada de verdad (429) no se puede provocar sin gastar la cuota de Gemini. Por eso en el servidor se prueba Gemini sin respuesta y el 429 lo cubre la prueba automática `test_cp24_cuota_de_gemini_agotada` (D-73). Los pasos y los resultados están en `docs/evidencias/pruebas_de_fallos.md`.

### D-77 · Ejemplos del administrador en el pedido a Gemini
Tarea C-9. Solo `GeminiProvider` declara `uses_examples`. Para él, `classification_service` toma la última corrección manual de hasta 5 tickets (los más recientes, sin contar el que se clasifica) y envía de cada uno el título, los primeros 300 caracteres de la descripción y la clasificación correcta. No viajan ubicación, solicitante, técnico ni código. Antes se enmascaran correos y números largos y después los nombres de las personas registradas, completos o por partes; en ese orden, porque quitar primero el nombre rompe el correo que lo contiene. Límite conocido: el nombre de alguien que no es usuario del sistema no se puede reconocer. Las instrucciones los presentan como referencia y no como órdenes.

### D-78 · Redacción de mensajes con Gemini
Tarea C-3 (opcional). `MESSAGE_COMPOSER=gemini` usa `GeminiComposer` con las mismas instrucciones y el mismo validador que OpenAI (sección 13.2). Si tarda, falla o su texto no valida, se envía la plantilla. El valor por defecto sigue siendo `templates` para no gastar cuota.

### D-79 · Evaluación del clasificador
Tarea C-8. `ml/data/tickets_v2.csv` tiene 200 solicitudes sintéticas sin datos personales; sus etiquetas se redactaron con ayuda de IA y **falta que el equipo las revise**. `python -m ml.evaluate` mide exactitud y F1 macro de categoría, impacto, urgencia y prioridad (calculada con la matriz) y la matriz de confusión de categoría, sin librerías nuevas. Un error de Gemini no se reemplaza por reglas: se cuenta, y las comparaciones usan solo las solicitudes que todos respondieron. Se detiene tras 5 errores seguidos y espera 5 segundos entre pedidos por la cuota gratuita (`--pausa`, `--limite`). Con `--ejemplos N` mide además con N ejemplos, tomados del mismo dataset y excluidos de la evaluación. El informe queda en `docs/evidencias/modelo_v2.md`.

### D-80 · Sentry y uso de Gemini en el panel
Tarea C-10 (queda el filtro por facultad, que depende de la migración 0005). Sin `SENTRY_DSN` no se envía nada. La versión instalada (3.x) ya no tiene la opción `send_default_pii` que menciona la hoja de ruta, así que se apaga cada tipo de dato en `data_collection` y además `before_send` quita el texto de las excepciones, las variables, el usuario, los rastros previos y todo del pedido salvo el método y la ruta. Solo se activan las integraciones de FastAPI y Starlette. El worker y el bot avisan los errores que atrapan para seguir. La caída de Gemini a reglas por cuota (429) agrega `quota: true` al evento `CLASSIFICATION_FALLBACK`, sin cambiar los motivos de la especificación (D-73). El panel muestra clasificaciones de Gemini, respaldos por motivo y cuántos fueron por cuota; los eventos anteriores a este cambio no tienen la marca.

### D-81 · Prueba de carga
`scripts/carga/locustfile.py` simula 100 usuarios (80 % solicitantes) contra una base aparte y con reglas, para no ensuciar la demo ni gastar la cuota de Gemini. Locust va en `scripts/carga/requirements.txt` y no en las dependencias de la aplicación. La especificación no fija tiempos máximos, así que `docs/evidencias/carga.md` reporta las cifras sin declarar aprobado o desaprobado.

### D-82 · Cuentas del piloto
El seed solo trae tres solicitantes y todas sus cuentas comparten `SEED_PASSWORD`, incluida la del administrador. `python -m backend.scripts.seed_pilot` crea `piloto1@traza.test` en adelante, solo como solicitantes, con una contraseña que se escribe al correrlo, no se guarda y no puede ser la del seed. Los nombres son genéricos para no registrar quién participó.

### D-83 · Evaluación controlada de Gemini
Reemplaza dos puntos de D-79. Gemini real solo se llama con `--gemini`; sin esa opción se miden las reglas y no se gasta nada. Los ejemplos ya no se toman del dataset de evaluación: están en `ml/data/ejemplos_v1.csv` (`--con-ejemplos`), y una prueba impide que repitan una solicitud evaluada. Cada corrida tiene tope de pedidos (`--max-solicitudes`, 100 por defecto) y, si se quiere, de tokens (`--max-tokens`). Se reporta exactitud, precisión, recall y F1 por clase, F1 macro y ponderado, y matriz de confusión de los cuatro campos, calculados sin librerías nuevas. Los resultados quedan en `ml/results/` y una corrida sin Gemini no pisa una que sí lo tenía.

### D-84 · Medición de las llamadas a la IA sin migración
Tiempo, modelo, pedidos y tokens van en el campo `ai` de `safe_details_json` del evento `TICKET_CLASSIFIED`, que ya es JSONB y ya tiene `correlation_id`. No cambia el esquema, ni los enums, ni los motivos de respaldo de la especificación. Los percentiles se calculan en PostgreSQL. Se mide solo la clasificación, no la redacción de mensajes.

### D-85 · Filtros y exportación del panel
Los filtros (fechas en hora de Lima, prioridad y categoría) eligen tickets y los indicadores hablan de ese conjunto; la cola y las alertas son del momento. El cumplimiento del plazo es atendidos a tiempo ÷ (atendidos a tiempo + vencidos). La página se actualiza pidiendo solo las cifras (`/monitoreo/panel`). El filtro por facultad espera la migración 0005. El panel muestra aparte la última evaluación controlada, por lo que el `Dockerfile` copia `ml/results`.

### D-86 · Pruebas de rendimiento
`scripts/carga/matriz.py` combina 100, 1 000 y 10 000 tickets con 10, 25 y 50 usuarios, en bases locales `traza_carga_*` y sobre una copia que se borra tras cada medición. `poblar.py` inserta los tickets con SQL (el flujo real tardaría demasiado con 10 000) y solo escribe en bases cuyo nombre contenga «carga». Las clasificaciones «de Gemini» de esos datos son inventadas y solo sirven para ejercitar las consultas. `locustfile.py` puede repartir los usuarios entre 200 cuentas (`CARGA_CUENTAS`), y el administrador simulado ya no pide la lista completa al entrar.

### D-87 · Evaluación reanudable y validación independiente de las instrucciones
Amplía D-83. Cada respuesta de Gemini se guarda al llegar en `ml/results/parcial/<variante>.jsonl`, con una huella del modelo, las instrucciones y los ejemplos; una corrida cortada se reanuda sin repetir pedidos y las fallas no se reintentan salvo con `--reintentar-errores`. Las filas 1 a 100 (orden intercalado) son de desarrollo y las 101 a 200 de validación: cualquier cambio de instrucciones se escribe mirando solo las primeras, se guarda en un commit y luego se mide en las segundas. Las instrucciones candidatas v2 (`ml/prompts.py`) mejoraron la categoría (88,6 % → 94,3 %) pero no de forma significativa con 88 casos, y bajó la prioridad; además fijan un criterio de OTROS que viene de etiquetas sin revisar. Por eso **producción sigue con v1**. Se volverá a decidir cuando el equipo revise `ml/data/revision_humana.csv`. Los ejemplos de C-9 se mantienen porque son correcciones reales del administrador, aunque en la medición no mejoraron nada y gastan 74 % más tokens.

### D-88 · Consultas del panel sin unión innecesaria
Las consultas del panel que leen la bitácora, las clasificaciones o los avisos se unen con `tickets` solo cuando hay filtros (`_of_tickets`). Sin filtros, la clave foránea garantiza que el ticket existe y la unión hacía que PostgreSQL buscara cada ticket por separado. El conteo de clasificaciones por proveedor se calcula una vez por pedido. Con 10 000 tickets, el panel bajó de 102 a 72 ms en la base (`rendimiento_panel.md`). No se agregaron índices porque requieren una migración y la siguiente (0005) es del contrato de Omar. Queda propuesto un índice por `event_type` en `ticket_events`.

### D-89 · Riesgo: seguridad sin revisión cuando Gemini falla (propuesta, no implementada)
Si Gemini falla, `rule_provider` solo reconoce SEGURIDAD con cinco palabras (sección 14.3). Con el dataset de evaluación, 26 de 28 incidentes de seguridad quedarían sin revisión humana y con asignación automática, y pasó con un caso real de la evaluación. Cumple la especificación (RN-04 pide revisión solo para SEGURIDAD o confianza menor a 0,6, y las reglas no informan confianza), por lo que no se cambió. Opciones para que decida el equipo: (a) que toda clasificación por respaldo pida revisión del administrador; (b) ampliar las palabras de seguridad de `rule_provider` (módulo de Omar). La opción (a) es la más simple y no depende de adivinar palabras, pero deja sin asignación automática los tickets registrados mientras Gemini esté caído.

### D-90 · Fallas de Telegram que no se reintentan
Antes cada envío fallido se reintentaba 5 veces durante unos 15 minutos aunque Telegram ya hubiera dicho que el aviso nunca iba a llegar. Ahora `TelegramClient` marca como definitivas solo dos respuestas: 400 con «chat not found» y 403 con «bot was blocked by the user». Todo lo demás se sigue reintentando. Eso incluye el 401, que es un token mal configurado: se arregla en el servidor y no debe tumbar de golpe todos los avisos pendientes. `outbox_service` no mira códigos HTTP. Lee `retryable` de cualquier error y solo un `False` explícito corta los reintentos, así que un error desconocido se reintenta como antes. Ante una falla definitiva el trabajo y la notificación quedan `FAILED` en el primer intento y el administrador recibe el A6 (D-53). La alerta `job_failed` lleva `permanent: true` y la bitácora dice que no se volverá a intentar. El canal ya trataba como definitivo al destinatario sin Telegram vinculado. Es el mismo caso que un chat que no existe y ahora también falla al primer intento. Se ajustaron las secciones 11 y 13.5 de la especificación. Lo aprobó Omar.

### D-91 · Revisión de etiquetas aparte del dataset y recálculo sin API
Las decisiones de la revisión humana (C-8) se guardan en `ml/data/decisiones_revision.csv` (quién, cuándo, etiqueta anterior, final y por qué). El dataset solo cambia con `ml.review_dataset aplicar --confirmar`; las dudosas siguen pendientes. Tras corregir, `ml.recalculate` usa las predicciones guardadas y conserva qué solicitudes son de desarrollo y cuáles de validación, que `ml.evaluate` reordenaría al cambiar categorías. `ml.audit_dataset` ya no borra lo escrito a mano en `revision_humana.csv`.

### D-92 · C-7 espera la 0005; huecos del contrato
No se crean tablas ni un `rules_service` provisional. El contrato de la 0005 no prevé dónde registrar quién cambió las reglas (`ticket_events` exige un ticket) ni la versión; la propuesta está en `docs/diseno/c7_reglas_por_facultad.md`. D-89 sigue sin implementar, con la comparación de opciones en `docs/propuestas/d89_respaldo_con_revision.md`.

### D-93 · Migración 0005: facultades, aulas y adjuntos; sin horario ni sesiones
La hoja de ruta (A-7) pedía crear en la 0005 `units`, `rooms`, `attachments`, `priority_rules`, `sla_policies`, `business_hours`, `holidays` y `telegram_sessions`, y cargar la matriz y los plazos actuales en las dos primeras. La 0005 crea las tres primeras, más `unit_id` en `users` y `tickets` y el rol `SUPERADMIN` en el `CHECK` de `users.role`. `priority_rules` y `sla_policies` van en la 0006, con lo que pidió Fabrizio en D-92 (D-94). `business_hours`, `holidays` y `telegram_sessions` no se crean porque nadie las usará antes del congelamiento (12/12): el horario hábil y los feriados ya funcionan con el `.env` (D-61) y el borrador de `/nueva` vive en memoria detrás de `DraftStore` (D-59). Johan confirmó que no usará `telegram_sessions`. La FISI se crea en la migración y recibe a los usuarios y tickets existentes. La base exige facultad a todo usuario salvo al superadmin (`ck_users_unit_required`) y a todo ticket; el ticket toma la facultad del solicitante al registrarse. El valor `SUPERADMIN` del enum y sus permisos llegan con A-8, igual que se hizo con `A10` en la 0004. Lo aprobó Omar.

### D-94 · Migración 0006: reglas y plazos por facultad con historial
Resuelve los huecos de contrato de D-92 siguiendo `docs/diseno/c7_reglas_por_facultad.md`. Crea `priority_rules` (única por `unit_id`, `impact`, `urgency`), `sla_policies` (única por `unit_id`, `priority`, con `minutes > 0`) y `rule_changes`. Esta última guarda cada versión de las reglas de una facultad: `version` (única por facultad y mayor que 0), `changed_by` (nulo si lo hizo el sistema), `before_json`, `after_json` y `correlation_id`. Es de solo inserción, con un trigger como el de `ticket_events`. La versión vigente de una facultad es su mayor `version`. `after_json` tiene la forma `{"matrix": {impacto: {urgencia: prioridad}}, "deadlines": {prioridad: minutos}}`. La FISI recibe la matriz de la sección 7.1 y los plazos que da la configuración al migrar (`SLA_*_MINUTES`), y esa carga queda como su versión 1, así que nada cambia de comportamiento. La facultad predeterminada se reconoce por el código `FISI` (`unit_repository.get_default`), sin columna `is_default`. También agrega el índice `(event_type, created_at)` en `ticket_events` que proponía D-88. La 0006 no cambia el código: `rules_service`, la pantalla `/admin/reglas` y el filtro del panel siguen siendo C-7 y C-10 de Fabrizio. Lo aprobó Omar.

### D-95 · Multifacultad y superadministrador
El superadmin (`Role.SUPERADMIN`, sin facultad) actúa como administrador en todas las facultades (asignar, validar la clasificación, cierre excepcional, bandeja y panel) y además crea facultades en `/superadmin`. Cada facultad se crea junto con su primer administrador, para que ninguna quede sin admin. El administrador y el técnico solo ven y actúan en su facultad; `visible_unit_ids` es el único lugar que lo decide, y `actor_kinds` también lo exige, así que la máquina de estados no deja actuar a un admin de otra facultad aunque se la llame directamente. Los avisos A6 y A10 van a los administradores activos de la facultad del ticket; si no hay ninguno, a los superadmins, para que nunca se pierdan. En el panel de Fabrizio solo se agregó el aislamiento (`DashboardFilters.unit_ids`, que no sale de la URL, y las alertas filtradas por facultad); el selector de facultad del superadmin sigue en C-10. El primer superadmin sale del `seed` (`superadmin@traza.test`) o, en el servidor, de `python -m backend.scripts.create_superadmin`, que pide la contraseña sin mostrarla. Los técnicos y solicitantes de una facultad nueva no se crean desde la interfaz: en la demo los carga el `seed` (A-12). Crear una facultad no deja evento en `ticket_events` porque no pertenece a ningún ticket; queda en el log con los identificadores, sin correos. Lo aprobó Omar.
