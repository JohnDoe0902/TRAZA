# Evidencias del frente de automatización (Integrante B)

Resultados reales de las pruebas del frente de automatización de TRAZA: cola de trabajos y worker, avisos, confirmación, plazos y recordatorios, salud del sistema y bot de Telegram. Cada cifra indica cómo se obtuvo para que cualquiera pueda repetirla.

- **Fecha de la medición:** 06/12/2026
- **Base del código:** rama `main` en el commit `e580c53` más las pruebas nuevas de esta entrega
- **Entorno:** Windows 11, Python 3.13.17, PostgreSQL 16 en Docker, base de pruebas `traza_test`

## 1. Resultado de la batería completa

Comando:

```powershell
python -m pytest -q --cov
```

| Medida | Resultado |
|---|---|
| Pruebas ejecutadas | **451 aprobadas, 0 fallidas** |
| Unitarias / integración / aceptación | 225 / 224 / 2 |
| Tiempo de ejecución | 18,07 s |
| Cobertura de todo `backend/` (líneas y ramas) | **95,7 %** |
| Cobertura de `backend/services/` | **96,7 %** |
| Revisión de estilo (`ruff check .` y `ruff format --check .`) | Sin observaciones |

La cobertura se mide con `pytest-cov` según la configuración de `pyproject.toml`: incluye ramas de cada condición y excluye `backend/scripts/`, que son utilidades que se ejecutan a mano.

## 2. Cobertura de los módulos del frente

| Módulo | Líneas | Cobertura |
|---|---:|---:|
| `services/sla_service.py` | 91 | 93,5 % |
| `services/health_service.py` | 64 | 100,0 % |
| `services/notification_service.py` | 84 | 94,3 % |
| `services/outbox_service.py` | 58 | 94,1 % |
| `services/confirmation_service.py` | 51 | 92,1 % |
| `services/message_service.py` | 48 | 100,0 % |
| `services/simulator_service.py` | 56 | 91,9 % |
| `services/telegram_bot_service.py` | 96 | 96,6 % |
| `services/telegram_link_service.py` | 80 | 97,8 % |
| `integrations/telegram_client.py` | 56 | 89,4 % |
| `integrations/telegram_channel.py` | 34 | 100,0 % |
| `integrations/telegram_format.py` | 39 | 100,0 % |
| `integrations/simulated_whatsapp.py` | 7 | 100,0 % |
| `workers/process_outbox.py` | 112 | 97,6 % |
| `workers/telegram_bot.py` | 64 | 95,9 % |
| `api/telegram.py` | 30 | 93,3 % |
| `api/health.py` | 9 | 100,0 % |
| `repositories/heartbeat_repository.py` | 10 | 100,0 % |
| **Total del frente** | **989 líneas y 176 ramas** | **95,8 %** |

La meta del plan era 70 % o más en `services/`. Se supera en todos los módulos.

### Pruebas agregadas en esta entrega

Antes de esta medición tres módulos del frente tenían partes sin probar. Se agregaron 13 pruebas para cubrir casos reales:

| Archivo | Pruebas | Qué cubre |
|---|---:|---|
| `tests/integration/test_sla_concurrency.py` | 6 | Otro worker bloquea la fila. El técnico atiende o el solicitante responde entre la consulta y el bloqueo. Conflicto de versión. Recordatorio ya enviado en la ronda |
| `tests/integration/test_worker_entrypoints.py` | 7 | Arranque del worker y del bot con configuración inválida. Modo `--once`. Caída de Telegram mientras escucha. Cierre con Ctrl+C |

| Módulo | Antes | Después |
|---|---:|---:|
| `workers/telegram_bot.py` | 55,4 % | 95,9 % |
| `workers/process_outbox.py` | 79,4 % | 97,6 % |
| `services/sla_service.py` | 85,0 % | 93,5 % |
| Todo `backend/` | 93,6 % | 95,7 % |

## 3. Casos de prueba de la especificación

Cada caso tiene al menos una prueba con su nombre. Todas aprobadas en la batería del punto 1.

