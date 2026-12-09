# Manual de instalación de TRAZA

Aquí está lo necesario para instalar TRAZA, configurarlo y mantenerlo funcionando. Sirve para una PC y para un servidor con HTTPS. Es la tarea B-12 de la hoja de ruta. Ya incluye la versión 2 con facultades, aulas con QR y fotos adjuntas.

TRAZA corre hoy en https://traza-fisi.duckdns.org y su monitoreo en https://estado.traza-fisi.duckdns.org

Hay cuatro formas de correrlo:

| Forma | Para qué sirve | Sección |
|---|---|---|
| En tu PC para programar | Cambiar el código y correr las pruebas | 3.1 |
| Demo en Windows | Mostrar TRAZA con doble clic | 3.2 |
| Todo en Docker en tu PC | Probar lo mismo que corre en el servidor | 3.3 |
| Servidor 24/7 con HTTPS | Dejarlo en internet para los usuarios | 3.4 |

## 1. Requisitos

### En tu PC

| Programa | Versión | Para qué |
|---|---|---|
| Git | Cualquiera reciente | Bajar el código |
| Python | 3.13 | Correr la app sin Docker |
| Docker Desktop | Con Docker Compose 2.24 o más nuevo | La base PostgreSQL 16 y el modo todo en Docker |
| Telegram | Opcional | Probar el bot y los avisos |

Compose 2.24 es el mínimo porque el compose usa `env_file` con `required`. Con una versión más vieja `docker compose` da error al leer el archivo.

### En el servidor

Esto es lo que usa hoy el servidor de TRAZA en Azure (D-72):

| Recurso | Lo que se usa |
|---|---|
| Sistema | Ubuntu 24.04. Los scripts también sirven en 22.04 |
| CPU y memoria | 2 vCPU y 1 GiB de RAM con 2 GB de swap |
| Disco | Todo ocupa 8,6 GB contando Ubuntu. Las imágenes de Docker son 4 GB. Conviene dejar al menos 20 GB para copias y actualizaciones |
| Puertos | 22 para SSH. 80 y 443 para la web |
| Dominio | Un subdominio que apunte a la IP pública. DuckDNS lo da gratis |

`preparar.sh` instala Docker y agrega el swap. En el servidor quedaron Docker 29.10 y Compose 5.8. Con todo encendido quedan entre 360 y 440 MB de memoria disponible y el swap lleva unos 570 MB en uso.

### Cuentas

- Acceso al repositorio `JohnDoe0902/TRAZA` en GitHub
- Un bot de Telegram creado con @BotFather. Cada PC o servidor usa su propio bot porque un token solo acepta un lector a la vez
- Para el servidor una cuenta de DuckDNS y una nube con Ubuntu. Nosotros usamos Azure for Students
- Una clave de Gemini para que la IA clasifique las solicitudes. Se crea en Google AI Studio y TRAZA usa su plan gratuito
- Una clave de OpenAI solo si eliges ese proveedor

## 2. El archivo `.env`

TRAZA lee toda su configuración de variables de entorno. Se guardan en el archivo `.env` de la carpeta del proyecto y se arma copiando `.env.example`:

```bash
cp .env.example .env          # Linux o Git Bash
copy .env.example .env        # PowerShell o cmd
```

- El `.env` nunca se sube a git. Ya está en `.gitignore`
- `.env.example` sí está en git así que nunca lleva valores reales
- Los tokens y las claves no se pegan en chats ni aparecen en capturas

