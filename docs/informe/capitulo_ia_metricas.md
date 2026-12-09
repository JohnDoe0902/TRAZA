# Capítulo: clasificación con IA, métricas y monitoreo

> **Versión final** (integrante C, Fabrizio Huaytalla), 08/12/2026. Cada cifra indica su fuente en `docs/evidencias/`. Se distinguen tres tipos de resultado:
> - **Experimental:** evaluación controlada con un dataset sintético. No sale del sistema en uso.
> - **Operativo local:** el sistema funcionando en este equipo con datos sintéticos.
> - **Operativo en el servidor:** el sistema desplegado en Azure, validado el 08 y 09/12 con tickets de prueba del equipo (sección 7.4, `validacion_operativa.md`). Son pocas llamadas: no son estadística de uso.

## 1. Fundamento técnico

TRAZA recibe solicitudes de soporte escritas en lenguaje natural («ninguna computadora del laboratorio 3 tiene internet»). Para atenderlas hay que saber de qué tipo son y cuán urgentes son. Hacerlo a mano demora la primera atención; hacerlo con reglas de palabras clave falla cuando el usuario no usa esas palabras.

Un modelo de lenguaje grande (LLM) puede leer el texto y devolver una clasificación estructurada. Tiene dos problemas conocidos que este diseño atiende:

1. **Se equivoca de formas difíciles de predecir.** Por eso la IA solo **sugiere** tres datos y no decide la prioridad:
   - la **categoría**: redes, hardware, software, accesos, seguridad u otros;
   - el **impacto**: una persona, un equipo de trabajo o un área completa;
   - la **urgencia**: baja, media o alta.
2. **No siempre responde igual** ante la misma entrada. Por eso la prioridad sale de una **matriz de impacto por urgencia**, una tabla fija que define cada facultad. Con eso la prioridad es explicable: cada clasificación guarda la versión de la matriz que usó (`rules_version`, D-106). Además, todo incidente de seguridad pide revisión humana y no se asigna solo (RN-04).

El modelo en uso es **Gemini** (`gemini-3.5-flash-lite`, plan gratuito). Está detrás de un adaptador, así que puede cambiarse por OpenAI o por las reglas sin tocar la lógica del sistema. La salida se valida con un esquema estricto (Pydantic): cualquier respuesta que no lo cumple se trata como fallida.

## 2. Arquitectura de la solución

Se respeta la estructura del proyecto: `api → services → repositories → models`. Los servicios usan las integraciones externas solo a través de adaptadores.

| Pieza | Función |
|---|---|
| `integrations/gemini_provider.py` | Arma el pedido, enmascara datos personales, valida la respuesta y anota latencia y tokens |
| `integrations/rule_provider.py` | Clasificador de respaldo por palabras clave |
| `services/rules_service.py` | Matriz y plazos de cada facultad, con versión e historial (C-7) |
| `services/classification_service.py` | Pide la sugerencia, aplica la matriz, decide si pide revisión y deja los eventos |
| `workers/process_outbox.py` | Procesa la cola `outbox_jobs` fuera del pedido web |
| `services/dashboard_service.py`, `ai_metrics_service.py` | Cifras del panel, calculadas con consultas a la base |
| `core/monitoring.py` | Sentry sin datos personales |
| `api/rules.py` y `/admin/reglas` | Edición de la matriz, con token anti-CSRF (D-106) |

### 2.1 Flujo de clasificación

```mermaid
flowchart TD
    A[Usuario registra el ticket] --> B[Una transacción: ticket + evento + trabajo en outbox_jobs]
    B --> C[Respuesta inmediata al usuario]
    B --> D[Worker toma el trabajo]
    D --> E{¿Gemini responde algo<br/>que cumple el esquema?}
    E -- Sí --> F[Sugerencia de Gemini]
    E -- "No: error, tiempo, cuota o respuesta inválida" --> G[Reglas de palabras clave<br/>+ evento CLASSIFICATION_FALLBACK]
    F --> H[Matriz de la facultad<br/>impacto × urgencia = prioridad]
    G --> H
    H --> I{¿Seguridad?}
    I -- Sí --> J[Queda en revisión del administrador]
    I -- No --> K[Asignación automática al técnico con menos carga]
    H --> L[Evento TICKET_CLASSIFIED con proveedor,<br/>modelo, latencia, tokens, rules_version y correlation_id]
```

