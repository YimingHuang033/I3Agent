#!/usr/bin/env bash
# Serve the locally staged Qwen4-35B-A3B-FP8 with the AFS nightly vLLM.
# One process per allocation; the scheduler owns CUDA_VISIBLE_DEVICES.
set -euo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
VENV=${VENV:-$RUNTIME/venv-vllm4}
MODEL_DIR=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
SERVED=${SERVED:-Qwen/Qwen4-35B-A3B-FP8}
PORT=${PORT:-8000}

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PATH="$VENV/bin:$PATH"
# Kernel/JIT caches live on AFS so a fresh container does not recompile flashinfer.
CACHE_ROOT=${CACHE_ROOT:-$RUNTIME/.cache}
export FLASHINFER_CACHE_DIR=${FLASHINFER_CACHE_DIR:-$CACHE_ROOT/flashinfer}
export TRITON_CACHE_DIR=${TRITON_CACHE_DIR:-$CACHE_ROOT/triton}
export TORCHINDUCTOR_CACHE_DIR=${TORCHINDUCTOR_CACHE_DIR:-$CACHE_ROOT/inductor}
export VLLM_CACHE_ROOT=${VLLM_CACHE_ROOT:-$CACHE_ROOT/vllm}
mkdir -p "$FLASHINFER_CACHE_DIR" "$TRITON_CACHE_DIR" "$TORCHINDUCTOR_CACHE_DIR" "$VLLM_CACHE_ROOT"

parser=${QWEN4_TOOL_PARSER:-}
if [ -z "$parser" ]; then
    if "$VENV/bin/python" - <<'PY' >/dev/null 2>&1
import sys
from vllm.entrypoints.openai.tool_parsers import ToolParserManager
sys.exit(0 if "qwen4" in ToolParserManager.tool_parsers else 1)
PY
    then parser=qwen4; else parser=qwen3_coder; fi
fi

exec "$VENV/bin/vllm" serve "$MODEL_DIR" \
  --served-model-name "$SERVED" \
  --host 127.0.0.1 --port "$PORT" --tensor-parallel-size 1 \
  --max-model-len "${QWEN4_CONTEXT:-65536}" --max-num-seqs "${QWEN4_SEQS:-32}" \
  --gpu-memory-utilization "${QWEN4_GPU_UTIL:-0.90}" \
  --enable-auto-tool-choice --tool-call-parser "$parser"
