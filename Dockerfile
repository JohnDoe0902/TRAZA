# Imagen única de TRAZA. La misma sirve para la web, el worker, el bot y las migraciones.
# Cada servicio del docker-compose.yml solo cambia el comando.
# Las claves no van en la imagen: llegan desde el .env al arrancar el contenedor.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Primero las dependencias para que Docker reutilice esta capa si solo cambia el código
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini pyproject.toml ./
COPY migrations ./migrations
COPY backend ./backend
# La última evaluación del clasificador, que el panel muestra aparte del uso real
COPY ml/results ./ml/results

# Nada corre como root dentro del contenedor.
# Carpeta de las fotos adjuntas (A-11): el volumen toma de aquí su dueño la primera vez.
RUN useradd --create-home --uid 10001 traza \
    && mkdir -p /app/data/adjuntos && chown -R traza:traza /app/data
USER traza

EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
