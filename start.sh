#!/usr/bin/env sh
set -eu

MODE="${1:-auto}"
ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

echo "=== MempoolSentinel — AI-Based Bitcoin Mempool Surveillance & XAI Engine ==="

if [ "$MODE" = "--docker" ] || { [ "$MODE" = "auto" ] && command -v docker >/dev/null 2>&1; }; then
  echo "[start] Launching full stack via Docker Compose (Kafka, Neo4j, Backend, Frontend)..."
  docker compose up --build -d
  echo "[start] Dashboard: http://localhost:5173"
  echo "[start] API Docs:  http://localhost:8000/docs"
  echo "[start] Neo4j UI:  http://localhost:7474 (neo4j / mempoolsentinel)"
  exit 0
fi

echo "[start] Launching local offline/replay stack (no Docker required)..."

if [ ! -d ".venv" ]; then
  echo "[start] Creating Python virtual environment (.venv)..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.docker.txt pytest pytest-asyncio
fi

if [ ! -f "ingestion/data/replay_mempool.json" ]; then
  echo "[start] Generating deterministic mempool replay dataset..."
  .venv/bin/python -m ingestion.replay_data_generator
fi

if [ ! -f "ml_service/weights/graphsage.pt" ]; then
  echo "[start] Training Elliptic-schema GraphSAGE, Isolation Forest, and LSTM weights..."
  .venv/bin/python ml_service/train_models.py
fi

if [ ! -d "frontend/node_modules" ]; then
  echo "[start] Installing frontend dependencies..."
  (cd frontend && npm install)
fi

echo "[start] Starting FastAPI backend on http://127.0.0.1:8000 ..."
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

trap 'echo ""; echo "[stop] Shutting down..."; kill "$BACKEND_PID" 2>/dev/null || true' INT TERM EXIT

echo "[start] Starting Vite dashboard on http://127.0.0.1:5173 ..."
(cd frontend && npm run dev)
