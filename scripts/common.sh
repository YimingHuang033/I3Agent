#!/usr/bin/env bash
# 公共 shell 入口：定位工程、选择 controller Python、记录调度日志。
set -euo pipefail
I3AGENT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$I3AGENT_ROOT${PYTHONPATH:+:$PYTHONPATH}"
I3AGENT_PYTHON="${I3AGENT_PYTHON:-python3}"

i3agent_command() {
  local tool="$1"; shift
  local arg
  for arg in "$@"; do
    if [[ "$arg" == --execute && "$(uname -s)" == Darwin ]]; then
      echo 'Mac 本地禁止实验；请交给 SLAI-PC 运维执行。' >&2
      return 2
    fi
  done
  cd "$I3AGENT_ROOT"
  local stamp log rc=0
  stamp="$(date '+%Y%m%dT%H%M%S')-$$"
  log="$I3AGENT_ROOT/logs/dispatch/$tool/$stamp.log"
  mkdir -p "$(dirname "$log")"
  # 不记录 argv，避免用户误把凭据传入 CLI 后泄漏到调度日志。
  printf '[START] tool=%s time=%s pid=%s\n' "$tool" "$stamp" "$$" >> "$log"
  "$I3AGENT_PYTHON" "$I3AGENT_ROOT/tools/$tool.py" "$@" > >(tee -a "$log") 2>&1 || rc=$?
  printf '[END] exit_code=%s time=%s\n' "$rc" "$(date -u '+%FT%TZ')" | tee -a "$log"
  return "$rc"
}
