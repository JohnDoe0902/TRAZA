# TRAZA en un servidor 24/7 con HTTPS

Guía para dejar TRAZA encendido todo el día en una máquina gratuita de Oracle Cloud, con una dirección `https://` propia. Caddy saca y renueva el certificado solo y DuckDNS da el subdominio gratis.

```text
Internet ──https──▶ Caddy (80/443) ──▶ web ──▶ db
                                       worker ─┘   bot ──▶ Telegram
```

Desde internet solo se llega a Caddy. La base de datos y la web no tienen puertos abiertos.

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

No hace falta tocar `DATABASE_URL` ni `APP_ENV`: el compose del servidor los fija.

Un token de Telegram solo puede tener un bot escuchando. Mientras el servidor esté encendido, no arranques el bot en tu laptop.

## 5. Desplegar

```bash
bash scripts/servidor/desplegar.sh
```

Revisa el `.env`, trae lo último de GitHub, construye la imagen, levanta todo y espera a que `https://DOMAIN/health` responda. La primera vez tarda unos minutos porque construye la imagen y Caddy pide el certificado. Al final muestra la dirección de TRAZA.

Para actualizar después de un merge a `main`, se corre el mismo comando.

## Comandos útiles

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps          # estado
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f web # registros de la web
docker compose -f docker-compose.yml -f docker-compose.prod.yml restart bot # reiniciar el bot
```

Todos los servicios se reinician solos si caen y vuelven a arrancar cuando la máquina se reinicia.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `desplegar.sh` espera 5 minutos y falla | Caddy no consiguió el certificado. Revisa que el subdominio apunte a la IP (`nslookup`) y que 80 y 443 estén abiertos en la Security List. Mira `logs caddy`. |
| La página muestra 502 | La web no arrancó. Mira `logs web` y `logs migrate`. |
| El bot no responde y en `logs bot` sale 409 | Hay otro bot con el mismo token, por ejemplo el de tu laptop. Ciérralo. |
| No se puede iniciar sesión | En producción la cookie solo viaja por `https://`. Entra siempre con la dirección `https`. |
