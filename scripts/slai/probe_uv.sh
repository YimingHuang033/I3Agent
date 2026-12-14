#!/usr/bin/env bash
# Look for a warm uv/pip cache on AFS so vLLM can be installed without network.
set -uo pipefail

UV_CACHE=/data/260010191/resource/.cache/uv

echo "== tooling =="
command -v uv || echo "no uv"
python3 -V
du -sh "$UV_CACHE" 2>/dev/null || echo "no uv cache"

echo "== cached vllm artifacts =="
ls "$UV_CACHE" 2>/dev/null | head
find "$UV_CACHE" -maxdepth 3 -iname "*vllm*" 2>/dev/null | head -10
find /data/260010191/resource/.tmp -maxdepth 2 -iname "*vllm*.whl" 2>/dev/null | head -5
find /data/260010191/resource/.tmp -maxdepth 2 -iname "*torch*.whl" 2>/dev/null | head -5

echo "== cached vllm package tree =="
ls /data/260010191/resource/.cache/uv/archive-v0/IWH4mMuIAbf5Ipsr/vllm 2>/dev/null | head -8
cat /data/260010191/resource/.cache/uv/archive-v0/IWH4mMuIAbf5Ipsr/vllm/version.py 2>/dev/null | head -3
echo "== arch support in cached package =="
grep -c "Qwen3_5" /data/260010191/resource/.cache/uv/archive-v0/IWH4mMuIAbf5Ipsr/vllm/model_executor/models/registry.py 2>/dev/null || echo "no registry file"
grep -o "Qwen3_5[A-Za-z]*" /data/260010191/resource/.cache/uv/archive-v0/IWH4mMuIAbf5Ipsr/vllm/model_executor/models/registry.py 2>/dev/null | sort -u | head -5

echo "== done =="
