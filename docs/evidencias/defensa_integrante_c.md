# Guía para defender el frente de IA y monitoreo

Fabrizio Huaytalla (`FABROX-debug`), integrante C. Estado detallado en `cumplimiento_integrante_c.md`; capítulo del informe en `docs/informe/capitulo_ia_metricas.md`; capturas en `capturas_integrante_c/`.

## 1. Evidencias de mis contribuciones en GitHub

Ocho pull requests unidos a `main` y 47 commits propios (sin contar uniones) al 08/12/2026:

| PR | Contenido |
|---|---|
| #18 | Gemini como clasificador detrás de un adaptador, panel `/monitoreo`, logs JSON |
| #20 | Redacción de mensajes con Gemini y evidencia de la prueba real |
| #21 | Observabilidad de la IA: latencia, tokens, respaldos, filtros y CSV |
| #22 | Evaluación con 200 casos, auditoría del dataset, privacidad de Sentry, panel optimizado |
| #24 | Herramienta de revisión de etiquetas, validación de Sentry, riesgo D-89 |
| #30 | `rules_service`: matriz y plazos por facultad (C-7, parte 1) |
| #34 | Pantalla `/admin/reglas`, selector de facultad del panel, ZAP base, Sentry real (C-7 parte 2 y C-10) |
| #36 | CSRF en reglas, versión de reglas en la bitácora, D-89 detrás de una opción, ZAP con sesión, prueba con dos facultades |

Además revisé y uní el PR #35 de Johan (plazos por facultad en el worker, D-105).

Para mostrarlo en vivo:

```powershell
git log origin/main --no-merges --author=Fabrizio --oneline
gh pr list --repo JohnDoe0902/TRAZA --state merged --author FABROX-debug
```

## 2. Guion de exposición (5 minutos)

| Tiempo | Qué digo | Qué muestro |
|---|---|---|
| 0:00–0:40 | «Mi parte es la clasificación con IA y el monitoreo. La IA **sugiere** categoría, impacto y urgencia; la **prioridad la decide una tabla** que cada facultad controla. Así la prioridad es explicable aunque el modelo se equivoque.» | Diagrama del flujo (capítulo, 2.1) |
| 0:40–1:40 | «Al registrar un ticket no se espera a la IA: se guarda y un worker lo clasifica después. Si Gemini falla, clasifican las reglas y queda constancia.» | Captura 05 (Gemini) y captura 06 (respaldo), o la demo en vivo |
| 1:40–2:40 | «Lo medimos: con 193 solicitudes, Gemini acierta 89,6 % de la categoría y las reglas 52,8 %. Ojo: las etiquetas se hicieron con ayuda de IA y no tienen revisión humana; es acuerdo con esas etiquetas.» | Matriz de confusión (capítulo, 4.3) |
| 2:40–3:30 | «Encontré un riesgo: si Gemini cae, las reglas reconocen 2 de 28 incidentes de seguridad. Lo dejé corregido detrás de una opción apagada, porque cambiar esa regla lo decide el equipo.» | D-89, `FALLBACK_REQUIRES_REVIEW` |
| 3:30–4:20 | «El panel muestra la atención y la IA: latencia, respaldos, cuota, por facultad. Las cifras salen de consultas a la base y las pruebas las comparan.» | `/monitoreo` o captura 01 y 07 |
| 4:20–5:00 | «Seguridad y calidad: 1033 pruebas locales, 97 % de cobertura; ZAP con sesión sin hallazgos altos confirmados; Sentry recibe errores sin datos personales.» | Capturas 08, 09 y 10 |

## 3. Demostración paso a paso

### 3.1 En el servidor (si hay internet y Gemini responde)

1. Entrar como solicitante y registrar «Sin internet en el laboratorio 3: ninguna PC tiene red y la clase no puede empezar».
2. Entrar como admin y abrir el ticket: en unos segundos aparece la clasificación de Gemini y en la bitácora «Clasificación automática». Con este mismo texto, en la prueba local salió Redes, área completa, urgencia alta → crítica (captura 05); en vivo puede variar, porque el modelo no es determinista.
3. Abrir `/admin/reglas`: «esta tabla decide la prioridad». Mostrar el historial de versiones. **No guardar cambios en el servidor durante la exposición.**
4. Abrir `/monitoreo`: tarjetas, alertas, gráficos, sección «Inteligencia artificial en uso» y «Exportar CSV».
5. Mostrar la captura 08 (Sentry) y la 09 (ZAP). No se provoca ningún fallo en el servidor en vivo.

### 3.2 Alternativa local (si falla internet, Gemini o el servidor)

Todo funciona sin internet salvo los gráficos de Chart.js (vienen de un CDN): sin red se ven las cifras y no los gráficos. Por eso conviene tener abiertas las capturas.

1. Antes de la exposición, con la base local preparada (`seed --demo`), dejar corriendo:
   ```powershell
   uvicorn backend.main:app --port 8000
   python -m backend.workers.process_outbox
   ```
   con `CLASSIFIER_PROVIDER=mock` en esa consola si no hay internet.
2. Registrar un ticket como `solicitante1@traza.test`: el worker lo clasifica con el simulador. Explicar que en producción lo hace Gemini y mostrar la captura 05.
3. Para el respaldo, mostrar la captura 06 (TRZ-0050). Para repetirlo en vivo con internet, iniciar el worker con `CLASSIFIER_PROVIDER=gemini` y una clave inválida: Gemini rechaza el pedido y el ticket se clasifica con reglas.
4. `/monitoreo` y `/admin/reglas` como en 3.1. En local sí se puede guardar una regla y mostrar la versión nueva en el historial.
5. Si tampoco hay equipo disponible: recorrer `capturas_integrante_c/README.md` en orden.

## 4. Preguntas probables del profesor

