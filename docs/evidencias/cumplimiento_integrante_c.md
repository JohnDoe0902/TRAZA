# Cumplimiento del integrante C (Fabrizio · IA y monitoreo)

Matriz de trazabilidad de las tareas C-1 a C-10 de la hoja de ruta V2 (`TRAZA_vFinal.md`, secciones 11.2, 12.4 y 13.3), verificada el 07/12/2026 sobre la rama `feature/cierre-integrante-c-fabrizio` (sale de `main` en `b2be34e`, que ya incluye los PR #18, #20, #21 y #22). C-7 y C-10 se actualizaron el 08/12 sobre `feature/reglas-facultad-fabrizio` (`rules_service`, PR #30) y `feature/reglas-pantalla-fabrizio` (pantalla y selector), con las migraciones 0005 a 0007 ya en `main`.

Una tarea cuenta como **Cumplida** solo si su código está en `main` o en esta rama, tiene pruebas automáticas que pasan y la evidencia que pide la hoja de ruta existe. **Parcial** = hecho lo que no depende de otros, con algo pendiente. **Bloqueada** = no se puede hacer sin un trabajo de otro integrante.

## Matriz

| Tarea | Requisito | Funcionalidad implementada | Archivos | Pruebas | Evidencia | Estado | Pendiente |
|---|---|---|---|---|---|---|---|
| C-1 | RF-05, RF-21 · configuración de Gemini | `CLASSIFIER_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`; sin clave el worker no arranca | `core/config.py`, `integrations/factory.py`, `.env.example` | `test_gemini_sin_credenciales_no_arranca`, `test_gemini_con_credenciales_crea_el_adaptador_sin_llamar_a_la_red` | PR #18 | Cumplida | — |
| C-2 | RF-21, RN-05, RN-14, CP-06, CP-24 | `GeminiProvider` con esquema y modo JSON de respaldo; timeout, 429, 5xx y salida inválida pasan a reglas con `CLASSIFICATION_FALLBACK` | `integrations/gemini_provider.py`, `services/classification_service.py` | `test_cp06_gemini_no_responde_a_tiempo`, `test_cp24_cuota_de_gemini_agotada`, `test_rn05_*`, `test_rn14_no_se_envian_correos_ni_telefonos` | `ia_v1.md` (5 textos del seed con Gemini real) | Cumplida | — |
| C-3 | RF-12 (opcional) | `MESSAGE_COMPOSER=gemini` con el validador de mensajes; si falla, plantilla | `integrations/gemini_provider.py` (`GeminiComposer`), `services/message_service.py` | `test_composer.py`, `test_redactor_gemini_usa_su_adaptador_y_exige_la_clave` | PR #20 | Cumplida | — |
| C-4 | CP-17 | `GET /api/dashboard/metrics` (solo ADMIN) con todas las cifras de la hoja de ruta, calculadas con consultas | `services/dashboard_service.py`, `repositories/dashboard_repository.py`, `api/dashboard.py` | `test_cp17_metricas_iguales_a_consulta_directa`, `test_dashboard.py` | `dashboard_monitoreo.md` | Cumplida | — |
| C-5 | Panel | `/monitoreo` con tarjetas, Chart.js, alertas y actualización cada 30 s sin recargar | `templates/monitoreo*.html`, `static/js/monitoreo.js` | `test_dashboard.py`, `test_dashboard_filters.py`, `test_pages.py` | `dashboard_monitoreo.md` | Cumplida | — |
| C-6 | RNF-02, RNF-05, CP-22 | Logs JSON con `ticket_code` y `correlation_id`, sin claves ni textos; prueba de seguridad → revisión | `core/logging.py` | `test_logging.py`, `test_worker_logs.py`, `test_cp22_seguridad_pide_revision_y_no_autoasigna` | `ia_v1.md` | Cumplida | — |
| C-7 | CP-31 · reglas editables por facultad | `rules_service` (matriz y plazos por facultad, FISI por defecto, versión e historial, permisos) y prioridad de las clasificaciones según la facultad. Pantalla `/admin/reglas` con 403 para técnicos, solicitantes y admins de otra facultad | `services/rules_service.py`, `repositories/rules_repository.py`, `services/classification_service.py`, `api/rules.py`, `templates/admin/reglas.html` | `test_rules_service.py` (19), `test_rules_page.py` (23) | D-101, D-103, `docs/diseno/c7_reglas_por_facultad.md` | Cumplida | Que el SLA use los plazos por facultad es de Johan |
| C-8 | Evaluación del clasificador | Dataset de 200, auditoría, evaluación reanudable con exactitud, precisión, recall, F1 macro y ponderado, matrices, errores por tipo, latencias P50/P95/P99 y tokens | `ml/data/tickets_v2.csv`, `ml/evaluate.py`, `ml/metrics.py`, `ml/audit_dataset.py`, `ml/review_dataset.py`, `ml/recalculate.py` | `test_evaluate.py`, `test_audit_dataset.py`, `test_review_dataset.py` | `modelo_v2.md` (Gemini 89,6 % de categoría frente a 52,8 % de reglas en 193 casos), `modelo_v2_validacion.md`, `evaluacion_gemini.md`, `auditoria_dataset.md`, `revision_etiquetas.md` | Cumplida | La revisión humana de etiquetas se deja fuera por decisión de Fabrizio (08/12): las métricas usan las etiquetas tal como se redactaron, con ayuda de IA, y el informe debe decirlo. La herramienta de revisión queda para quien quiera hacerla |
| C-9 | Ejemplos del administrador | Hasta 5 correcciones (`CLASSIFICATION_VALIDATED`) recientes como ejemplos, sin datos personales; medido con ejemplos fuera de lo evaluado | `services/classification_service.py`, `integrations/gemini_provider.py`, `ml/data/ejemplos_v1.csv` | `test_gemini_examples.py` (3), `test_c9_los_ejemplos_no_estan_entre_lo_que_se_evalua`, `test_c9_las_instrucciones_v2_solo_cambian_las_categorias` | `modelo_v2_validacion.md` | Cumplida | — (medida: no mejora de forma medible; ver D-87) |
| C-10 | RNF-02 · Sentry y panel por facultad | Sentry en web, worker y bot sin datos personales; panel con uso, respaldos, cuota, tasa de éxito y latencias de Gemini; selector de facultad del superadmin en página, API y CSV | `core/monitoring.py`, `main.py`, `workers/*.py`, `services/ai_metrics_service.py`, `scripts/sentry/validar.py`, `api/dashboard.py` | `test_monitoring.py`, `test_sentry_validation.py`, `test_ai_observability.py`, `test_c10_uso_respaldo_y_cuota_de_gemini`, `test_c10_un_trabajo_que_falla_se_avisa_a_sentry`, `test_dashboard_units.py` (7) | `observabilidad_ia.md`, `prueba_observabilidad.md` (sección C, Sentry real), `flujo_observabilidad/`, D-103 | Cumplida | Prueba real hecha el 08/12 con un proyecto de pruebas: 3 de 3 eventos, sin datos personales. Que el servidor tenga su propio DSN es de Johan |

## Criterio del porcentaje

Cada tarea vale lo mismo (1/10). Cumplida = 1; Parcial = 0,5; Bloqueada o no iniciada = 0. No se cuenta como cumplido nada que dependa de una revisión humana o de un trabajo ajeno aún no hecho.

| Tarea | Estado | Puntos |
|---|---|---|
| C-1 a C-6 | Cumplidas | 6 |
| C-7 | Cumplida | 1 |
| C-8 | Cumplida | 1 |
| C-9 | Cumplida | 1 |
| C-10 | Cumplida | 1 |
| **Total** | | **10 de 10 = 100 %** |

Las diez tareas tienen evidencia. Quedan pasos del equipo que no son de C-1 a C-10: el piloto, D-89 y el `SENTRY_DSN` del servidor. El porcentaje cuenta las dos ramas de C-7 y C-10; no vale como «en `main`» hasta que se fusionen.

## Alcance de C-7

La hoja de ruta (12.4) pide tres cosas. **Hecho:** `rules_service` que lee la matriz y los plazos de cada facultad (con la FISI por defecto), y la clasificación usando esa matriz, con una versión que cambia en cada edición. La pantalla `/admin/reglas` está en `feature/reglas-pantalla-fabrizio` (D-103).

## Otras verificaciones del cierre

| Tema | Resultado | Evidencia |
|---|---|---|
| Pruebas | 821 aprobadas (con `main` en `1759c4c` integrado), 39 omitidas, 1 falla esperada (D-89); cobertura 97 %; `ruff check` y `ruff format --check` limpios | `pruebas_omitidas.md` |
| Migraciones | Sube, baja y sube; `alembic check` sin diferencias; cabeza `0004` | `pruebas_omitidas.md` |
| Flujo de observabilidad | 7 de 7 comprobaciones, local, con 1 pedido real a Gemini | `flujo_observabilidad/resumen.md` |
| Memoria en las pruebas de carga | Corregida y repetible: mediana 125 MB; pico 446 MB por argon2 | `rendimiento_panel.md` |
| Seguridad del respaldo (D-89) | Reproducida y comparada; **sin implementar**, espera al equipo | `docs/propuestas/d89_respaldo_con_revision.md` |
| Piloto | Checklist, plantillas y cálculo listos; **sin ejecutar** | `docs/piloto/` |

## Checklist final

### Completado
- [x] C-1, C-2, C-3, C-4, C-5, C-6 y C-9, en `main`
- [x] Evaluación real de Gemini con 200 casos
- [x] Herramienta de revisión de etiquetas y recálculo sin API
- [x] Validación simulada de Sentry y flujo de observabilidad local
- [x] Medición de memoria corregida
- [x] Preparación documental del piloto

### Espera una decisión o revisión humana
- [x] ~~Revisar las etiquetas~~: fuera de alcance por decisión de Fabrizio (08/12); el informe aclara que no tienen revisión humana
- [ ] Criterio TRZ-0004: SOFTWARE o ACCESOS (equipo)
- [ ] Aprobar o rechazar D-89 (equipo)
- [x] Prueba real de Sentry (08/12): 3 de 3 eventos, sin señuelos

### Código pendiente, ya sin bloqueos
- [x] `rules_service` y prioridad por facultad
- [x] Pantalla `/admin/reglas` con CP-31 (en rama, falta unir)
- [x] Selector de facultad del superadmin en el panel (en rama, falta unir)

### Con Johan
- [ ] Prueba de observabilidad en el servidor (propuesta: 10/12)
- [ ] `SENTRY_DSN` en el servidor
- [ ] Conectar el SLA a `rules_service` (Johan, después del PR #30)
- [ ] Correr las 6 pruebas de copias con Docker sobre la versión final

### Hoja de ruta fuera de C-1 a C-10
- [x] Escaneo base de OWASP ZAP en el servidor (08/12): 0 altas, 2 medias (CSRF ya conocido en D-07 y falta de CSP), 3 informativas. Solo páginas públicas (`zap/README.md`)
- [ ] Locust con 100 usuarios en el servidor. Hay Locust local (`carga.md`)
- [ ] Informe (marco teórico, IA, métricas, SUS), presentación y README (15 y 16/12)

### Presencial
- [ ] Piloto con 5 a 8 personas (13 y 14/12)
- [ ] Ensayo y demo (16 y 17/12)