Tres propiedades del flujo:

1. **El registro no espera a la IA.** El ticket se guarda y se responde aunque Gemini esté caído (regla 5).
2. **Siempre hay respaldo.** Ningún ticket se pierde por una falla de la IA (regla 6).
3. **Privacidad.**
   - A Gemini solo viajan el título, la descripción y la ubicación, con correos y números largos enmascarados.
   - A Sentry solo llegan el tipo de error, el archivo y la línea.

## 3. Metodología experimental

### 3.1 Datos

Se armó un conjunto de **200 solicitudes sintéticas** (`ml/data/tickets_v2.csv`): ACCESOS 33, HARDWARE 42, OTROS 25, REDES 33, SEGURIDAD 28 y SOFTWARE 39.

Una auditoría automática (`python -m ml.audit_dataset`, fuente: `auditoria_dataset.md`) comprobó que:
- no hay textos ni títulos repetidos, ni pares casi iguales;
- no hay correos ni teléfonos;
- no aparecen los textos de prueba del sistema ni los ejemplos que se usan en el pedido al modelo.

**Las etiquetas del dataset se elaboraron con ayuda de IA y no cuentan con revisión humana.** El equipo dejó esa revisión fuera del alcance. Por eso las cifras de este capítulo miden el **acuerdo con esas etiquetas**, no un acierto validado por expertos del área de TI. La herramienta para revisarlas existe (`python -m ml.review_dataset`), pero no se usó.

### 3.2 Procedimiento

- Gemini y las reglas se compararon **sobre las mismas solicitudes**: solo las que ambos respondieron (193 de 200).
- La prioridad de cada clasificador se calculó con la matriz inicial de la FISI a partir de su impacto y su urgencia sugeridos.
- Métricas por campo:
  - exactitud, precisión, recall y F1, en promedio macro y ponderado;
  - matrices de confusión;
  - latencia (media, P50, P95 y P99), tokens y fallas por tipo.
- Las filas 1 a 100 se usaron para analizar errores. Las filas 101 a 200 quedaron reservadas para validar cualquier cambio de instrucciones.
- La evaluación es reanudable y guarda cada respuesta (`ml/results/`): se puede recalcular sin gastar cuota (`python -m ml.recalculate`).
- Una sola corrida por variante, el 07/12/2026.

## 4. Resultados experimentales

### 4.1 Disponibilidad y costo (200 solicitudes)

| Indicador | Gemini |
|---|---|
| Respondidas | 193 de 200 (96,5 %) |
| Fallas | 7: 6 errores del servidor de Google y 1 tiempo agotado; ninguna por cuota |
| Latencia media / P50 / P95 / P99 | 3,7 s / 3,1 s / 8,5 s / 9,3 s (límite configurado: 10 s) |
| Tokens por solicitud | unos 452 |

En el sistema, esas 7 fallas habrían ido al respaldo por reglas (fuente: `modelo_v2.md`).

### 4.2 Comparación de Gemini contra las reglas (193 solicitudes)

| Campo | Exactitud reglas | Exactitud Gemini | F1 macro reglas | F1 macro Gemini |
|---|---|---|---|---|
| Categoría | 52,8 % | **89,6 %** | 0,518 | **0,869** |
| Prioridad (por la matriz) | 33,7 % | **69,9 %** | 0,226 | **0,700** |
| Impacto | 46,6 % | **74,6 %** | 0,380 | **0,704** |
| Urgencia | 40,9 % | **79,8 %** | 0,271 | **0,794** |

Fuente: `modelo_v2.md` y `evaluacion_gemini.md`.

### 4.3 Matrices de confusión

Filas: etiqueta del dataset. Columnas: lo que predijo el clasificador. Fuente: `modelo_v2.md`.

