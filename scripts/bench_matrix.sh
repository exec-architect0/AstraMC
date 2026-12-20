#!/bin/bash
# bench_matrix.sh — bot-count matrix (Paper + AstraMC auto/1-thread) via cell.py.
#
# Env overrides: JAVA_BIN/JAVA_HOME, PAPER_JAR (required), ASTRA_JAR, OUT_DIR,
# SEED_DIR, CPUS, BOT_COUNTS ("10 50 100"), CLUSTERS, CLUSTER_SPACING,
# VD/SD, WARMUP/DURATION/SAMPLE_INTERVAL, REPEATS, TICK_THREADS, DYNAMIC.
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
  echo "ERROR: AstraMC jar not found: $ASTRA_JAR" >&2
  exit 1
fi
OUT_DIR="${OUT_DIR:-$ROOT/bench-out}"
mkdir -p "$OUT_DIR"
BOT_COUNTS="${BOT_COUNTS:-10 50 100}"
CLUSTERS="${CLUSTERS:-8}"
CLUSTER_SPACING="${CLUSTER_SPACING:-2048}"
VD="${VD:-6}"
SD="${SD:-6}"
WARMUP="${WARMUP:-20}"
DURATION="${DURATION:-30}"
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-10}"
REPEATS="${REPEATS:-1}"
CPUS="${CPUS:-0-3}"
DYNAMIC="${DYNAMIC:-off}"
TICK_THREADS="${TICK_THREADS:-1}"
PORT="${PORT:-25570}"
HEAP="${HEAP:-1400m}"
RUN_ROOT="${RUN_ROOT:-${TMPDIR:-/tmp}/astramc-matrix}"
mkdir -p "$RUN_ROOT"

COMMON=(--outdir "$OUT_DIR" --cpus "$CPUS" --port "$PORT"
  --clusters "$CLUSTERS" --cluster-spacing "$CLUSTER_SPACING"
  --vd "$VD" --sd "$SD" --warmup "$WARMUP" --duration "$DURATION"
  --sample-interval "$SAMPLE_INTERVAL" --dynamic "$DYNAMIC" --heap "$HEAP"
  --java "$JAVA")
if [ -n "${SEED_DIR:-}" ]; then COMMON+=(--seed-dir "$SEED_DIR"); fi
if [ -n "${NODE_BIN:-}" ]; then COMMON+=(--node "$NODE_BIN"); fi
if [ -n "${BOT_SCRIPT:-}" ]; then COMMON+=(--bot-script "$BOT_SCRIPT"); fi

run_one() {
  local kind=$1 label=$2 bots=$3 threads=$4 jar=$5
  python3 "$CELL" --kind "$kind" --jar "$jar" --label "$label" \
    --rundir "$RUN_ROOT/$label" --bots "$bots" --tick-threads "$threads" \
    "${COMMON[@]}"
}

for bots in $BOT_COUNTS; do
  for ((r = 1; r <= REPEATS; r++)); do
    run_one paper "matrix-paper-b${bots}-r${r}" "$bots" -1 "$PAPER_JAR"
    run_one astra "matrix-astra-auto-b${bots}-r${r}" "$bots" -1 "$ASTRA_JAR"
    run_one astra "matrix-astra-t${TICK_THREADS}-b${bots}-r${r}" "$bots" "$TICK_THREADS" "$ASTRA_JAR"
  done
done

python3 "$AGG" "$OUT_DIR/results.jsonl" \
  -o "$OUT_DIR/aggregate.json" --md "$OUT_DIR/aggregate.md"
