#!/usr/bin/env bash
set -euo pipefail

# Production startup script: apply Alembic migrations, then launch Uvicorn
alembic upgrade head

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips='*'