**Categoría, reglas:**

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | **28** | 0 | 0 | 1 | 0 | 4 |
| HARDWARE | 0 | **14** | 0 | 0 | 0 | 27 |
| SOFTWARE | 0 | 0 | **19** | 1 | 0 | 17 |
| ACCESOS | 1 | 1 | 1 | **18** | 1 | 10 |
| SEGURIDAD | 1 | 0 | 2 | 7 | **2** | 13 |
| OTROS | 0 | 3 | 1 | 0 | 0 | **21** |

**Categoría, Gemini:**

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | **32** | 1 | 0 | 0 | 0 | 0 |
| HARDWARE | 0 | **41** | 0 | 0 | 0 | 0 |
| SOFTWARE | 0 | 0 | **37** | 0 | 0 | 0 |
| ACCESOS | 1 | 1 | 0 | **30** | 0 | 0 |
| SEGURIDAD | 0 | 0 | 0 | 0 | **25** | 0 |
| OTROS | 1 | 13 | 2 | 1 | 0 | **8** |

**Prioridad (por la matriz), reglas:**

| Real \ Predicha | BAJA | MEDIA | ALTA | CRÍTICA |
|---|---|---|---|---|
| BAJA | **0** | 25 | 7 | 0 |
| MEDIA | 0 | **36** | 20 | 0 |
| ALTA | 0 | 46 | **27** | 1 |
| CRÍTICA | 0 | 16 | 13 | **2** |

**Prioridad (por la matriz), Gemini:**

| Real \ Predicha | BAJA | MEDIA | ALTA | CRÍTICA |
|---|---|---|---|---|
| BAJA | **23** | 5 | 4 | 0 |
| MEDIA | 8 | **35** | 13 | 0 |
| ALTA | 1 | 7 | **54** | 12 |
| CRÍTICA | 0 | 0 | 8 | **23** |

**Lectura:**

- **Gemini mejora en todos los campos.** La mayor diferencia está en la categoría: 37 puntos.
- **Seguridad.** Gemini reconoció los 25 incidentes que respondió (precisión y recall de 1,0). Las reglas reconocieron 2 de esos mismos 25 y mandaron 13 a OTROS.
- **Punto débil de Gemini: OTROS.** Acertó 8 de 25 y llevó 13 a HARDWARE. Son pedidos de servicio que mencionan un equipo (por ejemplo, «traslado de equipos de oficina»). El modelo los clasifica por el objeto que se menciona, no por lo que se pide.
- **Las reglas tienden a OTROS.** Cuando no encuentran una palabra clave, caen en esa clase: 92 de 193 casos. Por eso su recall en OTROS es alto (0,84) y su precisión baja (0,23).
- **La prioridad acierta menos que la categoría.** Combina dos sugerencias: un error en el impacto o en la urgencia basta para cambiarla. Los errores de Gemini quedan casi siempre en una clase vecina (ALTA ↔ CRÍTICA, MEDIA ↔ ALTA). Las reglas nunca predijeron BAJA.

### 4.4 Validación de cambios en las instrucciones (filas 101 a 200)

Con los errores de las filas 1 a 100 se escribieron unas instrucciones candidatas (v2). Precisan qué es cada categoría sin citar casos y se guardaron en un commit antes de medirlas. Resultados sobre las 88 solicitudes que respondieron todas las variantes (fuente: `modelo_v2_validacion.md`):

| Campo | Instrucciones en uso | v2 | Con 6 ejemplos |
|---|---|---|---|
| Categoría (exactitud) | 88,6 % | 94,3 % | 88,6 % |
| Prioridad | 71,6 % | 63,6 % | 65,9 % |
| OTROS reconocidos | 1 de 9 | 8 de 9 | 2 de 9 |
| Tokens por solicitud | 452 | 539 | 786 |

Con la prueba de McNemar sobre los mismos casos, **ninguna diferencia es significativa al 5 %**:
- en categoría, v2 mejora 8 casos y empeora 3 (p = 0,23);
- en prioridad, mejora 4 y empeora 11 (p = 0,12).

