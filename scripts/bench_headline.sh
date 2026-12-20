#!/bin/bash
# bench_headline.sh — paired AstraMC-vs-Paper headline cells using cell.py.
#
# Environment overrides (all optional):
#   JAVA_BIN, JAVA_HOME      JDK 21 used for both servers
#   PAPER_JAR                stock Paper 1.21.11 jar (required)
#   ASTRA_JAR                built AstraMC paperclip jar (default: gradle output)
#   OUT_DIR                  output dir (default: <repo>/bench-out)
#   SEED_DIR                 dir containing Paper's libraries/ and cache/ (symlinked
#                            into each fresh rundir to avoid re-downloading)
#   CPUS                     taskset CPU list for the server (default: 0-3)
#   BOTS (100) CLUSTERS (8) CLUSTER_SPACING (2048) VD (6) SD (6)
#   WARMUP (20) DURATION (30) SAMPLE_INTERVAL (10) REPEATS (2)
#   DYNAMIC (off) TICK_THREADS (1, used for the astra-t1 leg)
#   NODE_BIN, BOT_SCRIPT, EXTRA_ARGS (extra cell.py flags)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CELL="$ROOT/scripts/bench/cell.py"
AGG="$ROOT/scripts/bench_aggregate.py"

if [ -n "${JAVA_BIN:-}" ]; then
  JAVA="$JAVA_BIN"
elif [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
  JAVA="$JAVA_HOME/bin/java"
else
  JAVA="${JAVA:-java}"
fi
ASTRA_JAR="${ASTRA_JAR:-$ROOT/server-fork/Folia/folia-server/build/libs/folia-paperclip-1.21.11-R0.1-SNAPSHOT-mojmap.jar}"
PAPER_JAR="${PAPER_JAR:-}"
if [ -z "$PAPER_JAR" ] || [ ! -f "$PAPER_JAR" ]; then
  echo "ERROR: set PAPER_JAR to a stock Paper 1.21.11 server jar" >&2
  exit 1
fi
if [ ! -f "$ASTRA_JAR" ]; then
  echo "ERROR: AstraMC jar not found: $ASTRA_JAR (build with ./gradlew createMojmapPaperclipJar)" >&2
  exit 1
fi
OUT_DIR="${OUT_DIR:-$ROOT/bench-out}"
mkdir -p "$OUT_DIR"
BOTS="${BOTS:-100}"
CLUSTERS="${CLUSTERS:-8}"
CLUSTER_SPACING="${CLUSTER_SPACING:-2048}"
VD="${VD:-6}"
SD="${SD:-6}"
WARMUP="${WARMUP:-20}"
DURATION="${DURATION:-30}"
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-10}"
REPEATS="${REPEATS:-2}"
CPUS="${CPUS:-0-3}"
DYNAMIC="${DYNAMIC:-off}"
TICK_THREADS="${TICK_THREADS:-1}"
PORT="${PORT:-25570}"
HEAP="${HEAP:-1400m}"
RUN_ROOT="${RUN_ROOT:-${TMPDIR:-/tmp}/astramc-bench}"
mkdir -p "$RUN_ROOT"

COMMON=(--outdir "$OUT_DIR" --cpus "$CPUS" --port "$PORT"
  --bots "$BOTS" --clusters "$CLUSTERS" --cluster-spacing "$CLUSTER_SPACING"
  --vd "$VD" --sd "$SD" --warmup "$WARMUP" --duration "$DURATION"
  --sample-interval "$SAMPLE_INTERVAL" --dynamic "$DYNAMIC" --heap "$HEAP"
  --java "$JAVA")
if [ -n "${SEED_DIR:-}" ]; then
  COMMON+=(--seed-dir "$SEED_DIR")
fi
if [ -n "${NODE_BIN:-}" ]; then
  COMMON+=(--node "$NODE_BIN")
fi
if [ -n "${BOT_SCRIPT:-}" ]; then
  COMMON+=(--bot-script "$BOT_SCRIPT")
fi
# shellcheck disable=SC2206
EXTRA=( ${EXTRA_ARGS:-} )

run_cell() {
  local kind=$1 label=$2 threads=$3 jar=$4
  echo "=== START $label $(date +%T) ==="
  python3 "$CELL" --kind "$kind" --jar "$jar" --label "$label" \
    --rundir "$RUN_ROOT/$label" --tick-threads "$threads" \
    "${COMMON[@]}" "${EXTRA[@]}"
  echo "=== END $label $(date +%T) ==="
}

for ((r = 1; r <= REPEATS; r++)); do
  # Symmetric A-B-C-C-B-A ordering across repeats limits drift bias.
  run_cell paper "headline-paper-r$r" -1 "$PAPER_JAR"
  run_cell astra "headline-astra-auto-r$r" -1 "$ASTRA_JAR"
  run_cell astra "headline-astra-t$TICK_THREADS-r$r" "$TICK_THREADS" "$ASTRA_JAR"
done

python3 "$AGG" "$OUT_DIR/results.jsonl" \
  -o "$OUT_DIR/aggregate.json" --md "$OUT_DIR/aggregate.md"
