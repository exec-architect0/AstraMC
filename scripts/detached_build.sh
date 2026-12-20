#!/bin/bash
# detached_build.sh — start the full AstraMC build detached and log to file.
#
# Runs (in order): applyAllPatches -> scripts/apply_astramc.py ->
# createMojmapPaperclipJar. Poll with scripts/poll_build.sh.
#
# Env:
#   ROOT             repo root (default: parent of this script's directory)
#   FORK             materialized Folia tree (default: $ROOT/server-fork/Folia)
#   JAVA_HOME        JDK 21 home (or JAVA_BIN to a java 21 binary)
#   LOG              build log path (default: $ROOT/logs/build.log)
#   PID_FILE         pid file (default: $ROOT/logs/build.pid)
#   GRADLE_ARGS      extra gradle args, e.g. "--offline"
set -euo pipefail
ROOT="${ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
FORK="${FORK:-$ROOT/server-fork/Folia}"
LOG="${LOG:-$ROOT/logs/build.log}"
PID_FILE="${PID_FILE:-$ROOT/logs/build.pid}"
GRADLE_ARGS="${GRADLE_ARGS:-}"

if [ ! -d "$FORK" ]; then
  echo "ERROR: Folia tree not found: $FORK (run scripts/rebuild_env.sh clone first)" >&2
  exit 2
fi
if [ -n "${JAVA_BIN:-}" ] && [ -z "${JAVA_HOME:-}" ]; then
  JAVA_HOME="$(cd "$(dirname "$JAVA_BIN")/.." && pwd)"
  export JAVA_HOME
fi
mkdir -p "$(dirname "$LOG")" "$(dirname "$PID_FILE")"

(
  set -e
  cd "$FORK"
  # shellcheck disable=SC2086
  ./gradlew applyAllPatches --no-daemon --console=plain $GRADLE_ARGS
  cd "$ROOT"
  python3 scripts/apply_astramc.py --fork-dir "$FORK"
  cd "$FORK"
  # shellcheck disable=SC2086
  ./gradlew createMojmapPaperclipJar --no-daemon --console=plain $GRADLE_ARGS
) > "$LOG" 2>&1 &
echo $! > "$PID_FILE"
echo "STARTED PID $! log=$LOG"
