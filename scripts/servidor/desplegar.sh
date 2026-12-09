#!/usr/bin/env bash
# Despliega o actualiza TRAZA en el servidor con HTTPS.
#
# Uso (desde la carpeta del proyecto): bash scripts/servidor/desplegar.sh
#   --sin-pull   no trae cambios de GitHub y despliega lo que ya hay
#
# Revisa el .env y trae lo último de la rama actual. Luego reconstruye y levanta todo
# y espera a que https://DOMAIN/health responda.

set -euo pipefail
cd "$(dirname "$0")/../.."

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
REQUIRED=(SECRET_KEY SEED_PASSWORD DOMAIN DUCKDNS_SUBDOMAIN DUCKDNS_TOKEN)

fail() {
    echo "No se pudo desplegar: $1" >&2
    exit 1
}

# Lee una variable del .env sin ejecutarlo ni mostrar su valor
env_value() {
    grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | tr -d '\r' || true
}

echo "[1/4] Revisando el .env"
[[ -f .env ]] || fail "falta el .env. Copia .env.example y llénalo (ver docs/servidor.md)."
for name in "${REQUIRED[@]}"; do
    [[ -n "$(env_value "$name")" ]] || fail "en el .env falta $name."
done
secret_key="$(env_value SECRET_KEY)"
[[ ${#secret_key} -ge 32 ]] || fail "SECRET_KEY debe tener al menos 32 caracteres."
unset secret_key
# En internet los usuarios de prueba entran con esta contraseña
seed_password="$(env_value SEED_PASSWORD)"
[[ ${#seed_password} -ge 12 ]] || fail "SEED_PASSWORD debe tener al menos 12 caracteres en el servidor."
unset seed_password
if [[ "$(env_value NOTIFICATION_PROVIDER)" == "telegram" ]]; then
    [[ -n "$(env_value TELEGRAM_BOT_TOKEN)" ]] || fail "NOTIFICATION_PROVIDER=telegram pero falta TELEGRAM_BOT_TOKEN."
    [[ "$(env_value COMPOSE_PROFILES)" == *telegram* ]] \
        || echo "    Aviso: sin COMPOSE_PROFILES=telegram el bot no arranca y nadie podrá vincularse."
fi
# Con Gemini y sin clave el worker no arranca aunque la web responda. Por eso se revisa antes
if [[ "$(env_value CLASSIFIER_PROVIDER)" == "gemini" ]]; then
    [[ -n "$(env_value GEMINI_API_KEY)" ]] || fail "CLASSIFIER_PROVIDER=gemini pero falta GEMINI_API_KEY."
    # Sin la línea se usa el modelo por defecto. Si la línea está vacía el worker tampoco arranca
    if grep -qE "^GEMINI_MODEL=" .env && [[ -z "$(env_value GEMINI_MODEL)" ]]; then
        fail "GEMINI_MODEL está vacía. Pon gemini-3.5-flash-lite o borra esa línea."
    fi
fi
domain="$(env_value DOMAIN)"
echo "    Dominio: ${domain}"

echo "[2/4] Trayendo cambios"
if [[ "${1:-}" == "--sin-pull" ]]; then
    echo "    Sin pull. Se despliega lo que ya está en la carpeta"
else
    git pull --ff-only || fail "git pull no pudo avanzar. Revisa si hay cambios locales con git status."
fi
# La versión que mostrará /health (D-107): la etiqueta si la hay, si no el commit.
# Termina en -dirty si alguien cambió archivos del repo en el servidor
APP_VERSION="$(git describe --tags --always --dirty)"
export APP_VERSION
echo "    Versión: ${APP_VERSION} · $(git log -1 --format='%s')"

echo "[3/4] Construyendo y levantando los servicios"
# Si la crea Docker queda a nombre de root y restaurar.sh no podría escribir en ella
mkdir -p backups
chmod 700 backups
"${COMPOSE[@]}" up -d --build --remove-orphans
docker image prune -f >/dev/null

# Que /health responda no basta: tiene que contestar la web nueva, con la versión de arriba
has_version() {
    [[ "$1" == *"\"version\":\"${APP_VERSION}\""* ]]
}

# La primera vez Caddy pide el certificado y puede tardar un par de minutos
echo "[4/4] Esperando a https://${domain}/health con la versión ${APP_VERSION}"
last=""
for _ in $(seq 1 60); do
    if body="$(curl -fsS --max-time 5 "https://${domain}/health" 2>/dev/null)"; then
        last="${body}"
        if has_version "${body}"; then
            echo "    ${body}"
            echo
            echo "TRAZA ${APP_VERSION} está en https://${domain}"
            echo "Uptime Kuma está en https://estado.${domain}"
            exit 0
        fi
    fi
    sleep 5
done

"${COMPOSE[@]}" ps
if [[ -n "${last}" ]]; then
    fail "la web responde, pero no con la versión ${APP_VERSION}: ${last}"
fi
fail "https://${domain}/health no respondió en 5 minutos. Mira los registros con: docker compose logs caddy web"
