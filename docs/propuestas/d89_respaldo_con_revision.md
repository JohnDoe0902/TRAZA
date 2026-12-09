# D-89: seguridad sin revisión cuando Gemini falla

**Estado: aprobada por el equipo el 09/12/2026 (opción a, D-110).** `FALLBACK_REQUIRES_REVIEW` viene encendida y RN-04 de la especificación ya incluye el respaldo. Lo que sigue es el análisis con el que se decidió.

## Problema

Si Gemini falla, se clasifica con `rule_provider`, que solo reconoce SEGURIDAD con cinco palabras y no informa confianza. RN-04 pide revisión humana solo para SEGURIDAD o confianza menor a 0,6, así que el ticket se asigna solo. Ocurrió con un caso real de la evaluación («Computadora se mueve sola»).

Reproducción: `tests/integration/test_security_fallback.py::test_d89_hoy_el_incidente_se_asigna_sin_revision`.

## Opciones medidas

`python -m ml.security_fallback`, sin API. Supone que **todas** las solicitudes caen en el respaldo (Gemini caído del todo).

| Opción | Seguridad retenida (200 casos) | Seguridad que escapa | Otros tickets retenidos |
|---|---:|---:|---:|
| Hoy (5 palabras) | 2 de 28 | 26 | 1 de 172 |
| (b) Más palabras | 5 de 28 | 23 | 2 de 172 |
| (a) Todo respaldo pide revisión | 28 de 28 | 0 | 172 de 172 |

La lista de (b) es la que ya usa la auditoría del dataset (12 raíces). Se podría afinar mirando estos casos, pero eso mediría memoria y no detección: los incidentes se describen por lo que le pasa a la persona («el puntero se mueve solo»), no por su nombre.

## Impacto de (a) sobre la asignación

- Con Gemini sano no cambia nada. En la evaluación real fallaron 7 de 200 pedidos (3,5 %): esa habría sido la proporción retenida.
- Con Gemini caído o sin cuota, **ningún** ticket se asigna solo. El administrador lo desbloquea al validar la clasificación, que ya encola la asignación (`validate_classification`).
- El administrador no recibe hoy un aviso por Telegram cuando algo queda en revisión: solo lo ve en el panel («Clasificaciones por revisar») y en la bandeja. El plazo sigue corriendo y CRITICA y ALTA avisan al vencer. Si se quiere un aviso inmediato, es un `AlertReason` nuevo (`enums.py` de Omar, `alert_service` de Johan).
- Con `CLASSIFIER_PROVIDER=rules` o `mock` como proveedor principal no hay respaldo y nada cambia.

## Recomendación

**(a)**. Es la única que cierra el riesgo sin depender de adivinar palabras, cuesta una línea y se deshace igual de fácil. Su costo solo aparece cuando la IA falla. (b) se puede sumar después, pero sola no resuelve el problema.

## Cómo está preparado

`classify_ticket` ya tiene el cambio, condicionado a `FALLBACK_REQUIRES_REVIEW` (`core/config.py`, `.env.example`), que vale `false`:

```python
    if fallback_details is not None and get_settings().fallback_requires_review:
        review_required = True
```

Pruebas en `test_security_fallback.py`: con la opción apagada todo sigue igual; con la opción encendida el incidente queda `PENDIENTE` sin técnico pero con prioridad, Gemini sano no cambia nada y la validación del administrador lo asigna. **Continuidad:** el ticket nunca se pierde ni se bloquea el registro (regla 5); solo espera al administrador.

## Para aprobarlo

1. Poner `FALLBACK_REQUIRES_REVIEW=true` en el `.env` del servidor (Johan). Se revierte con `false` sin desplegar código.
2. Si se quiere como regla del sistema y no como opción: cambiar el valor por defecto a `true` y hacer los pasos siguientes.
3. Especificación, RN-04: «…o la clasificación proviene del respaldo por reglas».
4. Quitar la marca `xfail` de `test_d89_propuesta_todo_respaldo_pide_revision` y borrar la prueba que describe el comportamiento actual.
5. Actualizar 6 pruebas que hoy esperan asignación automática tras un respaldo (comprobado aplicando el cambio de forma temporal el 07/12: 787 aprobadas, 8 fallidas, de ellas 2 las de D-89):

| Prueba | Dueño |
|---|---|
| `test_gemini_fallback.py`: `test_cp06_…`, `test_cp24_…`, `test_rn05_…` (2) | Fabrizio |
| `test_openai_fallback.py::test_cp06_caida_de_ia_por_timeout` | Omar |
| `acceptance/test_providers_down.py::test_rnf03_…` | Johan |

6. Revisar el guion de la demo (paso 6: «se clasifica con reglas y no se pierde»): sigue siendo cierto, pero el ticket quedará esperando revisión.

## Para decidir

> D-89: si Gemini cae, 26 de 28 incidentes de seguridad del dataset se asignarían sin que nadie los mire. Propongo que todo ticket clasificado por respaldo pida revisión del administrador. Costo: con Gemini caído nada se asigna solo hasta que el admin valide. ¿Lo aprobamos antes del congelamiento del 12/12?
