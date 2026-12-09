# TRAZA

Sistema web para registrar, clasificar, priorizar y dar seguimiento a las solicitudes de soporte técnico del área de TI de la FISI (UNMSM). Un ticket solo se cierra cuando el solicitante confirma que el problema se resolvió.

Proyecto académico del curso Automatización y Control de Software (2026-II), grupo G3. La especificación completa está en [`docs/especificacion.md`](docs/especificacion.md) y las decisiones tomadas durante el desarrollo, en [`docs/decisiones.md`](docs/decisiones.md). Cómo se usa cada pantalla, por rol, está en [`docs/manual_usuario.md`](docs/manual_usuario.md).

Para colaborar (ramas, commits, pull requests y migraciones), lee [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Requisitos

- Python 3.13
- Docker y Docker Compose 2.24 o más nuevo (para PostgreSQL 16)
- Git

## Instalación

El manual completo está en [`docs/manual_instalacion.md`](docs/manual_instalacion.md). Tiene los requisitos, todas las variables del `.env`, el despliegue, las copias y cómo cambiar un token. Aquí va el camino corto para programar en tu PC.

### 1. Clonar y crear el archivo `.env`

```bash
git clone <url-del-repositorio> traza
cd traza
cp .env.example .env
```

Edita `.env` y completa como mínimo:

- `SECRET_KEY`: una cadena aleatoria larga. Puedes generarla con `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- `SEED_PASSWORD`: la contraseña común de los usuarios de prueba.

Para recibir los avisos en Telegram completa también `NOTIFICATION_PROVIDER=telegram` y `TELEGRAM_BOT_TOKEN` (ver [Avisos por Telegram](#avisos-por-telegram)).

### 2. Levantar PostgreSQL

```bash
docker compose up -d db
```

El primer arranque crea dos bases: `traza` (desarrollo) y `traza_test` (pruebas). Si ya tenías el volumen de una versión anterior sin `traza_test`, créala con:

```bash
docker compose exec db psql -U traza -d traza -c "CREATE DATABASE traza_test OWNER traza;"
```

### 3. Entorno virtual y dependencias

Linux / macOS (bash):

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4. Migraciones y datos de prueba

```bash
alembic upgrade head
python -m backend.scripts.seed
```

El seed crea 1 administrador, 2 técnicos activos, 1 técnico inactivo, 3 solicitantes y los tickets TRZ-0001 a TRZ-0005. Todos los usuarios usan la contraseña de `SEED_PASSWORD`:

| Correo | Rol |
|---|---|
| `admin@traza.test` | Administrador (recibe avisos en el simulador) |
| `tecnico1@traza.test`, `tecnico2@traza.test` | Técnico (recibe avisos en el simulador) |
| `tecnico3@traza.test` | Técnico inactivo (no puede entrar ni recibe tickets) |
| `solicitante1@traza.test`, `solicitante2@traza.test` | Solicitante con avisos en el simulador |
| `solicitante3@traza.test` | Solicitante sin avisos (confirma por la web) |

El seed es idempotente: si ya hay usuarios, no hace nada. Para empezar de cero: `alembic downgrade base && alembic upgrade head && python -m backend.scripts.seed`.

Para la demo y el panel de monitoreo hay un conjunto más grande:

```bash
python -m backend.scripts.seed --demo
```

Agrega unos 35 tickets (40 con los del seed base) en todos los estados: cerrados, reabiertos, escalados, con plazo vencido, en revisión y sin clasificar. Cada uno pasa por el flujo real, así que su bitácora es auténtica. Clasifica con el mock (no llama a Gemini) y deja los avisos en la cola para el worker. Solo funciona con `APP_ENV=development` o `test`, y si la demo ya está cargada no hace nada.

Además carga 6 aulas con su QR y una segunda facultad, la FCF, con su administrador (`admin.fcf@traza.test`), un técnico, dos solicitantes y 7 tickets propios, para mostrar que cada facultad ve solo lo suyo (D-98).

### 5. Arrancar el servidor

```bash
uvicorn backend.main:app --reload
```

Abre <http://localhost:8000> e inicia sesión con uno de los usuarios del seed.

### 6. Arrancar el worker

La clasificación, la asignación automática y el envío de mensajes no ocurren al registrar el ticket: los hace el worker a partir de la tabla `outbox_jobs`. En otra terminal:

```bash
python -m backend.workers.process_outbox          # bucle continuo
python -m backend.workers.process_outbox --once   # procesa lo pendiente y termina
```

Tras el seed, una pasada del worker clasifica TRZ-0001 a TRZ-0005 como en la sección 19 de la especificación y asigna los que no requieren revisión. TRZ-0005 (seguridad) queda pendiente de revisión del administrador.

En cada ciclo el worker también revisa los plazos de atención y los recordatorios de confirmación, y deja su latido para `/health`. Con `SLA_BUSINESS_HOURS=true` los plazos solo corren en horario hábil (por defecto de lunes a viernes de 8:00 a 18:00) y se saltan los feriados; para la demo conviene dejarlo en `false`.

### 7. Arrancar el bot de Telegram (si usas Telegram)

```bash
python -m backend.workers.telegram_bot          # se queda escuchando
python -m backend.workers.telegram_bot --once   # procesa lo pendiente y termina
```

### Arranque con un clic en Windows

`iniciar_demo.cmd` hace los pasos 2, 4, 5, 6 y 7 de una vez: abre Docker Desktop si está cerrado, levanta la base, aplica las migraciones, carga los usuarios y abre la web, el worker y el bot en ventanas separadas. `detener_demo.cmd` los cierra. La guía completa para presentar está en [`docs/demo.md`](docs/demo.md).

### Todo en Docker

Con el `.env` listo, un solo comando levanta la base, aplica las migraciones y el seed, y arranca la web y el worker. Si en el `.env` pones `COMPOSE_PROFILES=telegram` también arranca el bot.

```bash
docker compose up -d --build        # todo TRAZA en http://localhost:8000
docker compose ps                   # estado de cada servicio
docker compose logs -f worker       # ver lo que hace el worker
docker compose stop web worker bot  # apaga la app y deja la base
```

Usa Docker o `iniciar_demo.cmd`, no los dos a la vez: chocarían en el puerto y en el bot. Las claves nunca entran a la imagen, llegan desde el `.env` al arrancar (D-69).

### Servidor 24/7 con HTTPS

TRAZA corre en https://traza-fisi.duckdns.org sobre una máquina Ubuntu de Azure for Students (D-72). Queda detrás de Caddy, que saca el certificado HTTPS solo, con un subdominio gratis de DuckDNS. Solo Caddy queda abierto a internet. Cada día se guarda una copia de la base (quedan las últimas 7) y Uptime Kuma vigila `/health` con aviso por Telegram. Su panel está en https://estado.traza-fisi.duckdns.org. La guía paso a paso está en [`docs/servidor.md`](docs/servidor.md).

```bash
bash scripts/servidor/preparar.sh             # una vez: Docker, firewall y swap
bash scripts/servidor/desplegar.sh            # revisa el .env, trae cambios y levanta todo
bash scripts/servidor/restaurar.sh --probar   # prueba que la última copia se restaura
bash scripts/servidor/simular_fallo.sh estado # simulacro de fallos con worker, telegram o gemini
```

## Demo del ciclo completo

1. Como `solicitante1`, registra una solicitud en **Nueva solicitud**.
2. Corre el worker: el ticket se clasifica y se asigna al técnico con menos carga.
3. Como el técnico asignado, abre el ticket, pulsa **Iniciar atención** y luego **Proponer solución**.
4. Corre el worker para "enviar" la pregunta de confirmación.
5. En **Simulador** (solo en desarrollo) aparece el chat del solicitante con los botones **Sí, se solucionó** / **No, continúa**. Con "No" el ticket se reabre y el técnico recibe el aviso; con "Sí" se cierra.
6. La **Bitácora** del detalle muestra cada paso con su actor y hora.

Con la configuración por defecto ningún mensaje sale a la red: el canal es el simulador (`NOTIFICATION_PROVIDER=simulated`) y el clasificador es el mock (`CLASSIFIER_PROVIDER=mock`). Con Telegram los pasos 4 y 5 se hacen desde el celular con los botones del bot.

Los tickets de seguridad (como TRZ-0005) quedan en **Requiere revisión**: el administrador los valida o corrige desde la tarjeta **Validar clasificación** del detalle, y recién entonces se asignan automáticamente.

## Avisos por Telegram

TRAZA avisa a cada usuario por un bot de Telegram y el solicitante confirma la solución con los botones «Sí, se solucionó» o «No, continúa».

1. Crea tu bot en Telegram con @BotFather (`/newbot`) y copia el token.
2. En `.env`: `NOTIFICATION_PROVIDER=telegram` y `TELEGRAM_BOT_TOKEN=<tu token>`. El nombre del bot se obtiene solo a partir del token.
3. Arranca la web, el worker y el bot (pasos 5 a 7).
4. Cada usuario entra a la web, abre **Telegram** en el menú, pulsa **Vincular** y escanea el código QR con su celular. Al pulsar **Iniciar** en el bot queda vinculado.

- Cada PC usa su propio bot. El token va solo en `.env`: nunca se sube al repositorio ni aparece en los registros.
- Un Telegram se vincula a una sola cuenta. Para cambiarla primero se pulsa **Desvincular** con la cuenta anterior.
- El solicitante vinculado también puede registrar una solicitud escribiendo `/nueva` al bot: le pide título, descripción y lugar y al final muestra un resumen para confirmar. `/cancelar` la descarta.
- `/mis_tickets` muestra los tickets abiertos de cada usuario con su estado y prioridad. El solicitante ve los suyos, el técnico los asignados y el administrador todos.
- El bot recibe las respuestas consultando a Telegram (polling), así que no necesita HTTPS ni una dirección pública.
- Sin internet se vuelve a `NOTIFICATION_PROVIDER=simulated` y se usa la página **Simulador**.

## Clasificación con IA (opcional)

La IA del proyecto es la API de Gemini en su plan gratuito. Solo sugiere categoría, impacto y urgencia: la prioridad siempre la calcula la matriz de la facultad (la de la especificación por defecto, editable por el administrador en `/admin/reglas`) y, si la IA falla, tarda o se queda sin cuota, el ticket se clasifica con reglas y se registra `CLASSIFICATION_FALLBACK`. La opción `FALLBACK_REQUIRES_REVIEW` (apagada) haría que todo ticket clasificado por el respaldo espere la revisión del administrador; activarla es una decisión del equipo (D-89).

| Valor de `CLASSIFIER_PROVIDER` | Qué usa | Estado |
|---|---|---|
| `mock` | Respuestas fijas por palabra clave | Disponible (por defecto) |
| `rules` | Reglas por palabras clave | Disponible |
| `openai` | API de OpenAI con salida estructurada | Disponible |
| `gemini` | API de Gemini (plan gratuito) con salida estructurada | Disponible |

Para OpenAI completa en `.env` `OPENAI_API_KEY`, `OPENAI_MODEL` y `OPENAI_TIMEOUT_SECONDS`. Para Gemini, `GEMINI_API_KEY`, `GEMINI_MODEL` y `GEMINI_TIMEOUT_SECONDS`. Las claves van solo en `.env`.

- Si eliges un proveedor y falta su clave o su modelo, el worker no arranca y explica qué falta.
- A la IA solo se envían título, descripción y ubicación, con correos y números largos reemplazados por `[correo]` y `[número]`. Nunca nombres ni teléfonos.
- A Gemini se le envían además, como ejemplos, hasta 5 clasificaciones corregidas por el administrador (título, descripción y valores correctos, sin nombres, correos ni números).
- `MESSAGE_COMPOSER=gemini` redacta los avisos; si el texto no pasa la validación se envía la plantilla.

Para comprobar la configuración con los 5 textos del seed:

```bash
python -m backend.scripts.try_classifier
```

Para medir el clasificador con las 200 solicitudes de `ml/data/tickets_v2.csv`. Sin `--gemini` solo mide las reglas y no gasta nada; con `--gemini` hace pedidos reales, con tope de solicitudes y de tokens:

```bash
python -m ml.evaluate
python -m ml.evaluate --gemini --limite 100 --max-solicitudes 100
```

El informe queda en `docs/evidencias/modelo_v2.md` y los datos en `ml/results/` (JSON y CSV). La explicación está en `docs/evidencias/evaluacion_gemini.md`.

Los errores de la web, el worker y el bot se pueden enviar a Sentry poniendo `SENTRY_DSN` en `.env`. No se envían datos personales (D-80).

## Monitoreo

`/monitoreo` (solo administrador) muestra los indicadores de atención y de la IA, con filtros por fechas, prioridad y categoría. Cada administrador ve su facultad; el superadministrador elige una o todas (`?facultad=`). Se actualiza sola cada 30 segundos y exporta las cifras a CSV. Las mismas cifras están en `GET /api/dashboard/metrics?desde=&hasta=&prioridad=&categoria=&facultad=`.

- La latencia y los tokens de Gemini se registran por llamada (`docs/evidencias/observabilidad_ia.md`).
- La tabla «Evaluación controlada» sale del dataset, no del uso real. Sus etiquetas se hicieron con ayuda de IA y no tienen revisión humana.
- Capturas reales del panel, las reglas, Gemini, el respaldo, Sentry y ZAP: `docs/evidencias/capturas_integrante_c/`. Capítulo del informe: `docs/informe/capitulo_ia_metricas.md`.
- Para medir el rendimiento con 100, 1 000 y 10 000 tickets, en local: `python scripts/carga/matriz.py --salida docs/evidencias/rendimiento` (necesita `pip install -r scripts/carga/requirements.txt`).

## Pruebas y calidad

Las pruebas usan la base `traza_test` (variable `TEST_DATABASE_URL`) y aplican las migraciones automáticamente al empezar. Cada prueba corre en una transacción que se revierte al final. Nunca llaman a la IA ni a Telegram reales: usan el clasificador mock y un Telegram falso.

```bash
pytest                  # todas las pruebas
pytest tests/unit -q    # solo unitarias
pytest --cov            # pruebas con cobertura (reporte HTML: pytest --cov --cov-report=html)
ruff check .            # lint
ruff format .           # formato
```

## Estructura

```text
backend/
  main.py          # crea la app, monta routers, plantillas y estáticos
  api/             # routers JSON y páginas web
  core/            # configuración, base de datos, seguridad, permisos, errores
  models/          # modelos SQLAlchemy y enums de dominio
  schemas/         # esquemas Pydantic
  repositories/    # acceso a datos
  services/        # lógica de negocio
  integrations/    # adaptadores: IA, clasificadores mock y por reglas, simulador y Telegram
  workers/         # worker de outbox_jobs y proceso del bot de Telegram
  templates/       # plantillas Jinja2
  static/          # CSS y JavaScript propios
  scripts/         # seed y prueba manual del clasificador
scripts/           # demo en Windows, servidor, pruebas de carga y piloto
ml/                # dataset sintético, evaluación del clasificador y resultados
migrations/        # Alembic
tests/             # unit, integration, acceptance
docs/              # especificación, decisiones, demo, servidor, manual de instalación y evidencias
```

## Estado

- Fase 1 (Núcleo): login con roles, alta y listado de tickets con código único, evento `TICKET_CREATED` y trabajo en `outbox_jobs`.
- Fase 2 (Control): máquina de estados, asignación manual y automática, bitácora en el detalle, matriz de prioridad, clasificador mock y por reglas con fallback, worker de outbox con reintentos, notificaciones simuladas, confirmación por web y simulador.
- Fase 3 (IA y mensajes): proveedor de IA con salida estructurada y respaldo por reglas, validación de la clasificación por el administrador y redacción de mensajes validada antes de enviarse.
- Fase 4 (Confirmación): plazos de atención y recordatorios, aviso A6 al administrador ante fallas de envío, `/health` con latido del worker, bot de Telegram con avisos, botones Sí / No y vinculación por código QR.
- Versión 2: escalamiento a la segunda reapertura, bandeja del administrador y alertas A10.
- Servidor: corre 24/7 en Azure con HTTPS, copias diarias de la base y Uptime Kuma.

El plan por integrante está en la hoja de ruta de la Versión 2.
