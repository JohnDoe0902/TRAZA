# Escaneo base de OWASP ZAP sobre el servidor

**Fecha:** 08/12/2026, 19:05 (hora de Lima). **Objetivo:** `https://traza-fisi.duckdns.org`, con la versión que Johan desplegó ese día (`main` en `20a9524`). **Herramienta:** ZAP 2.17.1 (versión multiplataforma, Java 21), sin Docker. **Lo corrió:** Fabrizio, con aviso previo al equipo.

## Qué se hizo

Solo el escaneo base, como pide la hoja de ruta: la VM tiene menos de 1 GB de memoria y el escaneo activo manda miles de pedidos. El plan `scripts/zap/escaneo_base.yaml` hace lo mismo que `zap-baseline.py`: recorre el sitio un minuto como máximo (con 2 hilos) y analiza las respuestas sin atacar.

```powershell
zap.bat -cmd -dir <carpeta temporal> -autorun scripts\zap\escaneo_base.yaml
```

**Alcance:** sin sesión iniciada. El recorrido encontró 9 direcciones, todas públicas: la portada, `/login` y sus variantes, y los archivos estáticos. Las páginas que requieren usuario (bandeja, monitoreo, reglas) **no se revisaron**.

Archivos: `zap_escaneo_base.html` (informe completo), `zap_escaneo_base.md` y `zap_escaneo_base.json`.

## Resultado

| Riesgo (confianza) | Alerta | Dónde | Lectura |
|---|---|---|---|
| Medio (baja) | Falta un token anti-CSRF (10202) | Formulario de `/login` | Conocido: el CSRF está pendiente en todo el sistema (D-07). La cookie de sesión va con `SameSite=Lax`, que frena el envío desde otro sitio en los navegadores actuales, pero no reemplaza el token |
| Medio (alta) | No hay cabecera `Content-Security-Policy` (10038) | Portada y `/login` | Real. El resto de cabeceras sí están: `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` y `Referrer-Policy` |
| Informativo | Pedido de autenticación identificado (10111) | `/login` | Solo informa que ahí se inicia sesión |
| Informativo | Revisar `Cache-Control` (10015) | Portada y `/login` | Sin datos personales en esas páginas |
| Informativo | Atributo HTML controlado por el usuario (10031) | `/login?siguiente=…` | El valor sale escapado por Jinja y `after_login_path` solo acepta rutas internas: no hay XSS ni redirección abierta (`test_rooms_qr.py` prueba `//sitio-malo.test` y variantes) |

**Sin alertas de riesgo alto ni bajo.**

## Qué se recomienda (no se cambió nada)

1. **CSP:** agregar en Caddy una política que permita solo el propio sitio y `cdn.jsdelivr.net` (Bootstrap y Chart.js, que ya llevan `integrity`). Antes hay que sacar los manejadores en línea (`onsubmit` en `admin/aulas.html`, `onclick` en `admin/aulas_imprimir.html` y cuatro `onchange` en `tickets/list.html` y `simulator.html`) a un archivo JS, porque una CSP estricta los bloquea. La política y la lista están en `docs/propuestas/seguridad_csrf_csp.md`. La cabecera le corresponde a Johan (servidor).
2. **CSRF (D-07):** `/admin/reglas` ya exige token (D-106). El resto, en `docs/propuestas/seguridad_csrf_csp.md`.
3. **Con sesión:** hecho en una copia local con escaneo activo, sin tocar el servidor (`autenticado.md`).
