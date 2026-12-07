**Título propuesto:** IA y monitoreo: evaluación de Gemini con 200 casos, auditoría del dataset, privacidad de Sentry y panel más rápido

## Resumen
Cierra lo pendiente del integrante C después de los PR #20 y #21 (ya fusionados):

- Gemini evaluado de verdad con los 200 casos del dataset, con una evaluación que se puede reanudar sin repetir pedidos.
- Auditoría del dataset con 41 etiquetas para revisión del equipo.
- Validación independiente de unas instrucciones candidatas y de los ejemplos de C-9.
- Pruebas que demuestran que Sentry no envía claves ni datos personales.
- Tasa de éxito de Gemini en el panel.
- Prueba de carga específica del panel, con una optimización medida antes y después.

La rama sale de `main` (`d854e1c`) y no tiene conflictos.

## Requisitos cubiertos
| Tarea | Qué agrega este PR |
|---|---|
| C-8 | Evaluación reanudable, P99, tasa de éxito, errores por tipo, casos sin pedir, tokens por fila, tramos (`--desde`) y variantes. Gemini real en los 200 casos. `ml/audit_dataset.py` y `ml/data/revision_humana.csv` |
| C-9 | Ejemplos medidos contra la base sobre las mismas 88 solicitudes |
| C-10 | `success_rate` en la API, el panel y el CSV. 4 pruebas nuevas de privacidad de Sentry |
| RNF de rendimiento | Perfil `panel` en `scripts/carga/matriz.py`, con CPU y memoria. Optimización de las consultas del panel |

## Problemas corregidos
- La evaluación no se podía reanudar: un corte por cuota obligaba a repetir los pedidos ya pagados.
- Las fallas de Gemini no se separaban por tipo y faltaban el P99 y los casos que no se llegaron a pedir.
- El panel unía cada evento con `tickets` aunque no hubiera filtros y contaba las clasificaciones por proveedor 3 veces. Con 10 000 tickets pasó de 102 a 72 ms en la base.
- La prueba de 4 de 5 de `ia_v1.md` ahora está marcada como preliminar.

## Resultados reales
**Pruebas:** `pytest` → 785 pasan, 39 omitidas (Docker no instalado en el equipo); cobertura 97 %. Unitarias 380, integración 401, aceptación 4. `ruff check .` y `ruff format --check .` sin observaciones. `alembic check` sin diferencias (head 0004, sin migraciones nuevas).

**Gemini** (`gemini-3.5-flash-lite`, 07/12/2026). 200 casos, 193 respondidos; fallaron 6 por error del servidor y 1 por tiempo agotado.

| Campo | Reglas | Gemini |
|---|---|---|
| Categoría | 52,8 % | 89,6 % |
| Prioridad | 33,7 % | 69,9 % |
| Impacto | 46,6 % | 74,6 % |
| Urgencia | 40,9 % | 79,8 % |

- Latencia de Gemini: P50 3,1 s, P95 8,5 s y P99 9,3 s. Unos 452 tokens por solicitud.
- SEGURIDAD: Gemini reconoció 25 de 25 incidentes y las reglas 2 de 25.

**Validación (filas 101 a 200, 88 casos comunes):**
- Instrucciones v2: categoría de 88,6 % a 94,3 %, pero prioridad de 71,6 % a 63,6 %.
- Con ejemplos: sin mejora y 74 % más tokens.
- Ninguna diferencia es significativa (McNemar, p > 0,05). Producción sigue con las instrucciones actuales (D-87).

**Panel** (local, 60 s por combinación): 0 fallos en las 18 corridas. Con 10 000 tickets y 50 usuarios:

| | Antes | Después |
|---|---|---|
| P95 | 270 ms | 240 ms |
| Media | 147 ms | 130 ms |

## Instrucciones de ejecución
```bash
pytest && ruff check . && ruff format --check .
python -m ml.audit_dataset
python -m ml.evaluate                                     # reglas, sin gastar
python -m ml.evaluate --gemini --limite 200               # reanuda lo guardado: 0 pedidos nuevos
python scripts/carga/matriz.py --perfil panel --salida docs/evidencias/rendimiento_panel/despues
```

## Evidencias
- `docs/evidencias/evaluacion_gemini.md`, `modelo_v2.md`, `modelo_v2_validacion.md`, `auditoria_dataset.md`
- `docs/evidencias/rendimiento_panel.md` y los CSV de `rendimiento_panel/antes` y `rendimiento_panel/despues`
- `docs/evidencias/observabilidad_ia.md` (sección de Sentry)
- `docs/evidencias/cumplimiento_integrante_c.md` (matriz C-1 a C-10)
- `ml/results/parcial/*.jsonl`: cada respuesta de Gemini tal como llegó
- Decisiones D-87 a D-89

## Limitaciones
- Las etiquetas del dataset no están revisadas por el equipo: las cifras son preliminares.
- Una corrida por variante; Gemini varía entre corridas.
- C-7 y el filtro por facultad esperan la migración 0005 (Omar).
- Sentry no se probó con un proyecto real (no hay `SENTRY_DSN` local).
- La memoria del perfil de carga no es comparable entre antes y después.
- **Riesgo para decidir en equipo (D-89):** si Gemini falla, las reglas reconocen pocos incidentes de seguridad. Con el dataset, 26 de 28 quedarían sin revisión humana.

## Pedido al equipo
1. Revisar `ml/data/revision_humana.csv` (41 casos), en especial el criterio para «varias personas sin acceso a un sistema»: la especificación dice SOFTWARE y el dataset dice ACCESOS.
2. Elegir una opción de D-89.
3. Omar: avisar cuando esté la 0005, para C-7 y el filtro por facultad.

## Checklist de calidad
- [x] `pytest` en verde (785 pasan)
- [x] `ruff check .` y `ruff format --check .`
- [x] Sin migraciones nuevas; `alembic check` limpio
- [x] Ninguna prueba llama a Gemini, OpenAI ni Telegram reales
- [x] Sin secretos en el código ni en los resultados
- [x] Decisiones D-87 a D-89 anotadas, numeración consecutiva
- [x] Solo módulos del integrante C y scripts de carga; el núcleo no cambia
- [ ] Revisión de etiquetas por el equipo
- [ ] Migración 0005 (bloquea C-7 y el filtro por facultad)