Para generar `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Básicas

| Variable | Para qué | Por defecto |
|---|---|---|
| `APP_ENV` | `development`, `test` o `production`. En `production` la cookie de sesión solo viaja por HTTPS y el simulador se apaga | `development` |
| `SECRET_KEY` | Firma la cookie de sesión. Al menos 16 caracteres y en el servidor 32 o más | Obligatoria |
| `DATABASE_URL` | Conexión a PostgreSQL. En Docker la fija el compose | `postgresql+psycopg://traza:traza@localhost:5432/traza` |
| `TEST_DATABASE_URL` | Base aparte para las pruebas | La misma con `traza_test` |
| `DB_CONNECT_TIMEOUT_SECONDS` | Segundos máximos para conectarse con la base. Pasado ese tiempo la web muestra «La base de datos no responde» (503) en lugar de quedarse cargando. Mínimo 2 | `5` |
| `TIMEZONE` | Zona horaria para mostrar las fechas | `America/Lima` |
| `SEED_PASSWORD` | Contraseña común de los usuarios de prueba. Solo se usa la primera vez que corre el seed. En el servidor 12 caracteres o más | Obligatoria para el seed |
| `PUBLIC_BASE_URL` | Dirección pública de TRAZA, con `http://` o `https://`. Va dentro de los QR de las aulas. En el servidor no se pone porque `docker-compose.prod.yml` la arma con `DOMAIN` (D-100) | `http://localhost:8000` |
| `SESSION_MAX_AGE_SECONDS` | Cuánto dura una sesión. No está en `.env.example` | `28800` que son 8 horas |

### Fotos adjuntas

| Variable | Para qué | Por defecto |
|---|---|---|
| `ATTACHMENTS_DIR` | Carpeta donde se guardan las fotos de los tickets. En Docker es el volumen `traza-adjuntos` y no hace falta cambiarla | `data/adjuntos` |
| `ATTACHMENT_MAX_BYTES` | Tamaño máximo de una foto en bytes | `3145728` que son 3 MB |
| `ATTACHMENTS_PER_TICKET` | Cuántas fotos puede tener un ticket | `5` |

Solo se aceptan fotos JPG o PNG (D-99). La carpeta `data/adjuntos/` no entra a git.

### Proveedores

| Variable | Para qué | Por defecto |
|---|---|---|
| `CLASSIFIER_PROVIDER` | `mock`, `rules`, `gemini` u `openai`. `gemini` es la IA del proyecto y `rules` clasifica sin llamar a ninguna API | `mock` |
| `MESSAGE_COMPOSER` | `templates`, `gemini` u `openai`. Con `templates` los mensajes salen de plantillas fijas y no se gasta cuota | `templates` |
| `NOTIFICATION_PROVIDER` | `simulated` o `telegram`. `whatsapp` todavía no funciona | `simulated` |
| `GEMINI_API_KEY` | Clave de Google AI Studio. Solo si `CLASSIFIER_PROVIDER` o `MESSAGE_COMPOSER` es `gemini`. Si falta el worker no arranca y dice por qué | Vacía |
| `GEMINI_MODEL` | Modelo de Gemini que clasifica y redacta | `gemini-3.5-flash-lite` |
| `GEMINI_TIMEOUT_SECONDS` | Segundos máximos de espera a Gemini | `10` |
| `FALLBACK_REQUIRES_REVIEW` | RN-04 (D-110): lo que clasifica el respaldo por reglas espera la revisión del administrador en vez de asignarse solo. Ponlo en `false` solo para volver al comportamiento anterior en una emergencia | `true` |
| `OPENAI_API_KEY` y `OPENAI_MODEL` | Solo si algún proveedor es `openai`. Si faltan el proceso no arranca y dice por qué | Vacías |
| `OPENAI_TIMEOUT_SECONDS` | Segundos máximos de espera a OpenAI | `10` |
| `SENTRY_DSN` | Dirección del proyecto de Sentry que recibe los errores. Vacía significa apagado. No se envían datos personales | Vacía |
| `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` | Login con Google (A-9). Salen de un ID de cliente OAuth de tipo «Aplicación web» en Google Cloud, con la dirección de vuelta `PUBLIC_BASE_URL/auth/google/callback` (en el servidor, `https://DOMAIN/auth/google/callback`). Vacías, no aparece el botón; con una sola, la aplicación no arranca | Vacías |
| `GOOGLE_ALLOWED_DOMAIN` | Único dominio de correo que puede entrar con Google | `unmsm.edu.pe` |
| `GOOGLE_TIMEOUT_SECONDS` | Segundos máximos de espera a Google al volver del login | `10` |
| `WHATSAPP_*` | Quedan para una versión futura. Hoy no se usan | Vacías |

