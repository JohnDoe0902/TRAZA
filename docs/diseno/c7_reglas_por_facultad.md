# C-7 y filtro por facultad: diseño y contrato pendiente

**Estado al 08/12/2026:** la 0006 resolvió los huecos de la sección 2 (D-94) y `rules_service` ya está implementado (D-101). La pantalla `/admin/reglas` y el selector de facultad del panel están hechos (D-103) y los plazos del worker ya salen de cada facultad (D-105). Lo que sigue es el diseño original; donde difiera, mandan D-101, D-105 y el código.

## 1. Lo que la hoja de ruta ya fija

Tablas de la 0005 (12.1): `units` (con la FISI), `priority_rules` (unidad, impacto, urgencia, prioridad), `sla_policies` (unidad, prioridad, minutos), `unit_id` en `users` y `tickets`, y el rol `SUPERADMIN`. Se cargan con la matriz y los plazos actuales.

```text
rules_service.priority_for(db, unit_id, impact, urgency) -> Priority        (Fabrizio)
rules_service.deadline_minutes(db, unit_id, priority) -> int                (Fabrizio)
permissions.visible_unit_ids(user) -> set[int] | None   # None = todas      (Omar)
calendar_service.due_at(db, unit_id, start, minutes) -> datetime            (Johan)
```

## 2. Huecos del contrato que hay que resolver con Omar

| # | Hueco | Por qué importa | Propuesta |
|---|---|---|---|
| 1 | No hay dónde registrar «quién cambió qué y cuándo». `ticket_events.ticket_id` es obligatorio | C-7 pide ese registro y un cambio de reglas no pertenece a un ticket | Tabla `rule_changes` en la 0005: `id`, `unit_id`, `version` (int), `changed_by`, `created_at`, `before_json`, `after_json`, `correlation_id`; única por (`unit_id`, `version`) y de solo inserción, con el mismo trigger que `ticket_events` |
| 2 | Ninguna tabla guarda la versión de las reglas | C-7 pide que cambie en cada edición | Sale de `rule_changes`: la mayor `version` de la unidad. No hace falta otra columna |
| 3 | `classifications.rules_version` es `String(20)` | El valor debe distinguir facultad y versión | Formato `u<unit_id>-v<n>` (p. ej. `u1-v3`); `v1` queda en las filas antiguas |
| 4 | Claves de `priority_rules` y `sla_policies` | Sin unicidad, una edición puede duplicar celdas | Únicas (`unit_id`, `impact`, `urgency`) y (`unit_id`, `priority`); `minutes > 0` como CHECK |
| 5 | «Si no tiene reglas propias, usa las de la FISI»: ¿cómo se identifica la FISI? | `rules_service` no debe depender de que su id sea 1 | `units.is_default` booleano con índice parcial único, o un `code` fijo `FISI` |
| 6 | ¿Quién edita las reglas de otra facultad? | Define el permiso de `/admin/reglas` | `ADMIN`: solo su unidad. `SUPERADMIN`: cualquiera, eligiéndola. Resto: 403 |
| 7 | Índice por `event_type` en `ticket_events` (D-88) | Es lo que más frena el panel al crecer | Incluirlo en la 0005, ya que se toca el esquema |

## 3. `rules_service` (cuando exista la 0005)

- `priority_for` y `deadline_minutes`: leen las filas de la unidad; si la unidad no tiene **ninguna**, leen las de la predeterminada. Una matriz a medias no se mezcla con la FISI: la edición guarda siempre las 9 celdas y los 4 plazos juntos.
- `matrix_for(db, unit_id) -> Matrix` (celdas, versión y de qué facultad salen) y `deadlines_for(db, unit_id) -> dict`.
- `save(db, actor, unit_id, matrix, deadlines, expected_version=…)`: en una transacción valida, reemplaza, inserta la fila de `rule_changes` y sube la versión. Si `expected_version` no coincide, `ConcurrencyConflict` (409), como en los tickets.

Validación:

| Regla | Respuesta si falla |
|---|---|
| Las 9 combinaciones impacto × urgencia, cada una con una prioridad válida | 422 |
| Los 4 plazos presentes, enteros mayores que 0 | 422 |
| Plazo de CRITICA ≤ ALTA ≤ MEDIA ≤ BAJA | 422 |
| La prioridad no baja al subir el impacto o la urgencia | 422 |
| Sin cambios respecto a lo guardado | No crea versión |

