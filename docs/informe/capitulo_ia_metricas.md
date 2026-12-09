# Capítulo: clasificación con IA, métricas y monitoreo

> **Borrador para el informe final** (integrante C, Fabrizio). Todas las cifras salen de `docs/evidencias/` y se indica la fuente de cada una. Lo marcado **[pendiente]** depende del piloto del 13 y 14/12 o de pruebas que aún no se hicieron: no se debe llenar con valores estimados.

## 1. Papel de la IA en TRAZA

TRAZA usa un modelo de lenguaje para leer la solicitud y **sugerir** tres datos: la categoría (redes, hardware, software, accesos, seguridad u otros), el impacto (una persona, un equipo de trabajo o un área completa) y la urgencia (baja, media o alta). La IA no decide la prioridad. La prioridad sale de una matriz de impacto por urgencia que define cada facultad y que el administrador puede editar en `/admin/reglas` (D-101 y D-103). Si una facultad no tiene matriz propia, usa la de la FISI.

Esta separación responde a dos riesgos de los modelos de lenguaje. El primero es que se equivocan de formas difíciles de predecir. El segundo es que no siempre responden lo mismo ante la misma entrada. Con la prioridad en una tabla fija, el resultado es explicable y auditable: cada clasificación guarda qué versión de la matriz se usó (`rules_version`). Además, todo incidente clasificado como seguridad pide revisión humana y no se asigna solo.

El modelo en uso es **Gemini** (`gemini-3.5-flash-lite`, plan gratuito), detrás de un adaptador que permite cambiarlo por OpenAI o por reglas sin tocar la lógica del sistema.

## 2. Arquitectura

1. **Registro sin espera.** Al crear un ticket se guardan, en una sola transacción, el ticket, su evento de creación y un trabajo en la cola `outbox_jobs`. La respuesta al usuario no depende de la IA.
2. **Clasificación en segundo plano.** Un proceso aparte (worker) toma el trabajo y llama a Gemini. La respuesta debe pasar un esquema estricto (Pydantic); si no lo pasa, se considera fallida.
3. **Respaldo siempre.** Si Gemini falla (error del servidor, tiempo agotado, cuota agotada o respuesta inválida), el ticket se clasifica con reglas de palabras clave y queda el evento `CLASSIFICATION_FALLBACK` con el motivo. Ningún ticket se pierde por una falla de la IA.
4. **Privacidad.** A Gemini solo viajan el título, la descripción y la ubicación, con los correos y los números largos (como teléfonos) enmascarados. A Sentry solo llegan el tipo de error, el archivo y la línea, nunca textos de tickets, claves ni datos de personas. Las pruebas de `tests/unit/test_monitoring.py` lo comprueban con señuelos.
5. **Trazabilidad.** Cada clasificación deja en la bitácora el proveedor, el modelo, la latencia, los tokens y un `correlation_id`, que también aparece en los registros del worker.

## 3. Metodología de evaluación

### 3.1 Datos

Se armó un conjunto de **200 solicitudes sintéticas** (`ml/data/tickets_v2.csv`): ACCESOS 33, HARDWARE 42, OTROS 25, REDES 33, SEGURIDAD 28 y SOFTWARE 39. Una auditoría automática (`python -m ml.audit_dataset`) comprobó que no hay textos ni títulos repetidos, ni pares casi iguales, ni correos o teléfonos. Tampoco aparecen los textos de prueba del sistema ni los ejemplos que se usan en el pedido al modelo (fuente: `auditoria_dataset.md`).

Las etiquetas se redactaron con ayuda de IA y **no tienen revisión humana**: el equipo decidió dejar esa revisión fuera del alcance. Por eso las cifras de este capítulo miden el acuerdo con esas etiquetas, no un acierto validado por expertos.

### 3.2 Procedimiento

- Se compararon Gemini y las reglas **sobre las mismas solicitudes**: solo las que ambos respondieron.
- Métricas por campo: exactitud, precisión, recall y F1 (macro y ponderado), además de matrices de confusión. También se midieron la latencia (media, P50, P95 y P99), los tokens y las fallas por tipo.
- Las filas 1 a 100 se usaron para analizar errores; las filas 101 a 200 quedaron reservadas para validar cualquier cambio de instrucciones.
- La evaluación es reanudable y guarda cada respuesta, así que se puede repetir sin volver a gastar cuota (`ml/results/`).

## 4. Resultados

### 4.1 Disponibilidad y costo (200 solicitudes, 07/12/2026)

