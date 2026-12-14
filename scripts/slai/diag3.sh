#!/usr/bin/env bash
# Third-stage diagnostic: vLLM nightly wheel (dev571) + transformers from a shallow clone.
set -uo pipefail

MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}
WHEEL=${VLLM_WHEEL:-https://wheels.vllm.ai/168833ef852b30f3538f66f1fe6db8e7be633713/vllm-0.35.0rc1.dev571%2Bg168833ef8-cp38-abi3-manylinux_2_28_x86_64.whl}
PY=/opt/vllm/bin/python
VLLM=/opt/vllm/bin/vllm

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x "$VLLM" ]; then
    log "installing the vLLM nightly wheel"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q -i "$MIRROR" --upgrade pip
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -i "$MIRROR" "$WHEEL" || exit 1
fi
log "vllm: $("$VLLM" --version 2>&1 | tail -1)"

"$PY" - <<'PY'
import vllm, transformers
print("vllm:", vllm.__version__, "transformers:", transformers.__version__)
from vllm.model_executor.models import registry as r
names = sorted(r._VLLM_MODELS)
print("Qwen4 registry entries:", [n for n in names if "Qwen4" in n])
PY

if ! "$PY" -c "from transformers import AutoConfig; c=AutoConfig.from_pretrained('$MODEL_DIR'); print('CFG_OK', c.model_type)"; then
    log "installing transformers from a shallow clone"
    rm -rf /tmp/tf
    git clone --depth 1 https://github.com/huggingface/transformers.git /tmp/tf || log "clone failed"
    if [ -d /tmp/tf ]; then
        env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q --no-deps /tmp/tf || log "pip install of transformers failed"
    fi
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
for _ in $(seq 1 22); do
    if curl -sf --max-time 3 http://127.0.0.1:8201/v1/models; then echo "PROBE_READY"; break; fi
    sleep 10
done
log "probe log tail"
tail -25 /tmp/probe.log
log "diag3 done"
sleep 900
