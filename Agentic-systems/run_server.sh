#!/usr/bin/env bash
# Launch the Geophysics Agent API server.
# Usage:  bash run_server.sh [--port PORT] [--host HOST]
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"

# Python 3.11 shared library path
export LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:${LD_LIBRARY_PATH:-}

# Load .env if present
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    source "$SCRIPT_DIR/.env"
    set +a
fi

PORT="${PORT:-8200}"
HOST="${HOST:-0.0.0.0}"

# Parse --port and --host overrides
while [[ $# -gt 0 ]]; do
    case "$1" in
        --port) PORT="$2"; shift 2 ;;
        --host) HOST="$2"; shift 2 ;;
        *) shift ;;
    esac
done

exec "$VENV/bin/python" -m uvicorn main:app \
    --host "$HOST" \
    --port "$PORT" \
    --reload \
    --log-level info
