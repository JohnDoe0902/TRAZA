#!/usr/bin/env bash
# Restaura una copia de seguridad de la base (B-11).
#
#   bash scripts/servidor/restaurar.sh --probar [archivo]   restaura en una base aparte y compara
#   bash scripts/servidor/restaurar.sh [archivo]            reemplaza la base real (pide confirmación)
#
# Sin archivo usa la copia más reciente de backups/. Con --probar no se toca la base real:
# es la prueba de que las copias sirven (CP-29). También revisa que cada foto que conoce la
# base restaurada esté en traza-AAAAMMDD-HHMMSS-fotos.tar, la copia de las fotos que va con
# la de la base (D-100). Antes de reemplazar la base real se guarda una copia de cómo estaba
# por si hay que volver atrás. El modo real solo cambia la base: las fotos nunca se borran
# del volumen, así que siguen ahí.

set -euo pipefail
cd "$(dirname "$0")/../.."

DB_NAME="${DB_NAME:-traza}"
TEST_DB="traza_restauracion"
BACKUP_DIR="backups"
TABLES=(users tickets ticket_events notifications confirmations)
COMPOSE=(docker compose)

fail() {
    echo "No se pudo restaurar: $1" >&2
    exit 1
}

# Sin los avisos NOTICE de PostgreSQL. Los errores sí se muestran
in_db() {
    "${COMPOSE[@]}" exec -T -e PGOPTIONS="-c client_min_messages=warning" db "$@"
}

count_rows() {
    in_db psql -U traza -d "$1" -qtA -c "SELECT count(*) FROM $2"
}

# Recrea la base vacía y carga la copia. Se corta en el primer error
load_into() {
    local target="$1" file="$2"
    in_db dropdb -U traza --if-exists --force "$target" || return 1
    in_db createdb -U traza "$target" || return 1
    in_db pg_restore -U traza -d "$target" --no-owner --exit-on-error <"$file"
}

# El nombre lleva la fecha así que la última en orden alfabético es la más nueva
latest_backup() {
    local files=("${BACKUP_DIR}"/traza-*.dump)
    if [[ -e "${files[0]}" ]]; then
        echo "${files[-1]}"
    fi
}

# Se corre con la base restaurada todavía cargada. Escribe el resultado y falla si falta
# alguna foto que esa base conoce
check_photos() {
    local photos has_table registered listed name
    local total=0 missing=0
    local -A in_copy=()
    photos="${1%.dump}-fotos.tar"
    has_table="$(in_db psql -U traza -d "$TEST_DB" -qtA -c "SELECT to_regclass('attachments') IS NOT NULL")" \
        || { echo "no se pudo leer la base restaurada."; return 1; }
    if [[ "$has_table" != "t" ]]; then
        echo "La copia es de antes de las fotos adjuntas: no hay fotos que revisar."
        return 0
    fi
    registered="$(in_db psql -U traza -d "$TEST_DB" -qtA -c "SELECT storage_path FROM attachments")" \
        || { echo "no se pudo leer la base restaurada."; return 1; }
    while IFS= read -r name; do
        if [[ -n "$name" ]]; then total=$((total + 1)); fi
    done <<<"$registered"
    if [[ ! -f "$photos" ]]; then
        if [[ $total -eq 0 ]]; then
            echo "La copia no trae fotos y la base restaurada no tiene ninguna."
            return 0
        fi
        echo "la base restaurada tiene ${total} fotos y falta su copia $(basename "$photos")."
        return 1
    fi
    # tar lee desde la entrada igual que pg_restore. Así no importa cómo escribe las rutas cada sistema
    listed="$(in_db tar -tf - <"$photos")" \
        || { echo "la copia de las fotos $(basename "$photos") está dañada."; return 1; }
    # La carpeta raíz sale como ./ y queda vacía al quitarle el ./
    while IFS= read -r name; do
        name="${name#./}"
        if [[ -n "$name" ]]; then in_copy["$name"]=1; fi
    done <<<"$listed"
    while IFS= read -r name; do
        if [[ -n "$name" && -z "${in_copy[$name]:-}" ]]; then missing=$((missing + 1)); fi
    done <<<"$registered"
    if [[ $missing -gt 0 ]]; then
        echo "faltan ${missing} de las ${total} fotos en $(basename "$photos")."
        return 1
    fi
    echo "Las ${total} fotos de la base restaurada están en $(basename "$photos")."
}

