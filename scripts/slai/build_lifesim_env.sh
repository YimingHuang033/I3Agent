#!/usr/bin/env bash
# Build the LifeSim worker environment on AFS and wire it into the repo tree.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
REPO=$RUNTIME/repo
SOURCES=${SOURCES:-/data/260010191/projects/I3Agent/benchmarks/sources}
VENV=$RUNTIME/venv-lifesim
MODELS=${MODELS:-/data/260010191/resource/models}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "linking sources and embedding model"
ln -sfn "$SOURCES/lifesim" "$REPO/LifeSim"
mkdir -p "$REPO/vendor/models" "$REPO/.venvs"
ln -sfn "$MODELS/Qwen3-Embedding-0.6B" "$REPO/vendor/models/Qwen3-Embedding-0.6B"
ln -sfn "$VENV" "$REPO/.venvs/lifesim"
ls -l "$REPO/vendor/models" "$REPO/.venvs"

if [ ! -f "$VENV/.minimal" ]; then
    log "creating $VENV (with system site packages so the image torch is reused)"
    rm -rf "$VENV"
    python3 -m venv --system-site-packages "$VENV" || exit 1
    touch "$VENV/.minimal"
fi
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" install -q -i "$MIRROR" --upgrade pip setuptools wheel

log "installing a minimal LifeSim runtime (the frozen requirements pin GPU wheels that are not on PyPI)"
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" install -i "$MIRROR" \
    chromadb sentence-transformers tqdm pyyaml numpy pandas scikit-learn openai httpx || exit 1

log "import check"
"$VENV/bin/python" -c "import sys, torch, chromadb, sentence_transformers, yaml, numpy; print('python', sys.version.split()[0], 'torch', torch.__version__, 'chromadb', chromadb.__version__)"
log "lifesim env ready"
