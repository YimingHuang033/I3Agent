#!/usr/bin/env bash
# One-shot: link benchmark checkouts, build missing worker envs, print ledger.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
bash scripts/slai/link_and_envs.sh
echo "================ LEDGER ================"
python3 scripts/slai/ledger.py
sleep 1200
