#!/usr/bin/env bash
# Build the Pi-Bench and MemPABench worker environments on AFS.
# Pi first (needed by the d01 development freeze), MemPA second.
set -uo pipefail

RUNTIME=${RUNTIME:-/data/260010191/projects/i3agent_qwen4}
REPO=$RUNTIME/repo
SOURCES=${SOURCES:-/data/260010191/projects/I3Agent/benchmarks/sources}
MIRROR=${PIP_MIRROR:-https://mirrors.aliyun.com/pypi/simple}
SPACY_WHL=https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
pipx() { env -u PIP_CONSTRAINT -u PIP_CONSTRAINT_FILE "$@" ; }

PI_DEPS=(fastapi "fastapi-login>=1.10.2,<=1.10.3" "sqlmodel>=0.0.19" "pydantic>=2.12.0" sqlalchemy-utils pendulum freezegun uvicorn ipython typer text2num orjson "pydantic-extra-types[pendulum]" requests inflection email-validator polyfactory faker xxhash munch "rich>=13" tqdm python-dotenv cryptography python-multipart httpx libcst typing-extensions pyyaml pytest pytest-xdist
         pyyaml loguru discord
         litellm pydantic-settings websockets websocket-client "httpx>=0.28" oauth-cli-kit readability-lxml croniter msgpack python-socketio slack-sdk slackify-markdown)

MEMPA_DEPS=("pydantic>=2.0" "loguru>=0.7" "tiktoken>=0.5" "httpx>=0.25" "anthropic>=0.39" "openai>=1.0" "json-repair>=0.30" "pyyaml>=6.0" "python-dotenv>=1.0" "mcp>=1.0" "mem0ai" "qdrant-client>=1.15,<1.16" "huggingface-hub" "spacy==3.8.16" numpy pandas scikit-learn)

build() {
    local name=$1; shift
    local venv=$RUNTIME/venv-$name
    if [ -x "$venv/bin/python" ] && "$venv/bin/python" -c "import sys" 2>/dev/null && [ -f "$venv/.ready" ]; then
        log "$name env already ready"; return 0
    fi
    log "creating $venv"
    rm -rf "$venv"; python3 -m venv "$venv" || return 1
    pipx "$venv/bin/pip" install -q -i "$MIRROR" --upgrade pip setuptools wheel || return 1
    log "installing $name deps"
    pipx "$venv/bin/pip" install -i "$MIRROR" "$@" || return 1
    ln -sfn "$venv" "$REPO/.venvs/$name"
    touch "$venv/.ready"
    log "$name ready"
}

build pi "${PI_DEPS[@]}"
if [ -d "$SOURCES/Pi-Bench" ]; then
    log "installing appworld + Pi-Bench (no deps)"
    pipx "$REPO/.venvs/pi/bin/pip" install -i "$MIRROR" --no-deps -e "$SOURCES/Pi-Bench/third_party/appworld" || log "appworld install failed"
    pipx "$REPO/.venvs/pi/bin/pip" install -i "$MIRROR" --no-deps -e "$SOURCES/Pi-Bench" || log "pi-bench install failed"
fi

build mempa "${MEMPA_DEPS[@]}"
log "installing spaCy model wheel"
pipx "$REPO/.venvs/mempa/bin/pip" install "$SPACY_WHL" || log "spacy model install failed (may be optional)"
if [ -d "$SOURCES/MemPABench" ]; then
    pipx "$REPO/.venvs/mempa/bin/pip" install -i "$MIRROR" --no-deps -e "$SOURCES/MemPABench" || log "mempabench install failed"
fi

log "verify"
for b in vita lifesim mempa pi; do
    p="$REPO/.venvs/$b/bin/python"
    if [ -x "$p" ]; then printf '  %-8s ok %s\n' "$b" "$("$p" -c 'import sys;print(sys.version.split()[0])' 2>&1|head -1)"; else printf '  %-8s MISSING\n' "$b"; fi
done
