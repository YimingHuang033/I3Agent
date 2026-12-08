#!/usr/bin/env bash
set -euo pipefail
# One process per allocation. The scheduler owns CUDA_VISIBLE_DEVICES.
exec vllm serve Qwen/Qwen4-35B-A3B-FP8 \
  --revision 96ea0a8503cae69ab63ba4710bce595e50d2998e \
  --served-model-name Qwen/Qwen4-35B-A3B-FP8 \
  --host 127.0.0.1 --port "${PORT:-8000}" --tensor-parallel-size 1 \
  --max-model-len "${QWEN4_CONTEXT:-65536}" --max-num-seqs "${QWEN4_SEQS:-32}" \
  --gpu-memory-utilization "${QWEN4_GPU_UTIL:-0.90}" \
  --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4
