#!/bin/bash
# Starts the private PostgreSQL instance if needed, applies migrations, then runs the API.
set -e
cd "$(dirname "$0")/.."
PG=/opt/homebrew/opt/postgresql@17/bin
if ! "$PG/pg_ctl" -D .data/pg status >/dev/null 2>&1; then
  LC_ALL=C "$PG/pg_ctl" -D .data/pg -l .data/pg.log -w start
fi
cd backend
.venv/bin/python -m alembic upgrade head
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
