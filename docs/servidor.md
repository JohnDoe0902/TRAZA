# TRAZA en un servidor 24/7 con HTTPS

Guía para dejar TRAZA encendido todo el día en una máquina de Azure con una dirección `https://` propia. Caddy saca y renueva el certificado solo y DuckDNS da el subdominio gratis. Así corre hoy en https://traza-fisi.duckdns.org

```text
Internet ──https──▶ Caddy (80/443) ──▶ web ──▶ db ◀── backup: copia diaria en backups/
                      │                worker ─┘   bot ──▶ Telegram
                      └──▶ uptime-kuma (estado.DOMAIN): vigila /health y avisa por Telegram
```

Desde internet solo se llega a Caddy. La base de datos, la web y Uptime Kuma no tienen puertos abiertos.

## 1. Crear la máquina en Azure

Usamos la cuenta Azure for Students. Se activa con el correo de la universidad y da 100 US$ de crédito por un año sin pedir tarjeta.

1. En https://portal.azure.com busca **Máquinas virtuales** y entra a **Crear → Máquina virtual de Azure**.
2. En **Datos básicos** llena esto:
   - Grupo de recursos nuevo `traza-rg` y nombre `traza-vm`
   - Región **Chile Central**. Es la más cercana a Lima. En East US no había cupo para las máquinas pequeñas
   - Imagen **Ubuntu Server 24.04 LTS - x64 Gen2**
   - Tamaño **Standard_B2ats_v2** con 2 vCPU y 1 GiB. Entra en las 750 horas gratis al mes igual que la B1s. Si sale como no disponible prueba otra región
   - Autenticación con **clave pública SSH**, usuario `azureuser` y un par nuevo llamado `traza-vm_key`
   - Puertos de entrada **SSH (22)**, **HTTP (80)** y **HTTPS (443)**
3. En **Discos** cambia el disco del sistema a **64 GiB (P6)** con **SSD prémium**. Ese es el disco que entra gratis.
4. En **Revisar y crear** el apagado automático y la copia de seguridad de Azure deben salir desactivados. TRAZA tiene que estar siempre encendido y las copias ya las hace el servicio `backup` del paso 6.
5. Al presionar **Crear** descarga la clave privada porque solo se baja esa vez. Luego anota la **IP pública** que sale en **Información general**. En Azure ya es fija.

Los tres puertos quedan en el grupo de seguridad de red `traza-vm-nsg` y se ven en **Redes → Configuración de red**. Los scripts sirven en cualquier Ubuntu. Si usas Oracle Cloud abre también 80 y 443 en la Security List de la red.

## 2. Pedir el subdominio en DuckDNS

1. Entra a https://www.duckdns.org con tu cuenta de Google o GitHub.
2. Crea un subdominio, por ejemplo `traza-fisi`, y en **current ip** pon la IP pública de la máquina.
3. El **token** sale arriba en la misma página. Va solo en el `.env` del servidor y no debe salir en capturas. Si se filtra crea otro con **recreate token** en el menú de arriba a la derecha.

Comprueba desde tu PC que el subdominio ya apunta a la máquina con `nslookup traza-fisi.duckdns.org`. DuckDNS también resuelve `estado.traza-fisi.duckdns.org` que es el panel de Kuma.

## 3. Preparar la máquina

En PowerShell guarda la clave en tu carpeta `.ssh` y entra a la máquina:

```powershell
Move-Item $HOME\Downloads\traza-vm_key.pem $HOME\.ssh\
icacls $HOME\.ssh\traza-vm_key.pem /inheritance:r /grant:r "$($env:USERNAME):R"
ssh -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA
```

`icacls` deja la clave solo para tu usuario. Si otros usuarios pueden leerla `ssh` no la acepta.

Ya dentro de la máquina:

```bash
git clone https://github.com/JohnDoe0902/TRAZA.git traza
cd traza
bash scripts/servidor/preparar.sh
exit                      # sal y vuelve a entrar para usar docker sin sudo
```

`preparar.sh` instala Docker y agrega 2 GB de swap porque la máquina tiene unos 830 MB de RAM. Si el firewall de Ubuntu está activo también abre 80 y 443. Si Ctrl+V no pega en la terminal de SSH usa clic derecho.

## 4. Crear el `.env` del servidor

Lo más cómodo es armarlo en tu PC con VS Code y subirlo. Guárdalo **fuera de la carpeta del proyecto** para que nunca entre a git. Tampoco escribas valores reales en `.env.example` porque ese archivo sí está en git.

