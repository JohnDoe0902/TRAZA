# TRAZA en un servidor 24/7 con HTTPS

Guía para dejar TRAZA encendido todo el día en una máquina gratuita de Oracle Cloud, con una dirección `https://` propia. Caddy saca y renueva el certificado solo y DuckDNS da el subdominio gratis.

```text
Internet ──https──▶ Caddy (80/443) ──▶ web ──▶ db ◀── backup: copia diaria en backups/
                      │                worker ─┘   bot ──▶ Telegram
                      └──▶ uptime-kuma (estado.DOMAIN): vigila /health y avisa por Telegram
```

Desde internet solo se llega a Caddy. La base de datos, la web y Uptime Kuma no tienen puertos abiertos.

## 1. Crear la máquina en Oracle Cloud

1. Crea una cuenta en https://www.oracle.com/cloud/free/ (pide tarjeta para verificar, no cobra el plan Always Free). La verificación puede tardar.
2. **Compute → Instances → Create instance**:
   - Imagen: **Ubuntu 24.04**.
   - Forma: **VM.Standard.A1.Flex** con 2 OCPU y 12 GB si hay cupo. Si no, **VM.Standard.E2.1.Micro** (1 GB; el script agrega memoria swap).
   - Descarga la llave SSH privada que ofrece y guárdala.
3. Anota la **IP pública** de la instancia.
4. En la red de la instancia: **Virtual Cloud Network → Security Lists → Default → Add Ingress Rules**. Agrega dos reglas con origen `0.0.0.0/0`: TCP puerto **80** y TCP puerto **443**.

## 2. Pedir el subdominio en DuckDNS

1. Entra a https://www.duckdns.org con tu cuenta de Google o GitHub.
2. Crea un subdominio, por ejemplo `traza-fisi`, y en **current ip** pon la IP pública de la máquina.
3. Copia el **token** que aparece arriba. Va solo en el `.env` del servidor.

Comprueba desde tu PC que el subdominio ya apunta a la máquina: `nslookup traza-fisi.duckdns.org`.

## 3. Preparar la máquina

```bash
ssh -i llave.key ubuntu@IP_PUBLICA
git clone https://github.com/JohnDoe0902/TRAZA.git traza
cd traza
bash scripts/servidor/preparar.sh
exit                      # sal y vuelve a entrar para usar docker sin sudo
```

`preparar.sh` instala Docker, abre los puertos 80 y 443 en el firewall de la máquina y agrega swap si hay poca memoria. Si el repositorio es privado, `git clone` pide tu usuario de GitHub y un token personal en lugar de la contraseña.

## 4. Crear el `.env` del servidor

```bash
cd traza
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # copia el resultado en SECRET_KEY
nano .env
chmod 600 .env
```

| Variable | Valor en el servidor |
|---|---|
| `SECRET_KEY` | el texto generado arriba |
| `SEED_PASSWORD` | contraseña de los usuarios de prueba, de 12 caracteres o más |
| `NOTIFICATION_PROVIDER` | `telegram` |
| `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_USERNAME` | los de tu bot |
| `COMPOSE_PROFILES` | `telegram`, para que arranque el bot |
| `DOMAIN` | `traza-fisi.duckdns.org` |
| `DUCKDNS_SUBDOMAIN` | `traza-fisi` |
| `DUCKDNS_TOKEN` | el token de DuckDNS |
| `BACKUP_PUSH_URL` | vacío por ahora; se llena en el paso 7 |

No hace falta tocar `DATABASE_URL` ni `APP_ENV`: el compose del servidor los fija.

Un token de Telegram solo puede tener un bot escuchando. Mientras el servidor esté encendido, no arranques el bot en tu laptop.

## 5. Desplegar

```bash
bash scripts/servidor/desplegar.sh
```

Revisa el `.env`, trae lo último de GitHub, construye la imagen, levanta todo y espera a que `https://DOMAIN/health` responda. La primera vez tarda unos minutos porque construye la imagen y Caddy pide el certificado. Al final muestra la dirección de TRAZA.

Para actualizar después de un merge a `main`, se corre el mismo comando.

## 6. Copias de seguridad

El servicio `backup` hace una copia de la base con `pg_dump` al arrancar y luego una cada 24 horas. Guarda las últimas 7 en la carpeta `backups/` del servidor, que no entra al repositorio ni a la imagen porque tiene datos reales.