Las dos últimas reglas de orden no están en la especificación: **hay que aprobarlas en el equipo** o quitarlas.

La seguridad no se toca: `needs_review` (RN-04) sigue igual para toda facultad.

## 4. Cambios en código existente

| Archivo | Dueño | Cambio |
|---|---|---|
| `services/classification_service.py` | Fabrizio | `priority_for(db, ticket.unit_id, …)` en vez de `compute_priority`, en la clasificación y en la validación del administrador; `rules_version` de la unidad |
| `services/priority_rules.py` | Omar | Sin cambios: la matriz queda como valor inicial de la 0005 y la usan `ml/evaluate.py` y las pruebas, que no deben depender de la base |
| `services/sla_service.py` | Johan | `deadline_minutes` pasa a recibir la unidad; `sla_cutoffs` calcula cortes por (unidad, prioridad) |
| `repositories/ticket_repository.list_sla_due` | Omar | Filtrar con esos cortes por unidad |
| `scripts/servidor`, `.env` | Johan | `SLA_*_MINUTES` quedan solo como valor inicial |

Los tickets ya clasificados conservan su prioridad: una edición solo afecta a las clasificaciones nuevas.

## 5. Pantalla `/admin/reglas`

Jinja2 y Bootstrap, como el resto. Tabla 3 × 3 de selectores, cuatro campos de minutos, aviso si las reglas son heredadas de la FISI, versión vigente y las últimas 10 modificaciones. `POST` con la versión en un campo oculto. Nota: el CSRF sigue pendiente en todo el sistema (D-07).

## 6. Filtro por facultad del panel (resto de C-10)

El panel ya arma sus filtros como una lista de condiciones (`dashboard_repository.ticket_conditions`):

1. Agregar `unit_ids: set[int] | None` a `ticket_conditions` y a `DashboardFilters`.
2. El conjunto sale de `visible_unit_ids(user)`; el parámetro `unit_id` de la URL solo puede **reducirlo**. Pedir otra facultad da 403 y deja `ACCESS_DENIED`.
3. Con eso quedan cubiertos tarjetas, gráfica por día, métricas de Gemini, comparación de clasificadores, API y CSV, porque `_of_tickets` une con `tickets` cuando hay condiciones.
4. Revisar aparte lo que hoy no pasa por esos filtros: `active_alerts`, la cola `outbox_jobs` y los latidos. Las alertas se filtran por la unidad del ticket; la cola y la salud son del sistema y solo se muestran como totales.
5. La evaluación controlada (`ml/results`) no es de ninguna facultad y se rotula así.

## 7. Pruebas a escribir

| Prueba | Comprueba |
|---|---|
| `test_cp31_cambiar_la_matriz_cambia_la_prioridad` | El ticket nuevo usa la matriz editada y guarda la versión |
| `test_cp31_un_tecnico_no_edita_las_reglas` | 403, igual para solicitante |
| `test_cp31_cada_edicion_sube_la_version_y_queda_registrada` | Fila en `rule_changes` con autor, antes y después |
| `test_cp31_reglas_incompletas_o_incoherentes_se_rechazan` | 422 sin cambiar nada |
| `test_c7_facultad_sin_reglas_usa_las_de_la_fisi` | Herencia |
| `test_c7_editar_una_facultad_no_cambia_otra` | Aislamiento de reglas y plazos |
| `test_c7_admin_de_otra_facultad_recibe_403` | Aislamiento de permisos (con CP-25) |
| `test_c10_metricas_csv_y_graficas_solo_de_mi_facultad` | Dos facultades con datos distintos; cada cifra coincide con una consulta directa |

## 8. Mensaje para Omar

> Para C-7 y el filtro del panel necesito la 0005 en `main`. Además de lo de la hoja de ruta, propongo incluir: la tabla `rule_changes` (solo inserción), unicidad en `priority_rules` y `sla_policies`, una marca de unidad predeterminada y el índice por `event_type`. Detalle en `docs/diseno/c7_reglas_por_facultad.md`, sección 2. ¿Lo ves bien o cambiamos algo antes de que la escribas?

Plazo: el congelamiento es el 12/12 por la noche. Si la 0005 no está en `main` el **10/12**, C-7 y el filtro no caben con pruebas y deben pasar a «trabajo futuro» en el informe (regla de la sección 14 de la hoja de ruta). Esa fecha límite es una propuesta y la decide el equipo.
