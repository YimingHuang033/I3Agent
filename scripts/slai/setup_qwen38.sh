#!/usr/bin/env bash
# Build the Qwen3.8 serving runtime from the warm uv cache already on AFS
# (vllm 0.33.0 + torch 2.14 are cached for cp311), avoiding a 1.5 GB download.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
UV_CACHE=${UV_CACHE:-/data/260010191/resource/.cache/uv}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
VENV=${VENV:-/opt/vllm311}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

command -v uv >/dev/null || env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE pip install -q -i "$MIRROR" uv
log "uv: $(uv --version 2>&1 | head -1)"

if [ ! -x "$VENV/bin/vllm" ]; then
    log "installing python 3.11 (standalone) and creating $VENV"
    uv python install 3.11 || exit 1
    UV_CACHE_DIR=$UV_CACHE uv venv --python 3.11 "$VENV" || exit 1
    log "installing vllm==0.33.0 (uv, aliyun index; AFS cache reused when hashes match)"
    UV_CACHE_DIR=$UV_CACHE uv pip install --python "$VENV/bin/python" --index-url "$MIRROR" vllm==0.33.0 || \
        UV_CACHE_DIR=$UV_CACHE uv pip install --python "$VENV/bin/python" --offline vllm==0.33.0 || exit 1
fi

log "version check"
"$VENV/bin/python" - <<'PY'
import vllm
print("vllm", vllm.__version__)
from vllm.model_executor.models import registry as r
print("qwen3_5:", [n for n in sorted(r._VLLM_MODELS) if "Qwen3_5" in n])
PY
log "runtime ready"
