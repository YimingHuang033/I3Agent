#!/usr/bin/env bash
# Job entry: refresh the repo from the transfer bundle, then run a repo script.
# Keeps the platform --command short (long commands get truncated).
set -uo pipefail
R=/data/260010191/projects/i3agent_qwen4/repo
curl -sSLo /tmp/i3.bundle https://filebin.net/i3agent-qwen4-260191/i3agent.bundle || true
git -C "$R" -c safe.directory="$R" pull /tmp/i3.bundle exp_v1_slai_qwen4 || true
cd "$R" || exit 1
git --no-pager log --oneline -1
exec bash "$@"
