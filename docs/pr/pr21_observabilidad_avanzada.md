Título: Observabilidad de la IA, panel con filtros y mediciones de rendimiento

## Qué incluye
- Evaluación del clasificador con Gemini real solo a pedido, con topes, métricas por clase y exportación a JSON y CSV.
- Tiempo, modelo, pedidos y tokens de cada llamada a la IA, sin migración.
- Panel `/monitoreo` con filtros, serie diaria, cumplimiento del plazo, comparación de clasificadores, CSV y actualización sin recargar.
- Rendimiento con 100, 1 000 y 10 000 tickets y 10, 25 y 50 usuarios.
- Preparación del piloto: cuentas, guion, cálculo de SUS y prueba de carga.

Esta rama sale de la del PR #20, así que mientras ese no se una incluye también sus commits.

## Para el equipo
- **Johan:** cambia una línea del `Dockerfile` (`COPY ml/results`), para que el panel muestre la evaluación en el servidor.
- **Omar:** con 10 000 tickets, `/admin` pesa 12 MB y tarda 0,6 s por no estar paginado (`docs/evidencias/pruebas_rendimiento.md`). No se tocó.
- El filtro por facultad espera la migración 0005.

## Resultados
- `ruff check` y `ruff format --check` sin observaciones. `pytest`, ya unido con `main`: 768 pasan y 39 se saltan en mi equipo porque no tiene Docker.
- Gemini contra reglas, 97 solicitudes sintéticas: categoría 89,7 % contra 59,8 %; prioridad 68,0 % contra 39,2 %. Las etiquetas falta revisarlas.
- Rendimiento local: 0 fallos en las 9 combinaciones; P95 de 130 ms con 1 000 tickets y 50 usuarios, y 950 ms con 10 000.

## Cómo validarlo
1. `pytest` y `ruff check .`
2. `python -m backend.scripts.seed --demo`, levantar la web y entrar como administrador a `/monitoreo`.
3. Filtrar por categoría, exportar el CSV y comprobar que un solicitante recibe 403.
4. Con clave de Gemini: reiniciar el worker, registrar un ticket y ver la latencia y los tokens en el panel.

El detalle está en `docs/evidencias/` y las decisiones D-83 a D-86.
