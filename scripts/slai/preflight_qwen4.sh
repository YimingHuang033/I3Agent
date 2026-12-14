#!/usr/bin/env bash
# Preflight for the Qwen4 12h packing experiment: model identity, worker envs,
# vLLM4 availability and an inventory of existing attempt results.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
REPO=$RUNTIME/repo
MODEL=${MODEL_DIR:-/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms}
RESULTS=$REPO/results/exp_v1_slai_qwen4

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "MODEL IDENTITY"
ls -la "$MODEL" 2>/dev/null | head -5
python3 - "$MODEL" <<'PY'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1]) / "config.json"
d = json.loads(p.read_text())
keys = ("model_type", "architectures", "quantization_config", "num_hidden_layers", "hidden_size", "torch_dtype")
for k in keys:
    v = d.get(k)
    if k == "quantization_config" and isinstance(v, dict):
        v = {kk: v[kk] for kk in ("quant_method", "fmt", "weight_block_size") if kk in v}
    print(f"  {k}: {v}")
PY
du -sh "$MODEL" 2>/dev/null

log "WORKER ENVS"
for b in vita lifesim mempa pi; do
    for candidate in "$REPO/.venvs/$b/bin/python" "$RUNTIME/venv-$b/bin/python"; do
        if [ -x "$candidate" ]; then
            printf '  %-8s %s ' "$b" "$candidate"
            "$candidate" -c 'import sys;print("py",sys.version.split()[0])' 2>&1 | head -1
            break
        fi
    done
done

log "BENCHMARK CHECKOUTS"
for d in VitaBench-2.0 LifeSim mempa pi; do
    if [ -e "$REPO/$d" ]; then printf '  %-14s %s\n' "$d" "$(readlink -f "$REPO/$d")"; else printf '  %-14s MISSING\n' "$d"; fi
done

log "VLLM4 ENV"
if [ -x "$RUNTIME/venv-vllm4/bin/python" ]; then
    "$RUNTIME/venv-vllm4/bin/python" -c "
import vllm
from vllm.model_executor.models.registry import ModelRegistry
print('  vllm', vllm.__version__, 'qwen4', 'Qwen4MoeForConditionalGeneration' in set(ModelRegistry.get_supported_archs()))
" 2>&1 | tail -3
else
    log "  venv-vllm4 missing"
fi

log "RESULT INVENTORY (all model ids)"
if [ -d "$RESULTS" ]; then
    find "$RESULTS" -name worker_result.json | sed "s#$RESULTS/##" | awk -F/ '{printf "  %-9s %-18s %s\n", $1, $3, $4}' | sort | head -40
    printf '  TOTAL_FINISHED=%s\n' "$(find "$RESULTS" -name worker_result.json | wc -l)"
    ls "$RESULTS/development.json" 2>/dev/null && log "  development.json present"
else
    log "  no results tree yet"
fi
