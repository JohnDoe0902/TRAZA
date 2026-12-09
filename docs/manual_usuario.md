# Manual de usuario de TRAZA

TRAZA registra y sigue las solicitudes de soporte técnico de TI. Cada solicitud recibe un código (`TRZ-0001`), la clasifica el sistema, la atiende un técnico y **solo se cierra cuando la persona que la pidió confirma que el problema se resolvió**. Si nadie responde, el ticket no se cierra.

Este manual explica qué puede hacer cada rol. Las capturas son de la demostración (`python -m backend.scripts.seed --demo`), con datos ficticios.

## Contenido

- [Antes de empezar](#antes-de-empezar)
- [Solicitante](#solicitante)
- [Técnico](#técnico)
- [Administrador](#administrador)
- [Superadministrador](#superadministrador)
- [Preguntas frecuentes](#preguntas-frecuentes)

## Antes de empezar

### Roles

| Rol | Qué hace | Qué ve |
|---|---|---|
| Solicitante | Registra solicitudes, adjunta fotos y confirma si el problema se resolvió | Solo sus propias solicitudes |
| Técnico | Atiende los tickets que le asignan y propone la solución | Solo los tickets asignados a él |
| Administrador | Asigna, valida la clasificación, vigila plazos y gestiona las aulas de su facultad | Todos los tickets de su facultad |
| Superadministrador | Crea facultades y actúa como administrador en todas | Los tickets de todas las facultades |

Si alguien intenta abrir un ticket que no le corresponde, TRAZA responde «No tienes permiso» y el intento queda anotado en la bitácora de ese ticket, visible solo para el administrador.

### Entrar

Abre TRAZA en el navegador (en el servidor del curso, `https://traza-fisi.duckdns.org`; en una PC de desarrollo, `http://localhost:8000`) y escribe tu correo y tu contraseña.

![Pantalla de inicio de sesión](manual_usuario/01_login.png)

Para la demostración, todos los usuarios de prueba usan la contraseña definida en `SEED_PASSWORD` del archivo `.env`:

| Rol | Correo | Facultad |
|---|---|---|
| Solicitante | `solicitante1@traza.test`, `solicitante2@traza.test`, `solicitante3@traza.test` | FISI |
| Técnico | `tecnico1@traza.test`, `tecnico2@traza.test` | FISI |
| Administrador | `admin@traza.test` | FISI |
| Solicitante | `solicitante.fcf@traza.test`, `solicitante2.fcf@traza.test` | FCF |
| Técnico | `tecnico.fcf@traza.test` | FCF |
| Administrador | `admin.fcf@traza.test` | FCF |
| Superadministrador | `superadmin@traza.test` | Todas |

Si TRAZA tiene configurado el login con Google, también aparece **Entrar con Google**. Sirve solo con tu cuenta institucional @unmsm.edu.pe. Si es la primera vez, TRAZA te crea una cuenta de solicitante; si ya tenías una (por ejemplo, de técnico), entras con ella. Una cuenta creada con Google no tiene contraseña: siempre entra con Google.

La sesión dura 8 horas. Para salir, pulsa **Cerrar sesión** arriba a la derecha.

### Estados de un ticket

| Estado | Qué significa |
|---|---|
| Pendiente | Recién registrado. El sistema lo clasifica y lo asigna en unos segundos |
| Asignado | Ya tiene técnico, que aún no empieza |
| En proceso | El técnico está trabajando en él |
| Pendiente de confirmación | El técnico propuso una solución y espera tu respuesta |
| Cerrado | El solicitante confirmó que se resolvió (o el administrador lo cerró con motivo) |
| Reabierto | El solicitante respondió que el problema continúa; vuelve al técnico |

Además, un ticket puede llevar marcas: **Escalado** (se reabrió dos veces y el administrador ya fue avisado), **Plazo vencido** (no se atendió a tiempo según su prioridad) y **Revisión** (posible incidente de seguridad que el administrador debe revisar antes de asignar).

## Solicitante

### Ver mis solicitudes

En **Tickets** aparecen tus solicitudes con su código, estado, prioridad y técnico. Pulsa el código para ver el detalle.

![Lista de solicitudes de un solicitante](manual_usuario/02_mis_solicitudes.png)

### Registrar una solicitud

1. Pulsa **Nueva solicitud**.
2. Escribe un **título** corto (entre 5 y 120 caracteres), por ejemplo «Laboratorio 3 sin internet».
3. En la **descripción** (entre 10 y 2000 caracteres) cuenta qué pasa, desde cuándo y a cuántas personas afecta.
4. Si quieres, indica la **ubicación** y adjunta una **foto del problema** (JPG o PNG de hasta 3 MB).
5. Pulsa **Registrar solicitud**. TRAZA te muestra el código de tu ticket.

![Formulario de nueva solicitud](manual_usuario/03_nueva_solicitud.png)

No necesitas elegir categoría ni prioridad: el sistema las sugiere y las reglas de la facultad deciden la prioridad. Si un campo tiene un error, el formulario lo marca en rojo y no se guarda nada. Si el error fue en la foto, vuelve a elegirla antes de enviar.

### Registrar desde el QR del aula

En las puertas de las aulas y laboratorios hay un código QR. Escanéalo con la cámara del celular:

1. Si no has iniciado sesión, TRAZA te pide entrar y luego te devuelve al formulario.
2. El formulario ya trae el aula y la ubicación. Solo escribe el título y la descripción.
3. La solicitud va al soporte de la facultad del aula, aunque tú seas de otra facultad.

![Formulario abierto desde el QR del aula](manual_usuario/04_formulario_qr.png)

Si el QR es de un aula que ya no existe, el formulario lo avisa y puedes escribir la ubicación a mano.

### Agregar una foto después

En el detalle de un ticket que no esté cerrado, en el recuadro **Fotos**, elige el archivo y pulsa **Agregar foto**. Pueden subir fotos el solicitante, el técnico y el administrador, hasta 5 por ticket. Solo las ve quien puede ver el ticket.

![Detalle de un ticket con una foto adjunta](manual_usuario/15_foto.png)

### Confirmar la solución

Cuando el técnico propone una solución, el ticket pasa a **Pendiente de confirmación** y recibes un aviso. En el detalle verás la solución propuesta y la pregunta **¿El problema quedó solucionado?**

- **Sí, se solucionó**: el ticket se cierra.
- **No, continúa**: el ticket se reabre y vuelve al técnico. Si un ticket se reabre dos veces, se escala al administrador.

![Detalle de un ticket pendiente de confirmación](manual_usuario/05_confirmar.png)

Si no respondes, TRAZA te envía un recordatorio y avisa al administrador, pero **nunca cierra el ticket por su cuenta**. La **Bitácora** de cada ticket muestra todo lo que pasó, con fecha, hora y quién lo hizo.

### Recibir avisos por Telegram

En **Telegram** pulsa **Vincular mi Telegram**, escanea el código con el celular y pulsa **Iniciar** en el chat del bot. Desde ese momento recibes en Telegram los avisos de tus solicitudes y puedes confirmar la solución con un botón.

![Página para vincular Telegram](manual_usuario/06_telegram.png)

En el chat del bot también puedes escribir:

- `/nueva` para registrar una solicitud paso a paso (`/cancelar` la descarta).
- `/mis_tickets` para ver cómo van tus solicitudes abiertas.

## Técnico

### Ver mis tickets

En **Tickets** aparecen solo los tickets asignados a ti, con su prioridad y estado; arriba puedes filtrar por estado y por prioridad. Atiende primero los de prioridad **Crítica** y **Alta**: tienen el plazo más corto.

![Lista de tickets de un técnico](manual_usuario/07_tecnico_lista.png)

### Atender un ticket

1. Abre el ticket y pulsa **Iniciar atención**. El ticket pasa a **En proceso**.
2. Cuando lo resuelvas, escribe en **Solución aplicada** qué hiciste (entre 10 y 2000 caracteres) y pulsa **Proponer solución**.
3. El ticket pasa a **Pendiente de confirmación** y el solicitante recibe el aviso. **Tú no puedes cerrar el ticket**: solo el solicitante lo cierra al confirmar.

![Detalle de un ticket en proceso visto por el técnico](manual_usuario/08_tecnico_detalle.png)

Si el solicitante responde que el problema continúa, el ticket vuelve a ti como **Reabierto** y recibes un aviso. Pulsa **Retomar atención** y repite los pasos. Puedes agregar fotos del arreglo en el recuadro **Fotos**.

Si otra persona cambió el ticket mientras lo tenías abierto, TRAZA te pide recargar la página para no pisar su cambio.

## Administrador

El administrador ve todo lo de su facultad. Además de las páginas de los otros roles tiene **Bandeja**, **Monitoreo**, **Aulas** y **Reglas**.

### Bandeja

**Bandeja** lista los tickets de tu facultad con lo urgente primero: los escalados, luego los de plazo vencido y después por prioridad. Puedes filtrar por estado, prioridad, categoría y técnico, o marcar **Escalados**, **Plazo vencido** o **Requiere revisión**.

![Bandeja del administrador](manual_usuario/09_bandeja.png)

- **Asignar** o **Reasignar**: elige un técnico activo de tu facultad. Para reasignar debes escribir el motivo. Tras guardar vuelves a la bandeja con los mismos filtros.
- **Exportar CSV**: descarga los tickets con los filtros aplicados. El archivo no incluye nombres, correos, teléfonos ni descripciones.

### Validar una clasificación

Los posibles incidentes de seguridad y las clasificaciones dudosas no se asignan solos: llevan la marca **Revisión**. Abre el ticket, revisa la sugerencia del sistema en **Validar clasificación**, corrige categoría, impacto o urgencia si hace falta y pulsa **Validar y liberar asignación**. La prioridad se recalcula con la matriz de la facultad y el ticket se asigna.

![Ticket que requiere revisión del administrador](manual_usuario/10_validar.png)

### Cierre excepcional

Si el solicitante no puede responder (por ejemplo, dejó la universidad), en un ticket **Pendiente de confirmación** aparece **Cierre excepcional**. Escribe el motivo y pulsa **Cerrar sin confirmación**. Queda registrado como cierre del administrador, distinto de una confirmación del solicitante. Úsalo solo cuando sea necesario.

![Cierre excepcional en un ticket pendiente de confirmación](manual_usuario/11_cierre.png)

### Aulas y códigos QR

En **Aulas** registras las aulas y laboratorios de tu facultad:

1. En **Nueva aula** escribe un código (letras, números y guiones, por ejemplo `LAB-3`) y el nombre que verá el técnico.
2. Pulsa **Agregar aula**. Puedes cambiar el nombre con **Guardar** o borrar el aula con **Eliminar**.
3. Pulsa **Imprimir los QR** para obtener una página con un QR por aula. Imprímela y pega cada código en la puerta de su aula.

![Gestión de aulas](manual_usuario/12_aulas.png)

![Página imprimible con los QR de las aulas](manual_usuario/13_imprimir.png)

Si borras un aula, sus tickets no cambian, pero su QR deja de funcionar.

### Reglas de prioridad y plazos

En **Reglas** decides qué prioridad recibe cada combinación de impacto y urgencia, y cuántos minutos hay para la primera atención de cada prioridad. Cambia lo que necesites y pulsa **Guardar reglas**. Cada vez que guardas se crea una versión nueva y abajo queda quién cambió qué. Solo afecta a los tickets que se clasifiquen desde ese momento.

Si tu facultad todavía no tiene reglas propias, la página lo avisa y muestra las de la FISI. Si otra persona guardó mientras tenías la página abierta, TRAZA te pide recargar para no pisar su cambio.

### Monitoreo y alertas

**Monitoreo** muestra los indicadores de tu facultad: tickets registrados y cerrados por día, alertas activas y el uso de la clasificación automática. Se puede filtrar y exportar en CSV.

TRAZA te avisa (por Telegram, si lo vinculaste) cuando vence el plazo de un ticket crítico o alto, cuando un solicitante no confirma, cuando no hay técnicos disponibles, cuando falla un envío o cuando un ticket se escala. Cada alerta queda también en la bitácora del ticket.

## Superadministrador

El superadministrador no pertenece a ninguna facultad: actúa como administrador en todas (bandeja, asignación, validación, cierre excepcional, aulas, reglas y monitoreo) y además gestiona las facultades. En **Reglas** y en **Monitoreo** elige la facultad en el selector de arriba; en Monitoreo también puede ver todas juntas.

### Crear una facultad

En **Facultades** ves cada facultad con sus administradores y cuántos usuarios y tickets tiene. Para crear una:

1. Escribe el **código** (por ejemplo `FCF`) y el **nombre** de la facultad.
2. Completa los datos de **su primer administrador**: nombre, correo y una contraseña inicial de al menos 8 caracteres.
3. Pulsa **Crear facultad** y entrega la contraseña al administrador por un canal privado.

![Página de facultades del superadministrador](manual_usuario/14_facultades.png)

Toda facultad nace con su administrador, para que ninguna quede sin responsable. En **Aulas**, el superadministrador ve las aulas de todas las facultades y elige la facultad al crear una.

## Preguntas frecuentes

**Me sale «No tienes permiso para ver este ticket».** Solo puedes ver tus solicitudes (solicitante), las asignadas a ti (técnico) o las de tu facultad (administrador). El intento queda registrado.

**Mi foto no se sube.** Solo se aceptan fotos JPG o PNG de hasta 3 MB. Un archivo de otro tipo no se acepta aunque se le cambie la extensión. Un ticket cerrado no acepta fotos, y cada ticket admite hasta 5.

**El técnico dice que lo resolvió, pero el ticket sigue abierto.** Es lo esperado: falta tu confirmación. Entra al ticket y responde **Sí, se solucionó** o **No, continúa**.

**Escaneé el QR y dice que no encuentra el aula.** El aula se borró o el código cambió. Escribe la ubicación a mano y avisa al administrador de la facultad para que reimprima el QR.

**No puedo entrar.** Revisa el correo y la contraseña. Si tu cuenta fue desactivada o no la tienes, comunícate con el administrador de tu facultad.

**¿Qué es el Simulador?** Una página solo para desarrollo y demostración que muestra los mensajes como si se enviaran por mensajería, sin salir a la red. En el servidor real los avisos llegan por Telegram.