Para comprobar que las copias sirven (CP-29):

```bash
bash scripts/servidor/restaurar.sh --probar
```

Restaura la copia más reciente en una base aparte, compara las filas de usuarios, tickets, bitácora, avisos y confirmaciones con la base real y borra la base de prueba. La base real no se toca. Conviene correrlo cada semana y después de cada migración nueva. Así se ve con los datos de prueba:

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

Otros usos:

```bash
# Copia a mano, por ejemplo antes de actualizar
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup sh /usr/local/bin/backup.sh once

# Volver a una copia. Reemplaza la base real
bash scripts/servidor/restaurar.sh backups/traza-AAAAMMDD-HHMMSS.dump
```

Para volver a una copia el script pide escribir `RESTAURAR` y guarda antes cómo estaba la base en `backups/antes-de-restaurar-….dump`. Mientras carga apaga la web, el worker y el bot, y al terminar los vuelve a encender.

Las copias viven en la misma máquina. De vez en cuando baja una a tu PC:

```bash
scp -i llave.key ubuntu@IP_PUBLICA:traza/backups/traza-AAAAMMDD-HHMMSS.dump .
```

## 7. Uptime Kuma

Kuma revisa TRAZA cada minuto y avisa por Telegram si algo falla. Su panel se abre en `https://estado.DOMAIN`, por ejemplo `https://estado.traza-fisi.duckdns.org`. DuckDNS ya resuelve ese nombre y Caddy le saca su propio certificado.

1. Apenas despliegues, entra a `https://estado.DOMAIN` y crea el usuario administrador de Kuma. Hasta que lo crees, cualquiera podría hacerlo.
2. **Aviso por Telegram.** En *Settings → Notifications → Setup Notification* elige *Telegram*:
   - *Bot Token*: el mismo de TRAZA. Kuma solo envía mensajes, así que no choca con el bot. El token queda guardado solo en el panel de Kuma del servidor.
   - *Chat ID*: el del administrador vinculado en TRAZA. Sácalo con el comando de abajo. No uses el botón que lo busca solo, porque lee los mensajes del bot y compite con TRAZA.
   - Marca *Default enabled* y *Apply on all existing monitors*.
3. **Monitor de TRAZA.** *Add New Monitor → HTTP(s) - Keyword*, URL `https://DOMAIN/health`, palabra clave `"status":"ok"` e intervalo de 60 segundos. Si la web, la base o el worker fallan, la respuesta deja de decir `ok` y llega la alerta.
4. **Monitor de las copias.** *Add New Monitor → Push* con *Heartbeat Interval* de `90000` segundos (25 horas). Copia la URL que muestra, cambia el comienzo `https://estado.DOMAIN` por `http://uptime-kuma:3001` y ponla en el `.env` como `BACKUP_PUSH_URL`. Corre `desplegar.sh` otra vez: el servicio `backup` arranca, hace una copia y el monitor pasa a verde. Si un día no llega la copia, Kuma avisa.

```bash
docker compose exec db psql -U traza -tAc "SELECT telegram_chat_id FROM users WHERE role = 'ADMIN' AND telegram_chat_id IS NOT NULL"
```

Kuma corre en la misma máquina. Si se apaga la máquina entera, Kuma se apaga con ella y no puede avisar.

## Comandos útiles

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
| `desplegar.sh` espera 5 minutos y falla | Caddy no consiguió el certificado. Revisa que el subdominio apunte a la IP (`nslookup`) y que 80 y 443 estén abiertos en la Security List. Mira `logs caddy`. |
| La página muestra 502 | La web no arrancó. Mira `logs web` y `logs migrate`. |
| El bot no responde y en `logs bot` sale 409 | Hay otro bot con el mismo token, por ejemplo el de tu laptop. Ciérralo. |
| No se puede iniciar sesión | En producción la cookie solo viaja por `https://`. Entra siempre con la dirección `https`. |
| `https://estado.DOMAIN` no abre | Caddy pide un certificado aparte para ese nombre. Mira `logs caddy`. |
| Kuma marca las copias en rojo | La copia falló o no corrió. Mira `logs backup` y haz una copia a mano. |
