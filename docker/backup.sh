#!/bin/sh
# Copias de seguridad de la base (B-11). Corre dentro del contenedor backup.
#   backup.sh        hace una copia al arrancar y luego una cada BACKUP_EVERY_HOURS
#   backup.sh once   hace una sola copia y termina
#
# Guarda archivos traza-AAAAMMDD-HHMMSS.dump en /backups y deja solo los últimos BACKUP_KEEP.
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

backup_once() {
    stamp="$(date -u +%Y%m%d-%H%M%S)"
    file="${BACKUP_DIR}/traza-${stamp}.dump"
    # Primero a un temporal para que nunca quede una copia a medias con nombre válido
    if ! pg_dump --format=custom --file="${file}.tmp"; then
        rm -f "${file}.tmp"
        echo "La copia falló a las ${stamp} UTC"
        return 1
    fi
    mv "${file}.tmp" "${file}"
    echo "Copia lista: $(basename "${file}") ($(du -h "${file}" | cut -f1))"

    # El nombre lleva la fecha así que el orden alfabético va de la más vieja a la más nueva.
    # Se borran las más viejas hasta dejar KEEP
    set -- "${BACKUP_DIR}"/traza-*.dump
    excess=$(($# - KEEP))
    while [ "$excess" -gt 0 ]; do
        rm -f "$1"
        shift
        excess=$((excess - 1))
    done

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
