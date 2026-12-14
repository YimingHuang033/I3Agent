#!/usr/bin/env bash
# Link the four pinned benchmark checkouts into the repo and build the two
# missing worker environments (mempa, pi). Idempotent.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
REPO=$RUNTIME/repo
SOURCES=${SOURCES:-/data/260010191/projects/I3Agent/benchmarks/sources}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "linking checkouts"
ln -sfn "$SOURCES/MemPABench" "$REPO/MemPABench"
ln -sfn "$SOURCES/Pi-Bench" "$REPO/Pi-Bench"
[ -e "$REPO/VitaBench-2.0" ] || ln -sfn "$RUNTIME/VitaBench-2.0" "$REPO/VitaBench-2.0"
[ -e "$REPO/LifeSim" ] || ln -sfn "$SOURCES/lifesim" "$REPO/LifeSim"
for d in MemPABench Pi-Bench VitaBench-2.0 LifeSim; do
    printf '  %-14s %s\n' "$d" "$(readlink -f "$REPO/$d" 2>/dev/null || echo MISSING)"
done

mkdir -p "$REPO/.venvs"

build() {
    local bench=$1 venv=$RUNTIME/venv-$1 pip_args=$2
    if [ -x "$venv/bin/python" ] && "$venv/bin/python" -c "import sys" 2>/dev/null; then
        log "$bench venv exists: $venv"; return 0
    fi
    log "creating $venv"
    python3 -m venv "$venv" || return 1
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$venv/bin/pip" install -q -i "$MIRROR" --upgrade pip setuptools wheel || return 1
    log "installing $bench deps"
    # shellcheck disable=SC2086
    env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$venv/bin/pip" install -i "$MIRROR" $pip_args || return 1
    ln -sfn "$venv" "$REPO/.venvs/$bench"
    log "$bench done"
}

build mempa "$REPO/MemPABench"
build pi "pydantic loguru tiktoken httpx anthropic openai json-repair pyyaml python-dotenv rich tenacity"

log "verify"
for b in vita lifesim mempa pi; do
    p="$REPO/.venvs/$b/bin/python"
    if [ -x "$p" ]; then printf '  %-8s ok  %s\n' "$b" "$("$p" -c 'import sys;print(sys.version.split()[0])' 2>&1 | head -1)"; else printf '  %-8s MISSING\n' "$b"; fi
done
