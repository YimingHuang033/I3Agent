#!/usr/bin/env bash
# Single-GPU trial: serve Qwen4 FP8 with vLLM and measure prefill/decode throughput.
set -uo pipefail

ROOT=${ROOT:-/data/260010191/projects/i3agent_qwen4}
MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
VLLM=$ROOT/venv-vllm3/bin/vllm
PORT=${PORT:-8200}
NAME=Qwen/Qwen4-35B-A3B-FP8
OUT=${OUT:-/data/260010191/projects/i3agent_qwen4/trial}
mkdir -p "$OUT"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "gpu: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"
log "starting server on port $PORT"

nohup "$VLLM" serve "$MODEL_DIR" \
    --served-model-name "$NAME" \
    --host 127.0.0.1 --port "$PORT" --tensor-parallel-size 1 \
    --max-model-len "${QWEN4_CONTEXT:-65536}" \
    --max-num-seqs "${QWEN4_SEQS:-32}" \
    --gpu-memory-utilization "${QWEN4_GPU_UTIL:-0.90}" \
    --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4 \
    > "$OUT/vllm-$PORT.log" 2>&1 &

ready=0
for _ in $(seq 1 80); do
    if curl -sf --max-time 3 "http://127.0.0.1:$PORT/v1/models" -o "$OUT/models-$PORT.json"; then ready=1; break; fi
    sleep 10
done
if [ "$ready" != 1 ]; then
    log "server did not become ready"
    tail -60 "$OUT/vllm-$PORT.log"
    exit 75
fi
log "server ready"
cat "$OUT/models-$PORT.json"
log "KV cache / startup excerpt"
grep -E "KV cache|Maximum concurrency|graph capturing finished|torch.compile" "$OUT/vllm-$PORT.log" | tail -8

log "bench: 6500 prompt / 400 decode tokens, 32 concurrent requests"
"$ROOT/venv-vllm3/bin/vllm" bench serve \
    --backend openai-chat --endpoint /v1/chat/completions \
    --model "$NAME" --base-url "http://127.0.0.1:$PORT" \
    --dataset-name random --random-input-len 6500 --random-output-len 400 \
    --num-prompts 32 --max-concurrency 32 --seed 17 \
    --save-result --result-dir "$OUT" 2>&1 | tee "$OUT/bench-$PORT.txt" | tail -25

log "bench finished"
tail -3 "$OUT/bench-$PORT.txt"
