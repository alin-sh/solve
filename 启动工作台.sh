#!/usr/bin/env bash
# Solve Code v5.5 - One-click Launcher (Linux / macOS)
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$APP_DIR")"
export WB_PORT="${WB_PORT:-8090}"
export WB_HOST="${WB_HOST:-127.0.0.1}"
export WB_WORK_ROOT="${WB_WORK_ROOT:-$ROOT}"
export WB_OLLAMA_HOST="${WB_OLLAMA_HOST:-127.0.0.1:11434}"
export OLLAMA_HOST="$WB_OLLAMA_HOST"
export OLLAMA_MODELS="${OLLAMA_MODELS:-$ROOT/ollama/models}"

echo "[Solve Code] Work root : $WB_WORK_ROOT"
echo "[Solve Code] App dir   : $APP_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] Python 3.9+ not found." >&2; exit 1
fi

if ! python3 -c "import PIL" >/dev/null 2>&1; then
  echo "[Setup] Installing Python dependencies (Pillow)..."
  python3 -m pip install -r requirements.txt
fi

if ! curl -sf --max-time 2 "http://$WB_OLLAMA_HOST/api/version" >/dev/null 2>&1; then
  if command -v ollama >/dev/null 2>&1; then
    echo "[1/2] Starting Ollama..."
    ollama serve >/dev/null 2>&1 &
    sleep 2
  else
    echo "[1/2] Ollama not installed; cloud providers still work."
  fi
else
  echo "[1/2] Ollama is online."
fi

echo "[2/2] Starting Solve Code on http://$WB_HOST:$WB_PORT"
cd "$APP_DIR"
exec python3 server.py
