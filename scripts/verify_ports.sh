#!/bin/bash
# verify_ports.sh — boot a built AstraMC jar, join protocol-authentic bots,
# and scan for tick failures / ClassCastException / server errors.
#
# Usage: verify_ports.sh [jar] [rundir]
# Env:
#   JAVA_BIN or JAVA_HOME   JDK 21 (default: java on PATH)
#   ROOT                    repo root (default: parent of this script's dir)
#   SEED_DIR                dir with libraries/ and cache/ symlinked into rundir
#   PORT (25570) BOTS (5) BOT_SECS (20) HEAP (1400m) NODE_BIN (node)
# Prerequisite: `npm ci` in scripts/bench (minecraft-protocol pinned).
set -u
ROOT="${ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
JAR="${1:-$(ls "$ROOT"/server-fork/Folia/folia-server/build/libs/*paperclip*.jar 2>/dev/null | head -1)}"
RUNDIR="${2:-/tmp/astramc-verify-ports}"
PORT="${PORT:-25570}"
BOTS="${BOTS:-5}"
BOT_SECS="${BOT_SECS:-20}"
HEAP="${HEAP:-1400m}"
NODE_BIN="${NODE_BIN:-node}"
if [ -n "${JAVA_BIN:-}" ]; then
  JAVA="$JAVA_BIN"
elif [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
  JAVA="$JAVA_HOME/bin/java"
else
  JAVA="${JAVA:-java}"
fi
if [ -z "$JAR" ] || [ ! -f "$JAR" ]; then
  echo "ERROR: AstraMC jar not found (pass path or build first)" >&2
  exit 2
fi
JAR="$(cd "$(dirname "$JAR")" && pwd)/$(basename "$JAR")"
if [ ! -d "$ROOT/scripts/bench/node_modules/minecraft-protocol" ]; then
  echo "ERROR: scripts/bench node_modules missing — run: (cd scripts/bench && npm ci)" >&2
  exit 2
fi

rm -rf "$RUNDIR"
mkdir -p "$RUNDIR"
if [ -n "${SEED_DIR:-}" ]; then
  for sub in libraries cache; do
    [ -e "$SEED_DIR/$sub" ] && ln -s "$SEED_DIR/$sub" "$RUNDIR/$sub"
  done
fi
printf 'eula=true\n' > "$RUNDIR/eula.txt"
cat > "$RUNDIR/server.properties" <<EOF
level-name=world
level-type=minecraft\:flat
level-seed=628394265279201
online-mode=false
view-distance=4
simulation-distance=4
spawn-protection=0
max-players=200
server-port=$PORT
motd=verify-ports
EOF
LOG="$RUNDIR/server.log"
(cd "$RUNDIR" && exec "$JAVA" "-Xms$HEAP" "-Xmx$HEAP" -jar "$JAR" --nogui) > "$LOG" 2>&1 &
SRV=$!
cleanup() {
  [ -n "${BOT_PID:-}" ] && kill "$BOT_PID" 2>/dev/null || true
  kill -9 "$SRV" 2>/dev/null || true
}
trap cleanup EXIT
for _ in $(seq 1 "${BOOT_TIMEOUT:-180}"); do
  grep -q "Done (" "$LOG" 2>/dev/null && break
  kill -0 "$SRV" 2>/dev/null || { echo "FAILED-TO-BOOT"; tail -30 "$LOG"; exit 1; }
  sleep 1
done
grep -q "Done (" "$LOG" || { echo "BOOT-TIMEOUT"; tail -30 "$LOG"; exit 1; }
echo "boot OK: $(grep -oE 'Done \([0-9.]+s\)' "$LOG" | head -1)"
grep "AstraMC: config loaded" "$LOG" | head -1 || true

"$NODE_BIN" "$ROOT/scripts/bench/bot.js" --host 127.0.0.1 --port "$PORT" \
  --count "$BOTS" --duration "$((BOT_SECS + 10))" --prefix verify --stagger 100 \
  > "$RUNDIR/bots.log" 2>&1 &
BOT_PID=$!
sleep "$BOT_SECS"
kill "$BOT_PID" 2>/dev/null || true
wait "$BOT_PID" 2>/dev/null || true
kill -TERM "$SRV" 2>/dev/null || true
for _ in $(seq 1 30); do kill -0 "$SRV" 2>/dev/null || break; sleep 1; done
kill -9 "$SRV" 2>/dev/null || true
wait "$SRV" 2>/dev/null || true

TICKFAIL=$(grep -c "failed to tick" "$LOG" 2>/dev/null || true)
CCE=$(grep -c "ClassCastException" "$LOG" 2>/dev/null || true)
JOINED=$(grep -ac "logged in with entity id" "$LOG" 2>/dev/null || true)
ERRS=$(grep -E "ERROR|Exception" "$LOG" 2>/dev/null | grep -vcE "No key layers|StacklessClosedChannelException" || true)
echo "joined=$JOINED/$BOTS tickfail=${TICKFAIL:-0} cce=${CCE:-0} errlines=${ERRS:-0}"
grep -E "ERROR|Exception" "$LOG" 2>/dev/null | grep -vE "No key layers|StacklessClosedChannelException" | head -5 | cut -c1-200 || true
if [ "${TICKFAIL:-0}" != "0" ] || [ "${CCE:-0}" != "0" ] || [ "${ERRS:-0}" != "0" ]; then
  echo "PORTS-VERDICT: FAIL"
  exit 1
fi
echo "PORTS-VERDICT: PASS"
