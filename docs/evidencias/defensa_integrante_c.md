# Guía para defender el frente de IA y monitoreo

Fabrizio (`FABROX-debug`), integrante C. Estado detallado en `cumplimiento_integrante_c.md`.

## Rastro en el repositorio

| Entrega | Contenido |
|---|---|
| PR #18 | Gemini como clasificador, panel `/monitoreo`, logs JSON |
| PR #20 | Redacción con Gemini y evidencia de la prueba real |
| PR #21 | Observabilidad de la IA: latencia, tokens, filtros y CSV |
| PR #22 | Evaluación de 200 casos, auditoría, privacidad de Sentry, panel optimizado |
| PR #24 | Herramienta de revisión de etiquetas, validación de Sentry, D-89, piloto |
| PR #30 y #34 | Reglas por facultad (`rules_service`, `/admin/reglas`), selector de facultad del panel, ZAP, Sentry real y capítulo del informe |

```powershell
git log --no-merges --author=Fabrizio --oneline
```

## Demostración en 4 minutos

| Paso | Qué mostrar | Frase clave |
|---|---|---|
| 1 | Registrar «Laboratorio sin internet» | La IA sugiere; la matriz decide la prioridad |
| 2 | Bitácora del ticket | Proveedor, latencia, tokens y `correlation_id` |
| 3 | Gemini caído (`simular_fallo.sh gemini on`) | Se clasifica con reglas y no se pierde |
| 4 | `/monitoreo` y exportar CSV | Las cifras salen de consultas a la base (CP-17) |
| 5 | `python scripts/sentry/validar.py` | A Sentry llega dónde falló, nunca datos de personas |

## Preguntas probables

| Pregunta | Respuesta corta | Dónde se comprueba |
|---|---|---|
| ¿Qué tan bien clasifica? | 89,6 % de categoría contra 52,8 % de las reglas en 193 casos. **Preliminar**: etiquetas sintéticas sin revisión humana | `modelo_v2.md` |
| ¿Por qué no usaron las instrucciones v2 si daban 94,3 %? | La mejora no es significativa con 88 casos (McNemar, p = 0,23) y la prioridad bajó | D-87 |
| ¿Sirvieron los ejemplos del administrador? | No de forma medible, y gastan 74 % más tokens | `modelo_v2_validacion.md` |
| ¿Qué pasa si Gemini falla? | Reglas y `CLASSIFICATION_FALLBACK`. Con un riesgo conocido en seguridad | CP-06, CP-24, D-89 |
| ¿Mandan datos personales a Google o a Sentry? | A Gemini solo título, descripción y ubicación, con correos y teléfonos enmascarados; a Sentry, tipo y línea del error | `test_rn14_…`, `test_monitoring.py` |
| ¿Cómo aseguran que el panel no inventa cifras? | Se comparan con consultas directas | `test_cp17_…` |
| ¿Cuánto aguanta? | 50 administradores con 10 000 tickets sin errores, en un equipo local | `rendimiento_panel.md` |
| ¿Qué optimizaste? | Una unión innecesaria con `tickets` y un conteo repetido: 102 → 72 ms en la base | D-88 |
| ¿Probaron Sentry de verdad? | Sí, el 08/12 con un proyecto de pruebas: llegaron 3 de 3 errores y ninguno de los datos inventados | `prueba_observabilidad.md`, sección C |
| ¿Qué falta? | El piloto y la decisión sobre D-89. La revisión humana de etiquetas quedó fuera de alcance | Checklist |

## Qué no afirmar

- Que las etiquetas están validadas por el equipo.
- Que las latencias de la evaluación son de producción.
- Que el servidor ya envía errores a Sentry: la prueba real fue con un proyecto de pruebas desde este equipo.
