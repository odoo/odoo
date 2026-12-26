#!/usr/bin/env bash
set -euo pipefail
# Development only. The container publishes a loopback port, uses no production
# credentials, and deliberately does not expose PostgreSQL on public interfaces.
mg_container="${MG_PG_CONTAINER:-mg-logistics-postgres}"
mg_docker=(env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH docker --host=unix:///run/codex-docker/docker.sock)
if "${mg_docker[@]}" container inspect "$mg_container" >/dev/null 2>&1; then
  "${mg_docker[@]}" start "$mg_container" >/dev/null
else
  "${mg_docker[@]}" run -d --name "$mg_container" \
    --publish "127.0.0.1:${MG_DB_PORT:-55432}:5432" \
    -e POSTGRES_USER="${MG_DB_USER:-mg_test}" \
    -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16 >/dev/null
fi
for mg_attempt in {1..30}; do
  if "${mg_docker[@]}" exec "$mg_container" pg_isready -U "${MG_DB_USER:-mg_test}" >/dev/null; then
    echo "Isolated test PostgreSQL is ready on 127.0.0.1:${MG_DB_PORT:-55432}"
    exit 0
  fi
  sleep 1
done
echo "PostgreSQL did not become ready" >&2
exit 1
