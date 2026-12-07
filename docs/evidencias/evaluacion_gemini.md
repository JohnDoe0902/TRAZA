# Evaluación controlada de Gemini

## Objetivo
Medir qué tan bien clasifica Gemini frente a las reglas, con un dataset etiquetado y repetible. Es una prueba de laboratorio: **no son cifras de uso del sistema** (esas están en `observabilidad_ia.md`).

La prueba inicial de `ia_v1.md` (4 de 5 aciertos con los textos del seed) fue **preliminar**: con 5 casos no se puede estimar una exactitud general. Las cifras de esta página reemplazan esa lectura.

## Requisitos cubiertos
| Pedido | Estado |
|---|---|
| Dataset reproducible de 100 o más tickets sintéticos | 200 en `ml/data/tickets_v2.csv` |
| Auditoría de distribución, duplicados, filtraciones y etiquetas dudosas | `python -m ml.audit_dataset` → `auditoria_dataset.md` |
| Casos para validación humana | 41 en `ml/data/revision_humana.csv`, con la decisión en blanco |
| Ejemplos separados de los datos de evaluación | `ml/data/ejemplos_v1.csv`; pruebas de igualdad y de casi duplicados |
| Comparación Gemini contra reglas sobre los mismos casos | Solo las solicitudes que todos respondieron |
| Exactitud, precisión, recall, F1 macro y ponderado, matriz de confusión | Los cuatro campos; verificadas contra cálculos a mano |
| Errores, respaldos y casos sin respuesta por separado | Por tipo (servidor, tiempo, cuota, respuesta inválida) y «sin pedir» |
| Latencia media, P50, P95, P99 y tokens | Por variante |
| Resultados parciales y reanudación | `ml/results/parcial/*.jsonl`: una corrida cortada sigue sin repetir pedidos |
| Gemini real solo a pedido y con límites | `--gemini`, `--max-solicitudes`, `--max-tokens`, parada tras 5 errores seguidos |
| Pruebas sin la API real | 17 en `test_evaluate.py` y 4 en `test_audit_dataset.py` |

## Procedimiento de ejecución
```bash
python -m ml.audit_dataset                                    # sin API
python -m ml.evaluate                                         # solo reglas, sin gastar
python -m ml.evaluate --gemini --limite 200 --max-solicitudes 100
python -m ml.evaluate --gemini --desde 100 --variantes base,v2,ejemplos --max-solicitudes 200 \
  --salida docs/evidencias/modelo_v2_validacion.md --resultados ml/results/validacion
```

Necesita `GEMINI_API_KEY` en `.env`. Si una corrida se corta (cuota, red, Ctrl+C), se vuelve a lanzar el mismo comando: lo ya respondido se toma de `ml/results/parcial/` y no se vuelve a pedir. Las fallas guardadas tampoco se repiten salvo con `--reintentar-errores`. Lo guardado solo vale para el mismo modelo, instrucciones y ejemplos.

## Auditoría del dataset
200 solicitudes: ACCESOS 33, HARDWARE 42, OTROS 25, REDES 33, SEGURIDAD 28 y SOFTWARE 39. Sin textos ni títulos repetidos, sin pares casi iguales, sin correos ni teléfonos, sin los textos del seed y sin los ejemplos del pedido. El detalle está en `auditoria_dataset.md`.

41 solicitudes quedan para que el equipo las revise (procedimiento en `revision_etiquetas.md`). Los motivos más frecuentes: Gemini no coincide en la categoría (20) y OTROS que mencionan equipos o programas (16). **Las etiquetas se redactaron con ayuda de IA y nadie del equipo las revisó todavía**: todas las cifras son preliminares hasta esa revisión.

## Resultados reales: los 200 casos
Modelo `gemini-3.5-flash-lite`, instrucciones en uso (v1), sin ejemplos. Filas 1 a 100 el 07/12/2026 a las 14:34; filas 101 a 200 el 07/12/2026 desde las 15:05 (reanudación).

- Respondidas: 193 de 200 (96,5 %). Fallaron 7: 6 errores del servidor de Google y 1 tiempo agotado. Ninguna por cuota. En el sistema habrían ido a reglas.
- Latencia: media 3,7 s; P50 3,1 s; P95 8,5 s; P99 9,3 s. El límite configurado es 10 s.
- Tokens: 45 212 en las 100 filas medidas con tokens, unos 452 por solicitud (la corrida de las primeras 100 no guardó tokens por fila).

Sobre las 193 que ambos respondieron:

| Campo | Exactitud reglas | Exactitud Gemini | F1 macro reglas | F1 macro Gemini | F1 ponderado Gemini |
|---|---|---|---|---|---|
| Categoría | 52,8 % | **89,6 %** | 0,518 | **0,869** | 0,880 |
| Prioridad | 33,7 % | **69,9 %** | 0,226 | **0,700** | 0,699 |
| Impacto | 46,6 % | **74,6 %** | 0,380 | **0,704** | 0,745 |
| Urgencia | 40,9 % | **79,8 %** | 0,271 | **0,794** | 0,795 |

Tablas por clase y matrices de confusión: `modelo_v2.md`.

## Validación independiente: instrucciones v2 y ejemplos (C-9)
Las filas 1 a 100 sirvieron para analizar errores; las 101 a 200 quedaron aparte. Con lo visto en las primeras se escribieron unas instrucciones candidatas (`ml/prompts.py`, v2) que solo precisan las definiciones de categoría y no citan ningún caso. Se guardaron en un commit **antes** de medirlas. Después se midieron tres variantes sobre las filas 101 a 200: base, v2 y base con 6 ejemplos (`ejemplos_v1.csv`, como hace C-9 con las correcciones del administrador). Fueron 200 pedidos nuevos y la base se reutilizó.

