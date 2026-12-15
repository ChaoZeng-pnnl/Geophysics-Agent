#!/usr/bin/env bash
# Launch the SIP Agent frontend.
# Usage: bash run.sh [port]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${1:-8501}"

export LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib:${LD_LIBRARY_PATH:-}

# Optional: point at a non-default backend
# export SIP_API_URL=http://localhost:8200

# Uploads go straight to the ETL landing bucket; the processed store is read
# back to resolve an upload to its dataset. Leave unset to hide the panel.
# export SIP_LANDING_BUCKET=sip-landing-096429910977-us-west-2
# export SIP_PROCESSED_URI=s3://sip-processed-096429910977-us-west-2

cd "$SCRIPT_DIR"
# Invoke through `python -m` rather than .venv/bin/streamlit: the console-script
# shebang hardcodes the absolute path the venv was created at, so it breaks if
# the project directory is ever moved.
"$SCRIPT_DIR/.venv/bin/python" -m streamlit run app.py \
    --server.port "$PORT" \
    --server.maxUploadSize 200 \
    --server.address 0.0.0.0 \
    --server.headless true \
    "$@"
