#!/usr/bin/env bash
set -euo pipefail

export RESOLVR_DB_PATH=/var/data/resolvr.sqlite
export REMEDIATION_DB_PATH=/var/data/remediation.sqlite
export RESOLVR_DEMO_ROOT=/var/data/demo
export RESOLVR_BACKUP_DIR=/var/data/backups
export REMEDIATION_SERVICE_URL=http://127.0.0.1:8001
export RESOLVR_PYTHON=/opt/venv/bin/python
umask 077

install -d -o node -g node -m 700 /var/data "$RESOLVR_DEMO_ROOT" "$RESOLVR_BACKUP_DIR"
# Preserve approved edits while adding new assets shipped by future images.
gosu node cp -n /app/demo-website/* "$RESOLVR_DEMO_ROOT/"

pids=()
stop() {
  if (("${#pids[@]}")); then
    kill "${pids[@]}" 2>/dev/null || true
    wait "${pids[@]}" 2>/dev/null || true
  fi
}
trap stop EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

gosu node env -u GEMINI_API_KEY -u OPENAI_API_KEY -u RESOLVR_REVIEW_PASSWORD \
  python -m uvicorn remediation.app:app --host 127.0.0.1 --port 8001 --workers 1 &
pids+=("$!")
gosu node node /app/backend/server.js &
pids+=("$!")
wait -n "${pids[@]}"