1. Copia `.env.example` a un archivo fuera del repo como `C:\Users\TU_USUARIO\traza-servidor.env` y llénalo con la tabla de abajo.
2. Genera la clave de sesión con `python -c "import secrets; print(secrets.token_urlsafe(32))"` y ponla en `SECRET_KEY`.
3. Súbelo a la máquina y deja que solo tu usuario lo lea:

   ```powershell
   scp -i $HOME\.ssh\traza-vm_key.pem $HOME\traza-servidor.env azureuser@IP_PUBLICA:traza/.env
   ssh -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA "chmod 600 traza/.env"
   ```

4. Borra el archivo de tu PC.

Si prefieres hacerlo en la máquina usa `cp .env.example .env` y luego `nano .env` y `chmod 600 .env`.

| Variable | Valor en el servidor |
|---|---|
| `SECRET_KEY` | el texto generado de 32 caracteres o más |
| `SEED_PASSWORD` | contraseña de los usuarios de prueba de 12 caracteres o más. Usa letras, números y `- _ . ! @` porque un espacio, `#`, `$` o comillas rompen la lectura del `.env` en Docker |
| `CLASSIFIER_PROVIDER` | `rules` para clasificar sin llamar a ninguna API |
| `NOTIFICATION_PROVIDER` | `telegram` |
| `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_USERNAME` | los de tu bot |
| `COMPOSE_PROFILES` | `telegram` para que arranque el bot |
| `DOMAIN` | `traza-fisi.duckdns.org` |
| `DUCKDNS_SUBDOMAIN` | `traza-fisi` |
| `DUCKDNS_TOKEN` | el token de DuckDNS |
| `BACKUP_PUSH_URL` | vacío por ahora. Se llena en el paso 7 |

No hace falta tocar `DATABASE_URL`, `APP_ENV` ni `PUBLIC_BASE_URL` porque el compose del servidor los fija. La dirección que llevan los QR de las aulas sale de `DOMAIN`, así que nunca apunta a `localhost` (D-100).

La `SEED_PASSWORD` solo se usa en el primer despliegue. Si después la cambias en el `.env` los usuarios que ya existen siguen con la anterior.

Un token de Telegram solo puede tener un bot escuchando. Mientras el servidor esté encendido no arranques el bot en tu laptop.

## 5. Desplegar

```bash
bash scripts/servidor/desplegar.sh
```

Revisa el `.env`, trae lo último de GitHub, construye la imagen, levanta todo y espera a que `https://DOMAIN/health` responda con la versión recién desplegada (D-107). La versión es la etiqueta, por ejemplo `v2.0`, o el commit si no hay etiqueta, y se ve en el campo `version` de `/health`. La primera vez tarda unos 10 minutos porque construye la imagen y Caddy pide el certificado a Let's Encrypt. Al final muestra la versión, la dirección de TRAZA y la de Kuma.

Para actualizar después de un merge a `main` se corre el mismo comando. Para volver a levantar la web sin traer cambios, por ejemplo después de tocar el `.env`, usa `bash scripts/servidor/desplegar.sh --sin-pull`: con un `docker compose up` a mano la web queda sin versión.

Para probar entra a `https://DOMAIN` con `admin@traza.test` y tu `SEED_PASSWORD`. El seed crea 7 usuarios y 5 tickets de prueba y todos los usuarios tienen esa misma contraseña.

### Volver a una versión anterior

Si una versión nueva sale mal se vuelve a otra con su etiqueta o su commit (D-108):

```bash
bash scripts/servidor/volver_a.sh v2.0
```

Antes de tocar nada revisa cuatro cosas:

1. Que la versión exista. Primero trae las etiquetas de GitHub y, si GitHub no responde, usa las que ya están en el servidor.
2. Que nadie haya cambiado archivos del repo en el servidor.
3. Que esa versión muestre su versión en `/health` (D-107).
4. Que tenga las mismas migraciones que la actual. El código viejo no sabría leer una base con migraciones que no conoce, así que en ese caso no vuelve: hay que restaurar una copia (sección 6).

Después guarda una copia de la base en `backups/antes-de-volver-….dump`, cambia el código a esa versión y la despliega con `desplegar.sh --sin-pull`, que espera a que `/health` muestre la versión de destino. Al final dice cuántos segundos tardó.

Para regresar a lo último de `main`:

```bash
git switch main && bash scripts/servidor/desplegar.sh
```

## 6. Copias de seguridad

El servicio `backup` hace una copia de la base con `pg_dump` al arrancar y luego una cada 24 horas. Arranca después de las migraciones así que la primera copia ya trae datos. Las fotos adjuntas no están en la base y `pg_dump` no las ve. Por eso al lado de cada `traza-AAAAMMDD-HHMMSS.dump` deja `traza-AAAAMMDD-HHMMSS-fotos.tar` con las fotos del volumen `traza-adjuntos` (D-100). Guarda las últimas 7 de cada una en la carpeta `backups/` del servidor, que no entra al repositorio ni a la imagen porque tiene datos reales.