Gemini clasifica las solicitudes. Con `MESSAGE_COMPOSER=gemini` también redacta los mensajes (D-78), pero el valor por defecto es `templates` para no gastar cuota. Si Gemini no responde a tiempo o se acaba la cuota TRAZA clasifica con las reglas y deja `CLASSIFICATION_FALLBACK` en la bitácora. Si falla la redacción se envía la plantilla fija (regla 6 y D-73).

### Telegram

| Variable | Para qué | Por defecto |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot que da @BotFather | Vacía |
| `TELEGRAM_BOT_USERNAME` | Nombre del bot. Es opcional porque TRAZA se lo pregunta a Telegram con el token | Vacía |
| `TELEGRAM_TIMEOUT_SECONDS` | Segundos máximos de espera a Telegram | `10` |
| `TELEGRAM_LINK_MINUTES` | Minutos que dura el enlace para vincular una cuenta | `30` |

### Cola, avisos y plazos

| Variable | Para qué | Por defecto |
|---|---|---|
| `OUTBOX_POLL_SECONDS` | Cada cuántos segundos revisa la cola el worker | `5` |
| `OUTBOX_MAX_ATTEMPTS` | Intentos de un trabajo antes de darlo por fallido | `5` |
| `REMINDER_AFTER_MINUTES` | Minutos sin respuesta antes de recordarle al solicitante que confirme | `120` |
| `ESCALATE_AFTER_REOPENS` | Reaperturas con las que un ticket se escala al administrador | `2` |
| `SLA_CRITICA_MINUTES` `SLA_ALTA_MINUTES` `SLA_MEDIA_MINUTES` `SLA_BAJA_MINUTES` | Plazos iniciales de la FISI según la prioridad. La migración 0006 los copia a la base y después se editan por facultad, así que cambiarlos en el `.env` ya no hace nada | `15` `30` `120` `1440` |
| `SLA_BUSINESS_HOURS` | Con `true` los plazos solo corren en horario hábil | `false` |
| `BUSINESS_DAYS` | Días hábiles donde 1 es lunes y 7 es domingo | `1,2,3,4,5` |
| `BUSINESS_OPEN` y `BUSINESS_CLOSE` | Horario de atención | `08:00` y `18:00` |
| `HOLIDAYS` | Feriados separados por comas. Sin esta variable se usan los 16 feriados nacionales de 2026 | Feriados 2026 |

### Docker y servidor

| Variable | Para qué | Por defecto |
|---|---|---|
| `COMPOSE_PROFILES` | Con `telegram` Docker también levanta el bot | Vacía |
| `WEB_PORT` | Puerto de la web cuando corre en Docker en tu PC | `8000` |
| `DOMAIN` | Dominio del servidor. Por ejemplo `traza-fisi.duckdns.org` | Vacía |
| `DUCKDNS_SUBDOMAIN` | Solo el nombre. Por ejemplo `traza-fisi` | Vacía |
| `DUCKDNS_TOKEN` | Token de DuckDNS | Vacía |
| `BACKUP_KEEP` | Cuántas copias de la base se guardan | `7` |
| `BACKUP_EVERY_HOURS` | Horas entre una copia y la siguiente | `24` |
| `BACKUP_PUSH_URL` | Dirección push del monitor de copias en Kuma. Vacía significa sin aviso | Vacía |

`desplegar.sh` no despliega si faltan `SECRET_KEY`, `SEED_PASSWORD`, `DOMAIN`, `DUCKDNS_SUBDOMAIN` o `DUCKDNS_TOKEN`. Con `NOTIFICATION_PROVIDER=telegram` también exige el token del bot. Con `CLASSIFIER_PROVIDER=gemini` exige `GEMINI_API_KEY` y no acepta `GEMINI_MODEL` vacía.

## 3. Instalación

### 3.1 En tu PC para programar

1. Baja el código:

   ```bash
   git clone https://github.com/JohnDoe0902/TRAZA.git
   cd TRAZA
   ```

