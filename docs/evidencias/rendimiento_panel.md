# Rendimiento del panel de monitoreo

## Objetivo
Medir el panel y su API con 100, 1 000 y 10 000 tickets y con 10, 25 y 50 administradores a la vez, encontrar el cuello de botella con datos y comparar antes y después de optimizarlo. Complementa `pruebas_rendimiento.md`, que mezcla solicitantes, técnicos y administradores.

## Procedimiento
Todo en local y aislado: bases `traza_carga_100`, `_1000` y `_10000`, una copia nueva por medición, web y worker propios en el puerto 8001, reglas en vez de Gemini. No se probó el servidor de Azure.

```bash
pip install -r scripts/carga/requirements.txt
python scripts/carga/matriz.py --perfil panel --salida docs/evidencias/rendimiento_panel/antes
python scripts/carga/matriz.py --perfil panel --salida docs/evidencias/rendimiento_panel/despues
```

El perfil `panel` (`PanelAdmin` en `locustfile.py`) pide `/monitoreo/panel` con y sin filtros (4 de cada 8 pedidos), `/api/dashboard/metrics` (2), `/monitoreo` (1) y `/monitoreo/exportar.csv` (1), con 1 a 3 segundos entre pedidos. Son 60 segundos por combinación. Equipo: Ryzen 7 5700X, 32 GB, Windows 11, PostgreSQL 16 local. Las dos mediciones son del 07/12/2026 y se hicieron con la evaluación de Gemini corriendo a la vez en el mismo equipo (casi todo espera de red).

## Cuello de botella encontrado
Con 10 000 tickets, el panel hacía 35 consultas que sumaban 95 a 102 ms en la base, de unos 117 ms de respuesta. El resto (armar la página) era poco. Las más lentas:

| Consulta | ms (mediana de 5) |
|---|---:|
| Llamadas a Gemini por modelo (`ai_calls_by_model`) | 21,6 |
| Latencias P50/P95/P99 (`ai_latency`) | 15,9 |
| Tiempo medio hasta el cierre | 5,6 |
| Respaldos por motivo | 5,2 |
| Clasificaciones por proveedor (**se pedía 3 veces**) | 3 × 3,2 |

El plan de PostgreSQL de la primera mostraba la causa: unía cada evento con `tickets` aunque no hubiera filtros, estimaba 50 filas en vez de 8 524 y hacía 8 524 búsquedas en el índice de `tickets` (17 984 bloques leídos).

## Optimizaciones aplicadas
1. **Unir con `tickets` solo si hay filtros** (`_of_tickets` en `dashboard_repository.py`). Sin filtros la clave foránea ya garantiza que el ticket existe. Medido aislado: llamadas por modelo de 22,9 a 16,2 ms y latencias de 16,4 a 9,6 ms. Se aplicó también a respaldos por motivo, clasificaciones por proveedor y avisos fallidos.
2. **Contar clasificaciones por proveedor una sola vez** por pedido y pasar el resultado a `ai_metrics_service.metrics` y `comparison`.

No se agregaron índices: necesitan una migración, y la próxima (0005) es del contrato de Omar. Una prueba nueva (`test_con_filtro_las_cifras_de_la_ia_solo_cuentan_esos_tickets`) comprueba que con filtros las cifras siguen limitadas a esos tickets.

## Resultados: sin concurrencia
Mediana de 5 pedidos con `scripts/carga/consultas.py`.

| Tickets | Pantalla | Consultas antes → después | Base (ms) antes → después | Respuesta (ms) antes → después |
|---:|---|---|---|---|
| 100 | `/monitoreo/panel` | 34 → 32 | 7,9 → 6,4 | 20,6 → 18,1 |
| 1 000 | `/monitoreo/panel` | 35 → 33 | 16,8 → 13,1 | 29,9 → 25,1 |
| 10 000 | `/monitoreo/panel` | 35 → 33 | 101,8 → 71,6 | 117,5 → 84,9 |
| 10 000 | `/api/dashboard/metrics` | 25 → 23 | 95,4 → 65,5 | 110,3 → 76,7 |
| 10 000 | `/monitoreo/exportar.csv` | 25 → 23 | 93,4 → 66,1 | 106,7 → 77,1 |

## Resultados: con concurrencia
Totales de Locust; ningún pedido falló en ninguna de las 18 corridas.

