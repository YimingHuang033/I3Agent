#!/usr/bin/env bash
# One Linux allocation, one shared E1 queue. No external credentials in the command.
set -euo pipefail
: "${I3_ROOT:?}" "${I3_RUNTIME:?}" "${I3_MODEL_DIR:?}" "${I3_ENV_FILE:?}" "${CARD:?}"
cd "$I3_ROOT"
ROOT=$PWD
mkdir -p logs
JOB=$(hostname | grep -oE 'pt-[a-z0-9]+' || true)
JOB=${JOB:-$CARD-$(date +%s)}
exec >>"logs/$JOB.log" 2>&1
END=$(($(date +%s)+42600))
set -a
source "$I3_ENV_FILE"
set +a
: "${OPENCODE_GO_API_KEY:?missing Go key}"
cd "$I3_RUNTIME/repo"
source scripts/slai/q4_env.sh
cd "$ROOT"
export PYTHONPATH="$ROOT" PYTHONUTF8=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 RAYON_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
export QWEN38_BASE_URL=http://127.0.0.1:8100/v1 QWEN38_API_KEY=EMPTY
PY="$I3_RUNTIME/venv-controller/bin/python"
PLAN="${I3_PLAN:-$ROOT/logs/e1-live.jsonl}"
test -s "$PLAN"
LEN=${I3_CONTEXT:-98304}
SLOTS=${I3_SLOTS:-12}
echo "launch $JOB end=$END context=$LEN slots=$SLOTS plan=$PLAN"
python3 -u tools/q38_watchdog.py --dir "logs/watchdog/$JOB" --interval 15 --native-limit 262144 --reserve 16384 --isolate &
watch=$!
server=
cleanup() {
    kill "$watch" 2>/dev/null || true
    if [[ -n $server ]]; then kill "$server" 2>/dev/null || true; fi
}
trap cleanup EXIT
timeout -k 30 "$((END-$(date +%s)))" "$I3_RUNTIME/venv-vllm4/bin/vllm" serve "$I3_MODEL_DIR" \
    --trust-remote-code --served-model-name qwen3.8-27b --host 127.0.0.1 --port 8100 \
    --tensor-parallel-size 1 --max-model-len "$LEN" --max-num-seqs "$SLOTS" \
    --gpu-memory-utilization 0.90 --enable-prefix-caching --enable-auto-tool-choice \
    --tool-call-parser qwen3_coder >"logs/vllm-$JOB.log" 2>&1 &
server=$!
until curl -fs --max-time 3 "$QWEN38_BASE_URL/models" >/dev/null; do
    kill -0 "$server" "$watch"
    # A legitimately busy cold start can span minutes; a silent one must not
    # consume the allocation if vLLM never comes up.
    last=$(stat -c %Y "logs/vllm-$JOB.log" 2>/dev/null || echo "$((END-42600))")
    (( $(date +%s) - last < 240 && SECONDS < 1200 )) || exit 78
    sleep 5
done
echo "ready $JOB $(date -Is)"
"$PY" -u tools/q38_night_fill.py "$CARD" "$SLOTS" "$END" --plan "$PLAN"
