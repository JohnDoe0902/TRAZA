#!/usr/bin/env bash
# Simulacro de fallos para las pruebas del 11/12 (RNF-03 y RNF-10).
#
# Uso (desde la carpeta del proyecto):
#   bash scripts/servidor/simular_fallo.sh worker on        detiene el worker
#   bash scripts/servidor/simular_fallo.sh telegram on      el worker y el bot dejan de llegar a Telegram
#   bash scripts/servidor/simular_fallo.sh gemini on        el worker deja de llegar a Gemini
#   bash scripts/servidor/simular_fallo.sh <fallo> off      todo vuelve a la normalidad
#   bash scripts/servidor/simular_fallo.sh estado           qué fallo está activo y qué dice /health
#   bash scripts/servidor/simular_fallo.sh vigilar [seg]    /health con la hora cada 15 s o cada seg
#
# Se simula un fallo a la vez y ninguno toca el .env ni los tokens. Para cortar Telegram o Gemini
# el contenedor busca esa dirección en una IP reservada que nadie responde (docker/fallos y D-76).
# Los pasos de cada simulacro están en docs/evidencias/pruebas_de_fallos.md

set -euo pipefail
cd "$(dirname "$0")/../.."

COMPOSE=(docker compose -f docker-compose.yml)
# La misma IP de docker/fallos. Está reservada para documentación y nadie la responde
BLACKHOLE="192.0.2.1"
TELEGRAM_HOST="api.telegram.org"
GEMINI_HOST="generativelanguage.googleapis.com"
WORKER="traza-worker"
BOT="traza-bot"

# Pregunta a la web desde su contenedor. Así sirve igual en la PC y en el servidor
HEALTH_PY='
import urllib.error
import urllib.request

try:
    answer = urllib.request.urlopen("http://localhost:8000/health", timeout=5)
except urllib.error.HTTPError as error:
    answer = error
print(answer.read().decode())
'

usage() {
    cat >&2 <<'EOF'
Uso: bash scripts/servidor/simular_fallo.sh <worker|telegram|gemini> <on|off>
     bash scripts/servidor/simular_fallo.sh estado
     bash scripts/servidor/simular_fallo.sh vigilar [segundos]
EOF
    exit 2
}

fail() {
    echo "No se pudo simular el fallo: $1" >&2
    exit 1
}

# Lee una variable del .env sin ejecutarlo ni mostrar su valor
env_value() {
    grep -E "^$1=" .env 2>/dev/null | tail -n 1 | cut -d= -f2- | tr -d '\r' || true
}

exists() {
    docker inspect "$1" >/dev/null 2>&1
}

is_running() {
    [[ "$(docker inspect --format '{{.State.Running}}' "$1" 2>/dev/null)" == "true" ]]
}

# Mira si el contenedor busca ese host en la IP reservada. Docker lo guarda con : o con =
has_cut() {
    local hosts
    hosts="$(docker inspect --format '{{range .HostConfig.ExtraHosts}}{{println .}}{{end}}' "$1" 2>/dev/null)" \
        || return 1
    grep -Fxq -e "$2:${BLACKHOLE}" -e "$2=${BLACKHOLE}" <<<"$hosts"
}

# El fallo activo se lee de los contenedores así que no hay que guardar nada aparte
active_failure() {
    if exists "$WORKER" && ! is_running "$WORKER"; then
        echo worker
    elif has_cut "$WORKER" "$TELEGRAM_HOST"; then
        echo telegram
    elif has_cut "$WORKER" "$GEMINI_HOST"; then
        echo gemini
    else
        echo ninguno
    fi
}

health() {
    "${COMPOSE[@]}" exec -T web python -c "$HEALTH_PY" 2>/dev/null || echo "la web no respondió"
}

show_status() {
    echo "Fallo activo: $(active_failure)"
    echo "/health: $(health)"
}

# Recrea el worker con el compose de siempre más el corte que se pida
# El bot solo se toca si está corriendo porque sin el perfil telegram no existe
recreate() {
    local compose=("${COMPOSE[@]}") services=(worker)
    if [[ -n "$1" ]]; then
        compose+=(-f "$1")
    fi
    if is_running "$BOT"; then
        services+=(bot)
    fi
    "${compose[@]}" up -d --no-deps "${services[@]}"
}

# En el servidor el .env tiene DOMAIN y entonces también va el compose de producción
if [[ -n "$(env_value DOMAIN)" ]]; then
    COMPOSE+=(-f docker-compose.prod.yml)
fi

failure="${1:-}"
action="${2:-}"
case "$failure" in
    estado)
        show_status
        exit 0
        ;;
    vigilar)
        every="${2:-15}"
        [[ "$every" =~ ^[1-9][0-9]*$ ]] || usage
        echo "Cada ${every} s. Sal con Ctrl+C"
        while true; do
            echo "$(date -u +%H:%M:%S) UTC $(health)"
            sleep "$every"
        done
        ;;
    worker | telegram | gemini) ;;
    *) usage ;;
esac
[[ "$action" == "on" || "$action" == "off" ]] || usage

exists "$WORKER" || fail "no existe el contenedor ${WORKER}. Despliega primero con desplegar.sh"
current="$(active_failure)"
if [[ "$action" == "on" && "$current" != "ninguno" ]]; then
    fail "ya está activo el fallo ${current}. Apágalo con: bash scripts/servidor/simular_fallo.sh ${current} off"
fi
if [[ "$action" == "off" && "$current" != "$failure" ]]; then
    echo "El fallo ${failure} no está activo"
    show_status
    exit 0
fi

# Sin el proveedor real el corte no cambia nada y el simulacro no prueba lo que debe
if [[ "$action" == "on" && "$failure" == "telegram" && "$(env_value NOTIFICATION_PROVIDER)" != "telegram" ]]; then
    echo "Aviso: NOTIFICATION_PROVIDER no es telegram así que los avisos no pasan por Telegram"
fi
if [[ "$action" == "on" && "$failure" == "gemini" && "$(env_value CLASSIFIER_PROVIDER)" != "gemini" ]]; then
    echo "Aviso: CLASSIFIER_PROVIDER no es gemini así que la clasificación no pasa por Gemini"
fi

case "${failure}-${action}" in
    worker-on) "${COMPOSE[@]}" stop worker ;;
    worker-off) "${COMPOSE[@]}" start worker ;;
    telegram-on) recreate docker/fallos/sin-telegram.yml ;;
    gemini-on) recreate docker/fallos/sin-gemini.yml ;;
    telegram-off | gemini-off) recreate "" ;;
esac
echo "$(date -u +%H:%M:%S) UTC ${failure} ${action}"
show_status
