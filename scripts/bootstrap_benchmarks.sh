#!/usr/bin/env bash
# Copy the four pinned benchmark checkouts into this worktree.
#
# Usage:
#   scripts/bootstrap_benchmarks.sh [source-dir]
#
# Default source is ../resource/benchmarks relative to this repository root.
# The copies are gitignored; resource/benchmarks remains the read-only snapshot.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SOURCE="${1:-$ROOT/../resource/benchmarks}"

declare -A COMMITS=(
  ["Pi-Bench"]="4f545be5d289b28ff022d2904d455007358ed3b7"
  ["VitaBench-2.0"]="f60169e89f30499cb7883f3dad76bd03facc908d"
  ["MemPABench"]="45dea874cc5cf9dad4bec5646cd2456eaab5bc3a"
  ["LifeSim"]="44e3cb8fa26d296a9a29c663035ea7d2f7370272"
)

if [[ ! -d "$SOURCE" ]]; then
  echo "source not found: $SOURCE" >&2
  exit 2
fi

for name in "${!COMMITS[@]}"; do
  src="$SOURCE/$name"
  dst="$ROOT/$name"
  if [[ ! -d "$src" ]]; then
    echo "skip $name: $src not found" >&2
    continue
  fi
  if [[ -e "$dst" ]]; then
    echo "exists $name: $dst (not overwritten)"
  else
    echo "copy $name -> $dst"
    cp -a "$src" "$dst"
  fi
  if [[ -d "$dst/.git" ]]; then
    head="$(git -C "$dst" rev-parse HEAD)"
    if [[ "$head" != "${COMMITS[$name]}" ]]; then
      echo "WARNING: $name HEAD $head != ${COMMITS[$name]}" >&2
    fi
  fi
done

mkdir -p "$ROOT/vendor/models" "$ROOT/results"
echo
echo "Next:"
echo "  1. create each worker venv/uv environment (see README.md)"
echo "  2. install vendor/stitch and vendor/models/Qwen3-Embedding-0.6B"
echo "  3. cp VitaBench-2.0/src/vita/models.yaml.example VitaBench-2.0/src/vita/models.yaml"
echo "  4. export model credentials and run python scripts/check_env.py"