**Decisión (D-87): no se cambiaron las instrucciones en uso.** La mejora no está probada, la prioridad bajó y el criterio de OTROS de v2 sale de etiquetas sin revisión humana. Los ejemplos tampoco mejoraron nada medible, gastan 74 % más tokens y perdieron un incidente de seguridad.

Gemini no es determinista: entre dos corridas, la urgencia cambió en 8 de 88 casos sin que se tocara nada relacionado con ella.

## 5. Riesgo encontrado: seguridad cuando Gemini falla (D-89)

Si Gemini falla, las reglas solo reconocen seguridad con cinco palabras: «phishing», «credenciales», «virus», «malware» y «sospechoso». Si las 200 solicitudes cayeran al respaldo, **26 de los 28 incidentes de seguridad** se asignarían sin revisión humana. Pasó en la evaluación con un caso real: «Computadora se mueve sola».

La propuesta D-89 es que todo ticket clasificado por respaldo pida revisión del administrador. Con Gemini sano afectaría a un 3,5 % de los tickets (fuente: `docs/propuestas/d89_respaldo_con_revision.md`).

**Estado:** el equipo la aprobó el 09/12/2026 y es regla del sistema (RN-04, D-110): `FALLBACK_REQUIRES_REVIEW` viene encendida. Las pruebas cubren la regla y el interruptor de emergencia (`false`).

## 6. Resultados de rendimiento (operativos locales)

Mediciones en un equipo local (Ryzen 7 5700X, 32 GB, PostgreSQL 16, clasificación por reglas). **No son tiempos del servidor de Azure**, que tiene 2 vCPU y 1 GiB. No se hizo carga contra el servidor: requiere la autorización del equipo.

| Escenario | Resultado | Fuente |
|---|---|---|
| 100 usuarios mezclados, 3 minutos | 5 993 pedidos, 1 fallo (conexión cortada), P95 de 45 ms | `carga.md` |
| 50 usuarios con 1 000 tickets | Sin fallos, P95 de 130 ms | `pruebas_rendimiento.md` |
| 50 usuarios con 10 000 tickets | Sin fallos, P95 de 950 ms; el cuello de botella son las listas sin paginar | `pruebas_rendimiento.md` |
| Panel con 50 administradores y 10 000 tickets | Sin fallos, P95 de 240 ms; la optimización (D-88) bajó un 30 % el tiempo en la base | `rendimiento_panel.md` |
| Memoria de la web | Unos 125 MB sostenidos; picos de 446 MB por inicios de sesión simultáneos (argon2 reserva 64 MiB por cada uno) | `rendimiento_panel.md` |

**Hallazgo:** con 100 usuarios la cola de trabajos se atrasa (400 pendientes al terminar), porque el worker procesa unos 4 trabajos por segundo. El registro no se afecta, pero la clasificación llega tarde.

## 7. Observabilidad

### 7.1 Panel de monitoreo

El panel `/monitoreo` es solo para administradores. Muestra:
- tickets por estado, prioridad y categoría, y registrados y cerrados por día;
- cumplimiento de plazos, reaperturas y tiempos hasta la primera atención y hasta el cierre;
- alertas activas (worker caído, escalados, plazos vencidos, clasificaciones por revisar);
- para la IA: clasificaciones por proveedor, tasa de éxito, respaldos por motivo, errores por cuota, latencia P50/P95/P99, tokens y los últimos errores con su `correlation_id`.

Todo se puede filtrar por fecha, prioridad y categoría, y exportar en CSV con las fórmulas neutralizadas. Cada administrador ve solo su facultad; el superadministrador elige una o todas (C-10). Las cifras salen de consultas a la base, y las pruebas las comparan con consultas directas (CP-17).

### 7.2 Resultados operativos locales

**08/12/2026, revisión final.** Copia local con `seed --demo` (FISI y FCF) y 3 tickets sintéticos clasificados por el worker. Capturas en `capturas_integrante_c/`.