| Caso | Situación | Pruebas |
|---|---|---|
| CP-10 | El canal de avisos rechaza el envío | `test_cp10_falla_definitiva_deja_failed_y_el_ticket_intacto` · `test_cp10_al_agotar_intentos_se_avisa_al_admin_con_a6` |
| CP-11 | Falla temporal del canal | `test_cp11_falla_temporal_se_recupera_al_reintentar` |
| CP-12 | El solicitante confirma | `test_cp12_si_cierra_una_vez` |
| CP-13 | El solicitante rechaza | `test_cp13_no_reabre_y_avisa_al_tecnico` |
| CP-14 | Misma respuesta dos veces | `test_cp14_misma_respuesta_dos_veces_un_solo_cambio` · `test_cp14_doble_envio_web_un_solo_cambio` · `test_cp14_el_mismo_boton_repetido_cambia_una_sola_vez` |
| CP-15 | El solicitante no responde | `test_cp15_sin_respuesta_envia_recordatorio_y_alerta` · `test_cp15_antes_del_plazo_no_hay_recordatorio` |
| CP-16 | Código de vinculación inválido | `test_cp16_codigo_inventado_no_vincula` · `test_cp16_codigo_vencido_no_vincula` · `test_cp16_codigo_reemplazado_ya_no_sirve` |
| CP-18 | Trabajo abandonado tras un reinicio | `test_cp18_trabajo_running_abandonado_se_retoma` |
| CP-23 | Plazo de atención vencido | `test_cp23_plazo_vencido_se_registra_una_sola_vez` · `test_cp23_antes_del_plazo_no_se_registra_nada` |

Reglas del proyecto verificadas por el frente:

| Regla | Prueba |
|---|---|
| 1. El silencio nunca cierra | `test_regla1_el_silencio_nunca_cierra` (30 días simulados sin respuesta) |
| 5. Nada externo bloquea el registro | `test_regla5_el_alta_no_llama_a_proveedores_externos` |
| 7. Idempotencia | Pruebas de CP-14 |
| 9. Enviado no es entregado | `test_regla9_el_simulador_deja_estado_simulated_con_id` y el estado `SENT` de Telegram en `test_ciclo_completo_por_telegram` |

## 4. Rendimiento de la revisión periódica

El worker revisa plazos y recordatorios cada 5 segundos. La prueba `test_sin_nada_vencido_la_revision_cuesta_dos_consultas` cuenta las consultas SQL con 15 tickets esperando confirmación y ninguno vencido.

| Medida | Resultado |
|---|---|
| Consultas por ciclo sin tickets vencidos | **2**, sin importar cuántos tickets haya |

## 5. Prueba real con Telegram

Además de las pruebas automatizadas se probó el ciclo completo con el bot real y un celular el 17/11/2026. El Telegram del autor quedó vinculado a la solicitante de prueba Elena Quispe.

| Ticket | Recorrido | Resultado |
|---|---|---|
| TRZ-0007 | Registro → clasificación Crítica → asignación → solución propuesta → «Sí, se solucionó» en el celular | Cerrado. 16 eventos en la bitácora y los avisos A1 a A4 con estado `SENT` |
| TRZ-0008 | Registro → solución → «No, continúa» → reabierto → nueva solución → «Sí, se solucionó» | Cerrado en la segunda ronda. Dos confirmaciones guardadas con origen `TELEGRAM` |

## 6. Integración continua

El pull request #6 que unió el frente a `main` pasó la verificación automática de GitHub Actions (pytest y ruff sobre una base PostgreSQL limpia) en 53 segundos antes de unirse.

## 7. Cómo repetir estas mediciones

```powershell
docker compose up -d db
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q --cov                 # batería completa y cobertura en la terminal
python -m pytest -q --cov --cov-report=html   # reporte navegable en htmlcov/index.html
```

`htmlcov/` y `.coverage` están en `.gitignore`: el reporte se genera en cada PC y no se sube al repositorio.
