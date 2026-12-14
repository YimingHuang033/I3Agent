#!/usr/bin/env bash
# Second-stage diagnostic: nightly vLLM wheel (has Qwen4 MoE) + transformers main.
set -uo pipefail

MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}
NIGHTLY=${VLLM_NIGHTLY:-https://wheels.vllm.ai/nightly}
PY=/opt/vllm/bin/python
VLLM=/opt/vllm/bin/vllm

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x "$VLLM" ]; then
    log "creating /opt/vllm and installing the vLLM nightly wheel"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q -i "$MIRROR" --upgrade pip
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -i "$MIRROR" \
        --extra-index-url "$NIGHTLY" --pre vllm || exit 1
fi
log "vllm: $("$VLLM" --version 2>&1 | tail -1)"

"$PY" - <<'PY'
import transformers, vllm
print("vllm:", vllm.__version__, "transformers:", transformers.__version__)
from vllm.model_executor.models import registry as r
names = sorted(r._VLLM_MODELS)
print("Qwen4 registry entries:", [n for n in names if "Qwen4" in n])
PY

if ! "$PY" -c "import transformers as t; from transformers import AutoConfig; c=AutoConfig.from_pretrained('$MODEL_DIR'); assert c.model_type=='qwen4_moe'; print('CFG_OK', t.__version__)"; then
    log "transformers cannot parse qwen4_moe; installing main"
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q --no-deps --upgrade \
        git+https://github.com/huggingface/transformers.git
    "$PY" -c "import transformers as t; from transformers import AutoConfig; c=AutoConfig.from_pretrained('$MODEL_DIR'); print('CFG_OK_AFTER', t.__version__, c.model_type)"
fi

PARSER=qwen4
if ! "$VLLM" serve --help 2>&1 | grep -q "qwen4"; then PARSER=qwen3_coder; fi
log "using tool parser: $PARSER"

log "probing serve (trust-remote-code)"
nohup "$VLLM" serve "$MODEL_DIR" \
    --served-model-name Qwen/Qwen4-35B-A3B-FP8 --host 127.0.0.1 --port 8201 \
    --tensor-parallel-size 1 --max-model-len 16384 --max-num-seqs 8 \
    --gpu-memory-utilization 0.90 --trust-remote-code \
    --enable-auto-tool-choice --tool-call-parser "$PARSER" \
    > /tmp/probe.log 2>&1 &
for _ in $(seq 1 26); do
    if curl -sf --max-time 3 http://127.0.0.1:8201/v1/models; then echo "PROBE_READY"; break; fi
    sleep 10
done
log "probe log tail"
tail -30 /tmp/probe.log
log "diag2 done"
sleep 1200
