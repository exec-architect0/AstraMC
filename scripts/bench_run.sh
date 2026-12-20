#!/bin/bash
# bench_run.sh — single-cell entry point; forwards all arguments to
# scripts/bench/cell.py.
#
# Usage example:
#   scripts/bench_run.sh --kind astra \
#     --jar server-fork/Folia/folia-server/build/libs/folia-paperclip-1.21.11-R0.1-SNAPSHOT-mojmap.jar \
#     --label astra-auto-r1 --rundir /tmp/astramc-cell --outdir bench-out \
#     --cpus 0-3 --bots 100 --clusters 8 --cluster-spacing 2048 --vd 6 --sd 6
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$HERE/bench/cell.py" "$@"
