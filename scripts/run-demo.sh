#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
version=$(python -c 'import paperpilot; print(paperpilot.__version__)')
demo_root="$PWD/.demo/v$version"
mkdir -p "$demo_root"
export PAPERPILOT_DEMO_MODE=1
export PAPERPILOT_DATABASE_URL="sqlite:///$demo_root/paperpilot.db"
export PAPERPILOT_STORAGE_DIR="$demo_root/documents"
python -m alembic upgrade head
python scripts/seed_demo.py
exec python -m uvicorn paperpilot.main:app --host 127.0.0.1 --port 8001
