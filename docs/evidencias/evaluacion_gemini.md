# Evaluación controlada de Gemini

## Objetivo
Medir qué tan bien clasifica Gemini frente a las reglas, con un dataset etiquetado y repetible. Es una prueba de laboratorio: **no son cifras de uso del sistema** (esas están en `observabilidad_ia.md`).

## Requisitos cubiertos
| Pedido | Estado |
|---|---|
| Dataset reproducible de 100 o más tickets sintéticos | 200 en `ml/data/tickets_v2.csv` |
| Ejemplos separados de los datos de evaluación | `ml/data/ejemplos_v1.csv`; una prueba impide que se repitan |
| Comparación Gemini contra reglas | Hecho |
| Exactitud, precisión, recall y F1; F1 macro y ponderado | Hecho |
| Matriz de confusión | Hecho |
| Categoría y prioridad evaluadas por separado | Hecho (también impacto y urgencia) |
| Tiempo medio de clasificación | Hecho |
| Porcentaje de errores y respaldos | Hecho |
| Exportación CSV y JSON | `ml/results/` |
| Gemini real solo a pedido y con límites | `--gemini`, `--max-solicitudes`, `--max-tokens` |
| Pruebas con simuladores | Sí; ninguna llama a Gemini |

## Arquitectura de la solución
- `ml/evaluate.py` usa los mismos proveedores que el sistema (`GeminiProvider` y `RuleProvider`) y la misma matriz de prioridad.
- `ml/metrics.py` calcula las métricas sin librerías nuevas.
- Gemini no calcula la prioridad: sugiere impacto y urgencia, y la matriz decide.
- Un error de Gemini no se reemplaza por reglas: se cuenta. Las comparaciones usan solo las solicitudes que ambos respondieron.

## Funcionalidades implementadas
- Corre solo las reglas salvo que se pida `--gemini`.
- Se detiene al llegar al tope de pedidos o de tokens, o tras 5 errores seguidos, y espera entre pedidos (`--pausa`).
- Guarda `evaluacion.json`, `metricas.csv`, `predicciones.csv` y el informe `modelo_v2.md` con todas las tablas.
- El panel muestra el resumen, marcado como «no es uso real».

## Procedimiento de ejecución
```bash
python -m ml.evaluate                                              # solo reglas, sin gastar
python -m ml.evaluate --gemini --limite 100 --max-solicitudes 100  # unos 15 minutos
```

El segundo necesita `GEMINI_API_KEY` en `.env` y consume cuota del plan gratuito.

## Resultados reales obtenidos
Corrida del 07/12/2026 a las 14:34, modelo `gemini-3.5-flash-lite`, 100 solicitudes enviadas, sin ejemplos.

- Respondidas: 97 de 100. Fallaron 3 (dos errores del servidor de Google y un tiempo agotado): en el sistema habrían ido a reglas.
- Latencia: media 4,2 s, P95 9,1 s. El tiempo máximo configurado es 10 s.
- Consumo: 45 659 tokens, unos 456 por solicitud.

Sobre las 97 solicitudes que ambos respondieron:

| Campo | Exactitud reglas | Exactitud Gemini | F1 macro reglas | F1 macro Gemini | F1 ponderado Gemini |
|---|---|---|---|---|---|
| Categoría | 59,8 % | **89,7 %** | 0,567 | **0,886** | 0,886 |
| Prioridad | 39,2 % | **68,0 %** | 0,280 | **0,670** | 0,678 |
| Impacto | 50,5 % | **77,3 %** | 0,404 | **0,727** | 0,778 |
| Urgencia | 40,2 % | **79,4 %** | 0,265 | **0,788** | 0,792 |

Las tablas por clase y las matrices de confusión están en `modelo_v2.md`.

## Evidencias disponibles
- `ml/results/evaluacion.json`, `metricas.csv` y `predicciones.csv` (cada solicitud con lo esperado y lo predicho)
- `docs/evidencias/modelo_v2.md`
- `tests/unit/test_evaluate.py`

## Limitaciones
- **Las etiquetas se redactaron con ayuda de IA y el equipo todavía no las revisó.** Las cifras son preliminares: pueden subir o bajar al corregirlas.
- Las solicitudes son sintéticas y cortas; las reales tendrán faltas, mezclas de problemas y menos contexto.
- Una sola corrida con 100 de las 200 solicitudes, por la cuota gratuita. Otra corrida puede dar cifras algo distintas.
- No se midió la variante con ejemplos (`--con-ejemplos`): cuesta otros 100 pedidos.
- Con unos 15 casos por clase, cada error pesa unos 6 puntos de recall.
- La cifra de reglas sobre las 200 solicitudes de la primera medición fue 52 % de categoría; sobre estas 97 es 59,8 %. Depende del subconjunto.

## Interpretación de resultados
- **Gemini clasifica mucho mejor que las reglas en los cuatro campos.** La mayor diferencia práctica está en seguridad: reconoció 14 de 14 incidentes y las reglas 1 de 14.
- 9 de sus 10 errores de categoría son solicitudes etiquetadas «Otros» que mencionan equipos o programas (préstamo de proyector, limpieza de equipos, inventario). Antes de culpar al modelo conviene que el equipo decida qué entra en «Otros» y, si hace falta, lo explique en las instrucciones. No se ajustaron instrucciones mirando este dataset.
- La prioridad acierta menos (68 %) porque exige impacto y urgencia correctos a la vez. Cuando falla tiende a subirla (20 casos por encima y 11 por debajo). De 15 casos críticos reconoció 13 y los otros 2 quedaron en «Alta».
- Por eso la sugerencia sigue siendo una sugerencia: el administrador la puede corregir y la seguridad siempre pide revisión.
- El P95 de 9,1 s está cerca del límite de 10 s: con la red lenta habrá más respaldos por tiempo agotado. El registro del ticket no espera a Gemini.