2. Crea el `.env` y llena `SECRET_KEY` y `SEED_PASSWORD`. Lo demás puede quedar como viene.
3. Levanta solo la base con `docker compose up -d db`. La primera vez también crea `traza_test` para las pruebas.
4. Prepara Python:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate           # Windows
   source .venv/bin/activate        # Linux o Mac
   pip install -r requirements.txt
   ```

5. Crea las tablas y los datos de prueba:

   ```bash
   alembic upgrade head
   python -m backend.scripts.seed           # 8 usuarios y 5 tickets
   python -m backend.scripts.seed --demo    # además unos 35 tickets, la facultad FCF y 6 aulas con QR
   ```

6. Arranca cada proceso en su propia terminal:

   ```bash
   uvicorn backend.main:app --reload            # web en http://localhost:8000
   python -m backend.workers.process_outbox     # worker de la cola
   python -m backend.workers.telegram_bot       # bot. Solo con NOTIFICATION_PROVIDER=telegram
   ```

Los usuarios de prueba son `admin@traza.test`, `tecnico1@traza.test`, `solicitante1@traza.test` y algunos más. `superadmin@traza.test` es el superadministrador, el que crea facultades. Todos entran con la `SEED_PASSWORD`. El `--demo` solo corre con `APP_ENV` en `development` o `test`.

Si ya tenías TRAZA instalado, después de `git pull` corre `pip install -r requirements.txt` y `alembic upgrade head`. Las migraciones 0005 a 0007 agregan las facultades, las aulas y las fotos. Los usuarios y tickets que ya tenías pasan a la FISI (D-93).

Para correr las pruebas y el lint:

```bash
pytest
ruff check . && ruff format --check .
```

### 3.2 Demo en Windows con doble clic

`iniciar_demo.cmd` revisa el `.env` y abre Docker Desktop si está cerrado. Luego levanta la base, aplica las migraciones y carga los usuarios de prueba. Después abre la web, el worker y el bot cada uno en su ventana y al final abre el navegador. `detener_demo.cmd` cierra todo.

La PC se prepara una sola vez como dice [`docs/demo.md`](demo.md). Ahí está también la guía de la demo.

No uses el mismo bot en la laptop y en el servidor a la vez. Telegram responde 409 y uno de los dos deja de recibir mensajes.

### 3.3 Todo en Docker en tu PC

```bash
docker compose up -d --build
```

Levanta la base y corre las migraciones y el seed. Después deja arriba la web y el worker. Con `COMPOSE_PROFILES=telegram` en el `.env` también levanta el bot. La web queda en `http://localhost:8000` o en el `WEB_PORT` que elijas. Para apagar todo usa `docker compose stop`.

La base queda en el volumen `traza-db-data` y las fotos en `traza-adjuntos`. No uses `docker compose down -v` porque borra los dos.

### 3.4 Servidor 24/7 con HTTPS

La guía paso a paso con las pantallas de Azure está en [`docs/servidor.md`](servidor.md). Estos son los pasos:

1. Crea una máquina Ubuntu con los puertos 22, 80 y 443 abiertos.
2. Pide un subdominio en DuckDNS que apunte a su IP pública.
3. Entra por SSH, clona el repositorio en `~/traza` y corre `bash scripts/servidor/preparar.sh` una sola vez.
4. Arma el `.env` del servidor en tu PC fuera de la carpeta del proyecto. Súbelo con `scp` a `~/traza/.env` y déjalo con `chmod 600`.
5. Corre `bash scripts/servidor/desplegar.sh`. La primera vez tarda unos 10 minutos.
6. Crea el superadministrador con tu correo. El script pide la contraseña dos veces sin mostrarla. Tiene que tener 8 caracteres o más y ser distinta de la `SEED_PASSWORD`:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml exec web python -m backend.scripts.create_superadmin --correo tu.correo@unmsm.edu.pe --nombre "Tu nombre"
   ```

Después configura Uptime Kuma como dice la sección 7 de `docs/servidor.md`.

Los QR de las aulas se imprimen desde la web del servidor en **Aulas → Imprimir los QR**, como explica el [manual de usuario](manual_usuario.md). Llevan `https://DOMAIN/tickets/nuevo` porque el compose del servidor arma `PUBLIC_BASE_URL` con `DOMAIN` (D-100). Los que imprimas en tu PC llevan `localhost` y no sirven para pegarlos en las aulas.

