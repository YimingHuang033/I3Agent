#!/usr/bin/env bash
# Qwen4 lane runner: one H100, one lane of a packed 12h window.
# DAY/LANE are fixed across retries; every step resumes from AFS state.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

: "${DAY:?}" "${LANE:?}"
RUNTIME=/data/260010191/projects/i3agent_qwen4
PORT=${PORT:-$((8200+LANE))}
export QWEN4_BASE_URL="http://127.0.0.1:$PORT/v1"
export QWEN4_API_KEY="${QWEN4_API_KEY:-EMPTY}"
export MODEL_ID="${MODEL_ID:-qwen4-35b-a3b-fp8}"
export I3_PYTHON="${I3_PYTHON:-$RUNTIME/venv-controller/bin/python}"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

logs="logs/q4/day$DAY/lane$LANE"
mkdir -p "$logs"
exec > >(tee -a "$logs/window.log") 2>&1

echo "[$(date +%H:%M:%S)] lane $LANE day $DAY model $MODEL_ID"

set -a
# shellcheck disable=SC1091
. "$RUNTIME/run.env"
set +a

if curl -fsS --max-time 2 "$QWEN4_BASE_URL/models" >/dev/null 2>&1; then
    echo "port $PORT busy"; exit 2
fi

bash scripts/slai/serve_vllm4.sh >"$logs/service.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT

for _ in $(seq 1 500); do
    if curl -fsS --max-time 4 "$QWEN4_BASE_URL/models" -o "$logs/models.json" 2>/dev/null; then
        break
    fi
    if ! kill -0 "$server" 2>/dev/null; then
        echo "service died; see $logs/service.log"; tail -20 "$logs/service.log"; exit 1
    fi
    sleep 6
done

"$I3_PYTHON" - "$logs/models.json" <<'PY' || exit 1
import json, sys
data = json.load(open(sys.argv[1]))["data"]
ids = [m["id"] for m in data]
print("served:", ids)
assert "Qwen/Qwen4-35B-A3B-FP8" in ids, ids
PY
echo "[$(date +%H:%M:%S)] model verified"

"$I3_PYTHON" tools/exp_v1_slai_qwen4.py \
    --day "$DAY" --lane "$LANE" \
    --parallel "${WORKERS:-4}" --hours "${HOURS:-11.5}" \
    --phase "${PHASE:-all}" --execute
code=$?
echo "[$(date +%H:%M:%S)] lane $LANE exit $code"
exit $code
