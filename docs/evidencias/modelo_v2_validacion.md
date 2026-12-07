# Validación independiente: instrucciones v2 y ejemplos (C-9)

Generado por `python -m ml.evaluate` el 07/12/2026 15:46 (hora de Lima). Es una evaluación controlada: no son cifras de uso del sistema.

- Datos: `ml/data/tickets_v2.csv` (sha256 `9e78cb0a9797`), 100 solicitudes evaluadas (filas 101 a 200 en el orden intercalado) y 88 comparadas: las que todos los clasificadores respondieron.
- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. Falta que el equipo las revise (`ml/data/revision_humana.csv`): hasta entonces las cifras son preliminares.
- Modelo de Gemini: `gemini-3.5-flash-lite`.
- Ejemplos en el pedido: 6, de un archivo aparte del evaluado.

## Ejecución

| Clasificador | Respondidas | Tasa de éxito | Sin pedir | Latencia media / P50 / P95 / P99 (ms) | Pedidos nuevos | Tokens | Se detuvo |
|---|---|---|---|---|---|---|---|
| Reglas | 100 de 100 | 100.0% | 0 | 0 / 0 / 0 / 0 | — | — | no |
| Gemini | 96 de 100 | 96.0% | 0 | 3214 / 2034 / 7162 / 8040 | 0 (+100 reanudadas) | 45212 en 100 filas | no |
| Gemini instrucciones v2 | 96 de 100 | 96.0% | 0 | 3464 / 2845 / 7860 / 9938 | 100 (+0 reanudadas) | 53859 en 100 filas | no |
| Gemini con ejemplos | 95 de 100 | 95.0% | 0 | 2767 / 2363 / 6414 / 8265 | 100 (+0 reanudadas) | 78595 en 100 filas | no |

Fallas (en el sistema habrían ido al respaldo por reglas):

| Clasificador | Fallas | Por tipo | Excepción |
|---|---|---|---|
| Gemini | 4 | error del servidor ×4 | `InternalServerError` ×4 |
| Gemini instrucciones v2 | 4 | error del servidor ×3, tiempo agotado ×1 | `InternalServerError` ×3, `TimeoutError` ×1 |
| Gemini con ejemplos | 5 | tiempo agotado ×1, error del servidor ×4 | `TimeoutError` ×1, `InternalServerError` ×4 |

## Resultados sobre 88 solicitudes

| Campo | Clasificador | Exactitud | Precisión macro | Recall macro | F1 macro | F1 ponderado |
|---|---|---|---|---|---|---|
| Categoría | Reglas | 45.5% | 0.720 | 0.476 | 0.468 | 0.495 |
| Categoría | Gemini | 88.6% | 0.930 | 0.826 | 0.815 | 0.857 |
| Categoría | Gemini instrucciones v2 | 94.3% | 0.939 | 0.943 | 0.939 | 0.945 |
| Categoría | Gemini con ejemplos | 88.6% | 0.937 | 0.833 | 0.840 | 0.867 |
| Prioridad (matriz) | Reglas | 28.4% | 0.170 | 0.247 | 0.173 | 0.230 |
| Prioridad (matriz) | Gemini | 71.6% | 0.727 | 0.714 | 0.719 | 0.715 |
| Prioridad (matriz) | Gemini instrucciones v2 | 63.6% | 0.632 | 0.626 | 0.626 | 0.639 |
| Prioridad (matriz) | Gemini con ejemplos | 65.9% | 0.666 | 0.637 | 0.648 | 0.659 |
| Impacto | Reglas | 40.9% | 0.391 | 0.359 | 0.325 | 0.353 |
| Impacto | Gemini | 71.6% | 0.687 | 0.683 | 0.683 | 0.708 |
| Impacto | Gemini instrucciones v2 | 71.6% | 0.684 | 0.673 | 0.670 | 0.698 |
| Impacto | Gemini con ejemplos | 75.0% | 0.730 | 0.719 | 0.716 | 0.740 |
| Urgencia | Reglas | 42.0% | 0.408 | 0.395 | 0.288 | 0.297 |
| Urgencia | Gemini | 78.4% | 0.812 | 0.788 | 0.785 | 0.781 |
| Urgencia | Gemini instrucciones v2 | 71.6% | 0.767 | 0.720 | 0.714 | 0.709 |
| Urgencia | Gemini con ejemplos | 73.9% | 0.764 | 0.743 | 0.740 | 0.735 |

## Categoría por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 0.600 | 0.500 | 0.545 | 12 |
| HARDWARE | 0.750 | 0.273 | 0.400 | 22 |
| OTROS | 0.149 | 0.778 | 0.250 | 9 |
| REDES | 0.909 | 0.714 | 0.800 | 14 |
| SEGURIDAD | 1.000 | 0.091 | 0.167 | 11 |
| SOFTWARE | 0.909 | 0.500 | 0.645 | 20 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 10 | 0 | 0 | 1 | 0 | 3 |
| HARDWARE | 0 | 6 | 0 | 0 | 0 | 16 |
| SOFTWARE | 0 | 0 | 10 | 0 | 0 | 10 |
| ACCESOS | 0 | 1 | 0 | 6 | 0 | 5 |
| SEGURIDAD | 1 | 0 | 0 | 3 | 1 | 6 |
| OTROS | 0 | 1 | 1 | 0 | 0 | 7 |

