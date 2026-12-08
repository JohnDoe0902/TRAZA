# Evidencias de copias de seguridad y monitoreo (B-11)

Resultados reales de CP-29 y del monitoreo con Uptime Kuma. Cada resultado indica el comando que lo produjo para que cualquiera pueda repetirlo.

- **Fecha de la medición:** 06/12/2026. Las horas en los nombres de las copias están en UTC.
- **Base del código:** rama `feature/respaldos-monitoreo` sobre `main` en el commit `24886ee`. Las copias y restauraciones se midieron sobre `84110d6`; el PR #14, que llegó después, solo agrega pruebas y una fila de la especificación.
- **Entorno:** Windows 11 con Docker Desktop, PostgreSQL 16 en Docker y la base `traza` con los datos del seed
- **Dominio de prueba:** `DOMAIN=traza.internal`, con el certificado interno de Caddy. En el servidor el certificado es de Let's Encrypt.

## Flujo automático

```text
backup ─(cada 24 h)─▶ pg_dump y fotos ─▶ backups/ (últimas 7) ─▶ restaurar.sh --probar ─▶ base aparte (CP-29 y D-100)
   │
   └─ aviso push ─▶ Uptime Kuma ─(cada 60 s)─▶ https://DOMAIN/health
                           │
                           └─ sin aviso en 25 h o /health sin "ok" ─▶ alerta por Telegram al administrador
```

## 1. Prueba automática

```powershell
python -m pytest tests/integration/test_backup_restore.py -v
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_cp29_la_copia_se_restaura_con_tickets_y_bitacora` | `docker/backup.sh` copia la base `traza`, la copia se restaura en `traza_cp29` y las cinco tablas tienen todas las filas | Aprobada |
| `test_la_copia_deja_solo_las_ultimas_siete` | Con 8 copias viejas más la nueva quedan 7, se borran las 2 más antiguas y no queda ningún temporal | Aprobada |

La prueba se salta si el servicio `db` de Docker no está encendido, como en CI. Batería completa en esta rama, ya con el PR #14: **702 aprobadas, 0 fallidas** (36,0 s). `ruff check .` y `ruff format --check .` sin observaciones.

## 2. Copia con el servicio del servidor

```bash
DOMAIN=traza.internal docker compose -f docker-compose.yml -f docker-compose.prod.yml   run --rm --no-deps backup sh /usr/local/bin/backup.sh once
```

```text
Copia lista: traza-20261207-023555.dump (52.0K)
```

## 3. Restauración en una base aparte (CP-29)

```bash
bash scripts/servidor/restaurar.sh --probar
```

Con la copia más reciente:

```text
Tabla                 Copia     Actual
users                     7          7
tickets                   9          9
ticket_events            93         93
notifications            23         23
confirmations             4          4

La copia se restauró bien en una base aparte, que ya se borró.
Las 5 tablas tienen las mismas filas que la base actual.
```

## 4. Restauración real en una base desechable

Se cargó la copia en la base `traza_copia`, se agregó un usuario de marca (8 usuarios) y se restauró encima con el modo real del script:

```bash
echo RESTAURAR | DB_NAME=traza_copia bash scripts/servidor/restaurar.sh backups/traza-20261207-023555.dump
```

```text
Esto REEMPLAZA la base traza_copia con la copia. Lo que pasó después de la copia se pierde.
Copia de cómo estaba la base: backups/antes-de-restaurar-20261207-023557.dump
Base traza_copia restaurada. Revisa /health y entra a la web.
```

| Medida | Antes | Después |
|---|---:|---:|
| Usuarios en `traza_copia` | 8 | 7 |
| Código de salida | | 0 |

En otra corrida con el contenedor `web` encendido, el script lo apagó durante la carga y lo dejó encendido al terminar.

## 5. Copia dañada

Con los primeros 20 000 bytes de una copia:

```text
pg_restore: error: could not read from input file: end of file
No se pudo restaurar: la copia no se pudo cargar. Puede estar dañada o incompleta.
```

Código de salida 1 y ninguna base de prueba sobrante.

## 6. Rotación y valores no válidos

| Caso | Resultado |
|---|---|
| `BACKUP_KEEP=2` con 3 copias guardadas | Quedan las 2 más nuevas: `traza-20261207-023011.dump` y `traza-20261207-023215.dump` |
| `BACKUP_KEEP=0` | `BACKUP_KEEP y BACKUP_EVERY_HOURS deben ser números mayores que cero` |

## 7. Uptime Kuma

| Comprobación | Resultado |
|---|---|
| Panel por Caddy en `https://estado.traza.internal` | 302 con `Strict-Transport-Security` y `X-Frame-Options: DENY` |
| Kuma consulta `https://traza.internal/health` por el alias de red de Caddy | 200 con `"status":"ok"` |
| Base de datos de Kuma | SQLite por `UPTIME_KUMA_DB_TYPE`, sin pantalla de elección |
| Aviso de la copia a un monitor push | Latido `UP` con mensaje `OK` a las 02:30:11 UTC, la misma hora de la copia |
| `caddy validate` sobre `docker/Caddyfile` | Configuración válida |
| `shellcheck` sobre `backup.sh`, `restaurar.sh`, `desplegar.sh` y `preparar.sh` | Sin observaciones |

## 8. En el servidor de Azure

- **Fecha de la medición:** 07/12/2026. Las horas están en UTC.
- **Máquina:** `traza-vm` en Azure Chile Central con Ubuntu 24.04 (D-72)
- **Base del código:** `main` en el commit `2a556e8`
- **Dominio:** `traza-fisi.duckdns.org` con certificado de Let's Encrypt

```bash
curl https://traza-fisi.duckdns.org/health
```

```text
{"status":"ok","database":"ok","worker":{"status":"ok","last_seen_at":"2026-12-07T08:21:43.710251+00:00"},"queue":{"pending":0,"failed":0}}
```

| Comprobación | Resultado |
|---|---|
| Certificado | Let's Encrypt (YE1) válido del 07/12/2026 al 07/03/2027 |
| `docker ps` | Los 8 contenedores arriba. `traza-web`, `traza-db` y `traza-kuma` en `healthy` |
| `docker logs traza-backup` | `Copia lista: traza-20261207-080335.dump (48.0K)` a las 08:03:36 |
| Monitor push **Copias de la base** | Latido `UP` con mensaje `OK` a las 08:03:36. Espera un aviso cada 25 horas |
| Monitor **TRAZA web** cada 60 s | `200 - OK, keyword is found` en 17 ms a las 08:21:16 |
| Prueba de la notificación de Kuma | El mensaje llegó al Telegram del administrador |
| `free -m` | 441 MB disponibles de 836 MB y 572 MB de swap en uso |

Restauración en una base aparte (CP-29) dentro del servidor:

```bash
bash scripts/servidor/restaurar.sh --probar
```

```text
Copia: backups/traza-20261207-080335.dump

Tabla                 Copia     Actual
users                     7          7
tickets                   6          6
ticket_events            29         29
notifications             3          3
confirmations             0          0

La copia se restauró bien en una base aparte, que ya se borró.
Las 5 tablas tienen las mismas filas que la base actual.
```

Código de salida 0.

La primera copia `traza-20261207-071238.dump` pesa 832 bytes y no tiene datos. `pg_restore --list` no muestra ninguna tabla con datos y en la copia de las 08:03 muestra 10. El servicio `backup` la hizo a las 07:12:38 cuando `migrate` todavía corría entre las 07:12:37 y las 07:12:45. Ya se corrigió en el compose porque ahora `backup` espera a que `migrate` termine (sección 9). Esa copia vacía la borra sola la rotación cuando haya 7 copias más nuevas.

## 9. La primera copia espera a las migraciones

