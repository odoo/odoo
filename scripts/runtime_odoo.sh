#!/usr/bin/env bash
set -euo pipefail
mg_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$mg_root/.runtime/odoo"
export PATH="$mg_root/.venv/bin:$PATH"
exec "$mg_root/.venv/bin/python" "$mg_root/odoo-bin" \
  --addons-path="$mg_root/addons,$mg_root/custom_addons" \
  --data-dir="$mg_root/.runtime/odoo" \
  --db_host="${MG_DB_HOST:-127.0.0.1}" \
  --db_port="${MG_DB_PORT:-55432}" \
  --db_user="${MG_DB_USER:-mg_test}" \
  --database="${MG_DB_NAME:-mg_logistics_test}" \
  "$@"
