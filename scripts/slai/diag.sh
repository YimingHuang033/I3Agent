#!/usr/bin/env bash
# Diagnose whether this vLLM build can load the Qwen4 MoE FP8 checkpoint.
set -uo pipefail

MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}
PY=/opt/vllm/bin/python
VLLM=/opt/vllm/bin/vllm

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x "$VLLM" ]; then
    log "installing vllm into /opt/vllm"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q -i "$MIRROR" --upgrade pip
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q -i "$MIRROR" vllm || exit 1
fi
log "vllm: $("$VLLM" --version 2>&1 | tail -1)"
"$PY" - <<'PY'
import transformers, vllm
print("vllm:", vllm.__version__)
print("transformers:", transformers.__version__)
try:
    from vllm.model_executor.models import registry as r
    names = sorted(r._VLLM_MODELS)
    print("registry size:", len(names))
    print("qwen entries:", [n for n in names if "Qwen" in n and "4" in n])
    print("any qwen4:", [n for n in names if "qwen4" in n.lower()])
except Exception as exc:
    print("registry probe failed:", exc)
PY
log "checkpoint files"
ls "$MODEL_DIR" | head -12
ls "$MODEL_DIR" | grep -i -E "\.py$|modeling" || echo "no python modeling files shipped"

log "installing transformers from git main (bypasses the vllm version pin)"
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$PY" -m pip install -q --no-deps --upgrade \
    git+https://github.com/huggingface/transformers.git || log "transformers upgrade failed"
log "transformers after: $("$PY" -c 'import transformers;print(transformers.__version__)')"
"$PY" - <<'PY'
from transformers import AutoConfig
p = "/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms"
try:
    c = AutoConfig.from_pretrained(p, trust_remote_code=True)
    print("CONFIG_OK model_type=", c.model_type, "arch=", getattr(c, "architectures", None))
except Exception as exc:
    print("CONFIG_FAIL", type(exc).__name__, str(exc)[:400])
PY

log "probing serve startup for up to 300s"
nohup "$VLLM" serve "$MODEL_DIR" \
    --served-model-name Qwen/Qwen4-35B-A3B-FP8 --host 127.0.0.1 --port 8201 \
    --tensor-parallel-size 1 --max-model-len 16384 --max-num-seqs 8 \
    --gpu-memory-utilization 0.90 --trust-remote-code \
    --enable-auto-tool-choice --tool-call-parser qwen3_coder \
    > /tmp/probe.log 2>&1 &
for _ in $(seq 1 30); do
    if curl -sf --max-time 3 http://127.0.0.1:8201/v1/models; then echo "PROBE_READY"; break; fi
    sleep 10
done
grep -E "ERROR|Value error|not supported|Architecture|qwen4|KV cache" /tmp/probe.log | tail -12
log "diag done"
sleep 1200
