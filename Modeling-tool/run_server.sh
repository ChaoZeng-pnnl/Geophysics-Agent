#!/usr/bin/env bash
# Launch the SIP Mechanistic Modeling MCP server.
# Usage:  bash run_server.sh [--transport stdio|sse|streamable-http] [--port PORT]
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"

# Python 3.11 requires its shared library on the path
export LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:${LD_LIBRARY_PATH:-}

# Load .env if present
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    source "$SCRIPT_DIR/.env"
    set +a
fi

exec "$VENV/bin/python" "$SCRIPT_DIR/mcp_server.py" "$@"
