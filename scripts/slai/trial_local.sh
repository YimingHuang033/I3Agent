#!/usr/bin/env bash
# Single-GPU trial with a node-local vLLM install.
# AFS is too slow to install vLLM into an AFS venv inside one allocation,
# so install into /opt (node disk) and serve from there.
set -uo pipefail

MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
OUT=${OUT:-$RUNTIME/trial}
PORT=${PORT:-8200}
NAME=Qwen/Qwen4-35B-A3B-FP8
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}
PY=/opt/vllm/bin/python
VLLM=/opt/vllm/bin/vllm
mkdir -p "$OUT"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x "$VLLM" ]; then
    log "installing vllm into /opt/vllm"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q -i "$MIRROR" --upgrade pip || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -i "$MIRROR" vllm || exit 1
fi
"$VLLM" --version || exit 1
log "gpu: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"

PARSER=${QWEN4_TOOL_PARSER:-qwen3_coder}

log "starting server on $PORT (tool parser: $PARSER)"
nohup "$VLLM" serve "$MODEL_DIR" \
    --served-model-name "$NAME" \
    --host 127.0.0.1 --port "$PORT" --tensor-parallel-size 1 \
    --max-model-len "${QWEN4_CONTEXT:-65536}" \
    --max-num-seqs "${QWEN4_SEQS:-32}" \
    --gpu-memory-utilization "${QWEN4_GPU_UTIL:-0.90}" \
    --enable-auto-tool-choice --tool-call-parser "$PARSER" \
    > "$OUT/vllm-$PORT.log" 2>&1 &

ready=0
for _ in $(seq 1 70); do
    if curl -sf --max-time 3 "http://127.0.0.1:$PORT/v1/models" -o "$OUT/models-$PORT.json"; then ready=1; break; fi
    sleep 10
done
if [ "$ready" != 1 ]; then
    log "server did not become ready"
    tail -60 "$OUT/vllm-$PORT.log"
    exit 75
fi
log "server ready"
cat "$OUT/models-$PORT.json"; echo
grep -E "KV cache|Maximum concurrency|graph capturing finished|torch.compile" "$OUT/vllm-$PORT.log" | tail -8

log "bench: 6500 prompt / 400 decode tokens, 32 concurrent"
"$VLLM" bench serve \
    --backend openai-chat --endpoint /v1/chat/completions \
    --model "$NAME" --base-url "http://127.0.0.1:$PORT" \
    --dataset-name random --random-input-len 6500 --random-output-len 400 \
    --num-prompts 32 --max-concurrency 32 --seed 17 \
    --save-result --result-dir "$OUT" > "$OUT/bench-$PORT.txt" 2>&1
grep -E "Request throughput|Output token throughput|Total token throughput|Mean TTFT|Mean TPOT|Mean E2EL|Successful requests" "$OUT/bench-$PORT.txt" || tail -25 "$OUT/bench-$PORT.txt"
log "trial done"

log "tool-call smoke"
cat > "$OUT/tool_req.json" <<'JSON'
{"model":"Qwen/Qwen4-35B-A3B-FP8","messages":[{"role":"user","content":"What is the weather in Beijing? Use the get_weather tool."}],"tools":[{"type":"function","function":{"name":"get_weather","description":"Get the weather of a city","parameters":{"type":"object","properties":{"city":{"type":"string"}},"required":["city"]}}}],"tool_choice":"auto","max_tokens":256}
JSON
curl -sS --max-time 120 "http://127.0.0.1:$PORT/v1/chat/completions" \
    -H 'Content-Type: application/json' -d @"$OUT/tool_req.json" -o "$OUT/tool_resp.json"
head -c 1200 "$OUT/tool_resp.json"; echo
"$PY" - "$OUT/tool_resp.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
msg = data["choices"][0]["message"]
print("TOOL_CALLS:", json.dumps(msg.get("tool_calls"), ensure_ascii=False)[:500])
print("FINISH:", data["choices"][0].get("finish_reason"))
PY
log "tool smoke done"
sleep 1800
