#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
i3agent_command token_stats "$@"
i3agent_command write_min_stat
