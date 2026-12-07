# Evaluación del clasificador (C-8)

Generado por `python -m ml.evaluate` el 07/12/2026 13:28 (hora de Lima).

- Datos: `ml/data/tickets_v2.csv`, 200 solicitudes evaluadas.
- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. Falta que el equipo las revise: hasta entonces las cifras son preliminares.
- Gemini: **pendiente**, falta `GEMINI_API_KEY`.

## Resultados sobre 200 solicitudes

| Campo | Reglas: exactitud | Reglas: F1 macro |
|---|---|---|
| Categoría | 52.0% | 0.513 |
| Impacto | 45.5% | 0.370 |
| Urgencia | 40.0% | 0.263 |
| Prioridad (matriz) | 34.0% | 0.227 |

## Matriz de confusión de categoría: Reglas

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 28 | 0 | 0 | 1 | 0 | 4 |
| HARDWARE | 0 | 15 | 0 | 0 | 0 | 27 |
| SOFTWARE | 0 | 0 | 20 | 1 | 0 | 18 |
| ACCESOS | 1 | 1 | 1 | 18 | 1 | 11 |
| SEGURIDAD | 2 | 0 | 2 | 7 | 2 | 15 |
| OTROS | 0 | 3 | 1 | 0 | 0 | 21 |
