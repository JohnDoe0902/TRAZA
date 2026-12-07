# Prueba del clasificador con Gemini real (C-6)

> **Prueba preliminar.** Son 5 textos: sirve para comprobar que la conexión y el esquema funcionan, no para estimar la exactitud de Gemini (4 de 5 no significa 80 % en general). La medición con 200 casos está en `evaluacion_gemini.md`. El caso fallado («Sin acceso al sistema de trámites») se analiza allí: es ambiguo y la especificación y el dataset lo etiquetan distinto.

Salida de `python -m backend.scripts.try_classifier` con `CLASSIFIER_PROVIDER=gemini` y la clave del plan gratuito, el 07/12/2026. Son los 5 textos del seed (sección 19). Se corrió dos veces seguidas y se copian las dos salidas completas.

En la primera, Gemini devolvió un error del servidor en el cuarto texto y se clasificó con reglas, que es el respaldo previsto (RN-05). En la segunda respondió los cinco. En las dos coinciden 4 de 5 en categoría y prioridad. La confianza y la urgencia pueden variar entre corridas.

## Primera corrida

```text
Proveedor: gemini · modelo gemini-3.5-flash-lite
OK Laboratorio 3 sin internet
    obtenido: REDES · AREA · ALTA -> CRITICA (gemini, confianza 0.95)
    esperado: REDES · AREA · ALTA -> CRITICA
OK Impresora sin tinta
    obtenido: HARDWARE · INDIVIDUAL · BAJA -> BAJA (gemini, confianza 0.95)
    esperado: HARDWARE · INDIVIDUAL · BAJA -> BAJA
OK Sin acceso a la plataforma interna
    obtenido: ACCESOS · INDIVIDUAL · MEDIA -> MEDIA (gemini, confianza 0.90)
    esperado: ACCESOS · INDIVIDUAL · MEDIA -> MEDIA
  Sin acceso al sistema de trámites: falló (InternalServerError); se usaría el respaldo por reglas
-- Sin acceso al sistema de trámites
    obtenido: ACCESOS · EQUIPO · MEDIA -> ALTA (rules)
    esperado: SOFTWARE · EQUIPO · ALTA -> ALTA
OK Correo sospechoso
    obtenido: SEGURIDAD · INDIVIDUAL · MEDIA -> Revisión humana (gemini, confianza 0.95)
    esperado: SEGURIDAD · (por evaluar) · ALTA -> Revisión humana

Coinciden en categoría y prioridad: 4 de 5
```

## Segunda corrida

```text
Proveedor: gemini · modelo gemini-3.5-flash-lite
OK Laboratorio 3 sin internet
    obtenido: REDES · AREA · ALTA -> CRITICA (gemini, confianza 0.95)
    esperado: REDES · AREA · ALTA -> CRITICA
OK Impresora sin tinta
    obtenido: HARDWARE · INDIVIDUAL · BAJA -> BAJA (gemini, confianza 0.95)
    esperado: HARDWARE · INDIVIDUAL · BAJA -> BAJA
OK Sin acceso a la plataforma interna
    obtenido: ACCESOS · INDIVIDUAL · MEDIA -> MEDIA (gemini, confianza 0.80)
    esperado: ACCESOS · INDIVIDUAL · MEDIA -> MEDIA
-- Sin acceso al sistema de trámites
    obtenido: ACCESOS · EQUIPO · MEDIA -> ALTA (gemini, confianza 0.90)
    esperado: SOFTWARE · EQUIPO · ALTA -> ALTA
OK Correo sospechoso
    obtenido: SEGURIDAD · INDIVIDUAL · ALTA -> Revisión humana (gemini, confianza 0.95)
    esperado: SEGURIDAD · (por evaluar) · ALTA -> Revisión humana

Coinciden en categoría y prioridad: 4 de 5
```
