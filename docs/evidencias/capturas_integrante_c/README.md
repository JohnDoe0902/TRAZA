# Capturas del integrante C (IA y monitoreo)

Capturas reales tomadas el 08/12/2026 por la noche. De la 01 a la 10, en una copia local; de la 11 a la 14, en el servidor (la 13 y la 14 con un ticket de prueba que se cerró al terminar).

## Cómo se tomaron

- **Sistema (01 a 07):** copia local en `http://localhost:8010`, con el código de `feature/pulido-entrega-final-fabrizio`.
  - Base desechable con `seed --demo`: FISI 40 tickets, FCF 7, cuentas `@traza.test` con nombres inventados.
  - 3 tickets sintéticos más (TRZ-0048 a TRZ-0050), registrados por la API como `solicitante1@traza.test`.
  - El worker corría con `CLASSIFIER_PROVIDER=gemini`: TRZ-0048 y TRZ-0049 los clasificó **Gemini real**. TRZ-0050 se clasificó con una clave inválida a propósito, para provocar el **respaldo real**.
  - Chrome sin interfaz (`--headless`), 1280 px de ancho; la 03b a 375 px.
  - Nada se hizo contra el servidor compartido.
- **Sentry (08):** proyecto de pruebas `traza-pruebas`, en el navegador.
- **ZAP (09):** el reporte guardado del escaneo con sesión (`../zap/zap_autenticado_local.html`).
- **Pruebas (10):** el reporte de cobertura de la corrida completa de esta rama.

Ninguna captura muestra contraseñas, claves, el DSN de Sentry, correos personales ni teléfonos reales.

## Índice

| Archivo | Qué muestra | Requisito que demuestra |
|---|---|---|
| `01_panel_todas_las_facultades.png` | `/monitoreo` del superadministrador con «Todas»: 50 tickets, alertas, gráficos, uso de Gemini y evaluación controlada | C-4, C-5 (panel y métricas), C-10 (vista de todas las facultades) |
| `02_panel_por_facultad_fcf.png` | El mismo panel con la facultad FCF elegida: solo sus 7 tickets, también en la serie por día | C-10 (panel por facultad), CP-25 |
| `03_matriz_de_prioridad.png` | Matriz impacto × urgencia y plazos de atención de la FISI, versión 2 | C-7, CP-31 (reglas editables), RN-04 (la matriz decide) |
| `03b_matriz_en_celular.png` | `/admin/reglas` a 375 px: la tabla se desplaza y no corta «Crítica» | Diseño responsive (corrección del 08/12) |
| `04_historial_de_reglas.png` | «Últimos cambios»: v2 de Ana Torres (Equipo × Baja: Media → Alta; Crítica 15 → 20 min) y v1 inicial | C-7 (versión e historial de reglas) |
| `04b_reglas_fcf_heredadas.png` | El superadmin ve la FCF, que hereda las reglas de la FISI | C-7 (FISI por defecto), D-101 |
| `04c_reglas_validacion.png` | Plazo de 0 minutos rechazado: «Revisa los campos marcados. No se guardó nada.» | CP-31 (validación), mensajes de error |
| `05_clasificacion_gemini_trz0048.png` | Ticket clasificado por Gemini real: Redes, área completa, urgencia alta → crítica; confianza y justificación; bitácora y asignación automática | C-1, C-2, RN-04 |
| `06_respaldo_con_reglas_trz0050.png` | Gemini falló: «Clasificación por reglas (respaldo)», luego clasificación y asignación; el ticket no se perdió | C-2, RN-05, regla 6 (fallback siempre), CP-06 |
| `07_metricas_de_ia.png` | «Inteligencia artificial en uso»: 3 llamadas medidas, éxito 67 %, respaldo 1 (33 %), P50 · P95 · P99, tokens, error con correlación; evaluación controlada marcada «no es uso real» | C-10, observabilidad de la IA |
| `08_sentry_tres_eventos_sin_datos.png` | Los 3 eventos de la prueba real del 08/12 (web, worker y bot), con «(No error message)»: el texto con los señuelos no viajó | C-10, RNF-02 (Sentry sin datos personales) |
| `09_zap_autenticado_local.png` | Resumen del reporte de ZAP con sesión en la copia local. Las 2 alertas altas se verificaron a mano como falsos positivos (`../zap/autenticado.md`) | Seguridad (OWASP), D-106 |
| `10_pruebas_cobertura.png` | Cobertura de `backend`: 97 % en la corrida de 1033 aprobadas, 44 omitidas y 1 falla esperada | Pruebas automatizadas (`../pruebas_omitidas.md`) |
| `11_servidor_panel_fisi.jpg` | **Servidor de Azure**, admin de la FISI: 14 tickets reales de prueba, alertas y la serie por día | C-10 en el servidor, paso 8b de `../validacion_operativa.md` |
| `12_servidor_ia_en_uso.jpg` | **Servidor de Azure**: 8 llamadas medidas a Gemini y 2 respaldos por tiempo agotado con su correlación. Los 2 respaldos son simulacros de falla (TRZ-0009 y TRZ-0014) y suben la latencia del panel: ver `../validacion_operativa.md` | Observabilidad de la IA en el servidor (paso 8b) |
| `13_servidor_gemini_trz0015.jpg` | **Servidor**: TRZ-0015 clasificado por Gemini real (crítica) y asignado solo a Carla Ríos | C-1, C-2 en el servidor, paso 1 |
| `14_servidor_trz0015_cerrado.jpg` | **Servidor**: el mismo ticket cerrado por el solicitante, con la bitácora completa | Regla 1 (solo el usuario cierra), paso 9 |

## Para leerlas bien

- **Tiempos de atención «< 1 min».** Los datos de demostración se crean todos juntos, por eso los tiempos de atención salen así y la serie por día tiene un solo punto. No son cifras de operación.
- **Cifras de la 07.** Son 3 llamadas en la copia local: prueban la medición, no son estadística de uso.
- **Evaluación controlada.** Sale de 200 solicitudes sintéticas cuyas etiquetas se hicieron con ayuda de IA, **sin revisión humana**.

## Cómo repetirlas

Los scripts de apoyo no están en el repositorio. Los pasos son los mismos de `../zap/autenticado.md`, sección «Entorno aislado»:

1. Crear una base desechable, `alembic upgrade head`, `python -m backend.scripts.seed --demo` y `python -m backend.workers.process_outbox --once`.
2. `uvicorn backend.main:app --port 8010` y, aparte, el worker.
3. Entrar con las cuentas del seed y abrir las páginas de la tabla.