Para comprobar que las copias sirven (CP-29):

```bash
bash scripts/servidor/restaurar.sh --probar
```

Restaura la copia más reciente en una base aparte y compara las filas de usuarios, tickets, bitácora, avisos y confirmaciones con la base real. También revisa que cada foto que conoce la base restaurada esté en el `-fotos.tar` de la misma fecha y falla si falta alguna. Al final borra la base de prueba y la real no se toca. Conviene correrlo cada semana y después de cada migración nueva. Así salió en el servidor el 07/12/2026, antes de que existieran las fotos:

```text
Tabla                 Copia     Actual
users                     7          7
tickets                   6          6
ticket_events            29         29
notifications             3          3
confirmations             0          0

La copia se restauró bien en una base aparte, que ya se borró.
Las 5 tablas tienen las mismas filas que la base actual.
```

Otros usos:

```bash
# Copia a mano, por ejemplo antes de actualizar. Con --no-deps no vuelven a correr las migraciones
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --no-deps backup sh /usr/local/bin/backup.sh once

# Volver a una copia. Reemplaza la base real
bash scripts/servidor/restaurar.sh backups/traza-AAAAMMDD-HHMMSS.dump
```

Para volver a una copia el script pide escribir `RESTAURAR` y antes guarda cómo estaba la base en `backups/antes-de-restaurar-….dump`. Mientras carga apaga la web, el worker y el bot y al terminar los vuelve a encender. Solo cambia la base: las fotos nunca se borran del volumen, así que siguen ahí.

Las copias viven en la misma máquina. De vez en cuando baja una a tu PC desde PowerShell, con su paquete de fotos:

```powershell
scp -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA:traza/backups/traza-AAAAMMDD-HHMMSS.dump .
scp -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA:traza/backups/traza-AAAAMMDD-HHMMSS-fotos.tar .
```

## 7. Uptime Kuma

Kuma revisa TRAZA cada 30 segundos y avisa por Telegram si algo falla. Su panel se abre en `https://estado.DOMAIN`, en nuestro caso https://estado.traza-fisi.duckdns.org. DuckDNS ya resuelve ese nombre y Caddy le saca su propio certificado.

1. Apenas despliegues entra a `https://estado.DOMAIN` y crea el usuario administrador de Kuma. Hasta que lo crees cualquiera podría hacerlo.
2. **Aviso por Telegram.** En el círculo de tu usuario arriba a la derecha entra a **Configuración → Notificaciones → Configurar notificación** y elige **Telegram**:
   - **Token de Bot** es el mismo de TRAZA. Pega solo lo que va después de `TELEGRAM_BOT_TOKEN=`. Kuma solo envía mensajes así que no choca con el bot
   - **ID de Chat** es el del administrador vinculado en TRAZA. Sácalo con el comando de abajo. No uses el enlace `getUpdates` que muestra Kuma porque lee los mensajes del bot y compite con TRAZA
   - Activa **Habilitado por defecto** y **Aplicar en todos los monitores existentes**
   - **Test** debe dejar en tu chat el nombre de la notificación seguido de `Testing`. Si responde `404 Not Found` el token se pegó con algo de más. Al final presiona **Guardar**

   ```bash
   docker compose exec db psql -U traza -tAc "SELECT telegram_chat_id FROM users WHERE role = 'ADMIN' AND telegram_chat_id IS NOT NULL"
   ```

3. **Monitor de TRAZA.** **Añadir nuevo monitor** de tipo **HTTP(s) - Palabra clave** con URL `https://DOMAIN/health` y palabra clave `"status":"ok"`. Usa 30 segundos de intervalo y 1 reintento a los 20 segundos: un corte de segundos no manda una alerta falsa y una caída de la web avisa en cerca de un minuto. Si el que cae es el worker tarda cerca de un minuto más, porque `/health` lo da por caído recién tras 60 segundos sin latido: en el simulacro del 09/12 la alerta llegó 1 min 42 s después de detenerlo. Antes se usaban 60 segundos y 2 reintentos, y había tardado 3 min 46 s. En **Avanzado** marca la notificación de caducidad del certificado y desmarca la de expiración de dominio porque el dominio es de DuckDNS. Si la web, la base o el worker fallan la respuesta deja de decir `ok` y llega la alerta.
4. **Monitor de las copias.** **Añadir nuevo monitor** de tipo **Push** con `90000` segundos de intervalo, que son 25 horas. Guárdalo y conecta el servicio `backup` desde la máquina:

   ```bash
   cd ~/traza
   t=$(docker exec traza-kuma sqlite3 /app/data/kuma.db "SELECT push_token FROM monitor WHERE type='push' ORDER BY id DESC LIMIT 1")
   sed -i "s|^BACKUP_PUSH_URL=.*|BACKUP_PUSH_URL=http://uptime-kuma:3001/api/push/$t|" .env
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-deps backup
   ```

   Así no hay que copiar la dirección a mano. El servicio `backup` vuelve a arrancar con la dirección nueva, hace una copia y el monitor pasa a verde. Si un día no llega la copia Kuma avisa.

