# Prueba de carga con 100 usuarios

Corrida del 07/12/2026 con `scripts/carga/locustfile.py`: 100 usuarios (80 solicitantes, 10 técnicos y 10 sesiones de administrador), 10 nuevos por segundo, 3 minutos y entre 1 y 5 segundos entre acciones.

**Dónde corrió:** en una PC con Windows 11 (16 hilos), con un proceso de uvicorn, un worker, PostgreSQL 16 local y el clasificador por reglas. **No es el servidor de Azure** (2 vCPU y 1 GiB), así que estos tiempos no dicen cómo respondería allá.

## Resultado

| Pedido | Cantidad | Fallos | Mediana (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| GET /tickets | 2869 | 1 | 7 | 21 | 63 |
| GET /tickets/[código] | 1937 | 0 | 5 | 17 | 52 |
| POST /api/tickets (alta) | 411 | 0 | 9 | 67 | 96 |
| GET /admin | 397 | 0 | 20 | 50 | 91 |
| GET /monitoreo | 179 | 0 | 15 | 30 | 53 |
| POST /api/auth/login | 100 | 0 | 290 | 360 | 365 |
| GET /api/tickets | 100 | 0 | 46 | 91 | 100 |
| **Total** | **5993** | **1** | **7** | **45** | **270** |

- 33,8 pedidos por segundo en promedio. El máximo de cualquier pedido fue 366 ms.
- Se crearon 411 tickets sin códigos repetidos (RF-03).
- El único fallo fue una conexión cortada (`ConnectionResetError`). Los logs de la web y del worker no registran errores ni respuestas 500.

## Hallazgo: la cola se atrasa

Veinte segundos después de terminar quedaban **400 trabajos pendientes y 148 tickets sin clasificar** (800 trabajos hechos). El worker toma 20 trabajos y espera 5 segundos aunque queden más, así que no pasa de unos 4 trabajos por segundo. Con esa carga entraron más de 2 tickets por segundo, cada uno con varios trabajos. El alta siguió respondiendo porque no depende del worker (regla 5), pero la clasificación y los avisos llegan tarde.

Con el uso esperado del piloto (5 a 8 personas) no se llega a ese límite. Se puede corregir haciendo que el worker solo espere cuando el lote no vino lleno.

## Pendiente

- Repetir contra una instancia en el servidor.
- Escaneo base de OWASP ZAP (`scripts/carga/README.md`).
