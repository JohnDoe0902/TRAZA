# Evaluación del clasificador (C-8)

Generado por `python -m ml.evaluate` el 07/12/2026 15:22 (hora de Lima). Es una evaluación controlada: no son cifras de uso del sistema.

- Datos: `ml/data/tickets_v2.csv` (sha256 `9e78cb0a9797`), 200 solicitudes evaluadas (filas 1 a 200 en el orden intercalado) y 193 comparadas: las que todos los clasificadores respondieron.
- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. **No tienen revisión humana**: el equipo la dejó fuera del alcance (08/12). Las cifras miden el acuerdo con esas etiquetas, no un acierto validado por expertos. La herramienta (`python -m ml.review_dataset`) queda para quien quiera hacerla.
- Modelo de Gemini: `gemini-3.5-flash-lite`.

## Ejecución

| Clasificador | Respondidas | Tasa de éxito | Sin pedir | Latencia media / P50 / P95 / P99 (ms) | Pedidos nuevos | Tokens | Se detuvo |
|---|---|---|---|---|---|---|---|
| Reglas | 200 de 200 | 100.0% | 0 | 0 / 0 / 0 / 0 | — | — | no |
| Gemini | 193 de 200 | 96.5% | 0 | 3707 / 3064 / 8493 / 9310 | 100 (+100 reanudadas) | 45212 en 100 filas | no |

Fallas (en el sistema habrían ido al respaldo por reglas):

| Clasificador | Fallas | Por tipo | Excepción |
|---|---|---|---|
| Gemini | 7 | error del servidor ×6, tiempo agotado ×1 | `InternalServerError` ×6, `TimeoutError` ×1 |

## Resultados sobre 193 solicitudes

| Campo | Clasificador | Exactitud | Precisión macro | Recall macro | F1 macro | F1 ponderado |
|---|---|---|---|---|---|---|
| Categoría | Reglas | 52.8% | 0.683 | 0.531 | 0.518 | 0.540 |
| Categoría | Gemini | 89.6% | 0.932 | 0.871 | 0.869 | 0.880 |
| Prioridad (matriz) | Reglas | 33.7% | 0.341 | 0.268 | 0.226 | 0.282 |
| Prioridad (matriz) | Gemini | 69.9% | 0.701 | 0.704 | 0.700 | 0.699 |
| Impacto | Reglas | 46.6% | 0.401 | 0.390 | 0.380 | 0.432 |
| Impacto | Gemini | 74.6% | 0.705 | 0.704 | 0.704 | 0.745 |
| Urgencia | Reglas | 40.9% | 0.405 | 0.385 | 0.271 | 0.285 |
| Urgencia | Gemini | 79.8% | 0.809 | 0.794 | 0.794 | 0.795 |

## Categoría por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 0.667 | 0.562 | 0.610 | 32 |
| HARDWARE | 0.778 | 0.341 | 0.475 | 41 |
| OTROS | 0.228 | 0.840 | 0.359 | 25 |
| REDES | 0.933 | 0.848 | 0.889 | 33 |
| SEGURIDAD | 0.667 | 0.080 | 0.143 | 25 |
| SOFTWARE | 0.826 | 0.514 | 0.633 | 37 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 28 | 0 | 0 | 1 | 0 | 4 |
| HARDWARE | 0 | 14 | 0 | 0 | 0 | 27 |
| SOFTWARE | 0 | 0 | 19 | 1 | 0 | 17 |
| ACCESOS | 1 | 1 | 1 | 18 | 1 | 10 |
| SEGURIDAD | 1 | 0 | 2 | 7 | 2 | 13 |
| OTROS | 0 | 3 | 1 | 0 | 0 | 21 |

## Categoría por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 0.968 | 0.938 | 0.952 | 32 |
| HARDWARE | 0.732 | 1.000 | 0.845 | 41 |
| OTROS | 1.000 | 0.320 | 0.485 | 25 |
| REDES | 0.941 | 0.970 | 0.955 | 33 |
| SEGURIDAD | 1.000 | 1.000 | 1.000 | 25 |
| SOFTWARE | 0.949 | 1.000 | 0.974 | 37 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 32 | 1 | 0 | 0 | 0 | 0 |
| HARDWARE | 0 | 41 | 0 | 0 | 0 | 0 |
| SOFTWARE | 0 | 0 | 37 | 0 | 0 | 0 |
| ACCESOS | 1 | 1 | 0 | 30 | 0 | 0 |
| SEGURIDAD | 0 | 0 | 0 | 0 | 25 | 0 |
| OTROS | 1 | 13 | 2 | 1 | 0 | 8 |

## Prioridad (matriz) por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.403 | 0.365 | 0.383 | 74 |
| BAJA | 0.000 | 0.000 | 0.000 | 32 |
| CRITICA | 0.667 | 0.065 | 0.118 | 31 |
| MEDIA | 0.293 | 0.643 | 0.402 | 56 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 0 | 25 | 7 | 0 |
| MEDIA | 0 | 36 | 20 | 0 |
| ALTA | 0 | 46 | 27 | 1 |
| CRITICA | 0 | 16 | 13 | 2 |

## Prioridad (matriz) por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.684 | 0.730 | 0.706 | 74 |
| BAJA | 0.719 | 0.719 | 0.719 | 32 |
| CRITICA | 0.657 | 0.742 | 0.697 | 31 |
| MEDIA | 0.745 | 0.625 | 0.680 | 56 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 23 | 5 | 4 | 0 |
| MEDIA | 8 | 35 | 13 | 0 |
| ALTA | 1 | 7 | 54 | 12 |
| CRITICA | 0 | 0 | 8 | 23 |
