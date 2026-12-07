"""Instrucciones candidatas para el clasificador, en evaluación (D-87).

`CLASSIFIER_INSTRUCTIONS` de `openai_provider` es la versión en uso (v1). La v2 solo precisa
las definiciones de categoría que confundían a Gemini en el tramo de desarrollo del dataset
(filas 1 a 100 en el orden de `ml.evaluate.spread`): pedidos de servicio que mencionan un
equipo o un programa y que el dataset etiqueta como OTROS. Se redactó sin mirar las filas 101
a 200, que quedan como tramo de validación independiente. No menciona ningún caso concreto.
"""

from backend.integrations.openai_provider import CLASSIFIER_INSTRUCTIONS

V1_CATEGORIES = """\
Categorías:
- REDES: internet, wifi, red cableada, conectividad.
- HARDWARE: equipos físicos: computadoras, impresoras, monitores, proyectores, periféricos.
- SOFTWARE: programas, sistemas institucionales, instalación o fallas de aplicaciones.
- ACCESOS: cuentas, contraseñas, permisos, usuarios bloqueados.
- SEGURIDAD: phishing, credenciales expuestas, virus, malware, accesos sospechosos.
- OTROS: lo que no encaje en las anteriores.
"""

V2_CATEGORIES = """\
Categorías (elige según el problema o pedido principal, no según el objeto que se menciona):
- REDES: falta o lentitud de internet, wifi, red cableada o conectividad.
- HARDWARE: falla, daño o mal funcionamiento físico de un equipo: computadoras, impresoras, \
monitores, proyectores, periféricos.
- SOFTWARE: error, falla o instalación de un programa o de un sistema institucional.
- ACCESOS: cuentas, contraseñas, permisos, usuarios bloqueados o claves que no se aceptan, \
aunque sean de la red o de un equipo.
- SEGURIDAD: phishing, credenciales expuestas, virus, malware, accesos sospechosos, robo de \
información.
- OTROS: pedidos de servicio que no son una falla ni un problema de acceso: préstamos, \
traslados o cambios de ubicación, limpieza, inventario, capacitaciones, apoyo en eventos o \
copias de información a pedido, aunque mencionen un equipo o un programa.
"""

if V1_CATEGORIES not in CLASSIFIER_INSTRUCTIONS:  # pragma: no cover - aviso al editar la v1
    raise RuntimeError("Las categorías de la v1 cambiaron: actualiza ml/prompts.py")

INSTRUCTIONS = {
    "v1": CLASSIFIER_INSTRUCTIONS,
    "v2": CLASSIFIER_INSTRUCTIONS.replace(V1_CATEGORIES, V2_CATEGORIES),
}
