# Auditoría del dataset de evaluación

Generado por `python -m ml.audit_dataset`. Revisa `ml/data/tickets_v2.csv` sin llamar a ninguna API. Las señales son reglas simples para elegir qué mirar: **no corrigen etiquetas**; esa decisión es del equipo.

## Tamaño y distribución

- Solicitudes: 200.
- Categoría: ACCESOS 33, HARDWARE 42, OTROS 25, REDES 33, SEGURIDAD 28, SOFTWARE 39.
- Prioridad (matriz): ALTA 77, BAJA 33, CRITICA 33, MEDIA 57.
- Impacto: AREA 56, EQUIPO 50, INDIVIDUAL 94.
- Urgencia: ALTA 69, BAJA 61, MEDIA 70.

## Duplicados y filtraciones

- Textos idénticos: 0.
- Títulos repetidos: 0.
- Pares muy parecidos (Jaccard ≥ 0.6 en palabras de más de 3 letras): 0.
- Ejemplos del pedido (`ejemplos_v1.csv`) repetidos o casi repetidos en lo evaluado: 0.
- Textos del seed (los de `try_classifier`) dentro del dataset: 0.
- Solicitudes con correos o teléfonos: 0.

## Etiquetas para validación humana

41 solicitudes quedan en `ml/data/revision_humana.csv`. Se revisan con `python -m ml.review_dataset revisar` (ver `docs/evidencias/revision_etiquetas.md`).

| Motivo | Solicitudes |
|---|---|
| Gemini no coincide en categoría | 20 |
| OTROS que menciona equipos, programas o cuentas | 16 |
| sin palabras de su categoría y con palabras de otra | 7 |
| menciona a varias personas o un ambiente y el impacto es INDIVIDUAL | 6 |
| varias personas sin acceso a un sistema: la especificación (TRZ-0004) lo trata como SOFTWARE | 3 |
| menciona señales de seguridad y no está como SEGURIDAD | 2 |
| menciona un plazo inmediato y la urgencia es BAJA | 1 |