- **Fecha de la medición:** 07/12/2026. Las horas están en UTC.
- **Base del código:** rama `feature/servidor-azure` sobre `main` en el commit `2a556e8`
- **Entorno:** la laptop con una base nueva y vacía en un proyecto de Docker aparte. Se levantan `migrate` y `backup` a la vez como en un despliegue. La versión anterior del compose sale del commit `2a556e8`

| | Antes del arreglo | Con el arreglo |
|---|---|---|
| `migrate` corre | de 08:36:33 a 08:36:36 | de 08:36:45 a 08:36:47 |
| `backup` arranca | 08:36:33 junto con `migrate` | 08:36:47 cuando `migrate` ya terminó |
| Copia | `traza-20261207-083633.dump` de 832 bytes | `traza-20261207-083647.dump` de 43 970 bytes |
| Tablas con datos según `pg_restore --list` | 0 | 10 |

La copia de antes pesa lo mismo que la primera del servidor. La prueba `test_la_primera_copia_espera_a_las_migraciones` revisa que el compose del servidor mantenga esa espera.

## 10. La copia se intenta otra vez si la base no responde

- **Fecha de la medición:** 07/12/2026
- **Base del código:** rama `feature/manual-instalacion` sobre `main` en el commit `a08b8bf`
- **Entorno:** la laptop con la base de Docker. `backup.sh` corre en un contenedor `postgres:16-alpine` aparte como el servicio del servidor. Los reintentos van cada 1 s para que la prueba sea corta. En el servidor van cada 60 s

```powershell
python -m pytest tests/integration/test_backup_restore.py -v
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_la_copia_se_intenta_otra_vez_si_la_base_aun_no_responde` | La base aparece después del primer intento como al reiniciar la máquina. Sale `La copia falló`, luego `Intento 2 de 5 en 1 s` y al final `Copia lista` con un solo archivo | Aprobada |
| `test_la_copia_se_rinde_al_llegar_al_limite_de_intentos` | Con la base caída hace 2 intentos y escribe `Sin copia en este ciclo después de 2 intentos` sin dejar archivos | Aprobada |
| `test_los_reintentos_deben_ser_numeros_mayores_que_cero` | `BACKUP_RETRIES=0` y `BACKUP_RETRY_SECONDS=0` terminan con código 2 y un mensaje claro | Aprobada (2 casos) |

Las 6 pruebas del archivo pasan en 14 s y la batería completa queda en **707 aprobadas, 0 fallidas**. `shellcheck` sobre `backup.sh` sigue sin observaciones.

La primera versión de estas pruebas corría el script dentro del contenedor de la base. Al cortar el `sleep` con `timeout` el proceso quedaba colgado de PostgreSQL y PostgreSQL se reiniciaba entero (`server process was terminated by signal 15` en su registro). Por eso ahora corren en un contenedor aparte. La base local se recuperó sola sin perder datos.

## 11. Copia de las fotos adjuntas (D-100)

- **Fecha de la medición:** 08/12/2026. Las horas en los nombres de las copias están en UTC.
- **Base del código:** rama `feature/despliegue-v2-johan` sobre `feature/qr-adjuntos-omar` en el commit `274eaa0`, con los cambios de D-100 todavía sin commit
- **Entorno:** la laptop con la base de Docker. `traza_fotos` es una copia desechable de `traza` con 2 filas en `attachments` (`5d1e7a.jpg` y `c09b42.jpg`). La carpeta de fotos de mentira tiene esas 2 y una más (`e4f810.png`) que la base no conoce. Al terminar se borraron `traza_fotos`, las carpetas temporales del contenedor y `backups/`.

Copia con la carpeta de fotos, con `backup.sh once` dentro del contenedor de la base:

```text
Copia lista: traza-20261208-053650.dump (76K)
Fotos listas: traza-20261208-053650-fotos.tar (3 fotos, 12K)
```

