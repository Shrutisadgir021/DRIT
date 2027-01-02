#!/bin/sh
# DR-Intelligence installer for Linux and macOS: checks Docker, starts the stack, waits until the API is healthy.
#   sh ./install.sh
# Windows: use install.bat. Step-by-step guide and logins: RUN_GUIDE.md.
set -eu

cd "$(dirname "$0")"

PORT="${DRI_PORT:-8000}"
HEALTH_URL="http://127.0.0.1:${PORT}/api/health"
TIMEOUT_S=300

fail() {
    echo "ERROR: $1" >&2
    echo "See RUN_GUIDE.md section 8 (Troubleshooting)." >&2
    exit 1
}

command -v docker >/dev/null 2>&1 || fail "docker is not installed. Install Docker Desktop or Docker Engine (RUN_GUIDE.md section 1)."
docker info >/dev/null 2>&1 || fail "Docker is installed but not running (or this user cannot reach it). Start Docker and try again."
docker compose version >/dev/null 2>&1 || fail "the Docker Compose plugin is missing ('docker compose version' failed)."

if command -v curl >/dev/null 2>&1; then
    probe() { curl -fsS -o /dev/null --max-time 5 "$HEALTH_URL"; }
elif command -v wget >/dev/null 2>&1; then
    probe() { wget -q -O /dev/null -T 5 "$HEALTH_URL"; }
else
    fail "curl or wget is needed to check that the API is up."
fi

echo "Building and starting the stack (the first build takes a few minutes)..."
docker compose up -d --build

echo "Waiting for $HEALTH_URL (up to $TIMEOUT_S s)..."
elapsed=0
until probe >/dev/null 2>&1; do
    if [ "$elapsed" -ge "$TIMEOUT_S" ]; then
        docker compose ps
        fail "the API did not become healthy within $TIMEOUT_S s. Check 'docker compose logs api'."
    fi
    sleep 5
    elapsed=$((elapsed + 5))
done

cat <<EOF

DR-Intelligence is running.
  Dashboard   http://127.0.0.1:${PORT}
  API docs    http://127.0.0.1:${PORT}/docs
  Grafana     http://127.0.0.1:3000
  Prometheus  http://127.0.0.1:9090

Logins: see RUN_GUIDE.md section 3. Stop with 'docker compose stop'.
EOF