| Ticket | Qué pasó | Resultado |
|---|---|---|
| TRZ-0048 «Sin internet en el laboratorio 3» | Gemini real | Redes, área completa, urgencia alta → **crítica**; 1830 ms, 575 tokens |
| TRZ-0049 «No imprime la impresora de secretaría» | Gemini real | Clasificado en 1435 ms, 546 tokens |
| TRZ-0050 «Proyector del aula 105 sin imagen» | Clave de Gemini inválida a propósito | `CLASSIFICATION_FALLBACK` («el proveedor devolvió un error»); clasificado por reglas como Hardware → alta, y asignado |

El panel reflejó las 3 llamadas medidas, la tasa de éxito de 67 % y el respaldo con su motivo y su correlación. Son 3 llamadas: prueban que la medición funciona de punta a punta, no son estadística de uso.

**Defecto encontrado en la revisión y corregido:** el gráfico «Registrados y cerrados por día» del administrador sumaba los tickets de todas las facultades. Con los datos de demostración mostraba 47 en vez de 40. Lo cubre una prueba nueva (`test_c10_la_serie_por_dia_solo_cuenta_la_facultad_elegida`).

**07/12/2026 (histórico).** Flujo completo con 2 tickets sintéticos: Gemini clasificó uno en 4 915 ms y el otro cayó a reglas por tiempo agotado. El mismo `correlation_id` apareció en la bitácora y en el registro. El panel, la API y el CSV coincidieron (fuente: `flujo_observabilidad/resumen.md`).

### 7.3 Sentry

Sentry está configurado en la web, el worker y el bot, y solo se activa si hay `SENTRY_DSN`. Antes de enviar, `scrub` quita el texto de la excepción, las variables, la consulta, el cuerpo del pedido, el usuario, los extras y el rastro.

El 08/12/2026 se probó con un proyecto real (`traza-pruebas`). Se provocó un error en cada proceso, con datos personales y claves inventados. Llegaron los 3 eventos con el tipo de error, el archivo y la línea, y **ninguno de los datos inventados**: Sentry muestra «(No error message)» (fuente: `prueba_observabilidad.md`, sección C; captura 08).

El 09/12 se repitió en el servidor, con el proyecto `traza-servidor` y el entorno «pruebas»: llegaron los 3 eventos y ninguno contenía los señuelos (correos, claves ni textos), ni variables, cuerpo, cookies, cabeceras o IP (`validacion_operativa.md`).

### 7.4 Operativo en el servidor

El 08/12/2026 a las 23:39 se leyó el panel del servidor como administrador de la FISI, sin cambiar nada (`validacion_operativa.md`, paso 8b; capturas 11 y 12). Había 14 tickets de prueba del equipo.

Al 09/12 el panel del servidor contaba 9 llamadas medidas a Gemini. Dos de ellas son **simulacros de falla**, no lentitud del modelo: TRZ-0009 (simulacro «Gemini sin respuesta» del 08/12, `pruebas_de_fallos.md`) y TRZ-0014 (paso 5 de la validación). En los dos se cortó Gemini a propósito, la llamada agotó los 10 s y el ticket se clasificó por reglas. El panel mezcla esas llamadas fallidas en la latencia y en el promedio de tokens (`observabilidad_ia.md`), así que para medir a Gemini se separan:

| Indicador | Llamadas reales en el servidor (7) | Evaluación controlada (193) |
|---|---|---|
| Tiempos agotados | 0 | 1 de 200 |
| Latencia media | 3 985 ms | 3 707 ms |
| Mediana · máxima | 3 022 · 6 999 ms | 3,1 s · — |
| Tokens por llamada | unos 481 | unos 452 |

Fuente: registro del servidor revisado por Johan el 09/12 (pasos 2 y 3). La media y los tokens cuadran con el panel: 9 llamadas con media de 5 367 ms y 3 370 tokens, menos los 2 simulacros de unos 10,2 s cada uno, dan 3 983 ms y 481 tokens en las 7 reales. Con 7 llamadas no se puede afirmar que Azure sea más lento o más rápido que la evaluación: las cifras son del mismo orden.

