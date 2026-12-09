# Seguridad con sesión: ZAP activo y control de acceso, en una copia local

**Fecha:** 08/12/2026 por la noche. **Lo corrió:** Fabrizio. **Código:** `feature/seguridad-calidad-final-fabrizio` (sale de `main` en `51e1705`). **Herramienta:** ZAP 2.17.1 sin Docker.

## Entorno aislado

Nada de esto tocó el servidor compartido. El escaneo activo manda ataques reales y modifica datos, así que se usó una copia desechable:

- Una base `traza_zap` creada para esto en el PostgreSQL local, con `alembic upgrade head` y `seed --demo` (FISI y FCF), y una contraseña de prueba generada solo para esa base. La base se borró al terminar.
- La web en `http://localhost:8010` con proveedores falsos (`CLASSIFIER_PROVIDER=mock`, `NOTIFICATION_PROVIDER=simulated`), sin Gemini, Telegram, Sentry ni Google, y con las fotos en una carpeta temporal.
- Cuentas de prueba del seed: `solicitante1`, `solicitante2`, `tecnico1`, `admin` (FISI), `admin.fcf`, `solicitante.fcf` y `superadmin`, todas `@traza.test`.

Para repetirlo:

```powershell
# 1. Base desechable: crear traza_zap y apuntar DATABASE_URL a ella solo en esta consola
alembic upgrade head
python -m backend.scripts.seed --demo
python -m backend.workers.process_outbox --once
uvicorn backend.main:app --port 8010
# 2. En otra consola, con TRAZA_PRUEBA_PASSWORD = la SEED_PASSWORD de esa base
python scripts/zap/control_acceso.py --base http://localhost:8010 --salida control.md
# 3. Desde la carpeta de ZAP (zap.bat busca su .jar en la carpeta actual)
zap.bat -cmd -dir <carpeta temporal> -autorun <ruta>\TRAZA\scripts\zap\escaneo_autenticado_local.yaml
```

`control_acceso.py` se niega a correr si la dirección no es `localhost`.

## 1. Control de acceso, petición por petición

`control_acceso_local.md`: **39 de 39 comprobaciones dieron lo esperado.**

| Área | Qué se comprobó | Resultado |
|---|---|---|
| Objetos (regla 8) | Un solicitante no ve el ticket ni la bitácora de otro; un técnico no ve uno no asignado; sin sesión, 401 en la API y 303 al login en las páginas | 403, 401 y 303 |
| Facultades | El admin de la FISI no ve tickets, reglas, panel ni CSV de la FCF, ni el de la FCF los de la FISI. El superadmin sí ve ambas | 403 y 200 |
| Fotos adjuntas | Solo quien ve el ticket; se sirven con `nosniff` y `no-store`; un SVG disfrazado de PNG se rechaza | Correcto |
| CSV | La bandeja exportada no incluye tickets de otra facultad y un título `=cmd…` sale como `'=cmd…` (inyección de fórmulas neutralizada) | Correcto |
| Roles | Solicitante y técnico reciben 403 en `/admin`, `/admin/reglas`, `/monitoreo`, exportaciones y `/superadmin`; el admin, en `/superadmin` | 403 |
| CSRF (D-106) | `/admin/reglas` sin token o con uno inventado | 403 |
| Entradas | XSS en el título sale escapado; ticket vacío da 422; código inexistente da 404 | Correcto |
| Sesión | Cookie `HttpOnly` y `SameSite=Lax`; después de salir, 401 | Correcto |
| Sesión | Una copia de la cookie hecha **antes** de salir sigue valiendo | **200: hallazgo S-3** |

## 2. ZAP con sesión: recorrido con los 4 roles y escaneo activo

El plan `scripts/zap/escaneo_autenticado_local.yaml` inicia sesión por formulario con solicitante, técnico, admin y superadmin. Cada recorrido encontró más direcciones (47, 88, 214 y 360), lo que confirma que la sesión funcionó. Después corrió el escaneo activo como admin, acotado a 15 minutos. Informes: `zap_autenticado_local.html`, `.md` y `.json`.

| ZAP dice | Alerta | Dónde | Verificación | Severidad real |
|---|---|---|---|---|
| Alto (confianza baja) | Path Traversal (6) | `code`, `version`, `resolution_text` en POST de aulas, asignar y resolver | El «ataque» es el último tramo de la propia ruta (`aulas`, `asignar`, `resolver`) y ZAP no muestra evidencia. Esos campos nunca se usan como ruta de archivo: las fotos se guardan con nombre generado por el servidor | **Falso positivo** |
| Alto (confianza media) | SQL Injection (40018) | `hasta` en `/monitoreo/exportar.csv`; `reason` en `/tickets/…/asignar` | Repetido a mano sin el escaneo en curso: `…' AND '1'='1' --`, `…' AND '1'='2' --` y `basura` devuelven **el mismo CSV**. Una fecha inválida se descarta (`date.fromisoformat`, D-66) y todas las consultas usan SQLAlchemy con parámetros (no hay SQL armado con texto en `backend/`). La diferencia que vio ZAP se debe a que el escaneo activo cambiaba los datos mientras comparaba. `reason` se guarda con el ORM y la respuesta es una redirección | **Falso positivo** |
| Medio | Falta token anti-CSRF (10202) | `/telegram`, `/tickets/nuevo`, detalle de ticket | Real, conocido (D-07). `/admin/reglas` ya no aparece | **Medio → S-1** |
| Medio | Sin CSP (10038) | Todas las páginas | Real | **Medio → S-2** |
| Medio | Sitio solo HTTP (10106), sin `X-Frame-Options` (10020), sin `nosniff` (10021) | Todas | Propio de la copia local: en el servidor Caddy pone HTTPS, HSTS, `X-Frame-Options: DENY` y `nosniff`, como ya mostró el escaneo base (`README.md`) | **No aplica** en el servidor |
| Informativo | Pedido de autenticación, sesión, aplicación moderna, fuzzer de agente de usuario, atributo HTML controlado | — | El atributo controlado es el filtro de `/tickets`, escapado por Jinja | Sin riesgo |

**No hay hallazgos altos confirmados.**

## Hallazgos y recomendaciones

| Id | Severidad | Hallazgo | Recomendación | Dueño | Estado |
|---|---|---|---|---|---|
| S-1 | Media | Formularios sin token anti-CSRF, salvo `/admin/reglas` | Extender `core/csrf.py` a los formularios de la tabla de `docs/propuestas/seguridad_csrf_csp.md` | Omar y Johan, con Fabrizio | Propuesta |
| S-2 | Media | Sin `Content-Security-Policy` | Sacar los 6 manejadores en línea y publicar la CSP en Caddy, primero en modo «solo reporte» | Omar (plantillas) y Johan (Caddy) | Propuesta |
| S-3 | Baja | La sesión es una cookie firmada que guarda todo: salir borra la cookie del navegador, pero una copia robada antes sigue sirviendo hasta que vence (`SESSION_MAX_AGE_SECONDS`) | Aceptarlo y documentarlo, o guardar en la sesión una versión del usuario que cambie al salir o al desactivarlo. Lo segundo toca `core/security` y `deps` (Omar) | Omar | Para decidir |
| S-4 | Informativa | Path Traversal y SQL Injection reportados por ZAP | Verificados como falsos positivos (arriba) | — | Cerrado |

## Límites

- Una sola corrida, de 15 minutos de escaneo activo y con un solo rol atacando (admin). No reemplaza una auditoría.
- Local, con proveedores falsos: no prueba Gemini, Telegram ni Google reales.
- Las cabeceras del servidor se revisaron en el escaneo base del 08/12, no en este.
