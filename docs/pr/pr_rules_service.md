# C-7 (1 de 2): `rules_service` y prioridad según la facultad

## Qué cambia
- `services/rules_service.py`: matriz y plazos por facultad (la FISI si no tiene propias), guardado con versión, historial en `rule_changes` y permisos (admin: su facultad; superadmin: cualquiera).
- La clasificación automática y la corrección del administrador usan la matriz de la facultad del ticket.
- `rules_version` pasa de `v1` a `u<facultad>-v<versión>`. Se ajustó una línea de `test_classification.py`.

Sin migraciones: usa las tablas de la 0006. Sin pantalla: va en el PR siguiente.

## Para Johan: conectar el SLA
```python
rules_service.deadline_minutes(db, unit_id, priority)  # -> int, minutos
rules_service.deadlines_for(db, unit_id)               # -> {prioridad: minutos}, una sola lectura
```
Hoy `sla_service` sigue leyendo `SLA_*_MINUTES`, así que **los plazos editados no se aplican hasta conectarlo**. La 0006 cargó en la FISI los valores que tenía el `.env` al migrar; después de conectarlo, cambiar el `.env` ya no cambiará los plazos. `sla_cutoffs` tendrá que calcular cortes por facultad.

## Para el equipo: especificación 7.1
Dice que la matriz es la función pura `compute_priority` con `rules_version = "v1"`. Texto propuesto, sin aplicar:

> La matriz de la tabla es la inicial de la FISI (`services/priority_rules.py`). Cada facultad puede tener la suya y sus plazos; si no la tiene, usa la de la FISI. La prioridad sale de `rules_service.priority_for` y cada clasificación guarda `rules_version = "u<facultad>-v<versión>"`.

## Pruebas
- `pytest`: 940 aprobadas, 44 omitidas (sin Docker en el equipo), 1 falla esperada (D-89).
- `ruff check` y `ruff format --check`: limpios.
- `alembic`: cabeza `0007`; `check` sin diferencias.
- Concurrencia comprobada aparte, en una base desechable: 20 rondas de dos ediciones a la vez, siempre una guarda y la otra recibe 409.
