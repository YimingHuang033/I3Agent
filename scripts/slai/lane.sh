#!/usr/bin/env bash
# Run one lane of a packed 12h window on a single H100 allocation.
#   bash scripts/slai/lane.sh <lane 0..3>
# Reads DAY/PHASE/WORKERS/HOURS plus JUDGE_* and QWEN4_* from the environment.
set -uo pipefail

LANE=${1:?usage: lane.sh <0..3>}
ROOT=${ROOT:-/data/260010191/projects/i3agent_qwen4/repo}
RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen3.8-27B}
NAME=${SERVED_NAME:-qwen3.8-27b}
PARSER=${QWEN4_TOOL_PARSER:-hermes}
REASONING=${QWEN4_REASONING_PARSER:-qwen3}
CONTEXT=${QWEN4_CONTEXT:-32768}
PORT=${PORT:-$((8200 + LANE))}
CVD=${CUDA_VISIBLE_DEVICES:-0}
DAY=${DAY:?packed window number}
PHASE=${PHASE:-all}
WORKERS=${WORKERS:-4}
HOURS=${HOURS:-11.75}
ENVFILE=${ENVFILE:-/data/260010191/projects/i3agent_qwen4/run.env}
if [ -f "$ENVFILE" ]; then set -a; . "$ENVFILE"; set +a; fi
: "${JUDGE_MODEL:?}" "${JUDGE_BASE_URL:?}"

LOGS=$RUNTIME/logs/day$DAY/lane$LANE
mkdir -p "$LOGS"

export CUDA_VISIBLE_DEVICES=$CVD
export QWEN4_BASE_URL="http://127.0.0.1:$PORT/v1"
export QWEN4_API_KEY=${QWEN4_API_KEY:-EMPTY}
export PYTHONPATH=$ROOT${PYTHONPATH:+:$PYTHONPATH}

echo "[$(date +%H:%M:%S)] lane $LANE day $DAY phase $PHASE gpu $CUDA_VISIBLE_DEVICES port $PORT"

nohup "${VLLM_BIN:-/opt/vllm311/bin/vllm}" serve "$MODEL_DIR" \
    --served-model-name "$NAME" \
    --host 127.0.0.1 --port "$PORT" --tensor-parallel-size 1 \
    --max-model-len "$CONTEXT" \
    --max-num-seqs "${QWEN4_SEQS:-16}" \
    --gpu-memory-utilization "${QWEN4_GPU_UTIL:-0.92}" \
    --enable-auto-tool-choice --tool-call-parser "$PARSER" --reasoning-parser "$REASONING" \
    > "$LOGS/service.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT

for _ in $(seq 1 90); do
    curl -sf --max-time 3 "$QWEN4_BASE_URL/models" -o "$LOGS/models.json" && break
    kill -0 "$server" 2>/dev/null || { echo "service exited"; tail -40 "$LOGS/service.log"; exit 74; }
    sleep 10
done
grep -q "$NAME" "$LOGS/models.json" || { echo "model not served"; tail -40 "$LOGS/service.log"; exit 74; }
echo "[$(date +%H:%M:%S)] service ready"

cd "$ROOT" || exit 1
"$RUNTIME/venv-controller/bin/python" tools/exp_v1_slai_qwen4.py \
    --day "$DAY" --lane "$LANE" --parallel "$WORKERS" --hours "$HOURS" \
    --phase "$PHASE" --execute 2>&1 | tee -a "$LOGS/window.log"
rc=${PIPESTATUS[0]}
echo "[$(date +%H:%M:%S)] lane $LANE exit $rc"
exit "$rc"
