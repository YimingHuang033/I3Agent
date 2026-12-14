#!/usr/bin/env bash
# Install the nightly vLLM runtime into /opt from the AFS wheel cache.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
WHEELS=$RUNTIME/wheels

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -d "$WHEELS" ]; then
    log "no wheel cache at $WHEELS"
    exit 76
fi
log "wheel cache: $(ls -1 "$WHEELS" | wc -l) files, $(du -sm "$WHEELS" | cut -f1) MiB"

if [ ! -x /opt/vllm/bin/vllm ]; then
    log "installing offline from $WHEELS"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE /opt/vllm/bin/python -m pip install -q --no-index --find-links "$WHEELS" vllm || exit 1
fi
/opt/vllm/bin/vllm --version || exit 1
log "offline install ok"