El panel y su CSV coincidieron en todas las cifras y con todos los filtros, y un administrador de la FISI recibió 403 al pedir otra facultad. Además, un ticket sintético (TRZ-0015) recorrió el ciclo completo en el servidor: Gemini lo clasificó como crítico en unos 1,9 s con 497 tokens, se asignó solo, el técnico propuso la solución y el solicitante lo cerró; el panel pasó de 8 a 9 llamadas medidas (pasos 1, 4 y 9, capturas 13 y 14). Johan hizo el respaldo simulado (TRZ-0014 se clasificó por reglas y no se perdió) y comprobó que el `correlation_id` del registro es el mismo de los eventos de la bitácora. Sentry del servidor recibió los 3 errores de prueba (web, worker y bot) sin ninguno de los datos señuelo (sección 7.3).

## 8. Seguridad

| Control | Resultado | Fuente |
|---|---|---|
| Permisos por objeto y por facultad | 39 de 39 comprobaciones de control de acceso correctas (copia local): un solicitante no ve tickets ajenos, un admin no ve otra facultad, y técnicos y solicitantes reciben 403 en las páginas de administración | `zap/control_acceso_local.md` |
| Escaneo base de ZAP en el servidor (pasivo, sin sesión) | 0 altas, 2 medias (falta de token anti-CSRF y de `Content-Security-Policy`), 3 informativas | `zap/README.md` |
| ZAP con sesión de 4 roles y escaneo activo (solo en una copia local) | Sin altas confirmadas: Path Traversal y SQL Injection se verificaron a mano como falsos positivos. Medias reales: CSRF (S-1) y CSP (S-2). Baja: una copia de la cookie hecha antes de salir sigue valiendo hasta que vence (S-3) | `zap/autenticado.md`, captura 09 |
| CSRF en la pantalla de reglas | Token por sesión comparado con `hmac.compare_digest`; sin token, con uno inventado o con el de otra sesión, 403 y no se guarda nada | D-106, `test_rules_page.py` |
| Privacidad hacia Gemini y Sentry | Pruebas con señuelos: correos, teléfonos, claves y texto del ticket no salen | `test_rn14_…`, `test_monitoring.py` |
| Inyección en CSV | Los valores que empiezan con `=`, `+`, `-` o `@` salen con `'` delante | `export_service.safe_cell` |

El escaneo activo nunca se corrió contra el servidor compartido.

## 9. Limitaciones

- **Etiquetas sin revisión humana.** Son sintéticas y se elaboraron con ayuda de IA; las métricas miden el acuerdo con ellas.
- **Textos idealizados.** Las solicitudes del dataset son cortas y limpias; las reales tendrán faltas, mezclas de problemas y menos contexto.
- **Poca repetición.** Hay una sola corrida por variante y Gemini no es determinista. Con 9 a 22 casos por clase en la validación, un solo error mueve el recall entre 5 y 11 puntos.
- **Criterio sin resolver (TRZ-0004).** No está decidido si «varias personas sin acceso a un sistema» es SOFTWARE o ACCESOS: la especificación y el dataset no coinciden. Lo decide el equipo.
- **Latencias.** Las de la evaluación dependen de la carga de Google en ese momento y no son tiempos del sistema en uso.
- **Rendimiento y escaneo activo.** Se midieron en un equipo local, no en el servidor.
- **Sin piloto.** El equipo lo reemplazó por la exposición (D-104), así que no hay cifras de usuarios reales.
- **Riesgo D-89 abierto.** Mientras el equipo no decida, un incidente de seguridad que cae al respaldo puede asignarse sin revisión.
- **Formularios sin CSRF.** Solo `/admin/reglas` tiene token anti-CSRF; el resto queda como propuesta (S-1).

## 10. Trabajo futuro

1. Avisar al administrador por Telegram cuando un ticket queda en revisión por el respaldo (hoy solo se ve en el panel y la bandeja; D-110).
2. Revisar las etiquetas con personas del área de TI y recalcular sin gastar cuota (`python -m ml.recalculate`).
3. Medir con tickets reales en el servidor y compararlos con la evaluación controlada.
4. Extender el token anti-CSRF a los demás formularios y publicar una CSP (`docs/propuestas/seguridad_csrf_csp.md`).
5. Paginar las listas de tickets y hacer que el worker no espere cuando la cola está llena.
