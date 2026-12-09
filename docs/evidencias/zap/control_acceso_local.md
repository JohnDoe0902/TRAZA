**39 de 39 comprobaciones como se esperaba.**

| Área | Usuario | Comprobación | Esperado | Obtenido | |
|---|---|---|---|---|---|
| Objetos | solicitante1@traza.test | su ticket | 200 | 200 | ✔ |
| Objetos | solicitante2@traza.test | ticket de otro solicitante | 403 | 403 | ✔ |
| Objetos | solicitante2@traza.test | su bitácora | 403 | 403 | ✔ |
| Objetos | tecnico1@traza.test | ticket asignado | 200 | 200 | ✔ |
| Objetos | tecnico1@traza.test | ticket no asignado | 403 | 403 | ✔ |
| Objetos | anónimo | API de tickets | 401 | 401 | ✔ |
| Objetos | anónimo | página de tickets | 303 | 303 | ✔ |
| Fotos | solicitante1@traza.test | su foto | 200 | 200 | ✔ |
| Fotos | solicitante2@traza.test | foto de otro | 403 | 403 | ✔ |
| Fotos | admin.fcf@traza.test | foto de la FISI | 403 | 403 | ✔ |
| Fotos | anónimo | foto sin sesión | 401|303 | 303 | ✔ |
| Fotos | solicitante1@traza.test | nosniff y no-store | sí | sí | ✔ |
| Facultad | admin@traza.test | ticket de la FCF | 403 | 403 | ✔ |
| Facultad | admin.fcf@traza.test | ticket de la FISI | 403 | 403 | ✔ |
| Facultad | admin@traza.test | reglas de la FCF | 403 | 403 | ✔ |
| Facultad | admin@traza.test | panel de la FCF | 403 | 403 | ✔ |
| Facultad | admin@traza.test | CSV del panel de la FCF | 403 | 403 | ✔ |
| CSV | admin@traza.test | bandeja exportada | 200 | 200 | ✔ |
| CSV | admin@traza.test | sin tickets de la FCF | sí | sí | ✔ |
| CSV | admin@traza.test | fórmula neutralizada | sí | sí | ✔ |
| Facultad | superadmin@traza.test | ticket de la FCF | 200 | 200 | ✔ |
| Rol | solicitante1@traza.test | /admin | 403 | 403 | ✔ |
| Rol | solicitante1@traza.test | /admin/reglas | 403 | 403 | ✔ |
| Rol | solicitante1@traza.test | /monitoreo | 403 | 403 | ✔ |
| Rol | solicitante1@traza.test | /admin/exportar.csv | 403 | 403 | ✔ |
| Rol | solicitante1@traza.test | /superadmin | 403 | 403 | ✔ |
| Rol | tecnico1@traza.test | /admin | 403 | 403 | ✔ |
| Rol | tecnico1@traza.test | /admin/reglas | 403 | 403 | ✔ |
| Rol | tecnico1@traza.test | /monitoreo/exportar.csv | 403 | 403 | ✔ |
| Rol | admin@traza.test | /superadmin | 403 | 403 | ✔ |
| CSRF | admin@traza.test | reglas sin token | 403 | 403 | ✔ |
| CSRF | admin@traza.test | reglas con token falso | 403 | 403 | ✔ |
| Entradas | solicitante1@traza.test | XSS en el título se escapa | sí | sí | ✔ |
| Entradas | solicitante1@traza.test | ticket vacío | 422 | 422 | ✔ |
| Entradas | solicitante1@traza.test | SVG disfrazado de PNG | rechazado | rechazado | ✔ |
| Entradas | solicitante1@traza.test | código de ticket inexistente | 404 | 404 | ✔ |
| Sesión | anónimo | cookie HttpOnly y SameSite=Lax | sí | sí | ✔ |
| Sesión | solicitante1@traza.test | después de salir | 401 | 401 | ✔ |
| Sesión | superadmin@traza.test | cookie copiada antes de salir | 200|401 | 200 | ✔ |
