#!/usr/bin/env bash
# 默认只生成计划；运维恢复执行后才可显式传 --execute。
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/common.sh"
i3agent_command run_matrix --experiment smoke2 --methods stateforge,voi,revoir,stitch_official "$@"
