#!/usr/bin/env bash
# Runs the database on this server, with a copy on Neon that is updated every 30 minutes.
#   ./localdb.sh setup    copy everything from Neon to this server and switch to it
#   ./localdb.sh status   what is in use, and the last updates of Neon
#   ./localdb.sh sync     update Neon now
#   ./localdb.sh undo     update Neon, then use that copy instead of this server's database
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

fail() { echo; echo "FAILED: $1"; exit 1; }
get() {  # the last one counts, as for Docker; without quotes, spaces around it or Windows line ends
  sed -nE "s/^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*=[[:space:]]*//p" .env | tail -1 | tr -d '\r' |
    sed -E "s/[[:space:]]+$//; s/^\"([^\"]*)\".*/\1/; s/^'([^']*)'.*/\1/"
}
put() { { grep -vE "^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*=" .env || true; printf '%s=%s\n' "$1" "$2"; } > .env.new; chmod 600 .env.new; mv .env.new .env; }  # the last line may lack its line break
tool() { docker compose run --rm -T db-sync sh /db/sync.sh "$1" < /dev/null; }
healthy() {
  for _ in $(seq 30); do
    curl -fs -m 5 http://localhost/api/health/details 2>/dev/null | grep -q '"status":"ok"' && return
    sleep "${CHECK_WAIT:-3}"
  done
  return 1
}
restart() { docker compose up -d backend && docker compose up -d --no-deps --force-recreate nginx && healthy; }
is_local() { [[ "$(get DATABASE_URL)" == *"@postgres:5432/"* ]]; }

[ -f .env ] || fail ".env is missing"
[ -z "$(tail -c1 .env)" ] || echo >> .env
exec 9> .git/update.lock
[ "${1:-}" = status ] || flock -n 9 || fail "an update is already running"

case "${1:-}" in
setup)
  is_local && fail "this server already uses its own database"
  url=$(get DATABASE_URL)
  [ -n "$url" ] || fail "DATABASE_URL is missing or empty in .env"
  [[ "$url" == postgres*://*neon.tech* ]] || fail "DATABASE_URL in .env is not a Neon address. It reads: $(sed -E 's#//[^@]*@#//***@#' <<< "$url")"
  umask 077; cp .env .env.before-localdb
  back() { trap - EXIT; echo "Going back to Neon"; cp .env.before-localdb .env; docker compose up -d backend || true; fail "$1. The site uses Neon as before"; }
  trap 'back "a step did not work"' EXIT  # whatever goes wrong from here on, also Ctrl+C
  echo "[1/5] Starting the database on this server"
  put NEON_DATABASE_URL "$(get DATABASE_URL)"
  [ -n "$(get LOCAL_DB_PASSWORD)" ] || put LOCAL_DB_PASSWORD "$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  profiles=$(get COMPOSE_PROFILES)
  [[ ",$profiles," == *,localdb,* ]] || put COMPOSE_PROFILES "${profiles:+$profiles,}localdb"
  docker compose up -d --wait postgres
  echo "[2/5] Pausing Kai, so nothing changes while copying (up to 2 minutes)"
  docker compose stop backend
  echo "[3/5] Copying everything from Neon"
  tool import
  echo "[4/5] Switching"
  put DATABASE_URL "postgresql+asyncpg://cpaa:$(get LOCAL_DB_PASSWORD)@postgres:5432/cpaa"
  restart
  trap - EXIT
  echo "[5/5] First update of Neon"
  tool sync || echo "Neon could not be updated yet. It is tried again every 30 minutes; see: ./localdb.sh status"
  docker compose up -d db-sync
  echo; echo "OK: this server uses its own database. The original on Neon was not changed."
  ;;
status)
  is_local && echo "In use: this server's own database" || echo "In use: Neon"
  docker compose ps postgres db-sync 2>/dev/null || true
  docker compose logs --no-log-prefix --tail 5 db-sync 2>/dev/null || true
  ;;
sync) is_local || fail "this server doesn't use its own database"; tool sync ;;
undo)
  is_local || fail "this server already uses Neon"
  docker compose stop backend db-sync
  tool sync || { docker compose up -d backend db-sync; fail "Neon could not be updated, so nothing was changed"; }
  db=$(get NEON_BACKUP_DB); put DATABASE_URL "$(get NEON_DATABASE_URL | sed "s#^\(postgres[^/]*//[^/]*/\)[^?]*#\1${db:-cpaa_backup}#")"
  put COMPOSE_PROFILES "$(get COMPOSE_PROFILES | tr ',' '\n' | { grep -vx localdb || true; } | paste -sd, -)"
  restart || fail "the site does not answer properly. See: docker compose logs --tail 50 backend"
  echo "OK: the site uses Neon (database ${db:-cpaa_backup}). This server's database is kept, but stopped being used."
  ;;
*) sed -n '2,6p' "$0" | sed 's/^# //; s/^#//' ;;
esac
