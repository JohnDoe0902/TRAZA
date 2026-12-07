# Cierre del integrante C: revisión de etiquetas, validación de Sentry, D-89 y piloto

## Qué cambia
- Revisión humana de las etiquetas (`ml.review_dataset`) y recálculo de métricas sin llamar a Gemini (`ml.recalculate`).
- `ml.audit_dataset` ya no borra lo escrito a mano y no falla al redirigir la salida en Windows.
- Validación de Sentry en web, worker y bot (simulada, o real con `--enviar`).
- Flujo de observabilidad de punta a punta, con evidencia local.
- Resumen de tareas y tiempos del piloto, checklist y plantillas vacías.
- La medición de memoria de las pruebas de carga separa mediana y máximo.
- Documentos: diseño de C-7, propuesta de D-89, pruebas omitidas, matriz y guía de defensa.

## Qué no cambia
No toca `backend/`, las migraciones ni la especificación. D-89 **no** está implementada. Mis decisiones quedan como D-91 y D-92, porque D-90 ya entró con el PR #23.

## Pruebas
- `pytest` con `main` integrado (`1759c4c`): 821 aprobadas, 39 omitidas (sin Docker en el equipo), 1 falla esperada; cobertura 97 %.
- `ruff check` y `ruff format --check`: limpios.
- `alembic`: cabeza `0004`; sube, baja y sube; sin diferencias con los modelos.

## Estado
80 %: sin cambios respecto al PR #22. C-7 sigue bloqueada por la 0005; C-8 espera la revisión humana; C-10, la 0005 y un Sentry real.

## Para quien revise
- **Omar:** huecos del contrato de la 0005 (`docs/diseno/c7_reglas_por_facultad.md`, sección 2).
- **Johan:** `docs/evidencias/prueba_observabilidad.md` y la nota de memoria del servidor en `rendimiento_panel.md`.
- **Los tres:** decidir `docs/propuestas/d89_respaldo_con_revision.md`.
