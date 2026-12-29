#!/bin/sh
# Copies the database between this server and Neon. Runs in the db-sync container; use ../../localdb.sh on the server.
#   import  Neon's original database -> this server (only into an empty one)
#   sync    this server -> its own database on Neon, all or nothing
#   loop    sync every SYNC_MINUTES, plus one file a day in /backups, kept for 7 days
set -eu

LOCAL="postgresql://cpaa:$LOCAL_DB_PASSWORD@postgres:5432/cpaa"
NEON=$(printf '%s' "$NEON_DATABASE_URL" | sed 's/+asyncpg//; s/-pooler\././; s/\([?&]\)ssl=/\1sslmode=/')  # as pg_dump expects it
BACKUP_DB=${NEON_BACKUP_DB:-cpaa_backup}
NEON_COPY=$(printf '%s' "$NEON" | sed "s#^\(postgres[a-z]*://[^/]*/\)[^?]*#\1$BACKUP_DB#")
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

say() { echo "$(date '+%d %b %H:%M') $*"; }
q() { psql -X -q -At -v ON_ERROR_STOP=1 -d "$1" -c "$2"; }
dump() { pg_dump --no-owner --no-privileges -d "$1" -f "$2"; }
fingerprint() { grep -v '^\\\(un\)\{0,1\}restrict ' "$1" | sha256sum | cut -d' ' -f1; }  # that line is random in every dump
# every table with its exact number of rows
counts() {
  q "$1" "select format('select %L, count(*) from %I.%I;', schemaname||'.'||tablename, schemaname, tablename) from pg_tables
          where schemaname !~ '^pg_' and schemaname <> 'information_schema' order by 1" > "$TMP/count.sql"
  psql -X -q -At -v ON_ERROR_STOP=1 -d "$1" -f "$TMP/count.sql"
}

import() {
  [ "$(q "$LOCAL" "select count(*) from pg_tables where schemaname='public'")" = 0 ] || { say "This server's database already has data; nothing was copied"; exit 1; }
  dump "$NEON" "$TMP/in.sql"
  psql -X -q -v ON_ERROR_STOP=1 --single-transaction -d "$LOCAL" -f "$TMP/in.sql" > /dev/null
  counts "$NEON" > "$TMP/a"; counts "$LOCAL" > "$TMP/b"
  cmp -s "$TMP/a" "$TMP/b" || { say "The copy does not match the original"; diff "$TMP/a" "$TMP/b" || true; exit 1; }
  say "Copied from Neon, every table matches: $(wc -l < "$TMP/a") tables, $(awk -F'|' '{n+=$2} END {print n+0}' "$TMP/a") rows"
}

sync() {
  # An empty database here means something went wrong, and must never replace the good copy
  [ "$(q "$LOCAL" "select count(*) from users")" -gt 0 ] || { say "No users in this server's database, so Neon was not updated"; return 1; }
  dump "$LOCAL" "$TMP/out.sql" || return 1
  today=/backups/$(date +%F).sql.gz
  if [ ! -f "$today" ]; then
    (umask 077; gzip -c "$TMP/out.sql" > "$today.part") && mv "$today.part" "$today"
    find /backups -name '*.sql.gz' -mtime +7 -delete
  fi
  new=$(fingerprint "$TMP/out.sql")
  if [ "${1:-}" != force ] && [ "$new" = "$(cat /backups/last-sync 2>/dev/null)" ]; then say "Nothing new since the last update"; return 0; fi
  [ "$(q "$NEON" "select count(*) from pg_database where datname='$BACKUP_DB'")" = 1 ] || q "$NEON" "create database \"$BACKUP_DB\"" || return 1
  {
    echo "do \$\$ declare s text; begin for s in select nspname from pg_namespace where nspname !~ '^pg_' and nspname <> 'information_schema'
          loop execute format('drop schema %I cascade', s); end loop; end \$\$; create schema public;"
    cat "$TMP/out.sql"
  } > "$TMP/all.sql"
  PGOPTIONS='-c client_min_messages=warning' psql -X -q -v ON_ERROR_STOP=1 --single-transaction -d "$NEON_COPY" -f "$TMP/all.sql" > /dev/null || return 1
  echo "$new" > /backups/last-sync
  say "Neon is up to date ($BACKUP_DB)"
}

case "${1:-loop}" in
  import) import ;;
  sync) sync force ;;
  loop) while :; do sh "$0" once || say "FAILED: Neon was not updated and keeps its last copy. Trying again later"; sleep $((${SYNC_MINUTES:-30} * 60)); done ;;
  once) sync ;;
esac
