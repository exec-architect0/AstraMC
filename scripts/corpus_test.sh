#!/bin/bash
# corpus_test.sh — boot AstraMC with a set of plugin jars and protocol bots,
# then report plugin load results and server errors.
#
# Usage: corpus_test.sh <jar> <rundir> <plugin_jar_or_dir> [...]
# Env:   JAVA_BIN/JAVA_HOME, HEAP (1400m), PORT (25570), BOT_DIR
#        (default: scripts/bench), BOT_COUNT (5), RUN_SECS (25)
#        SEED_DIR (dir with libraries/ and cache/ symlinked into rundir)
# The bot script needs Node + `npm ci` in scripts/bench (or NODE_PATH).
set -euo pipefail
JAR="${1:?usage: corpus_test.sh <jar> <rundir> <plugin_jar_or_dir> [...]}"
RUNDIR_IN="${2:?usage: corpus_test.sh <jar> <rundir> <plugin_jar_or_dir> [...]}"
shift 2
if [ ! -f "$JAR" ]; then
  echo "ERROR: server jar not found: $JAR" >&2
  exit 2
fi
JAR="$(cd "$(dirname "$JAR")" && pwd)/$(basename "$JAR")"
RUNDIR="$RUNDIR_IN"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PORT="${PORT:-25570}"
HEAP="${HEAP:-1400m}"
BOT_COUNT="${BOT_COUNT:-5}"
RUN_SECS="${RUN_SECS:-25}"
BOT_DIR="${BOT_DIR:-$HERE/bench}"
if [ -n "${JAVA_BIN:-}" ]; then
  JAVA="$JAVA_BIN"
elif [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
  JAVA="$JAVA_HOME/bin/java"
else
  JAVA="${JAVA:-java}"
fi
NODE_BIN="${NODE_BIN:-node}"

rm -rf "$RUNDIR"
mkdir -p "$RUNDIR/plugins"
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
motd=plugin-corpus
EOF
for item in "$@"; do
  if [ -d "$item" ]; then
    cp "$item"/*.jar "$RUNDIR/plugins/" 2>/dev/null || true
  elif [ -f "$item" ]; then
    cp "$item" "$RUNDIR/plugins/"
  else
    echo "WARN: plugin path not found: $item" >&2
  fi
done
PLUGIN_COUNT=$(find "$RUNDIR/plugins" -maxdepth 1 -name '*.jar' | wc -l)
if [ "$PLUGIN_COUNT" -eq 0 ]; then
  echo "ERROR: no plugin jars found in $RUNDIR/plugins (pass jars or a directory)" >&2
  exit 2
fi
echo "Plugins ($PLUGIN_COUNT): $(find "$RUNDIR/plugins" -maxdepth 1 -name '*.jar' -printf '%f ' )"

LOG="$RUNDIR/server.log"
(cd "$RUNDIR" && exec "$JAVA" "-Xms${HEAP}" "-Xmx${HEAP}" -jar "$JAR" --nogui) > "$LOG" 2>&1 &
SRV=$!
cleanup() {
  kill -9 "$SRV" 2>/dev/null || true
  [ -n "${BOT_PID:-}" ] && kill "$BOT_PID" 2>/dev/null || true
}
trap cleanup EXIT
for _ in $(seq 1 "${BOOT_TIMEOUT:-180}"); do
  grep -q "Done (" "$LOG" 2>/dev/null && break
  kill -0 "$SRV" 2>/dev/null || { echo "BOOT-DEAD"; tail -30 "$LOG"; exit 1; }
  sleep 1
done
grep -q "Done (" "$LOG" || { echo "BOOT-TIMEOUT"; tail -30 "$LOG"; exit 1; }
echo "booted"
"$NODE_BIN" "$BOT_DIR/bot.js" --host 127.0.0.1 --port "$PORT" --count "$BOT_COUNT" \
  --duration "$((RUN_SECS + 5))" --prefix corpus --stagger 100 > "$RUNDIR/bots.log" 2>&1 &
BOT_PID=$!
sleep "$RUN_SECS"
kill "$BOT_PID" 2>/dev/null || true
wait "$BOT_PID" 2>/dev/null || true
kill -0 "$SRV" 2>/dev/null && { printf 'stop\n' > /dev/null; kill -TERM "$SRV" 2>/dev/null || true; }
wait "$SRV" 2>/dev/null || true
echo "=== plugin evidence ==="
grep -E "Enabling |Could not load plugin|ERROR.*plugin|plugin.*enabled|Plugin .* enabled" "$LOG" | head -30 || true
echo "=== join evidence ==="
echo "joined=$(grep -ac 'logged in with entity id' "$LOG")"
echo "=== errors ==="
grep -E "ERROR|Exception|ClassCastException" "$LOG" | grep -vE "No key layers|StacklessClosedChannelException" | head -10 || true
echo "CORPUS-DONE"
