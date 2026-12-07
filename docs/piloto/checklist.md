# Checklist del piloto (13 y 14/12)

El guion, las tareas, el consentimiento y el SUS están en `guion.md`.

## Antes (hasta el sáb 12/12)

- [ ] 5 a 8 personas que no desarrollaron TRAZA confirmadas, con día y hora
- [ ] `v2.0` desplegada y `/health` en `ok` (Johan)
- [ ] `CLASSIFIER_PROVIDER=gemini` en el servidor y un ticket de prueba clasificado (Johan)
- [ ] Cuentas creadas: `python -m backend.scripts.seed_pilot`, con contraseña distinta de la del seed
- [ ] Formulario SUS creado con los 10 títulos numerados, sin recoger correos, y probado una vez
- [ ] Copias de `plantillas/participantes.csv` y `plantillas/tiempos.csv` **fuera del repositorio**
- [ ] Omar confirma que hará de técnico y Johan de administrador y soporte
- [ ] Decidido qué hacer con D-89 (si Gemini cae, los tickets se asignan solos)
- [ ] Ensayo completo con una persona del equipo, cronometrado (no se cuenta en los resultados)
- [ ] Copia de seguridad antes de empezar (Johan)

## Con cada participante

- [ ] Leer el texto de consentimiento; si no acepta, no participa
- [ ] Anotar como P1, P2…: sin nombre, correo ni teléfono
- [ ] Cronometrar cada tarea; resultado: `sola`, `con ayuda` o `no logró`
- [ ] Ayudar solo después de 2 minutos
- [ ] Anotar lo que dijo o le costó, con sus palabras
- [ ] SUS sin comentar las respuestas
- [ ] Cerrar sesión antes del siguiente

## Después (14/12)

- [ ] Descargar el CSV del formulario (no se sube al repositorio)
- [ ] `python scripts/piloto/resumen.py tiempos.csv`
- [ ] `python scripts/piloto/sus.py respuestas.csv`
- [ ] Copiar `plantillas/informe.md` a `docs/evidencias/piloto.md` y completar solo con lo medido
- [ ] Exportar el CSV del panel: esas son las métricas operativas
- [ ] Desactivar las cuentas del piloto
