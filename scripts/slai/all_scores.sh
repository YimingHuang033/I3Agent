#!/usr/bin/env bash
# Summarise every finished attempt under the experiment results tree.
set -uo pipefail
ROOT=${1:-/data/260010191/projects/i3agent_qwen4/repo/results/exp_v1_slai_qwen4}
HERE=$(cd "$(dirname "$0")" && pwd)

find "$ROOT" -name worker_result.json | sort | while read -r f; do
    echo "=================================================================="
    bash "$HERE/show_scores.sh" "$(dirname "$f")"
done
echo "TOTAL_FINISHED=$(find "$ROOT" -name worker_result.json | wc -l)"
