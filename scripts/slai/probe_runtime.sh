#!/usr/bin/env bash
# Inspect an existing vLLM environment without modifying it.
set -uo pipefail

VENV=${VENV:-/data/260010191/projects/.venvs/vllm}
MODEL=${MODEL:-/data/260010191/resource/models/Qwen3.8-27B}

echo "== venv python =="
ls "$VENV/bin" | grep -i python
"$VENV/bin/python" -V

echo "== vllm version =="
"$VENV/bin/python" - <<'PY'
import vllm, transformers
print("vllm", vllm.__version__, "transformers", transformers.__version__)
from vllm.model_executor.models import registry as r
names = sorted(r._VLLM_MODELS)
print("qwen3_5 entries:", [n for n in names if "Qwen3_5" in n or "Qwen3.5" in n])
print("qwen4 entries:", [n for n in names if "Qwen4" in n])
PY

echo "== model config =="
"$VENV/bin/python" - <<'PY'
from transformers import AutoConfig
c = AutoConfig.from_pretrained("/data/260010191/resource/models/Qwen3.8-27B")
print("model_type", c.model_type, "arch", getattr(c, "architectures", None))
PY

echo "== weights =="
du -sh "$MODEL"
ls "$MODEL" | head -5
