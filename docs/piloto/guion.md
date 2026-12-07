# Guion del piloto (13 y 14/12)

## Objetivo

Ver si 5 a 8 personas que no desarrollaron TRAZA pueden registrar una solicitud, seguirla y confirmar la solución sin ayuda, y medir su opinión con el cuestionario SUS.

Checklist en `checklist.md`; plantillas de participantes, tiempos, respuestas SUS e informe en `plantillas/`. En `tiempos.csv` el resultado es `sola`, `con ayuda` o `no logró`, y el resumen sale de `python scripts/piloto/resumen.py tiempos.csv`.

## Quién hace qué

| Rol | Persona | Qué hace |
|---|---|---|
| Guía | Fabrizio | Recibe, lee las tareas, cronometra, anota y aplica el SUS |
| Técnico | Omar | Atiende las solicitudes del piloto y propone soluciones |
| Administrador y soporte | Johan | Mira la bandeja, ayuda con Telegram y vigila el servidor |

## Antes del primer participante

- [ ] La versión `v2.0` está desplegada y `/health` responde bien.
- [ ] El servidor tiene la clave de Gemini y `CLASSIFIER_PROVIDER=gemini`.
- [ ] Cuentas del piloto creadas: `python -m backend.scripts.seed_pilot` (contraseña distinta de la del seed).
- [ ] Formulario SUS creado y probado.
- [ ] Una ficha de registro por participante y un cronómetro.

## Qué se le dice al participante

> Estamos probando el sistema, no a ti. Participar es voluntario y puedes parar cuando quieras. No pedimos tu nombre: te identificaremos como P1, P2, etc. No escribas datos personales en las solicitudes, porque el texto se envía a un servicio de inteligencia artificial de Google que en su plan gratuito puede usarlo para mejorar sus productos. ¿Aceptas participar?

Si no acepta, no participa. Vincular su Telegram es opcional.

## Tareas

El guía lee cada tarea y no explica cómo hacerla. Si la persona se traba más de 2 minutos, ayuda y anota "con ayuda".

| # | Lo que lee el guía | Se logra cuando | Mientras tanto |
|---|---|---|---|
| T1 | "Entra con la cuenta que te dimos." | Ve "Mis tickets" | |
| T2 | "En el aula donde estás, el proyector no muestra imagen y tienes clase en una hora. Pide ayuda." | La solicitud queda registrada con su código | |
| T3 | "Averigua quién la atiende y qué tan urgente la consideraron." | Dice el técnico y la prioridad | |
| T4 | "El técnico dice que ya lo arregló, pero sigue igual. Respóndele." | Responde "No" y la solicitud queda reabierta | Omar la atiende y propone solución antes de leer T4 |
| T5 | "Ahora sí funciona. Confírmalo." | Responde "Sí" y queda cerrada | Omar propone la segunda solución |
| T6 | "Revisa qué pasó con tu solicitud desde que la creaste." | Abre el historial y explica los pasos | |

## Ficha de registro (una por participante)

| Participante | Perfil (docente, administrativo, estudiante) | Telegram (sí/no) |
|---|---|---|
| P__ | | |

| Tarea | Tiempo | Resultado (sola, con ayuda, no logró) | Qué le costó o qué dijo |
|---|---|---|---|
| T1 | | | |
| T2 | | | |
| T3 | | | |
| T4 | | | |
| T5 | | | |
| T6 | | | |

## Cuestionario SUS (Google Forms)

Después de las tareas y sin comentar las respuestas. Las diez son obligatorias, en escala lineal de 1 (totalmente en desacuerdo) a 5 (totalmente de acuerdo). El título de cada pregunta debe empezar con su número y punto, porque el cálculo lo usa. No actives la recolección de correos.

1. Creo que me gustaría usar TRAZA con frecuencia.
2. Encontré TRAZA innecesariamente complejo.
3. Me pareció que TRAZA era fácil de usar.
4. Creo que necesitaría la ayuda de una persona con conocimientos técnicos para usar TRAZA.
5. Las funciones de TRAZA estaban bien integradas.
6. Me pareció que había demasiada inconsistencia en TRAZA.
7. Imagino que la mayoría de las personas aprendería a usar TRAZA muy rápido.
8. TRAZA me resultó muy engorroso de usar.
9. Me sentí con mucha confianza al usar TRAZA.
10. Necesité aprender muchas cosas antes de poder manejar TRAZA.

Al final, una pregunta abierta y opcional: "¿Qué cambiarías?"

## Resultados

Exporta las respuestas a CSV y corre:

```bash
python scripts/piloto/sus.py respuestas.csv
```

El puntaje va de 0 a 100 y no es un porcentaje; 68 se suele tomar como el promedio de referencia. Con 5 a 8 personas es orientativo y así se presenta en el informe. En `docs/evidencias/piloto.md` van solo los puntajes, los tiempos y las observaciones por P1, P2, etc. El CSV original no se sube al repositorio.
