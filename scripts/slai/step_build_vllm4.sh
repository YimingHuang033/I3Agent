#!/usr/bin/env bash
# One-shot: report state, build the Qwen4 vLLM env, report again.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

bash scripts/slai/preflight_qwen4.sh
echo "================ BUILD VLLM4 ================"
bash scripts/slai/build_vllm4_env.sh
echo "================ AFTER BUILD ================"
bash scripts/slai/preflight_qwen4.sh
sleep 3600
