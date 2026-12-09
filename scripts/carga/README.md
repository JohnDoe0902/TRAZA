# Prueba de carga y de seguridad

## Carga con Locust

Crea cientos de tickets, así que va siempre contra una base aparte y con reglas en vez de Gemini. Los comandos son de PowerShell.

1. Crear la base (una vez): `docker compose exec db createdb -U traza traza_carga`
2. En cada terminal de la web y del worker, apuntar a esa base:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://traza:traza@localhost:5432/traza_carga"
$env:CLASSIFIER_PROVIDER = "rules"
```

3. Preparar y levantar:

```powershell
alembic upgrade head
python -m backend.scripts.seed --demo
uvicorn backend.main:app --port 8001
python -m backend.workers.process_outbox   # en otra terminal
```

4. En una tercera terminal, con la contraseña del seed (`SEED_PASSWORD`):

```powershell
pip install -r scripts/carga/requirements.txt
$env:CARGA_PASSWORD = "..."
locust -f scripts/carga/locustfile.py --headless --users 100 --spawn-rate 10 --run-time 3m --host http://localhost:8001
```

Los resultados van a `docs/evidencias/carga.md`.

## Rendimiento por volumen de tickets

`matriz.py` hace todo solo: crea las bases de 100, 1 000 y 10 000 tickets, levanta la web y el worker en el puerto 8001 y mide con 10, 25 y 50 usuarios. Corre contra el PostgreSQL de este equipo (unos 12 minutos):

```powershell
python scripts/carga/matriz.py --salida docs/evidencias/rendimiento
```

Los resultados se explican en `docs/evidencias/pruebas_rendimiento.md`.

## Seguridad con OWASP ZAP (escaneo base)

El escaneo base solo observa las respuestas, no ataca. Se corre únicamente contra nuestro servidor, avisando antes al equipo. Necesita Docker; la primera vez descarga la imagen de ZAP.

```powershell
docker run --rm -v "${PWD}:/zap/wrk:rw" -t ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t https://traza-fisi.duckdns.org -r zap.html
```

Sin sesión iniciada solo revisa las páginas públicas; eso se anota junto con el resultado.

Sin Docker, con la versión multiplataforma de ZAP y Java 17 o superior, el plan `scripts/zap/escaneo_base.yaml` hace lo mismo y deja los informes en `docs/evidencias/zap/`:

```powershell
zap.bat -cmd -dir $env:TEMP\zap -autorun scripts\zap\escaneo_base.yaml
```
