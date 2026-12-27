#!/usr/bin/env bash
set -euo pipefail

# CampusFlow local one-command setup script
cd "$(dirname "$0")/.."

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example — remember to update SECRET_KEY, ADMIN_API_KEY, and GOOGLE_CLIENT_ID."
fi

.venv/bin/alembic upgrade head
.venv/bin/python -m app.db.seed

echo ""
echo "CampusFlow setup complete!"
echo "Start the server with:  .venv/bin/uvicorn app.main:app --reload"
echo "Swagger UI:             http://127.0.0.1:8000/docs"
echo "Run tests with:         .venv/bin/pytest"
