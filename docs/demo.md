# Cómo correr la demo de TRAZA

Guía para quien va a mostrar TRAZA en su propia PC con Windows. Arranca todo con un doble clic.

## 1. Una sola vez: preparar la PC

1. Instalar **Git**, **Python 3.13** y **Docker Desktop**.
2. Clonar el repositorio y entrar a la carpeta:
   ```powershell
   git clone https://github.com/JohnDoe0902/TRAZA.git
   cd TRAZA
   ```
3. Crear el entorno de Python e instalar las dependencias:
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
4. Copiar `.env.example` como `.env` y llenar:

   | Variable | Qué poner |
   |---|---|
   | `SECRET_KEY` | Un texto largo y aleatorio (mínimo 16 caracteres) |
   | `SEED_PASSWORD` | La contraseña que tendrán todos los usuarios de prueba |
   | `NOTIFICATION_PROVIDER` | `telegram` para usar el bot, o `simulated` si no hay internet |
   | `TELEGRAM_BOT_TOKEN` | El token de **tu propio bot** (paso 2) |

   El `.env` nunca se sube al repositorio ni se comparte por chat.

## 2. Una sola vez: crear tu bot de Telegram

1. En Telegram, busca **@BotFather** y escríbele `/newbot`.
2. Ponle un nombre (por ejemplo «TRAZA Demo G3») y un usuario que termine en `bot`.
3. Copia el token que te da y pégalo en tu `.env` como `TELEGRAM_BOT_TOKEN=...`.

No hace falta escribir el nombre del bot: TRAZA lo obtiene solo a partir del token. Cada PC usa su propio bot; los tokens no se comparten.

## 3. Arrancar la demo

Doble clic en **`iniciar_demo.cmd`** (en la raíz del proyecto). El script:

1. Revisa el `.env`.
2. Abre Docker Desktop si estaba cerrado y espera a que arranque.
3. Levanta la base de datos, aplica las migraciones y carga los usuarios de prueba.
4. Abre tres ventanas: **TRAZA · web**, **TRAZA · worker** y **TRAZA · bot de Telegram**.
5. Espera a que la web responda y abre el navegador en `http://localhost:8000`.

El primer arranque del día puede tardar un poco más. Si algo falla, el script dice qué falta y qué hacer.

**Usuarios de prueba** (contraseña: la de `SEED_PASSWORD`):

| Rol | Correo |
|---|---|
| Solicitante | `solicitante1@traza.test`, `solicitante2@traza.test`, `solicitante3@traza.test` |
| Técnico | `tecnico1@traza.test`, `tecnico2@traza.test`, `tecnico3@traza.test` |
| Administrador | `admin@traza.test` |

## 4. Vincular el Telegram de cada integrante

Cada persona usa **un usuario distinto**:

1. Entra a la web con su usuario.
2. Menú **Telegram** → **Vincular mi Telegram**.
3. Escanea el código QR con la cámara del celular y pulsa **Iniciar** en el chat del bot.
4. El bot responde «¡Listo!». Desde ahí le llegan los avisos de su rol.

Un Telegram va con una sola cuenta. Para cambiarla: entrar con la cuenta vieja → **Telegram** → **Desvincular**, y volver a escanear con la nueva.

## 5. Guion corto de la demo

1. Como **solicitante**, registrar «Laboratorio 3 sin internet» en **Nueva solicitud**. Llega el aviso al Telegram.
2. En segundos el worker lo clasifica, fija la prioridad y lo asigna. Llega el aviso de técnico asignado.
3. Como **técnico**, iniciar la atención y proponer la solución. Al solicitante le llega la pregunta con botones.
4. Pulsar **No, continúa** → el ticket se reabre y se avisa al técnico.
5. El técnico propone otra solución → pulsar **Sí, se solucionó** → el ticket queda **Cerrado**.
6. Abrir el detalle del ticket: la bitácora muestra cada paso con hora y responsable.
7. Abrir `http://localhost:8000/health`: estado de la base, del worker y de la cola.
8. Desde el Telegram del solicitante escribir `/nueva` al bot, responder los tres pasos y pulsar **Registrar**. El ticket aparece en la web con su código.
9. Escribir `/mis_tickets` al bot: muestra el ticket recién registrado con su estado.
10. En el servidor mostrar que sin Gemini no se pierde nada. Correr `bash scripts/servidor/simular_fallo.sh gemini on` y registrar una solicitud. Unos 15 segundos después ya está clasificada con reglas y su bitácora muestra `CLASSIFICATION_FALLBACK`. No se asigna sola: queda en la bandeja esperando que el administrador valide la clasificación (D-110), y al validarla se asigna. Al terminar correr `bash scripts/servidor/simular_fallo.sh gemini off`.

Para el paso 10 no sirve borrar `GEMINI_API_KEY` del `.env`. Sin clave el worker no arranca y la solicitud se queda en `PENDIENTE`. El simulacro deja la clave como está y solo impide que el worker llegue a Gemini (D-76).

## 6. Cerrar la demo

Doble clic en **`detener_demo.cmd`**. Cierra la web, el worker y el bot; la base queda encendida para que el próximo arranque sea más rápido. Para apagar también la base:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\detener_demo.ps1 -TambienBase
```

## Otra forma: todo en Docker

En una PC con Docker y sin Python basta el `.env` y este comando en la carpeta del proyecto. Con `COMPOSE_PROFILES=telegram` en el `.env` también arranca el bot.

```powershell
docker compose up -d --build
```

La web queda en http://localhost:8000. Para apagarla: `docker compose stop web worker bot`. No la uses junto con `iniciar_demo.cmd`; el script avisa si TRAZA ya corre en Docker.

## Si no hay internet en el aula

En el `.env`, cambiar `NOTIFICATION_PROVIDER=telegram` por `NOTIFICATION_PROVIDER=simulated` y volver a arrancar. Los avisos y los botones Sí / No se ven en la página **Simulador** de la web, sin Telegram.

## Problemas frecuentes

| Problema | Qué hacer |
|---|---|
| «Docker no responde» | Abrir Docker Desktop, esperar «Engine running» y volver a ejecutar |
| «El puerto 8000 ya está en uso» | La demo ya está abierta: cerrarla con `detener_demo.cmd` y volver a intentar |
| El bot responde «Este Telegram ya está vinculado a otra cuenta» | Desvincular desde la cuenta que indica el bot y volver a escanear |
| No llegan avisos a Telegram | Revisar que la ventana **TRAZA · bot de Telegram** esté abierta y que esa cuenta esté vinculada |