Kuma corre en la misma máquina. Si se apaga la máquina entera Kuma se apaga con ella y no puede avisar.

## 8. Simulacro de fallos

Sirve para probar que TRAZA aguanta cuando algo falla (RNF-03 y RNF-10). Hazlo antes del piloto porque cada fallo es de verdad para quien use el sistema en ese momento. No toca el `.env` ni los tokens (D-76).

```bash
bash scripts/servidor/simular_fallo.sh vigilar        # en otra terminal: /health con la hora cada 15 s
bash scripts/servidor/simular_fallo.sh worker on      # detiene el worker
bash scripts/servidor/simular_fallo.sh telegram on    # el worker y el bot dejan de llegar a Telegram
bash scripts/servidor/simular_fallo.sh gemini on      # el worker deja de llegar a Gemini
bash scripts/servidor/simular_fallo.sh telegram off   # cada fallo se apaga con off
bash scripts/servidor/simular_fallo.sh estado         # qué fallo está activo
```

Se simula un fallo a la vez. Si uno queda encendido `estado` lo muestra y `desplegar.sh` también lo apaga porque vuelve a levantar todo sin el corte. Los pasos de cada simulacro y sus resultados están en [`evidencias/pruebas_de_fallos.md`](evidencias/pruebas_de_fallos.md).

## Costo

La B2ats_v2 y el disco P6 entran en los servicios gratis de Azure for Students. La IP pública puede descontar unos 3 o 4 US$ al mes del crédito. Revisa **Cost Management** al día siguiente de crear la máquina. Si el crédito se acaba la máquina se apaga y no se cobra nada a ninguna tarjeta. Al terminar el curso borra el grupo `traza-rg` completo y no queda nada gastando.

## Comandos útiles

Desde tu PC se entra con `ssh -i $HOME\.ssh\traza-vm_key.pem azureuser@IP_PUBLICA`. Dentro de `~/traza`:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps             # estado
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f web    # registros de la web
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs backup    # copias de la base
docker compose -f docker-compose.yml -f docker-compose.prod.yml restart bot    # reiniciar el bot
```

Todos los servicios se reinician solos si caen y vuelven a arrancar cuando la máquina se reinicia.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| Azure dice que el tamaño no está disponible | Esa región no tiene cupo para tu suscripción. Prueba otra. A nosotros nos funcionó Chile Central |
| `desplegar.sh` espera 5 minutos y falla | Caddy no consiguió el certificado. Revisa que el subdominio apunte a la IP con `nslookup` y que 80 y 443 estén abiertos en el grupo de seguridad de red. Mira `logs caddy` |
| `desplegar.sh` dice «la web responde, pero no con la versión…» | Sigue contestando la web anterior: la nueva no arrancó. Mira `ps` y `logs web` |
| `desplegar.sh` dice «git pull no pudo avanzar» después de `volver_a.sh` | El servidor quedó en una versión anterior, fuera de toda rama, y no hay de dónde traer cambios. Regresa con `git switch main && bash scripts/servidor/desplegar.sh` |
| La página muestra 502 | La web no arrancó. Mira `logs web` y `logs migrate` |
| El bot no responde y en `logs bot` sale 409 | Hay otro bot con el mismo token, por ejemplo el de tu laptop. Ciérralo |
| No se puede iniciar sesión | En producción la cookie solo viaja por `https://` así que entra siempre con esa dirección. La contraseña es la `SEED_PASSWORD` del servidor y se ve con `grep ^SEED_PASSWORD= ~/traza/.env` |
| Kuma responde `404 Not Found` al probar Telegram | El token se pegó con algo de más. Copia solo lo que va después de `TELEGRAM_BOT_TOKEN=` |
| `https://estado.DOMAIN` no abre | Caddy pide un certificado aparte para ese nombre. Mira `logs caddy` |
| Kuma marca las copias en rojo | La copia falló o no corrió. Mira `logs backup` y haz una copia a mano |
