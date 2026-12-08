#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
benchmark="${1:?usage: check_smoke.sh vita|lifesim --attempt PATH}"; shift
case "$benchmark" in
  vita|lifesim) i3agent_command "check_${benchmark}_smoke" "$@" ;;
  *) echo 'Pi/MemPA require their own native acceptance evidence; no generic pass.' >&2; exit 2 ;;
esac