# Contenedores de la app encendidos ahora mismo. Se manejan con docker y no con compose
# porque compose exige que exista el contenedor de migrate y en una PC puede no estar
app_containers() {
    "${COMPOSE[@]}" ps --status running --format '{{.ID}} {{.Service}}' \
        | awk '$2 == "web" || $2 == "worker" || $2 == "bot" { print $1 }'
}

probar=false
if [[ "${1:-}" == "--probar" ]]; then
    probar=true
    shift
fi
file="${1:-$(latest_backup)}"
[[ -n "$file" && -f "$file" ]] || fail "no hay copias en ${BACKUP_DIR}/ ni se indicó un archivo."
echo "Copia: ${file}"

if $probar; then
    if ! load_into "$TEST_DB" "$file"; then
        in_db dropdb -U traza --if-exists --force "$TEST_DB" || true
        fail "la copia no se pudo cargar. Puede estar dañada o incompleta."
    fi
    printf "\n%-16s %10s %10s\n" "Tabla" "Copia" "Actual"
    same=true
    for table in "${TABLES[@]}"; do
        restored="$(count_rows "$TEST_DB" "$table")"
        current="$(count_rows "$DB_NAME" "$table")"
        printf "%-16s %10s %10s\n" "$table" "$restored" "$current"
        [[ "$restored" == "$current" ]] || same=false
    done
    restored_users="$(count_rows "$TEST_DB" users)"
    photos_ok=true
    photos_result="$(check_photos "$file")" || photos_ok=false
    in_db dropdb -U traza --force "$TEST_DB"
    [[ "$restored_users" -gt 0 ]] || fail "la copia restaurada no tiene usuarios."
    $photos_ok || fail "$photos_result"
    echo
    echo "La copia se restauró bien en una base aparte, que ya se borró."
    if $same; then
        echo "Las ${#TABLES[@]} tablas tienen las mismas filas que la base actual."
    else
        echo "Hay diferencias con la base actual. Es normal si hubo actividad después de la copia."
    fi
    echo "$photos_result"
    exit 0
fi

echo
echo "Esto REEMPLAZA la base ${DB_NAME} con la copia. Lo que pasó después de la copia se pierde."
read -r -p "Escribe RESTAURAR para continuar: " answer
[[ "$answer" == "RESTAURAR" ]] || fail "cancelado."

mkdir -p "$BACKUP_DIR"
safety="${BACKUP_DIR}/antes-de-restaurar-$(date -u +%Y%m%d-%H%M%S).dump"
in_db pg_dump -U traza --format=custom "$DB_NAME" >"$safety"
echo "Copia de cómo estaba la base: ${safety}"

# Nadie debe escribir mientras se carga la copia. Luego se encienden solo los que estaban
mapfile -t running < <(app_containers)
if [[ ${#running[@]} -gt 0 ]]; then
    docker stop "${running[@]}" >/dev/null
fi
# Si la carga se corta la app queda apagada para que nadie trabaje sobre una base a medias
load_into "$DB_NAME" "$file" \
    || fail "la carga se cortó y la base quedó a medias. Vuelve a como estaba con: bash scripts/servidor/restaurar.sh ${safety}"
if [[ ${#running[@]} -gt 0 ]]; then
    docker start "${running[@]}" >/dev/null
fi
echo "Base ${DB_NAME} restaurada. Revisa /health y entra a la web."
