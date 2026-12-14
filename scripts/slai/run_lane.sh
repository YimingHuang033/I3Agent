#!/usr/bin/env bash
# Entry point for one ACP allocation: install the vLLM nightly runtime into /opt
# (node disk, reset per job), then hand over to lane.sh for the real work.
set -uo pipefail

LANE=${1:?usage: run_lane.sh <0..3>}
RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
WHEEL=${VLLM_WHEEL:-https://wheels.vllm.ai/168833ef852b30f3538f66f1fe6db8e7be633713/vllm-0.35.0rc1.dev571%2Bg168833ef8-cp38-abi3-manylinux_2_28_x86_64.whl}
TGZ=$RUNTIME/vllm_opt.tgz

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ ! -x /opt/vllm311/bin/vllm ]; then
    log "building the Qwen3.8 runtime via the AFS uv cache"
    bash "$RUNTIME/repo/scripts/slai/setup_qwen38.sh" || exit 1
fi
log "vllm: $(/opt/vllm311/bin/vllm --version 2>&1 | tail -1)"

export VLLM_BIN=/opt/vllm311/bin/vllm
export MODEL_ID=${MODEL_ID:-qwen38-27b}
exec bash "$RUNTIME/repo/scripts/slai/lane.sh" "$LANE"