| Indicador | Gemini |
|---|---|
| Respondidas | 193 de 200 (96,5 %) |
| Fallas | 7: 6 errores del servidor de Google y 1 tiempo agotado; ninguna por cuota |
| Latencia media / P50 / P95 / P99 | 3,7 s / 3,1 s / 8,5 s / 9,3 s (límite configurado: 10 s) |
| Tokens por solicitud | unos 452 |

Las 7 fallas en el sistema real habrían ido al respaldo por reglas (fuente: `modelo_v2.md`).

### 4.2 Calidad frente a las reglas (193 solicitudes comparadas)

| Campo | Exactitud reglas | Exactitud Gemini | F1 macro reglas | F1 macro Gemini |
|---|---|---|---|---|
| Categoría | 52,8 % | **89,6 %** | 0,518 | **0,869** |
| Prioridad (por la matriz) | 33,7 % | **69,9 %** | 0,226 | **0,700** |
| Impacto | 46,6 % | **74,6 %** | 0,380 | **0,704** |
| Urgencia | 40,9 % | **79,8 %** | 0,271 | **0,794** |

Fuente: `modelo_v2.md` y `evaluacion_gemini.md`.

**Lectura:**
- Gemini mejora en todos los campos. La mayor diferencia está en la categoría (37 puntos).
- **Seguridad:** Gemini reconoció los 25 incidentes que respondió (precisión y recall de 1,0). Las reglas reconocieron 2 de esos mismos 25.
- **Su punto débil es OTROS:** Gemini solo acertó 8 de 25 y llevó 13 a HARDWARE. Son pedidos de servicio que mencionan un equipo (por ejemplo, «traslado de equipos de oficina»), y el modelo los clasifica por el objeto que se menciona y no por lo que se pide.
- La prioridad acierta menos que la categoría porque combina dos sugerencias: un error en el impacto o en la urgencia basta para cambiarla.

### 4.3 Validación de cambios en las instrucciones (filas 101 a 200)

Con los errores de las filas 1 a 100 se escribieron unas instrucciones candidatas (v2), que precisan qué es cada categoría sin citar casos. Se guardaron en un commit antes de medirlas. Sobre las 88 solicitudes que respondieron todas las variantes:

| Campo | Instrucciones en uso | v2 | Con 6 ejemplos |
|---|---|---|---|
| Categoría (exactitud) | 88,6 % | 94,3 % | 88,6 % |
| Prioridad | 71,6 % | 63,6 % | 65,9 % |
| OTROS reconocidos | 1 de 9 | 8 de 9 | 2 de 9 |
| Tokens por solicitud | 452 | 539 | 786 |

Con la prueba de McNemar sobre los mismos casos, **ninguna diferencia es significativa al 5 %**. En categoría, v2 mejora 8 casos y empeora 3 (p = 0,23). En prioridad, mejora 4 y empeora 11 (p = 0,12). **Decisión (D-87): no se cambiaron las instrucciones en producción.** La mejora no está probada, la prioridad bajó y el criterio de OTROS de v2 sale de etiquetas que no se revisaron. Los ejemplos tampoco mejoraron nada medible, gastan 74 % más tokens y perdieron un incidente de seguridad.

También se observó que Gemini no es determinista: entre dos corridas, la urgencia cambió en 8 de 88 casos sin que se tocara nada que tuviera que ver con ella.

## 5. Riesgo encontrado: seguridad cuando Gemini falla

Si Gemini falla, las reglas solo reconocen seguridad con cinco palabras («phishing», «credenciales», «virus», «malware», «sospechoso»). Si las 200 solicitudes cayeran al respaldo, **26 de los 28 incidentes de seguridad** se asignarían sin revisión humana. Esto pasó en la evaluación con un caso real («Computadora se mueve sola»). La propuesta D-89 es que todo ticket clasificado por respaldo pida revisión. Con Gemini sano solo afectaría al 3,5 % de los tickets (fuente: `docs/propuestas/d89_respaldo_con_revision.md`). Quedó en el código detrás de la opción `FALLBACK_REQUIRES_REVIEW`, apagada, porque cambia una regla de negocio y la decide el equipo.

**Estado:** [pendiente: decisión del equipo sobre D-89].

## 6. Monitoreo y observabilidad

El panel `/monitoreo`, solo para administradores, muestra:
- tickets por estado, prioridad y categoría;
- registrados y cerrados por día;
- cumplimiento de plazos, reaperturas y tiempos hasta la primera atención y hasta el cierre;
- alertas activas;
- para la IA: clasificaciones por proveedor, tasa de éxito, respaldos por motivo, errores por cuota, latencia P50/P95/P99 y tokens.

Todo se puede filtrar por fecha, prioridad y categoría y exportar en CSV. Cada administrador ve solo su facultad, y el superadministrador elige una o todas (D-103). Las cifras salen de consultas a la base, no de contadores aparte, y las pruebas las comparan con consultas directas.

