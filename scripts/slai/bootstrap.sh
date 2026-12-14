#!/usr/bin/env bash
# Prepare the AFS-side runtime for the Qwen4 four-GPU windows.
# Idempotent and resumable: re-running only fills in what is missing.
set -uo pipefail

ROOT=${ROOT:-/data/260010191/projects/i3agent_qwen4}
MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}
TOOLS=$ROOT/venv-tools
VLLM=$ROOT/venv-vllm3

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

# 1. model weights (ModelScope mirror; HF direct is throttled from the cluster)
if [ ! -x "$TOOLS/bin/modelscope" ]; then
    log "creating $TOOLS"
    python3 -m venv "$TOOLS" || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$TOOLS/bin/pip" install -q -i "$MIRROR" modelscope || exit 1
fi
log "resuming model download into $MODEL_DIR"
"$TOOLS/bin/modelscope" download --model Qwen/Qwen4-35B-A3B-FP8 --local_dir "$MODEL_DIR"
incomplete=$(find "$MODEL_DIR" -name '*.incomplete' | wc -l)
log "incomplete files: $incomplete"
du -sh "$MODEL_DIR"

# 2. vLLM runtime
if [ ! -x "$VLLM/bin/vllm" ]; then
    log "installing vllm into $VLLM (constraint pin from the base image is bypassed)"
    [ -d "$VLLM" ] || python3 -m venv "$VLLM" || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VLLM/bin/pip" install -i "$MIRROR" --upgrade pip || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VLLM/bin/pip" install -i "$MIRROR" vllm || exit 1
fi
"$VLLM/bin/vllm" --version || exit 1
log "bootstrap done"
