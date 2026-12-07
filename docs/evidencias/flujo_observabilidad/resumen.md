# Flujo de observabilidad de la IA (ejecución local)

Generado por `scripts/observabilidad/verificar_flujo.py` el 07/12/2026 16:05 (hora de Lima), en una base desechable de este equipo. **No son métricas del servidor** ni de la evaluación de 200 casos: son 2 tickets sintéticos.

| Comprobación | Resultado |
|---|---|
| Gemini clasificó el primer ticket | Sí |
| Quedaron latencia y tokens | Sí |
| El segundo cayó a reglas por tiempo | Sí |
| Un mismo correlation_id en eventos y log | Sí |
| El panel muestra la sección de Gemini | Sí |
| La API cuenta 1 respuesta y 1 respaldo | Sí |
| El CSV trae los tokens | Sí |

| Ticket | Caso | Proveedor usado | correlation_id |
|---|---|---|---|
| TRZ-0006 | gemini | gemini | `d479f48b-6ec8-4820-9efe-74ba0c42bd45` |
| TRZ-0007 | respaldo | rules | `b9467aaa-a2bd-4828-9d63-eab7b6b9f108` |

Llamada a Gemini: 4915 ms, 402 tokens de entrada, 72 de salida, modelo `gemini-3.5-flash-lite`.

Detalle en `tickets.json` (eventos y líneas del worker), `metricas_ia.json` y `panel.csv`.