**Comprobación del flujo (07/12/2026, local, 2 tickets sintéticos):** pasaron las 7 comprobaciones. Gemini clasificó el primer ticket en 4 915 ms con 402 tokens de entrada y 72 de salida. El segundo cayó a reglas por tiempo agotado. El mismo `correlation_id` aparece en la bitácora y en el registro, y el panel, la API y el CSV coinciden (fuente: `flujo_observabilidad/resumen.md`). Es una prueba de funcionamiento, no cifras de uso.

**Cifras de uso real:** [pendiente: piloto del 13 y 14/12]. Para el informe se toman del panel del servidor: llamadas medidas, tasa de éxito, latencia P50/P95 y respaldos por motivo.

**Sentry:** configurado en la web, el worker y el bot. El 08/12/2026 se probó con un proyecto real: se provocó un error en cada proceso con datos personales y claves inventados. Llegaron los 3 eventos con el tipo de error, el archivo, la línea y el proceso, y **ninguno de los datos inventados** (fuente: `prueba_observabilidad.md`, sección C).

## 7. Rendimiento

Mediciones locales (Ryzen 7 5700X, 32 GB, PostgreSQL 16, clasificación por reglas). **No son tiempos del servidor de Azure**, que tiene 2 vCPU y 1 GiB.

| Escenario | Resultado | Fuente |
|---|---|---|
| 100 usuarios mezclados, 3 minutos | 5 993 pedidos, 1 fallo (conexión cortada), P95 de 45 ms | `carga.md` |
| 50 usuarios con 1 000 tickets | Sin fallos, P95 de 130 ms | `pruebas_rendimiento.md` |
| 50 usuarios con 10 000 tickets | Sin fallos, P95 de 950 ms; el cuello de botella son las listas sin paginar | `pruebas_rendimiento.md` |
| Panel con 50 administradores y 10 000 tickets | Sin fallos, P95 de 240 ms; la optimización bajó un 30 % el tiempo en la base | `rendimiento_panel.md` |
| Memoria de la web | Unos 125 MB sostenidos; picos de 446 MB por inicios de sesión simultáneos (argon2 reserva 64 MiB por cada uno) | `rendimiento_panel.md` |

**Hallazgo:** con 100 usuarios la cola de trabajos se atrasa (400 pendientes al terminar), porque el worker procesa unos 4 trabajos por segundo. El registro no se afecta, pero la clasificación llega tarde. Con el volumen del piloto no se alcanza ese límite.

## 8. Seguridad web: escaneo base de OWASP ZAP

El 08/12/2026 se corrió el escaneo base (pasivo) de ZAP 2.17.1 sobre `https://traza-fisi.duckdns.org`, sin iniciar sesión. Recorrió 9 direcciones públicas.

| Riesgo | Alertas | Detalle |
|---|---|---|
| Alto | 0 | — |
| Medio | 2 | Falta un token anti-CSRF en `/login` (ya conocido, D-07) y el servidor no envía `Content-Security-Policy` |
| Bajo | 0 | — |
| Informativo | 3 | Sin hallazgos reales; el posible XSS en `?siguiente=` no aplica porque el valor se escapa y solo se aceptan rutas internas |

El servidor sí envía HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` y `Referrer-Policy`. Fuente: `docs/evidencias/zap/README.md`.

## 9. Limitaciones

- Las etiquetas son sintéticas, se redactaron con ayuda de IA y no tienen revisión humana.
- Las solicitudes son cortas y limpias; las reales tendrán faltas, mezclas de problemas y menos contexto.
- Hay una sola corrida por variante, y Gemini no es determinista.
- Con 9 a 22 casos por clase en la validación, un solo error mueve el recall entre 5 y 11 puntos.
- Hay un criterio sin resolver: si «varias personas sin acceso a un sistema» es SOFTWARE o ACCESOS. La especificación y el dataset no coinciden (TRZ-0004).
- Las latencias de la evaluación dependen de la carga de Google en ese momento y no son tiempos del sistema en uso.
- El rendimiento se midió en un equipo local; el escaneo de ZAP no cubrió las páginas con sesión.

## 10. Trabajo futuro

1. Decidir e implementar D-89 (revisión de todo ticket clasificado por respaldo).
2. Revisar las etiquetas con personas del área de TI y repetir la evaluación sin gastar cuota (`python -m ml.recalculate`).
3. Medir con tickets reales después del piloto y comparar con la evaluación controlada.
4. Paginar las listas de tickets y ajustar el worker para que no espere cuando la cola está llena.
5. Agregar una `Content-Security-Policy` y el token anti-CSRF, y repetir ZAP con sesión iniciada.
