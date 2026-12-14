#!/usr/bin/env bash
# Download every wheel the nightly vLLM runtime needs into an AFS directory.
# Resumable: pip skips files that already exist, so repeated 35-minute
# allocations converge instead of restarting the transfer.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
WHEELS=$RUNTIME/wheels
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
WHEEL=${VLLM_WHEEL:-https://wheels.vllm.ai/168833ef852b30f3538f66f1fe6db8e7be633713/vllm-0.35.0rc1.dev571%2Bg168833ef8-cp38-abi3-manylinux_2_28_x86_64.whl}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
mkdir -p "$WHEELS"

log "wheels so far: $(ls -1 "$WHEELS" | wc -l) files, $(du -sm "$WHEELS" | cut -f1) MiB"
log "fetching vllm nightly + deps into $WHEELS"
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE /usr/bin/python3 -m pip download \
    -d "$WHEELS" -i "$MIRROR" --timeout 60 --retries 2 "$WHEEL" || log "download stopped early"
log "wheels now: $(ls -1 "$WHEELS" | wc -l) files, $(du -sm "$WHEELS" | cut -f1) MiB"
