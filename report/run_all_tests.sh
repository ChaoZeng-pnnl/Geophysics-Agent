#!/usr/bin/env bash
# Run every test suite in the Chao_TEST tree and print one line per suite.
#
# Exists because Claude Code's Bash tool cannot start a command while / is full
# on the login node: it needs a capture file on that volume. This script is run
# from a Terminal tab instead. Output goes to /scratch, which has room.
#
# Usage: bash report/run_all_tests.sh [pytest args...]
set -uo pipefail

export LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib
export TMPDIR="${TMPDIR:-/scratch/$USER/tmp}"
mkdir -p "$TMPDIR"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="${TMPDIR}/sip_tests_$(date +%Y%m%dT%H%M%S).log"

suites=(Agentic-systems Modeling-tool Characterization-tool ETL-tool frontend)
total=0
failed_suites=()

for suite in "${suites[@]}"; do
    dir="${ROOT}/${suite}"
    [[ -d "${dir}/tests" ]] || { printf '%-22s SKIP (no tests/)\n' "$suite"; continue; }

    if [[ -x "${dir}/.venv/bin/python" ]]; then
        py="${dir}/.venv/bin/python"
    elif [[ -f "${dir}/package.json" ]]; then
        printf '%-22s JS suite — run its own runner\n' "$suite"
        continue
    else
        printf '%-22s SKIP (no .venv)\n' "$suite"
        continue
    fi

    {
        echo "######## ${suite} ########"
        (cd "$dir" && "$py" -m pytest tests -q "$@" 2>&1)
    } >>"$LOG"
    status=$?

    line=$(grep -Eo '[0-9]+ (passed|failed)[^|]*' "$LOG" | tail -1)
    n=$(grep -Eo '^[0-9]+ passed|[^0-9]([0-9]+) passed' <<<"$line" | grep -Eo '[0-9]+' | tail -1)
    [[ -n "${n:-}" ]] && total=$((total + n))

    if [[ $status -eq 0 ]]; then
        printf '%-22s OK    %s\n' "$suite" "$line"
    else
        printf '%-22s FAIL  %s\n' "$suite" "$line"
        failed_suites+=("$suite")
    fi
done

echo "----"
echo "python tests passed: ${total}"
if ((${#failed_suites[@]})); then
    echo "FAILING SUITES: ${failed_suites[*]}"
    echo "full log: ${LOG}"
    exit 1
fi
echo "ALL_SUITES_OK"
echo "full log: ${LOG}"