Estos contenedores quedan corriendo:

| Contenedor | Qué hace |
|---|---|
| `traza-caddy` | Es el único abierto a internet. Saca y renueva el certificado HTTPS |
| `traza-web` | La web y la API |
| `traza-worker` | Procesa la cola de trabajos y revisa plazos y recordatorios |
| `traza-bot` | Lee los mensajes que llegan al bot de Telegram |
| `traza-db` | PostgreSQL 16 |
| `traza-backup` | Copia diaria de la base y de las fotos |
| `traza-kuma` | Uptime Kuma |
| `traza-duckdns` | Mantiene el subdominio apuntando a la IP |

`traza-migrate` aplica las migraciones y el seed en cada despliegue y luego termina.

### 3.5 Actualizar a una versión nueva

Cuando se une un PR a `main` entra al servidor y corre esto dentro de `~/traza`:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --no-deps backup sh /usr/local/bin/backup.sh once
bash scripts/servidor/desplegar.sh
```

La primera línea guarda una copia por si algo sale mal. `desplegar.sh` trae lo último de GitHub y reconstruye la imagen. Las migraciones corren antes de que arranquen la web, el worker, el bot y la copia. Al final espera a que `/health` responda por HTTPS.

La primera vez que actualices a la versión con facultades corren las migraciones 0005 a 0007. Los usuarios y tickets que ya había pasan a la FISI (D-93). El seed no crea el superadministrador si la base ya tenía usuarios, así que créalo como en el paso 6 de la sección 3.4.

## 4. Copias de seguridad

- El servicio `backup` copia la base con `pg_dump` cuando arranca y luego cada 24 horas. Arranca después de las migraciones
- Las fotos no están en la base. Por eso al lado de cada copia deja `traza-AAAAMMDD-HHMMSS-fotos.tar` con las fotos del volumen `traza-adjuntos` (D-100)
- Guarda las últimas 7 de cada una en `~/traza/backups/`. Esa carpeta no entra a git ni a la imagen porque tiene datos reales
- Si una copia falla la intenta otra vez cada minuto hasta 10 veces. Pasa por ejemplo cuando la máquina se reinicia. Si fallan las fotos tampoco queda la copia de la base, así nunca queda una sin la otra
- Después de cada copia buena avisa a Kuma. Si pasan 25 horas sin aviso Kuma alerta por Telegram

Estos comandos se corren dentro de `~/traza`:

| Tarea | Comando |
|---|---|
| Probar que la última copia se restaura con sus fotos (CP-29) | `bash scripts/servidor/restaurar.sh --probar` |
| Hacer una copia a mano | `docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --no-deps backup sh /usr/local/bin/backup.sh once` |
| Volver a una copia | `bash scripts/servidor/restaurar.sh backups/traza-AAAAMMDD-HHMMSS.dump` |
| Ver las copias guardadas | `ls -lh backups/` |
| Ver el registro de las copias | `docker compose -f docker-compose.yml -f docker-compose.prod.yml logs backup` |

`--probar` restaura la copia en una base aparte y compara las filas de cinco tablas. También revisa que cada foto de esa base esté en el `-fotos.tar` de la misma fecha y falla si falta alguna. Al final borra esa base y la real no se toca. Conviene correrlo cada semana y después de cada migración nueva.

Volver a una copia reemplaza la base real. El script pide escribir `RESTAURAR` y antes guarda una copia de cómo estaba la base. Mientras carga apaga la web, el worker y el bot. Las fotos no se tocan porque nunca se borran del volumen.

Las copias viven en la misma máquina. De vez en cuando baja una a tu PC desde PowerShell, junto con sus fotos:

```powershell
scp -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA:traza/backups/traza-AAAAMMDD-HHMMSS.dump .
scp -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA:traza/backups/traza-AAAAMMDD-HHMMSS-fotos.tar .
```

Guárdalas en un lugar privado porque tienen datos de los usuarios.

## 5. Cómo cambiar un token

Cambia un token si se filtró o si alguien que lo conocía deja el equipo. En el servidor siempre son los mismos pasos:

1. Consigue el valor nuevo en el servicio que lo da.
2. Cámbialo en el `.env` con `nano ~/traza/.env`.
3. Aplica el cambio:

   ```bash
   cd ~/traza
   bash scripts/servidor/desplegar.sh --sin-pull
   ```

`--sin-pull` revisa el `.env` y vuelve a crear los contenedores que leen esa variable. No trae código nuevo de GitHub. No hace falta reiniciar nada a mano.

### Token del bot de Telegram

1. En Telegram abre @BotFather y escribe `/revoke`. Elige el bot de TRAZA. Te da un token nuevo y el anterior deja de servir en ese momento.
2. Cambia `TELEGRAM_BOT_TOKEN` en el `.env` y corre `desplegar.sh --sin-pull`. La web lo usa para el enlace de vinculación, el worker para enviar avisos y el bot para leer mensajes.
3. En Kuma entra a **Configuración → Notificaciones** y edita **Telegram TRAZA**. Pega el token nuevo en **Token de Bot**, presiona **Test** y luego **Guardar**.

Con `/revoke` el bot sigue siendo el mismo así que nadie tiene que volver a vincularse. Si en cambio creas un bot nuevo cada usuario entra a **Telegram** en el menú de la web y se vincula otra vez.

### Token de DuckDNS

1. En https://www.duckdns.org abre el menú de arriba a la derecha y presiona **recreate token**.
2. Cambia `DUCKDNS_TOKEN` en el `.env` y corre `desplegar.sh --sin-pull`.
3. Revisa que el subdominio se siga actualizando:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml logs --tail 3 duckdns
   ```

   Tiene que decir `DuckDNS al día`.