Sobre las 88 solicitudes que respondieron todas:

| Campo | Base | v2 | Con ejemplos |
|---|---|---|---|
| Categoría (exactitud · F1 macro) | 88,6 % · 0,815 | 94,3 % · 0,939 | 88,6 % · 0,840 |
| Prioridad | 71,6 % | 63,6 % | 65,9 % |
| Impacto | 71,6 % | 71,6 % | 75,0 % |
| Urgencia | 78,4 % | 71,6 % | 73,9 % |
| SEGURIDAD reconocida | 11 de 11 | 11 de 11 | 10 de 11 |
| OTROS reconocida | 1 de 9 | 8 de 9 | 2 de 9 |
| Tokens por solicitud | 452 | 539 | 786 |

Prueba de McNemar sobre los mismos casos (base contra cada variante): ninguna diferencia es significativa al 5 %. Categoría con v2: 8 casos mejoran y 3 empeoran (p = 0,23). Prioridad con v2: 4 mejoran y 11 empeoran (p = 0,12). Entre base y v2 la urgencia cambió en 8 de 88 casos, aunque v2 no toca nada de urgencia: es la variación propia de Gemini de una corrida a otra.

**Decisión (D-87): no se cambian las instrucciones en producción.** v2 corrige casi todo OTROS y mantiene SEGURIDAD, pero (1) la mejora no es significativa con 88 casos, (2) la prioridad bajó y (3) v2 vuelve explícito un criterio de OTROS que salió de etiquetas que el equipo no revisó. Los ejemplos de C-9 no mejoraron nada medible, gastan 74 % más tokens y perdieron un incidente de seguridad («Extensión rara en el navegador» → SOFTWARE). El mecanismo se mantiene (son correcciones reales del administrador y la seguridad siempre pide revisión), pero sin evidencia de que ayude.

## Caso «Sin acceso al sistema de trámites»
En `ia_v1.md`, Gemini dijo ACCESOS donde el seed espera SOFTWARE («Tres compañeros sin acceso al sistema de trámites»). Lo que se encontró:

| Posible causa | Qué muestran los datos |
|---|---|
| Ambigüedad del ticket | **Sí.** El texto no dice si falla el sistema o las cuentas. Las dos lecturas son razonables. |
| Etiquetado incorrecto o inconsistente | **Sí, entre documentos.** La especificación (sección 19) lo etiqueta SOFTWARE, pero el dataset etiqueta ACCESOS tres casos de la misma forma («Oficina entera sin acceso al sistema contable», «Todo el salón sin usuario», «Los docentes nuevos no entran al aula virtual»). |
| Instrucciones insuficientes | En parte: ni las instrucciones ni la especificación dicen qué hacer cuando varias personas no pueden entrar a un sistema. |
| Falta de contexto | Sí: no hay mensaje de error ni se sabe si otros usuarios sí entran. |
| Reglas poco claras | La especificación (14.3) manda a ACCESOS todo lo que diga «acceso»: el respaldo también diría ACCESOS. |

No se cambiaron las instrucciones para acertar este caso. Hace falta que el equipo decida el criterio («varias personas sin acceso a un sistema» ¿es SOFTWARE o ACCESOS?) y corrija la especificación o el dataset para que digan lo mismo. Los tres casos quedan marcados en `revision_humana.csv`.

## Incidentes de seguridad
- De los 28 incidentes del dataset, Gemini respondió 25 y los reconoció todos (precisión y recall 1,0); los otros 3 fallaron por error del servidor o tiempo. Sobre esos mismos 25, las reglas reconocieron 2.
- Toda clasificación SEGURIDAD pide revisión humana y no se asigna sola (`test_cp22_seguridad_pide_revision_y_no_autoasigna`).
- **Riesgo encontrado:** si Gemini falla, el respaldo por reglas solo reconoce seguridad con 5 palabras («phishing», «credenciales», «virus», «malware», «sospechoso»). Con el dataset, 26 de 28 incidentes de seguridad quedarían sin revisión humana y con asignación automática. Pasó de verdad en esta evaluación: «Computadora se mueve sola» falló por error del servidor y las reglas la habrían dejado en OTROS, sin revisión. Las reglas son del núcleo (Omar) y siguen la especificación, así que no se cambiaron. La propuesta está en D-89.

## Evidencias disponibles
- `modelo_v2.md` (200 casos) y `modelo_v2_validacion.md` (validación con tres variantes)
- `ml/results/` y `ml/results/validacion/`: `evaluacion.json`, `metricas.csv`, `predicciones.csv` (cada solicitud con lo esperado, lo predicho, el tipo de error, la latencia y los tokens)
- `ml/results/parcial/gemini-*.jsonl`: cada respuesta de Gemini tal como llegó
- `auditoria_dataset.md` y `ml/data/revision_humana.csv`

## Limitaciones
- Las etiquetas no están revisadas por el equipo.
- Solicitudes sintéticas y cortas. Las reales tendrán faltas, mezclas de problemas y menos contexto.
- Una sola corrida por variante. Gemini no da siempre la misma respuesta (8 de 88 urgencias cambiaron sin cambiar nada de urgencia).
- Con 9 a 22 casos por clase en la validación, un error mueve el recall de 5 a 11 puntos.
- Las filas 1 a 100 y 101 a 200 se midieron con una hora de diferencia: la latencia depende de la carga de Google en ese momento.
