# Pruebas de rendimiento

## Objetivo
Saber cómo responde TRAZA al crecer los tickets y los usuarios a la vez, y encontrar el cuello de botella con datos. Complementa `carga.md` (100 usuarios sobre una base pequeña).

## Requisitos cubiertos
- 100, 1 000 y 10 000 tickets.
- 10, 25 y 50 usuarios a la vez.
- Tiempo de respuesta, P95, P99, pedidos por segundo y tasa de error.
- Consultas a la base: cuántas hace cada pantalla y cuánto tardan.

Todo en un entorno local y aislado. No se probó el servidor de Azure.

## Arquitectura de la solución
| Archivo | Función |
|---|---|
| `scripts/carga/matriz.py` | Recorre las 9 combinaciones y guarda los CSV |
| `scripts/carga/poblar.py` | Llena la base con tickets sintéticos de 90 días |
| `scripts/carga/consultas.py` | Mide consultas y tiempos de cada pantalla, sin concurrencia |
| `scripts/carga/locustfile.py` | Usuarios simulados: 8 solicitantes por cada técnico y administrador |

Cada medición usa una copia nueva de la base, con una web (un proceso de uvicorn) y un worker propios, reglas en vez de Gemini y avisos simulados.

## Funcionalidades implementadas
- Guardas: solo corre contra PostgreSQL del mismo equipo y solo puebla bases cuyo nombre contenga «carga».
- 200 cuentas de solicitante, para que cada uno vea unos pocos tickets y no la base entera.
- Resultados repetibles en CSV.

## Procedimiento de ejecución
Con PostgreSQL local encendido y `.env` con `SEED_PASSWORD`:

```bash
pip install -r scripts/carga/requirements.txt
python scripts/carga/matriz.py --salida docs/evidencias/rendimiento
```

Tarda unos 12 minutos. Las bases `traza_carga_100`, `_1000` y `_10000` quedan creadas para repetir; se pueden borrar.

## Resultados reales obtenidos
07/12/2026, Ryzen 7 5700X (8 núcleos), 32 GB, Windows 11, PostgreSQL 16 local. 60 segundos por combinación. Locust, la web y la base en la misma máquina.

| Tickets | Usuarios | Pedidos | Fallos | P50 (ms) | P95 (ms) | P99 (ms) | Pedidos/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 10 | 213 | 0 | 5 | 94 | 290 | 3,6 |
| 100 | 25 | 507 | 0 | 5 | 98 | 270 | 8,5 |
| 100 | 50 | 1048 | 0 | 5 | 110 | 270 | 17,6 |
| 1 000 | 10 | 223 | 0 | 5 | 98 | 300 | 3,7 |
| 1 000 | 25 | 550 | 0 | 5 | 110 | 310 | 9,2 |
| 1 000 | 50 | 1073 | 0 | 5 | 130 | 310 | 18,0 |
| 10 000 | 10 | 219 | 0 | 6 | 550 | 600 | 3,7 |
| 10 000 | 25 | 538 | 0 | 31 | 590 | 990 | 9,0 |
| 10 000 | 50 | 974 | 0 | 180 | 950 | 1600 | 16,3 |

Pantallas sin concurrencia, con 10 000 tickets (mediana de 5):

| Usuario y pantalla | Consultas | En la base (ms) | Respuesta (ms) | Tamaño |
|---|---:|---:|---:|---:|
| Administrador, `/admin` | 5 | 92 | 619 | 12,0 MB |
| Administrador, `/tickets` | 4 | 19 | 348 | 5,3 MB |
| Administrador, `/api/tickets` | 2 | 19 | 294 | 5,6 MB |
| Administrador, `/monitoreo` | 35 | 99 | 114 | 21 KB |
| Técnico, `/tickets` | 2 | 9 | 99 | 2,2 MB |
| Solicitante, `/tickets` | 3 | 1 | 7 | 30 KB |

Con 100 y 1 000 tickets ninguna pantalla pasa de 54 ms.

## Evidencias disponibles
`docs/evidencias/rendimiento/resumen.csv`, `por_pedido.csv` y `consultas.csv`.

## Limitaciones
- Un solo equipo para todo: en Azure, con menos CPU, los tiempos serán mayores. Estas cifras sirven para comparar entre sí, no para prometer tiempos en producción.
- 60 segundos por combinación: los percentiles por pantalla salen de pocas muestras.
- Tickets sintéticos con textos cortos y una bitácora más corta que la real.
- No mide Gemini ni Telegram.
- No se comprobó que el worker alcance a vaciar la cola; ese problema está en `carga.md`.

## Interpretación de resultados
- **Hasta 1 000 tickets el sistema responde holgado** con 50 usuarios: P95 de 130 ms y sin fallos. Ahí el P99 de unos 300 ms es el inicio de sesión, que es lento a propósito (argon2).
- **El cuello de botella con 10 000 tickets son las listas sin paginar.** `/admin` envía las 10 000 filas (12 MB) en cada visita. La base tarda 92 ms; los otros 500 ms son armar la página.
- Ese trabajo ocupa el proceso web y frena a los demás: la mediana de «mis tickets» pasa de 4 ms (100 tickets, 50 usuarios) a 140 ms (10 000, 50 usuarios).
- El panel de monitoreo escala bien: 114 ms con 10 000 tickets. No se optimizó nada de él porque no hay evidencia de que haga falta.
- **No se cambió ningún código por rendimiento.** La mejora que corresponde es paginar `/admin`, `/tickets` y `/api/tickets`, que son del núcleo (Omar) y cambian lo que devuelve la API: hay que coordinarlo. El volumen esperado del piloto es mucho menor que 1 000.
