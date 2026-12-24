#!/usr/bin/env bash
# Updates CPAA on the server: pulls the latest commit, rebuilds, restarts and checks it.
# Usage: ./update.sh
# Changes made on the server (domain, .env) are kept. If a step fails before the restart, the running site is untouched.
set -euo pipefail

fail() { echo; echo "FAILED: $1"; exit 1; }

main() {
  cd "$(dirname "$(readlink -f "$0")")"
  exec 9> .git/update.lock
  flock -n 9 || fail "another update is already running"
  [ -f .env ] || fail ".env is missing"

  echo "[1/5] Getting the latest commit"
  before=$(git rev-parse --short HEAD)
  git pull --ff-only --autostash || fail "git could not pull. Nothing was changed on the site"
  [ -z "$(git ls-files --unmerged)" ] || fail "your server edits conflict with the new code. See: git status"
  after=$(git rev-parse --short HEAD)

  echo "[2/5] Building (one at a time, to save memory)"
  docker compose build backend || fail "backend build. The old version is still running"
  docker compose build frontend || fail "website build. The old version is still running"

  echo "[3/5] Updating the database tables"
  docker compose run --rm -T backend alembic upgrade head < /dev/null || fail "database update. The old version is still running"

  echo "[4/5] Restarting"
  docker compose up -d || fail "restart. See: docker compose ps"
  docker compose up -d --no-deps --force-recreate nginx || fail "nginx restart"  # finds the new containers and settings

  echo "[5/5] Checking"
  for _ in $(seq 30); do
    if curl -fs -m 5 http://localhost/api/health/details 2>/dev/null | grep -q '"status":"ok"' &&
       curl -fs -m 5 -o /dev/null http://localhost/ 2>/dev/null; then
      docker image prune -f > /dev/null || true  # untagged leftovers of old builds
      echo; echo "OK: $before -> $after, $(git log -1 --format=%s)"
      return
    fi
    sleep "${CHECK_WAIT:-3}"
  done
  docker compose ps || true
  fail "the site does not answer properly. See: docker compose logs --tail 50 backend"
}

main "$@"; exit