### Clave de sesión `SECRET_KEY`

Dentro de `~/traza` esto genera una clave nueva y la guarda en el `.env` sin mostrarla:

```bash
nueva=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${nueva}|" .env && unset nueva
bash scripts/servidor/desplegar.sh --sin-pull
```

Todas las sesiones abiertas se cierran y cada usuario vuelve a iniciar sesión. No se pierde ningún dato porque esa clave solo firma la cookie de sesión.

### Clave de Gemini

1. En Google AI Studio crea una clave nueva y borra la vieja.
2. Cambia `GEMINI_API_KEY` en el `.env` y corre `desplegar.sh --sin-pull`. Solo la usa el worker para clasificar.
3. Prueba la clave con los 5 textos del seed:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml exec worker python -m backend.scripts.try_classifier
   ```

   Tiene que decir `Proveedor: gemini` y cada texto tiene que salir con `(gemini`. Si un texto dice `falló` la clave no sirve o se acabó la cuota. La prueba gasta unas 5 consultas de la cuota.

Si la clave deja de servir TRAZA no se cae. Clasifica con las reglas y registra `CLASSIFICATION_FALLBACK` con el motivo `provider_error` (regla 6). Si la variable queda vacía con `CLASSIFIER_PROVIDER=gemini` el worker no arranca y su registro dice qué falta.

### Clave de OpenAI

1. Crea una clave nueva en la consola de OpenAI y borra la vieja.
2. Cambia `OPENAI_API_KEY` en el `.env` y corre `desplegar.sh --sin-pull`. La usa el worker para clasificar y redactar.

Si la clave deja de servir TRAZA no se cae. Clasifica con las reglas, registra `CLASSIFICATION_FALLBACK` y redacta con las plantillas fijas (regla 6). Si la variable queda vacía con un proveedor `openai` el worker no arranca y su registro dice qué falta.

### Contraseña de Uptime Kuma

En el panel de Kuma entra a **Configuración → Seguridad** y cámbiala ahí. Kuma la guarda en su propia base y no está en el `.env`.

### Contraseña de los usuarios de prueba

`SEED_PASSWORD` solo se usa la primera vez que corre el seed. Si la cambias después los usuarios que ya existen siguen con la anterior. TRAZA todavía no tiene una pantalla para cambiar contraseñas.

## 6. Comprobar que funciona

1. Abre `https://DOMAIN/health` o `http://localhost:8000/health` en tu PC. Debe responder algo así:

   ```json
   {"status":"ok","database":"ok","worker":{"status":"ok","last_seen_at":"..."},"queue":{"pending":0,"failed":0}}
   ```

2. Entra a la web con `admin@traza.test` y la `SEED_PASSWORD`.
3. Entra como superadministrador y abre **Facultades**. Tiene que aparecer la FISI.
4. Agrega una foto a un ticket de prueba y ábrela desde su detalle.
5. En el servidor escanea con el celular un QR impreso desde **Aulas**. Tiene que abrir `https://DOMAIN/tickets/nuevo`.
6. En el servidor revisa que los dos monitores de Kuma estén en verde.

`status` solo dice `ok` si la base y el worker están bien. Si no dice `degraded`. El worker sale `down` cuando lleva más de 60 segundos sin dar señales y `never_seen` si nunca arrancó. Si la base cae la respuesta es un 503.

## 7. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| La web muestra «La base de datos no responde» o `/health` da `database: error` | PostgreSQL no está corriendo. En una PC, abre Docker Desktop y ejecuta `docker compose up -d db`; en el servidor, `docker compose ps` y revisa el contenedor de la base |
| `docker compose` da error al leer el compose | Tu Docker Compose es anterior a 2.24. Actualiza Docker Desktop o el plugin de Compose |
| `Elegiste Telegram, pero falta TELEGRAM_BOT_TOKEN en el .env` | Pon el token del bot o usa `NOTIFICATION_PROVIDER=simulated` |
| `Elegiste Gemini, pero faltan GEMINI_API_KEY o GEMINI_MODEL` | Complétalas o usa `CLASSIFIER_PROVIDER=rules` |
| Elegiste Gemini pero las solicitudes salen clasificadas por reglas | La clave no sirve, se acabó la cuota o Gemini tardó más de `GEMINI_TIMEOUT_SECONDS`. El motivo está en el evento `CLASSIFICATION_FALLBACK` de la bitácora. Prueba la clave como dice la sección 5 |
| `Elegiste OpenAI, pero faltan OPENAI_API_KEY u OPENAI_MODEL` | Complétalas o vuelve a `rules` y `templates` |
| El bot no responde y su registro muestra 409 | Otro proceso usa el mismo token. Por ejemplo el bot de tu laptop mientras corre el del servidor. Cierra uno |
| `docker compose up -d db` falla porque el puerto 5432 está ocupado | Otra base PostgreSQL usa ese puerto. Apágala mientras usas TRAZA |
| La web no abre en el puerto 8000 | Otro programa lo usa. En Docker pon otro `WEB_PORT`. Sin Docker corre `uvicorn` con `--port` |
| `/health` dice `degraded` | Mira el registro del worker con `docker compose logs worker` o su ventana en la demo |
| Los QR de las aulas abren `localhost` | Se imprimieron desde tu PC. Imprímelos desde la web del servidor, donde `PUBLIC_BASE_URL` sale de `DOMAIN` |
| No deja subir una foto | El mensaje dice la causa. Solo se aceptan JPG o PNG de hasta `ATTACHMENT_MAX_BYTES`, hasta `ATTACHMENTS_PER_TICKET` por ticket y nunca en un ticket cerrado |
| La copia dice `No existe la carpeta de fotos /adjuntos` | Al servicio `backup` le falta el volumen de las fotos. Despliega con el `docker-compose.prod.yml` del repositorio |
| `restaurar.sh --probar` dice que faltan fotos o que el paquete está dañado | Esa copia de las fotos no sirve. Prueba con la anterior y mira el registro del servicio `backup` |
| `create_superadmin` dice `Ya existe un usuario con ese correo` | Ese correo ya tiene una cuenta. Usa otro |

Los problemas propios del servidor están en la tabla final de [`docs/servidor.md`](servidor.md).
