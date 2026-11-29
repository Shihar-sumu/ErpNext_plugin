#!/bin/bash
set -euo pipefail
COMPOSE_DIR="${COMPOSE_DIR:-$(cd "$(dirname "$0")/../../frappe_docker" 2>/dev/null && pwd)}"
if [[ -z "$COMPOSE_DIR" || ! -d "$COMPOSE_DIR" ]]; then
  echo "Set COMPOSE_DIR to your frappe_docker checkout (export COMPOSE_DIR=/path/to/frappe_docker)" >&2
  exit 1
fi
cd "$COMPOSE_DIR"
docker compose -f pwd.yml -f docker-compose.sumu.yml exec -T backend bash -c '
  cd /home/frappe/frappe-bench
  ./env/bin/pip install -q -e apps/erpnext_sumu_einvoice requests
  if ! grep -q erpnext_sumu_einvoice sites/apps.txt 2>/dev/null; then
    echo erpnext_sumu_einvoice >> sites/apps.txt
  fi
  bench --site frontend install-app erpnext_sumu_einvoice || bench --site frontend install-app erpnext_sumu_einvoice --force
  bench --site frontend migrate
  bench restart
'
echo "ERPNext: http://localhost:8080 (user Administrator / admin)"