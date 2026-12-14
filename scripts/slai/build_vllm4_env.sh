#!/usr/bin/env bash
# Persistent, resumable vLLM nightly environment for Qwen4 on AFS.
# Safe to re-run: it verifies before installing anything.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
VENV=${VENV:-$RUNTIME/venv-vllm4}
TARGET=${VLLM_VERSION:-auto}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
NIGHTLY=${VLLM_INDEX:-https://wheels.vllm.ai/nightly}
export UV_CACHE_DIR=${UV_CACHE_DIR:-$RUNTIME/.cache/uv}
export PIP_CACHE_DIR=${PIP_CACHE_DIR:-$RUNTIME/.cache/pip}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

check() {
    "$VENV/bin/python" - <<'PY' 2>/dev/null
import vllm
from vllm.model_executor.models.registry import ModelRegistry
names = set(ModelRegistry.get_supported_archs())
ok = "Qwen4MoeForConditionalGeneration" in names
print("vllm", vllm.__version__, "qwen4_arch", ok)
raise SystemExit(0 if ok else 1)
PY
}

if [ -x "$VENV/bin/python" ] && check; then
    log "existing env already supports Qwen4; nothing to do"
    exit 0
fi

mkdir -p "$UV_CACHE_DIR" "$PIP_CACHE_DIR"

if [ ! -x "$VENV/bin/pip" ]; then
    log "creating $VENV"
    python3 -m venv "$VENV" || exit 1
fi

log "installing uv"
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" install -q -i "$MIRROR" uv || exit 1

if [ "$TARGET" = auto ]; then
    log "resolving newest nightly"
    TARGET=$(env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" index versions vllm \
        --index-url "$NIGHTLY" --pre 2>/dev/null \
        | grep -oE '0\.[0-9]+\.[0-9]+rc[0-9]+\.dev[0-9]+' | sort -V | tail -1)
    log "target: ${TARGET:-<unpinned>}"
fi

install_vllm() {
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/uv" pip install \
        --python "$VENV/bin/python" \
        --index-url "$NIGHTLY" \
        --extra-index-url "$MIRROR" \
        --index-strategy unsafe-best-match \
        --prerelease=allow \
        "$1"
}

log "installing vllm ${TARGET:-latest}"
if [ -n "$TARGET" ] && [ "$TARGET" != auto ]; then
    install_vllm "vllm==$TARGET" || { log "pinned build unavailable; retrying unpinned"; install_vllm vllm || exit 1; }
else
    install_vllm vllm || exit 1
fi

log "verifying"
if check; then
    log "vllm4 env ready: $VENV"
else
    log "ERROR: vllm installed but Qwen4 arch missing"
    exit 1
fi
