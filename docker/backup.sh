#!/bin/sh
# Copias de seguridad de la base y de las fotos adjuntas (B-11 y D-100). Corre dentro del
# contenedor backup.
#   backup.sh        hace una copia al arrancar y luego una cada BACKUP_EVERY_HOURS
#   backup.sh once   hace una sola copia y termina
#
# Guarda archivos traza-AAAAMMDD-HHMMSS.dump en /backups y deja solo los últimos BACKUP_KEEP.
# Si BACKUP_ATTACHMENTS_DIR apunta a la carpeta de las fotos deja al lado
# traza-AAAAMMDD-HHMMSS-fotos.tar con la misma fecha. Las fotos se empaquetan después de la
# base: la web guarda el archivo antes que su fila, así que toda foto que conoce la copia de
# la base ya está en el disco. Si las fotos fallan no queda ninguna de las dos.
# Si hay BACKUP_PUSH_URL avisa a Uptime Kuma después de cada copia buena. Si un día no
# llega ese aviso Kuma da la alerta.
# Cuando la máquina se reinicia la base tarda un poco en aceptar conexiones. Por eso en el
# modo normal una copia que falla se intenta otra vez cada BACKUP_RETRY_SECONDS hasta
# completar BACKUP_RETRIES intentos. El compose no las pasa así que en el servidor quedan
# en 60 segundos y 10 intentos. Las pruebas las bajan para no esperar.

set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP="${BACKUP_KEEP:-7}"
EVERY_HOURS="${BACKUP_EVERY_HOURS:-24}"
RETRIES="${BACKUP_RETRIES:-10}"
RETRY_SECONDS="${BACKUP_RETRY_SECONDS:-60}"
# Vacío en una PC o en las pruebas que solo copian la base
ATTACHMENTS_DIR="${BACKUP_ATTACHMENTS_DIR:-}"
# Kuma muestra la dirección con ?status=up... al final. Se quita para armarla aquí
PUSH_URL="${BACKUP_PUSH_URL:-}"
PUSH_URL="${PUSH_URL%%\?*}"

# Corta con el mensaje si algún valor no es un número mayor que cero
require_positive() {
    message="$1"
    shift
    for value in "$@"; do
        case "$value" in
            '' | *[!0-9]* | 0)
                echo "$message"
                exit 2
                ;;
        esac
    done
}

require_positive "BACKUP_KEEP y BACKUP_EVERY_HOURS deben ser números mayores que cero" \
    "$KEEP" "$EVERY_HOURS"
require_positive "BACKUP_RETRIES y BACKUP_RETRY_SECONDS deben ser números mayores que cero" \
    "$RETRIES" "$RETRY_SECONDS"

# Sin comprimir porque JPG y PNG ya vienen comprimidos
pack_photos() {
    if [ ! -d "${ATTACHMENTS_DIR}" ]; then
        echo "No existe la carpeta de fotos ${ATTACHMENTS_DIR}"
        return 1
    fi
    tar -cf "$1" -C "${ATTACHMENTS_DIR}" .
}

# Las carpetas del paquete terminan en / y no cuentan como fotos
count_photos() {
    tar -tf "$1" | awk '!/\/$/ { n++ } END { print n + 0 }'
}

# Deja solo los KEEP más nuevos. El nombre lleva la fecha así que el orden alfabético va del
# más viejo al más nuevo
keep_latest() {
    excess=$(($# - KEEP))
    while [ "$excess" -gt 0 ]; do
        rm -f "$1"
        shift
        excess=$((excess - 1))
    done
}

backup_once() {
    stamp="$(date -u +%Y%m%d-%H%M%S)"
    file="${BACKUP_DIR}/traza-${stamp}.dump"
    photos="${BACKUP_DIR}/traza-${stamp}-fotos.tar"
    # Primero a temporales para que nunca quede una copia a medias con nombre válido
    if ! pg_dump --format=custom --file="${file}.tmp"; then
        rm -f "${file}.tmp"
        echo "La copia falló a las ${stamp} UTC"
        return 1
    fi
    if [ -n "${ATTACHMENTS_DIR}" ] && ! pack_photos "${photos}.tmp"; then
        rm -f "${file}.tmp" "${photos}.tmp"
        echo "La copia de las fotos falló a las ${stamp} UTC"
        return 1
    fi
    mv "${file}.tmp" "${file}"
    echo "Copia lista: $(basename "${file}") ($(du -h "${file}" | cut -f1))"
    if [ -n "${ATTACHMENTS_DIR}" ]; then
        mv "${photos}.tmp" "${photos}"
        echo "Fotos listas: $(basename "${photos}") ($(count_photos "${photos}") fotos, $(du -h "${photos}" | cut -f1))"
    fi

    keep_latest "${BACKUP_DIR}"/traza-*.dump
    keep_latest "${BACKUP_DIR}"/traza-*-fotos.tar

    if [ -n "${PUSH_URL}" ]; then
        wget -q -O /dev/null "${PUSH_URL}?status=up&msg=OK" || echo "No se pudo avisar a Uptime Kuma"
    fi
}

# Si todos los intentos fallan no avisa a Kuma y Kuma da la alerta a las 25 horas
backup_with_retries() {
    attempt=1
    until backup_once; do
        if [ "$attempt" -ge "$RETRIES" ]; then
            echo "Sin copia en este ciclo después de ${RETRIES} intentos"
            return 1
        fi
        attempt=$((attempt + 1))
        echo "Intento ${attempt} de ${RETRIES} en ${RETRY_SECONDS} s"
        sleep "$RETRY_SECONDS"
    done
}

mkdir -p "${BACKUP_DIR}"
case "${1:-loop}" in
    once)
        backup_once
        ;;
    loop)
        while true; do
            backup_with_retries || true
            sleep "$((EVERY_HOURS * 3600))"
        done
        ;;
    *)
        echo "Uso: backup.sh [once|loop]"
        exit 2
        ;;
esac
