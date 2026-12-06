#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "[WealthOS] Creating Python virtual environment..."
  python3 -m venv .venv
fi

echo "[WealthOS] Installing/verifying Python dependencies..."
./.venv/bin/pip install -q -r requirements.txt

if [ ! -d "frontend/node_modules" ]; then
  echo "[WealthOS] Installing frontend npm dependencies..."
  (cd frontend && npm ci)
fi

echo "[WealthOS] Running 50-account 24-month sample simulation..."
./.venv/bin/python simulation/runner.py --seed 42 --months 24 --clients 50

echo "[WealthOS] Starting FastAPI backend on http://127.0.0.1:8000 ..."
./.venv/bin/uvicorn backend.src.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!
trap 'kill $BACKEND_PID 2>/dev/null || true' EXIT

echo "[WealthOS] Starting Vite React dashboard on http://localhost:5173 ..."
(cd frontend && npm run dev)
