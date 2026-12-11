#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source .venv/bin/activate
export PAPERPILOT_OLLAMA_URL="${PAPERPILOT_OLLAMA_URL:-http://127.0.0.1:11434}"
export PAPERPILOT_EMBED_MODEL="${PAPERPILOT_EMBED_MODEL:-bge-m3}"
export PAPERPILOT_CHAT_MODEL="${PAPERPILOT_CHAT_MODEL:-qwen2.5:7b}"
python -m alembic upgrade head
exec python -m uvicorn paperpilot.main:app --host 127.0.0.1 --port 8000