| Pregunta | Respuesta fundamentada | Dónde se comprueba |
|---|---|---|
| ¿Qué tan bien clasifica? | 89,6 % de categoría contra 52,8 % de las reglas, en las 193 solicitudes que ambos respondieron. Es acuerdo con etiquetas hechas con ayuda de IA y sin revisión humana | `modelo_v2.md`, capítulo 4 |
| ¿Por qué la IA no decide la prioridad? | Porque se equivoca de formas impredecibles y no es determinista: la urgencia cambió en 8 de 88 casos entre dos corridas. Una tabla fija da prioridades explicables y auditables, con su versión en la bitácora | RN-04, D-101, D-106 |
| ¿En qué se equivoca más Gemini? | En OTROS: 8 de 25; 13 los llevó a HARDWARE porque mencionan un equipo | Matriz de confusión |
| ¿Por qué no usaron las instrucciones v2 si daban 94,3 %? | La mejora no es significativa con 88 casos (McNemar, p = 0,23) y la prioridad bajó | D-87 |
| ¿Sirvieron los ejemplos del administrador? | No de forma medible, y gastan 74 % más tokens | `modelo_v2_validacion.md` |
| ¿Qué pasa si Gemini falla? | Clasifican las reglas, queda `CLASSIFICATION_FALLBACK` y el ticket no se pierde. Probado en real el 08/12 en local (TRZ-0050) | CP-06, CP-24, captura 06 |
| ¿Y si el que falla es un incidente de seguridad? | Es el riesgo D-89: las reglas reconocen pocos. La corrección está lista detrás de `FALLBACK_REQUIRES_REVIEW`, apagada hasta que el equipo decida | `d89_respaldo_con_revision.md` |
| ¿Mandan datos personales a Google o a Sentry? | A Gemini solo título, descripción y ubicación, con correos y teléfonos enmascarados; a Sentry, tipo de error, archivo y línea | `test_rn14_…`, `test_monitoring.py`, captura 08 |
| ¿Cómo saben que el panel no inventa cifras? | Las pruebas comparan cada cifra con una consulta directa. En la revisión final encontré y corregí que la serie diaria sumaba otras facultades | CP-17, `test_dashboard_units.py` |
| ¿Un admin puede ver otra facultad? | No: 403 en panel, CSV, reglas y tickets; 39 de 39 comprobaciones de acceso | `zap/control_acceso_local.md` |
| ¿Cuánto aguanta? | 50 administradores con 10 000 tickets sin errores, P95 240 ms, en un equipo local (no en Azure) | `rendimiento_panel.md` |
| ¿Qué optimizaste? | Una unión innecesaria con `tickets` y un conteo repetido: 102 → 72 ms en la base | D-88 |
| ¿Probaron Sentry de verdad? | Sí, el 08/12 con un proyecto de pruebas: llegaron 3 de 3 errores y ninguno de los datos inventados | `prueba_observabilidad.md` C |
| ¿Hicieron pruebas de seguridad? | ZAP pasivo en el servidor y ZAP activo con sesión en una copia local. Sin altas confirmadas; CSRF y CSP como medias | `zap/autenticado.md` |
| ¿Cuántas pruebas hay y cuáles no corren? | 1033 aprobadas en local; 44 omitidas porque este equipo no tiene Docker. En la CI solo se omiten las 9 de copias, que se corren con Docker | `pruebas_omitidas.md` |

## 5. Justificación de las decisiones de arquitectura

| Decisión | Por qué | Alternativa descartada |
|---|---|---|
| La IA sugiere y la matriz decide | Prioridad explicable, editable por cada facultad y con versión | Que el modelo devuelva la prioridad directamente |
| Cola en la base (`outbox_jobs`) y worker propio | El registro nunca espera a Gemini; sin Redis ni Celery que operar en una VM de 1 GiB | Llamar a Gemini dentro del pedido web |
| Adaptador por proveedor | Cambiar Gemini, OpenAI, reglas o el simulador sin tocar la lógica; las pruebas no llaman a la red | Llamar al SDK desde los servicios |
| Esquema estricto en la respuesta | Una respuesta rara se trata como falla y va al respaldo | Confiar en el texto del modelo |
| Medición en la bitácora (sin tablas nuevas) | La bitácora ya es de solo inserción y lleva `correlation_id` | Una tabla de métricas aparte |
| Cifras del panel por consulta | No pueden desincronizarse de los tickets | Contadores que se actualizan aparte |
| D-89 detrás de una opción apagada | Cambia una regla de negocio: no la cambio sin el equipo | Activarla por mi cuenta |

## 6. Limitaciones reales (decirlas antes de que las pregunten)

- Las etiquetas del dataset se hicieron con ayuda de IA y **no tienen revisión humana**.
- No hay piloto (D-104): no hay cifras de usuarios reales.
- Del servidor hay pocas cifras: 7 llamadas reales a Gemini (media 4 s, ninguna agotó el tiempo) y 2 simulacros de falla, un ticket de prueba de punta a punta (TRZ-0015) y Sentry con 3 eventos sin datos personales. No son estadística de uso.
- El riesgo D-89 sigue abierto hasta que el equipo decida.
- Solo `/admin/reglas` tiene token anti-CSRF; no hay CSP.
- El rendimiento y el ZAP activo se midieron en local, no en Azure.
- Sin internet, el panel muestra las cifras pero no los gráficos.

## 7. Qué no afirmar

- Que las etiquetas están validadas por personas.
- Que las latencias de la evaluación son del sistema en producción.
- Que Gemini en Azure es más lento por los 2 tiempos agotados del panel: los dos fueron simulacros de falla.
- Que hubo piloto con usuarios.
- Que las 9 pruebas de copias con Docker pasan en la versión final: no se han corrido todavía.
