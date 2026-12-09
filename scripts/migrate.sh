#!/usr/bin/env bash
# Runs Alembic migrations against the database in DATABASE_URL (for Neon, use the direct URL, not -pooler).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL is not set. Export it first, e.g.: read -rsp 'DATABASE_URL: ' DATABASE_URL; export DATABASE_URL" >&2
  exit 1
fi

uv run alembic upgrade head
uv run alembic current
