#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "=== AcadGuard AI - Linux/macOS Setup & Launch ==="

# 1. Check Ollama and pull qwen2.5:3b if available
if command -v ollama >/dev/null 2>&1; then
  echo "[1/5] Ollama found. Ensuring qwen2.5:3b is pulled..."
  ollama pull qwen2.5:3b || echo "WARNING: Could not pull qwen2.5:3b (is ollama serve running?)."
else
  echo "[1/5] WARNING: Ollama not found in PATH. Backend will use extractive fallback."
fi

# 2. Backend venv & requirements
cd "$ROOT_DIR/backend"
if [ ! -d ".venv" ]; then
  echo "[2/5] Creating Python virtual environment..."
  python3 -m venv .venv
fi
echo "[3/5] Installing backend requirements..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

# 3. Generate sample PDFs and ingest into ChromaDB
echo "[4/5] Generating sample PDFs and ingesting into ChromaDB..."
.venv/bin/python -m app.sample_data_generator
.venv/bin/python -m app.ingest

# 4. Start backend and clean up on exit
echo "[5/5] Starting FastAPI backend (port 8000) and Vite frontend (port 5173)..."
.venv/bin/python -m uvicorn app.main:app --port 8000 &
BACKEND_PID=$!
trap 'echo "Stopping backend ($BACKEND_PID)..."; kill "$BACKEND_PID" 2>/dev/null || true' EXIT

# 5. Frontend install & dev server
cd "$ROOT_DIR/frontend"
if [ ! -d "node_modules" ]; then
  npm install
fi
npm run dev
