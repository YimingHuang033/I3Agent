#!/usr/bin/env bash
# Linux allocation entry point. DAY/LANE are fixed across retries.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DAY:?packed window number}" "${LANE:?0..3}" "${JUDGE_MODEL:?}" "${JUDGE_API_KEY:?}" "${JUDGE_BASE_URL:?}"
export PORT="${PORT:-$((8200+LANE))}"
export QWEN4_BASE_URL="http://127.0.0.1:$PORT/v1"
export QWEN4_API_KEY="${QWEN4_API_KEY:-EMPTY}"
run_python="${I3_PYTHON:-python}"
logs="logs/dispatch/exp_v1_slai_qwen4/day$DAY/lane$LANE"
mkdir -p "$logs"
if curl -fsS --max-time 2 "$QWEN4_BASE_URL/models" >/dev/null 2>&1; then
    echo "Port $PORT already occupied. Allocate another PORT." >&2; exit 2
fi
deadline=$((SECONDS+43200))
"$run_python" tools/exp_v1_slai_qwen4.py --preflight --day "$DAY" --lane "$LANE" --phase "${PHASE:-all}"
scripts/serve_qwen4_h100.sh >"$logs/service-$(date +%s).log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true' EXIT
until curl -fsS --max-time 4 "$QWEN4_BASE_URL/models" >"$logs/models.json" 2>/dev/null; do
    kill -0 "$server"
    if (( SECONDS+300 >= deadline )); then exit 75; fi
    sleep 4
done
"$run_python" -c 'import json,sys; assert any(x["id"]=="Qwen/Qwen4-35B-A3B-FP8" for x in json.load(open(sys.argv[1]))["data"])' "$logs/models.json"
hours=$("$run_python" -c 'import sys;print(min(11.75,(float(sys.argv[1])-120)/3600))' "$((deadline-SECONDS))")
args=(--day "$DAY" --lane "$LANE" --parallel "${WORKERS:-4}" --hours "$hours" --execute)
args+=(--phase "${PHASE:-all}")
"$run_python" tools/exp_v1_slai_qwen4.py "${args[@]}"
