#!/usr/bin/env bash
# Build the vLLM nightly runtime once and cache it on AFS as a tarball, so every
# subsequent allocation can restore it in seconds instead of re-downloading ~1.5 GB.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
WHEEL=${VLLM_WHEEL:-https://wheels.vllm.ai/168833ef852b30f3538f66f1fe6db8e7be633713/vllm-0.35.0rc1.dev571%2Bg168833ef8-cp38-abi3-manylinux_2_28_x86_64.whl}
TGZ=$RUNTIME/vllm_opt.tgz

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x /opt/vllm/bin/vllm ]; then
    log "installing vLLM nightly into /opt/vllm"
    python3 -m venv /opt/vllm || exit 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE /opt/vllm/bin/python -m pip install -q -i "$MIRROR" --upgrade pip
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE /opt/vllm/bin/python -m pip install -i "$MIRROR" "$WHEEL" || exit 1
fi
/opt/vllm/bin/vllm --version || exit 1

log "packing /opt/vllm -> $TGZ"
tar -czf "$TGZ" -C /opt vllm || exit 1
ls -lh "$TGZ"
log "pack done"
