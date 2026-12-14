#!/usr/bin/env bash
# Build the Vita worker environment on AFS and wire it into the repo tree.
# Re-running resumes whatever pip already installed.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
REPO=$RUNTIME/repo
SOURCES=${SOURCES:-/data/260010191/projects/I3Agent/benchmarks/sources}
VENV=$RUNTIME/venv-vita
MIRROR=${PIP_MIRROR:-https://pypi.tuna.tsinghua.edu.cn/simple}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "linking benchmark sources into the repo"
ln -sfn "$RUNTIME/VitaBench-2.0" "$REPO/VitaBench-2.0"
ln -sfn "$SOURCES/lifesim" "$REPO/LifeSim"
ln -sfn "$SOURCES/Pi-Bench" "$REPO/Pi-Bench"
ln -sfn "$SOURCES/MemPABench" "$REPO/MemPABench"
mkdir -p "$REPO/.venvs"
ln -sfn "$VENV" "$REPO/.venvs/vita"
ls -l "$REPO" | grep -E "Vita|Life|Pi-|MemPA"

if [ ! -x "$VENV/bin/pip" ]; then
    log "creating $VENV"
    python3 -m venv "$VENV" || exit 1
fi
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" install -q -i "$MIRROR" --upgrade pip setuptools wheel

log "installing vita (editable)"
env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$VENV/bin/pip" install -i "$MIRROR" -e "$REPO/VitaBench-2.0" || exit 1

log "import check"
"$VENV/bin/python" -c "import vita, sys; print('vita', vita.__file__, sys.version)"
log "vita env ready"
