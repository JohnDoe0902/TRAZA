#!/usr/bin/env bash
# Vuelve el servidor a una versión anterior de TRAZA y comprueba en /health que quedó (D-108).
#
# Uso (desde la carpeta del proyecto): bash scripts/servidor/volver_a.sh <versión>
#   <versión> es una etiqueta, por ejemplo v2.0, o un commit, por ejemplo eeb8265
#
# Solo cambia el código. Por eso la versión de destino debe tener las mismas migraciones que
# la actual y mostrar su versión en /health (D-107). Antes guarda una copia de la base en
# backups/ y al final dice cuántos segundos tardó y cómo regresar a main.
#
# Todo va dentro de main porque git switch cambia este mismo archivo mientras corre.
# Así bash ya lo leyó entero antes de que cambie

set -euo pipefail

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
BACK_TO_MAIN="git switch main && bash scripts/servidor/desplegar.sh"

fail() {
    echo "No se pudo volver: $1" >&2
    exit 1
}

main() {
    local version="${1:-}" started target current safety
    started="$(date +%s)"
    cd "$(dirname "$0")/../.."
    [[ -n "${version}" && "${version}" != -* ]] \
        || fail "falta la versión. Uso: bash scripts/servidor/volver_a.sh v2.0"
    # En una PC desplegar.sh fallaría recién después de cambiar el código
    grep -qE "^DOMAIN=.+" .env 2>/dev/null || fail "es para el servidor y el .env no tiene DOMAIN."

    echo "[1/4] Revisando la versión ${version}"
    # Una etiqueta creada en GitHub después del último pull todavía no está aquí
    git fetch --tags --quiet origin 2>/dev/null \
        || echo "    Aviso: GitHub no respondió. Se usan las versiones que ya están en el servidor"
    target="$(git rev-parse --verify --quiet "${version}^{commit}")" \
        || fail "no existe la versión ${version}. Las etiquetas más nuevas: $(git tag --sort=-creatordate | head -n 5 | xargs)"
    current="$(git rev-parse HEAD)"
    [[ "${target}" != "${current}" ]] || fail "el servidor ya está en ${version}."
    git diff --quiet HEAD -- || fail "hay archivos del repo cambiados en el servidor. Revisa git status."
    # Sin D-107 /health no dice la versión y no habría cómo comprobar la vuelta
    [[ "$(git show "${target}:scripts/servidor/desplegar.sh" 2>/dev/null)" == *has_version* ]] \
        || fail "${version} es anterior a D-107: su /health no muestra la versión."
    # El código viejo no sabría leer una base con migraciones que no conoce
    git diff --quiet "${target}" "${current}" -- migrations \
        || fail "${version} tiene otras migraciones que la versión actual. Para eso hay que restaurar una copia (docs/servidor.md, sección 6)."
    echo "    De $(git describe --tags --always "${current}") a $(git describe --tags --always "${target}")"

    echo "[2/4] Copiando la base antes de volver"
    mkdir -p backups
    chmod 700 backups
    safety="backups/antes-de-volver-$(date -u +%Y%m%d-%H%M%S).dump"
    if ! "${COMPOSE[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" --format=custom "$POSTGRES_DB"' >"${safety}"; then
        rm -f "${safety}"
        fail "no se pudo copiar la base. El código no se cambió."
    fi
    echo "    ${safety}"

    echo "[3/4] Cambiando el código a ${version}"
    git switch --quiet --detach "${target}"

    echo "[4/4] Desplegando ${version}"
    if ! bash scripts/servidor/desplegar.sh --sin-pull; then
        fail "el despliegue de ${version} falló. Para regresar a main: ${BACK_TO_MAIN}"
    fi
    echo
    echo "Volvió a ${version} en $(($(date +%s) - started)) s"
    echo "Para regresar a lo último de main: ${BACK_TO_MAIN}"
}

main "$@"; exit
