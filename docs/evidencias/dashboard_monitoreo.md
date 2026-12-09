# Panel de monitoreo

## Objetivo
Que el administrador vea el estado de la atención y de la IA con datos reales, lo filtre y lo exporte.

## Requisitos cubiertos
| Pedido | Estado |
|---|---|
| Filtro por rango de fechas, prioridad y categoría | Hecho |
| Filtro por facultad | Hecho (C-10, PR #34): el superadministrador elige una o todas; el admin solo ve la suya y pedir otra da 403. Desde el 08/12 también la serie diaria y su CSV (antes sumaban todas) |
| Evolución de tickets registrados y cerrados | Hecho |
| Cumplimiento del plazo (SLA) | Hecho |
| Tasa de reapertura | Ya estaba; ahora respeta los filtros |
| Tiempo hasta la primera atención y hasta el cierre | Ya estaba; ahora respeta los filtros |
| Distribución por estado, prioridad y categoría | Ya estaba; ahora respeta los filtros |
| Rendimiento de Gemini, errores y respaldos | Hecho |
| Comparación de clasificadores | Hecho |
| Exportar los indicadores a CSV | Hecho |
| Actualización sin recargar la página | Hecho (cada 30 s y al filtrar) |
| Estados de carga, error y sin datos | Hecho |
| Escritorio, tableta y móvil | Hecho |
| Acceso solo para el administrador | Se mantiene, incluidas las rutas nuevas |

## Arquitectura de la solución
Se mantiene `api → services → repositories → models`, con Jinja2, Bootstrap y Chart.js, sin librerías nuevas.

| Pieza | Función |
|---|---|
| `repositories/dashboard_repository.py` | Consultas agregadas, con las condiciones del filtro |
| `services/dashboard_service.py` | Indicadores, plazos y serie diaria |
| `services/dashboard_export.py` | CSV |
| `services/evaluation_service.py` | Lee la última evaluación controlada |
| `api/dashboard.py` | `/monitoreo`, `/monitoreo/panel`, `/monitoreo/exportar.csv`, `/api/dashboard/metrics` |
| `templates/monitoreo.html` y `monitoreo_panel.html` | Filtros y cifras |
| `static/js/monitoreo.js` | Gráficos y actualización |

Reglas de cálculo:
- Los filtros eligen tickets por su facultad, su fecha de registro en hora de Lima, su prioridad y su categoría. Las alertas de tickets respetan la facultad; la cola de trabajos es de todo el sistema y no se filtra.
- Cumplimiento del plazo = atendidos antes de vencer ÷ (esos + vencidos). Los que siguen dentro del plazo sin atender no cuentan.
- La serie diaria muestra los últimos 30 días, o las fechas elegidas hasta un máximo de 366.
- Si no hay datos para una tasa, se muestra «—», no un cero.

Las cifras de uso van bajo «Inteligencia artificial en uso». La tabla «Evaluación controlada» lleva la marca «no es uso real» y sale de `ml/results/evaluacion.json`.

## Funcionalidades implementadas
- Formulario de filtros que funciona también sin JavaScript.
- La dirección de la página conserva el filtro, para compartirlo.
- Si la actualización falla, se avisa y quedan las últimas cifras; si la sesión venció, se muestra el inicio de sesión.
- El CSV usa los filtros aplicados, lleva solo cifras y neutraliza fórmulas.
- La API rechaza un filtro inválido (422); la página lo ignora.

## Procedimiento de ejecución
```bash
python -m backend.scripts.seed --demo
uvicorn backend.main:app --reload
python -m backend.workers.process_outbox
```

Entrar con `admin@traza.test` (FISI) o `superadmin@traza.test` (todas, con selector) a <http://localhost:8000/monitoreo>.

```bash
pytest tests/integration/test_dashboard.py tests/integration/test_dashboard_filters.py tests/integration/test_dashboard_units.py
```

## Resultados reales obtenidos

### Revisión final (08/12, copia local, datos sintéticos)

Base desechable con `seed --demo` (FISI 40 tickets, FCF 7) y 3 tickets sintéticos más (2 clasificados por Gemini real y 1 por el respaldo):

- **Defecto encontrado y corregido:** el gráfico «Registrados y cerrados por día» del admin de la FISI mostraba 47 registrados (los de las dos facultades) aunque el resto del panel decía 40. Tras el arreglo muestra 40; lo cubre `test_c10_la_serie_por_dia_solo_cuenta_la_facultad_elegida`.
- Superadministrador: «todas» = 50 tickets; FCF = 7, con su propia serie diaria (capturas 01 y 02).
- Estado de error (pedido fallido): aparece el aviso y quedan las 11 cifras. Sin datos (desde 2030): «No hay tickets con estos filtros» y «Sin datos para estas fechas». Fechas invertidas: aviso y no se filtra por fecha.
- Con el selector de facultad, «Exportar CSV» quedaba a media fila; ahora va en una fila propia, a la derecha.
- En 375 px no hay desplazamiento horizontal.

### Revisión anterior (07/12, histórica)

Comprobado en el navegador, con la base de desarrollo (`seed --demo`, 40 tickets):
- Sin filtro: 29 abiertos de 40, cumplimiento del plazo 57 %, reapertura 32 %.
- Filtro desde el 01/12 y categoría Hardware: las cifras cambiaron sin recargar la página y el CSV salió con 9 tickets y ese filtro.
- Al cortar la red a propósito apareció el aviso de error, y desapareció al volver.
- Sin errores en la consola. En móvil (375 px) no hay desplazamiento horizontal.
- La tabla de evaluación controlada muestra la corrida del 07/12 (Gemini 90 % en categoría y 68 % en prioridad, sobre 97 solicitudes).

Los datos de demostración se crean todos a la vez: la serie diaria tiene un solo punto y los tiempos promedio salen «< 1 min». No son cifras de operación.

## Evidencias disponibles
- `tests/integration/test_dashboard.py` y `test_dashboard_filters.py`: filtros contra consultas directas, hora de Lima, plazos, serie diaria, CSV, permisos, sin datos y valores inválidos.
- `tests/integration/test_dashboard_units.py`: panel por facultad, 403 a otra facultad, serie diaria por facultad.
- Capturas reales en `capturas_integrante_c/` (01, 02 y 07), con datos sintéticos.

## Limitaciones
- Los gráficos usan Chart.js desde un CDN: sin internet se ven las cifras y no los gráficos.
- Cada actualización recalcula todo (34 consultas). Los tiempos medidos están en `pruebas_rendimiento.md`.
- Los contadores «en total» y «registrados» se refieren a los tickets filtrados.

## Interpretación de resultados
- El cumplimiento del plazo solo cuenta tickets que ya se pueden juzgar; mirar al lado «Plazos vencidos».
- Muchas reaperturas indican soluciones que no resolvieron el problema.
- «Cierres confirmados» debajo de 100 % significa que el administrador cerró tickets sin la confirmación del solicitante.
