#!/usr/bin/env bash
# Updates CPAA on the server without taking the site down. Usage: ./update.sh
# The new version is started next to the old one, visitors are moved over once it answers, and only then is the old
# one stopped, after finishing its replies. Also use it after changing .env.
# Changes made on the server (domain, .env) are kept. If a step fails, the running version stays.
set -euo pipefail

GATEWAY=cpaa-gateway
NEEDED_MB=600   # free memory (swap included) for a second copy of one container
WAIT="${CHECK_WAIT:-2}"
declare -A PORT=([backend]=8000 [frontend]=3000) CHECK=([backend]=/health [frontend]=/) ON=([backend]=backend [frontend]=frontend)

fail() { echo; echo "FAILED: $1"; exit 1; }

exists() { docker container inspect "$1" > /dev/null 2>&1; }

# answers <host> <service> [tries]: asked from nginx, so it is what visitors would get
answers() {
  local i
  for ((i = 0; i < ${3:-60}; i++)); do
    docker exec "$GATEWAY" wget -q -T 5 -O /dev/null "http://$1:${PORT[$2]}${CHECK[$2]}" 2> /dev/null && return 0
    sleep "$WAIT"
  done
  return 1
}

# point <service> <host>: send visitors there. Requests already running stay where they are.
point() {
  local was=${ON[$1]}
  ON[$1]=$2
  if docker exec "$GATEWAY" sh -c "sed -e 's/server backend:8000/server ${ON[backend]}:8000/' -e 's/server frontend:3000/server ${ON[frontend]}:3000/' \
      /config/nginx.conf > /tmp/next.conf && nginx -t -q -c /tmp/next.conf && cat /tmp/next.conf > /tmp/nginx.conf && nginx -s reload -c /tmp/nginx.conf"; then
    sleep 2  # nginx needs a moment to start using it
  else
    ON[$1]=$was
    return 1
  fi
}

# In a session of its own, so Ctrl+C or a lost SSH connection can't stop it halfway
swap() { setsid -w docker compose up -d --no-deps "$1" < /dev/null; }

# Back to the normal containers, also after an update that was interrupted
tidy() {
  local s
  trap '' INT TERM HUP  # half a clean-up would leave things worse
  for s in backend frontend; do
    exists "cpaa-$s-next" || continue
    ON[$s]=$s
    if docker exec "$GATEWAY" grep -q "server cpaa-$s-next:" /tmp/nginx.conf; then ON[$s]="cpaa-$s-next"; fi
  done
  for s in backend frontend; do
    exists "cpaa-$s-next" || continue
    if ! answers "cpaa-$s" "$s" 2; then  # stopped halfway: finish starting it
      echo "  $s: finishing the interrupted change"
      if [ "${ON[$s]}" != "$s" ]; then  # nobody uses these leftovers
        docker ps -aq --filter "label=com.docker.compose.project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$GATEWAY")" \
          --filter "label=com.docker.compose.service=$s" --filter label=com.docker.compose.oneoff=False | xargs -r docker rm -f > /dev/null || true
      fi
      swap "$s" > /dev/null 2>&1 || true
    fi
    if answers "cpaa-$s" "$s" 30 && point "$s" "$s"; then
      docker stop -t 120 "cpaa-$s-next" > /dev/null || true
      docker rm -f "cpaa-$s-next" > /dev/null || true
    else
      echo "The $s runs in the container cpaa-$s-next for now. Run ./update.sh again."
    fi
  done
}

# Compose compares the image and the settings itself; it says "Running" if it would leave the container alone
unchanged() {
  local plan
  plan=$(docker compose up -d --no-deps --dry-run "$1" 2>&1) || return 1
  [[ "$plan" == *"cpaa-$1 "*Running* && "$plan" != *ecreate* ]]
}

free_mb() { awk '/^(MemAvailable|SwapFree):/ {s += $2} END {print int(s / 1024)}' /proc/meminfo; }

replace() {
  local s=$1 next="cpaa-$1-next"
  if unchanged "$s"; then echo "  $s: nothing changed"; return; fi
  if ! exists "cpaa-$s"; then docker compose up -d --no-deps "$s"; return; fi
  if [ "$(free_mb)" -lt "$NEEDED_MB" ]; then
    echo "  $s: only $(free_mb) MB of memory is free, too little for two copies. It will be away for a moment"
    docker compose up -d --no-deps "$s" || fail "$s restart. See: docker compose ps"
    answers "cpaa-$s" "$s" || fail "the new $s does not answer. See: docker compose logs --tail 50 $s"
    point "$s" "$s" || fail "nginx did not accept its settings"
    return
  fi
  echo "  $s: starting the new version next to the old one"
  docker compose run -d --no-deps --name "$next" "$s" > /dev/null || fail "$s did not start. The old version is still running"
  if ! answers "$next" "$s"; then
    docker logs --tail 30 "$next" || true
    docker rm -f "$next" > /dev/null || true
    fail "the new $s does not answer. The old version is still running"
  fi
  point "$s" "$next" || fail "nginx did not accept its settings. The old version is still running"
  echo "  $s: visitors are on the new version; the old one finishes its work"
  trap '' INT TERM HUP
  swap "$s" || fail "$s restart. Visitors are on $next"
  answers "cpaa-$s" "$s" || fail "$s does not answer. See: docker compose logs --tail 50 $s"
  tidy
  trap 'exit 130' INT TERM HUP
}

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

  echo "[4/5] Moving to the new version"
  if exists cpaa-backend && exists cpaa-frontend; then
    docker compose up -d --no-deps nginx || fail "nginx restart"  # only does something if its settings in docker-compose.yml changed
    trap tidy EXIT
    tidy
    trap 'exit 130' INT TERM HUP
    ! exists cpaa-backend-next && ! exists cpaa-frontend-next || fail "the last update could not be finished. See: docker compose logs --tail 50"
    replace backend
    replace frontend
    point backend backend || fail "nginx did not accept docker/nginx.conf. It still uses the previous settings"
    trap - EXIT INT TERM HUP
  fi
  docker compose up -d || fail "restart. See: docker compose ps"  # everything else, if it changed

  echo "[5/5] Checking"
  for _ in $(seq 30); do
    if curl -fs -m 5 http://localhost/api/health/details 2>/dev/null | grep -q '"status":"ok"' &&
       curl -fs -m 5 -o /dev/null http://localhost/ 2>/dev/null; then
      docker image prune -f > /dev/null || true  # untagged leftovers of old builds
      echo; echo "OK: $before -> $after, $(git log -1 --format=%s)"
      return
    fi
    sleep "$WAIT"
  done
  docker compose ps || true
  fail "the site does not answer properly. See: docker compose logs --tail 50 backend"
}

main "$@"; exit