`DB_NAME=traza_fotos bash scripts/servidor/restaurar.sh --probar ARCHIVO` en cada caso. Las 5 tablas coincidieron siempre con la base y la base de prueba quedó borrada también cuando falló:

| Caso | Lo que escribe al final | Salida |
|---|---|---:|
| Copia con su paquete de fotos | `Las 2 fotos de la base restaurada están en traza-20261208-053650-fotos.tar.` | 0 |
| Al paquete le falta una foto | `No se pudo restaurar: faltan 1 de las 2 fotos en traza-20261208-053650-fotos.tar.` | 1 |
| Falta el paquete de fotos | `No se pudo restaurar: la base restaurada tiene 2 fotos y falta su copia traza-20261208-053650-fotos.tar.` | 1 |
| Paquete cortado en 1000 bytes, justo después de la carpeta raíz | `No se pudo restaurar: faltan 2 de las 2 fotos en traza-20261208-053650-fotos.tar.` | 1 |
| Paquete cortado en 1200 bytes, dentro de la primera foto | `tar: Unexpected EOF in archive` y luego `No se pudo restaurar: la copia de las fotos traza-20261208-053650-fotos.tar está dañada.` | 1 |
| Copia de `traza`, que no tiene fotos, hecha sin carpeta de fotos | `La copia no trae fotos y la base restaurada no tiene ninguna.` | 0 |
| Copia sin la tabla `attachments`, como las de antes de la 0005 | `La copia es de antes de las fotos adjuntas: no hay fotos que revisar.` | 0 |

Cortado en el borde de una cabecera, el `tar` de GNU lista lo que alcanzó a leer y termina con 0. Por eso la revisión no se queda con lo que diga `tar`: busca cada foto de la base en la lista del paquete. En una prueba aparte con otro paquete, el `tar` de busybox, que es el de la imagen del servicio `backup`, sí falló con los dos tipos de corte (`invalid tar magic` y `short read`).

Pruebas automáticas nuevas:

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_las_fotos_se_copian_con_la_fecha_de_la_base_y_el_mismo_limite` | En el contenedor de la base el paquete sale con la fecha de la copia, trae las 2 fotos y con 8 paquetes viejos quedan 7 | Aprobada |
| `test_con_la_imagen_del_servidor_las_fotos_van_junto_a_la_base` | Lo mismo con `postgres:16-alpine` y el `tar` de busybox, como en el servidor | Aprobada |
| `test_si_las_fotos_no_se_pueden_copiar_no_queda_ninguna_copia` | Con `BACKUP_ATTACHMENTS_DIR=/no-existe` sale `La copia de las fotos falló`, código 1 y ningún archivo, ni la copia de la base | Aprobada |
| `test_la_copia_lee_las_fotos_del_mismo_volumen_que_la_web` | El servicio `backup` monta `traza-adjuntos` solo para leer y le pasa esa carpeta a `backup.sh` | Aprobada |
| `test_los_qr_de_las_aulas_llevan_el_dominio_del_servidor` | En el compose del servidor la web recibe `PUBLIC_BASE_URL=https://DOMAIN` | Aprobada |

`test_la_copia_deja_solo_las_ultimas_siete` ahora también revisa que no quede ningún temporal de las fotos. Las 55 pruebas de `test_docker_files.py` y `test_backup_restore.py` pasan en 16 s. Batería completa: **965 aprobadas, 1 xfail (D-89), 0 fallidas y 0 saltadas**, con 97 % de cobertura, en 85,6 s y con una base de pruebas aparte. Repetida sobre `main` en `435f959` (PR #28 de Omar, con su arreglo del Dockerfile) dio lo mismo en 91,6 s. `ruff check .`, `ruff format --check .` y `shellcheck` sobre `backup.sh` y `restaurar.sh` sin observaciones.

**Falta en el servidor (10/12):** después de desplegar, subir una foto de prueba, hacer una copia a mano y correr `restaurar.sh --probar`.
