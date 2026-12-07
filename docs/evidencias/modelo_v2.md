# Evaluación del clasificador (C-8)

Generado por `python -m ml.evaluate` el 07/12/2026 14:34 (hora de Lima). Es una evaluación controlada: no son cifras de uso del sistema.

- Datos: `ml/data/tickets_v2.csv` (sha256 `9e78cb0a9797`), 100 solicitudes evaluadas y 97 comparadas.
- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. Falta que el equipo las revise: hasta entonces las cifras son preliminares.
- Modelo de Gemini: `gemini-3.5-flash-lite`.

## Ejecución

| Clasificador | Respondidas | Errores (serían respaldo) | Latencia media / P95 (ms) | Solicitudes | Tokens | Se detuvo |
|---|---|---|---|---|---|---|
| Reglas | 100 de 100 | 0.0% | 0 / 0 | — | — | no |
| Gemini | 97 de 100 | 3.0% (InternalServerError ×2, TimeoutError ×1) | 4201 / 9064 | 100 | 45659 | no |

## Resultados sobre 97 solicitudes

| Campo | Clasificador | Exactitud | Precisión macro | Recall macro | F1 macro | F1 ponderado |
|---|---|---|---|---|---|---|
| Categoría | Reglas | 59.8% | 0.666 | 0.584 | 0.567 | 0.582 |
| Categoría | Gemini | 89.7% | 0.922 | 0.896 | 0.886 | 0.886 |
| Prioridad (matriz) | Reglas | 39.2% | 0.440 | 0.301 | 0.280 | 0.342 |
| Prioridad (matriz) | Gemini | 68.0% | 0.663 | 0.686 | 0.670 | 0.678 |
| Impacto | Reglas | 50.5% | 0.407 | 0.412 | 0.404 | 0.482 |
| Impacto | Gemini | 77.3% | 0.723 | 0.735 | 0.727 | 0.778 |
| Urgencia | Reglas | 40.2% | 0.402 | 0.382 | 0.265 | 0.278 |
| Urgencia | Gemini | 79.4% | 0.794 | 0.787 | 0.788 | 0.792 |

## Categoría por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 0.688 | 0.647 | 0.667 | 17 |
| HARDWARE | 0.778 | 0.438 | 0.560 | 16 |
| OTROS | 0.341 | 0.875 | 0.491 | 16 |
| REDES | 0.941 | 0.941 | 0.941 | 17 |
| SEGURIDAD | 0.500 | 0.071 | 0.125 | 14 |
| SOFTWARE | 0.750 | 0.529 | 0.621 | 17 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 16 | 0 | 0 | 0 | 0 | 1 |
| HARDWARE | 0 | 7 | 0 | 0 | 0 | 9 |
| SOFTWARE | 0 | 0 | 9 | 1 | 0 | 7 |
| ACCESOS | 1 | 0 | 1 | 11 | 1 | 3 |
| SEGURIDAD | 0 | 0 | 2 | 4 | 1 | 7 |
| OTROS | 0 | 2 | 0 | 0 | 0 | 14 |

## Categoría por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 1.000 | 0.941 | 0.970 | 17 |
| HARDWARE | 0.696 | 1.000 | 0.821 | 16 |
| OTROS | 1.000 | 0.438 | 0.609 | 16 |
| REDES | 0.944 | 1.000 | 0.971 | 17 |
| SEGURIDAD | 1.000 | 1.000 | 1.000 | 14 |
| SOFTWARE | 0.895 | 1.000 | 0.944 | 17 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 17 | 0 | 0 | 0 | 0 | 0 |
| HARDWARE | 0 | 16 | 0 | 0 | 0 | 0 |
| SOFTWARE | 0 | 0 | 17 | 0 | 0 | 0 |
| ACCESOS | 1 | 0 | 0 | 16 | 0 | 0 |
| SEGURIDAD | 0 | 0 | 0 | 0 | 14 | 0 |
| OTROS | 0 | 7 | 2 | 0 | 0 | 7 |

## Prioridad (matriz) por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.385 | 0.455 | 0.417 | 33 |
| BAJA | 0.000 | 0.000 | 0.000 | 15 |
| CRITICA | 1.000 | 0.133 | 0.235 | 15 |
| MEDIA | 0.375 | 0.618 | 0.467 | 34 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 0 | 11 | 4 | 0 |
| MEDIA | 0 | 21 | 13 | 0 |
| ALTA | 0 | 18 | 15 | 0 |
| CRITICA | 0 | 6 | 7 | 2 |

## Prioridad (matriz) por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.686 | 0.727 | 0.706 | 33 |
| BAJA | 0.533 | 0.533 | 0.533 | 15 |
| CRITICA | 0.684 | 0.867 | 0.765 | 15 |
| MEDIA | 0.750 | 0.618 | 0.677 | 34 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 8 | 5 | 2 | 0 |
| MEDIA | 6 | 21 | 7 | 0 |
| ALTA | 1 | 2 | 24 | 6 |
| CRITICA | 0 | 0 | 2 | 13 |