## Categoría por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 0.917 | 0.917 | 0.917 | 12 |
| HARDWARE | 0.733 | 1.000 | 0.846 | 22 |
| OTROS | 1.000 | 0.111 | 0.200 | 9 |
| REDES | 0.929 | 0.929 | 0.929 | 14 |
| SEGURIDAD | 1.000 | 1.000 | 1.000 | 11 |
| SOFTWARE | 1.000 | 1.000 | 1.000 | 20 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 13 | 1 | 0 | 0 | 0 | 0 |
| HARDWARE | 0 | 22 | 0 | 0 | 0 | 0 |
| SOFTWARE | 0 | 0 | 20 | 0 | 0 | 0 |
| ACCESOS | 0 | 1 | 0 | 11 | 0 | 0 |
| SEGURIDAD | 0 | 0 | 0 | 0 | 11 | 0 |
| OTROS | 1 | 6 | 0 | 1 | 0 | 1 |

## Categoría por clase: Gemini instrucciones v2

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 1.000 | 1.000 | 1.000 | 12 |
| HARDWARE | 0.909 | 0.909 | 0.909 | 22 |
| OTROS | 0.727 | 0.889 | 0.800 | 9 |
| REDES | 1.000 | 0.857 | 0.923 | 14 |
| SEGURIDAD | 1.000 | 1.000 | 1.000 | 11 |
| SOFTWARE | 1.000 | 1.000 | 1.000 | 20 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 12 | 1 | 0 | 0 | 0 | 1 |
| HARDWARE | 0 | 20 | 0 | 0 | 0 | 2 |
| SOFTWARE | 0 | 0 | 20 | 0 | 0 | 0 |
| ACCESOS | 0 | 0 | 0 | 12 | 0 | 0 |
| SEGURIDAD | 0 | 0 | 0 | 0 | 11 | 0 |
| OTROS | 0 | 1 | 0 | 0 | 0 | 8 |

## Categoría por clase: Gemini con ejemplos

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ACCESOS | 1.000 | 0.917 | 0.957 | 12 |
| HARDWARE | 0.759 | 1.000 | 0.863 | 22 |
| OTROS | 1.000 | 0.222 | 0.364 | 9 |
| REDES | 1.000 | 1.000 | 1.000 | 14 |
| SEGURIDAD | 1.000 | 0.909 | 0.952 | 11 |
| SOFTWARE | 0.864 | 0.950 | 0.905 | 20 |

Matriz de confusión (categoría, filas = real):

| Real \ Predicha | REDES | HARDWARE | SOFTWARE | ACCESOS | SEGURIDAD | OTROS |
|---|---|---|---|---|---|---|
| REDES | 14 | 0 | 0 | 0 | 0 | 0 |
| HARDWARE | 0 | 22 | 0 | 0 | 0 | 0 |
| SOFTWARE | 0 | 1 | 19 | 0 | 0 | 0 |
| ACCESOS | 0 | 1 | 0 | 11 | 0 | 0 |
| SEGURIDAD | 0 | 0 | 1 | 0 | 10 | 0 |
| OTROS | 0 | 5 | 2 | 0 | 0 | 2 |

## Prioridad (matriz) por clase: Reglas

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.458 | 0.289 | 0.355 | 38 |
| BAJA | 0.000 | 0.000 | 0.000 | 16 |
| CRITICA | 0.000 | 0.000 | 0.000 | 14 |
| MEDIA | 0.222 | 0.700 | 0.337 | 20 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 0 | 13 | 3 | 0 |
| MEDIA | 0 | 14 | 6 | 0 |
| ALTA | 0 | 26 | 11 | 1 |
| CRITICA | 0 | 10 | 4 | 0 |

## Prioridad (matriz) por clase: Gemini

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.683 | 0.737 | 0.709 | 38 |
| BAJA | 0.875 | 0.875 | 0.875 | 16 |
| CRITICA | 0.643 | 0.643 | 0.643 | 14 |
| MEDIA | 0.706 | 0.600 | 0.649 | 20 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 14 | 0 | 2 | 0 |
| MEDIA | 2 | 12 | 6 | 0 |
| ALTA | 0 | 5 | 28 | 5 |
| CRITICA | 0 | 0 | 5 | 9 |

## Prioridad (matriz) por clase: Gemini instrucciones v2

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.694 | 0.658 | 0.676 | 38 |
| BAJA | 0.769 | 0.625 | 0.690 | 16 |
| CRITICA | 0.500 | 0.571 | 0.533 | 14 |
| MEDIA | 0.565 | 0.650 | 0.605 | 20 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 10 | 5 | 1 | 0 |
| MEDIA | 3 | 13 | 4 | 0 |
| ALTA | 0 | 5 | 25 | 8 |
| CRITICA | 0 | 0 | 6 | 8 |

## Prioridad (matriz) por clase: Gemini con ejemplos

| Clase | Precisión | Recall | F1 | Casos |
|---|---|---|---|---|
| ALTA | 0.675 | 0.711 | 0.692 | 38 |
| BAJA | 0.786 | 0.688 | 0.733 | 16 |
| CRITICA | 0.636 | 0.500 | 0.560 | 14 |
| MEDIA | 0.565 | 0.650 | 0.605 | 20 |

Matriz de confusión (prioridad (matriz), filas = real):

| Real \ Predicha | BAJA | MEDIA | ALTA | CRITICA |
|---|---|---|---|---|
| BAJA | 11 | 4 | 1 | 0 |
| MEDIA | 2 | 13 | 5 | 0 |
| ALTA | 1 | 6 | 27 | 4 |
| CRITICA | 0 | 0 | 7 | 7 |
