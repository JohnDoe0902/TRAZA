# CSRF y CSP en todo TRAZA (hallazgos medios de ZAP)

**Estado: propuesta para el equipo.** La parte de Fabrizio está hecha (D-106). Lo demás toca formularios y archivos de Omar y Johan, así que no se cambió sin acordarlo.

## De dónde sale

El escaneo base de ZAP del 08/12 (`docs/evidencias/zap/`) dio 0 altas y 2 medias:

| Hallazgo | Riesgo | Situación |
|---|---|---|
| Formularios sin token anti-CSRF (10010) | Medio | Conocido desde D-07. Hoy la defensa es la cookie `SameSite=Lax`, que bloquea el POST desde otro sitio en navegadores actuales. No cubre navegadores viejos ni un subdominio comprometido |
| Sin cabecera `Content-Security-Policy` (10038) | Medio | Sin CSP, una inyección HTML que se escape del autoescape de Jinja2 podría ejecutar scripts |

## Hecho (Fabrizio, D-106)

- `backend/core/csrf.py`: un token por sesión (`secrets.token_urlsafe(32)`) guardado en la cookie firmada y comparado con `hmac.compare_digest`. Sin dependencias nuevas.
- `/admin/reglas` lo exige antes de leer el formulario. Sin token, con uno inventado o con el de otra sesión: 403 y las reglas no cambian (`test_rules_page.py`, 5 casos).
- `monitoreo_panel.html` ya no tiene estilos en línea: el color de las leyendas va en `data-color` y lo aplica `monitoreo.js`. Así el panel funciona con una CSP sin `'unsafe-inline'` en `style-src` para atributos.

## Propuesta para el resto

### 1. CSRF en los demás formularios

Usar el mismo `csrf.py`: el formulario agrega `<input type="hidden" name="csrf_token" value="{{ csrf_token }}">` y la ruta llama a `verify_csrf(request, form.get("csrf_token"))`.

| Formulario | Plantilla | Dueño |
|---|---|---|
| Aulas (crear, eliminar) | `admin/aulas.html` | Omar |
| Bandeja del admin | `admin/bandeja.html` | Omar |
| Facultades del superadmin | `superadmin/facultades.html` | Omar |
| Nuevo ticket, detalle (iniciar, resolver, fotos) | `tickets/new.html`, `tickets/detail.html` | Omar |
| Salir (`base.html`) | `base.html` | Omar |
| Vincular Telegram | `telegram.html` | Johan |
| Simulador | `simulator.html` | Johan |

**No se toca:**

- `/login`: un CSRF en el login solo puede iniciar sesión con la cuenta del atacante. Si se quiere cubrir, el token se crea en el GET del login con la sesión anónima.
- Google: `/auth/google` ya usa `state` y `nonce` (D-102). El token de CSRF no participa.
- Telegram: el bot pregunta con `getUpdates` desde el worker (`workers/telegram_bot.py`); no hay webhook ni formulario que proteger.
- La API JSON (`/api/...`): un formulario de otro sitio no puede mandar `application/json` sin preflight de CORS, y TRAZA no configura CORS (no hay `CORSMiddleware`).

Una alternativa con menos cambios es un middleware que exija el token en todo POST de formulario. Es más fácil olvidarse de nada, pero rompe a la vez todas las pruebas que hoy postean formularios sin token, así que conviene hacerlo en un solo PR acordado.

### 2. CSP

Cabecera propuesta, en un middleware de `main.py` o en Caddy (Johan):

```text
Content-Security-Policy: default-src 'self'; script-src 'self' https://cdn.jsdelivr.net;
  style-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; connect-src 'self';
  frame-ancestors 'none'; base-uri 'self'; form-action 'self'
```

- Bootstrap y Chart.js salen de `cdn.jsdelivr.net`; por eso está en `script-src` y `style-src`.
- `<script type="application/json">` del panel no se ejecuta, así que la CSP no lo bloquea.
- El login con Google es un enlace y una redirección (D-102), no un formulario: `form-action 'self'` no lo afecta.
- Antes de activarla hay que sacar los manejadores en línea, que una CSP sin `'unsafe-inline'` bloquea:

| Manejador | Plantilla | Dueño |
|---|---|---|
| `onsubmit="return confirm(...)"` | `admin/aulas.html` | Omar |
| `onclick="window.print()"` | `admin/aulas_imprimir.html` | Omar |
| `onchange="this.form.submit()"` (3) | `tickets/list.html` | Omar |
| `onchange="this.form.submit()"` | `simulator.html` | Johan |

Se resuelven con un `static/js/formularios.js` de pocas líneas que escuche `data-confirmar` y `data-enviar-al-cambiar`.

**Paso seguro:** publicarla primero como `Content-Security-Policy-Report-Only` un día en el servidor y revisar la consola antes de pasarla a obligatoria.

## Para decidir

> ZAP marcó CSRF y falta de CSP como medias. Ya protegí `/admin/reglas` con un token por sesión y dejé el panel sin estilos en línea. ¿Agregamos el token a sus formularios (Omar: aulas, bandeja, facultades, tickets; Johan: Telegram y simulador) y la CSP en Caddy en modo «solo reporte» antes del congelamiento?