| Tickets | Usuarios | Pedidos/s | Media (ms) | P50 | P95 | P99 | CPU web media |
|---:|---:|---|---|---|---|---|---|
| 100 | 10 | 5,2 → 5,2 | 34 → 33 | 22 → 18 | 150 → 220 | 328 → 300 | 12 % → 6 % |
| 100 | 25 | 12,7 → 12,6 | 34 → 31 | 22 → 18 | 130 → 140 | 290 → 300 | 28 % → 15 % |
| 100 | 50 | 24,9 → 25,0 | 39 → 33 | 23 → 19 | 170 → 140 | 290 → 280 | 58 % → 43 % |
| 1 000 | 10 | 5,1 → 5,3 | 42 → 38 | 29 → 25 | 170 → 170 | 310 → 290 | 11 % → 4 % |
| 1 000 | 25 | 12,7 → 12,8 | 41 → 35 | 30 → 25 | 120 → 120 | 280 → 280 | 29 % → 12 % |
| 1 000 | 50 | 24,6 → 24,9 | 51 → 41 | 35 → 27 | 190 → 150 | 300 → 290 | 59 % → 40 % |
| 10 000 | 10 | 4,9 → 5,0 | 126 → 98 | 120 → 88 | 230 → 240 | 329 → 310 | 12 % → 5 % |
| 10 000 | 25 | 12,2 → 12,2 | 138 → 107 | 130 → 94 | 200 → 170 | 320 → 290 | 31 % → 18 % |
| 10 000 | 50 | 23,7 → 23,9 | 147 → 130 | 130 → 110 | 270 → 240 | 380 → 340 | 64 % → 55 % |

CPU en % de un núcleo (el equipo tiene 16 hilos). Los CSV completos están en `rendimiento_panel/antes/` y `rendimiento_panel/despues/` (`resumen.csv`, `por_pedido.csv`, `consultas.csv`).

## Interpretación
- **El panel aguanta 50 administradores a la vez con 10 000 tickets sin errores**, con P95 de 240 ms. Es mucho más de lo que tendrá el piloto (un administrador y cientos de tickets).
- La optimización baja **un 30 % el tiempo en la base** con 10 000 tickets, y la mediana con carga de 120–130 a 88–110 ms. La CPU de la web también baja.
- Los pedidos por segundo no cambian: los limita la pausa de los usuarios simulados, no el servidor.
- Con 100 tickets las diferencias de P95 (150 → 220 ms con 10 usuarios) son ruido: con unos 300 pedidos, el P95 son 15 pedidos, y ahí pesa el inicio de sesión (argon2, unos 300 ms a propósito).
- Lo que más falta para crecer es un índice por `event_type` en `ticket_events` (las consultas de la IA leen toda la bitácora). Queda propuesto para cuando se coordine una migración con Omar.

## Limitaciones
- Un solo equipo para Locust, la web y la base. Sirve para comparar antes y después, no para prometer tiempos en Azure.
- 60 segundos por combinación: los percentiles altos salen de pocos pedidos.
- **La memoria de las tablas de antes y después no es comparable** (ver «Memoria»). La CPU de PostgreSQL se descartó porque solo cuenta los procesos que existían al empezar.
- Tickets y bitácora sintéticos (`poblar.py`), con las clasificaciones «de Gemini» inventadas para ejercitar las consultas.

## Memoria (medición corregida el 07/12/2026)

La primera medición leía solo el lanzador del venv (4 MB). La segunda sumaba al proceso hijo, pero fijaba la lista de procesos al empezar y solo guardaba el máximo. `matriz.py` ahora relee el árbol de procesos en cada muestra e informa **mediana** (uso sostenido) y **máximo** (picos). Código actual, 1 000 tickets, perfil `panel`, dos corridas:

```bash
python scripts/carga/matriz.py --perfil panel --volumenes 1000 --usuarios 10 25 50 --salida docs/evidencias/rendimiento_panel/memoria/corrida1
```

| Usuarios | RAM web mediana (corrida 1 / 2) | RAM web máxima (corrida 1 / 2) | Fallos |
|---:|---|---|---:|
| 10 | 125 / 124 MB | 125 / 124 MB | 0 |
| 25 | 125 / 125 MB | 126 / 126 MB | 0 |
| 50 | 127 / 128 MB | 446 / 446 MB | 0 |

- El panel no hace crecer la memoria: la mediana queda en unos 125 MB con cualquier carga.
- El pico es de los inicios de sesión. argon2id reserva 64 MiB por verificación; medido aparte en un solo proceso: 1 simultánea +64 MB, 5 +321 MB, 10 +641 MB. Unas 5 a la vez explican el salto de 125 a 446 MB.
- Los ~750 MB de la medición «después» no se reprodujeron aquí (era la matriz completa, con la evaluación de Gemini corriendo a la vez); por el mecanismo anterior corresponderían a unas 10 verificaciones simultáneas, pero eso no se comprobó.
- **Para Johan:** el servidor tiene 836 MB de RAM y 441 MB libres (`copias_y_monitoreo.md`). Muchos inicios de sesión en el mismo segundo podrían llevarlo al swap. Con 5 a 8 participantes entrando por turnos no es esperable. No se cambiaron los parámetros de argon2: son del núcleo y bajan la seguridad.
- Son resultados de Windows (conjunto de trabajo); en Linux las cifras absolutas serán otras.
