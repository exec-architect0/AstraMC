#!/bin/bash
# smoke_boot.sh — boot an AstraMC paperclip jar, wait for "Done (", send
# "stop", and check for the config-loaded line and ClassCastException.
#
# Usage: smoke_boot.sh <paperclip.jar> <rundir> [timeout_s]
# Env:   JAVA_BIN or JAVA_HOME/bin/java (default: java on PATH), HEAP (1400m)
set -u
JAR="${1:?usage: smoke_boot.sh <paperclip.jar> <rundir> [timeout_s]}"
RUNDIR="${2:?usage: smoke_boot.sh <paperclip.jar> <rundir> [timeout_s]}"
TIMEOUT="${3:-300}"
if [ -n "${JAVA_BIN:-}" ]; then
  JAVA="$JAVA_BIN"
elif [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
  JAVA="$JAVA_HOME/bin/java"
else
  JAVA="${JAVA:-java}"
fi
HEAP="${HEAP:-1400m}"
if [ ! -f "$JAR" ]; then
  echo "ERROR: server jar not found: $JAR" >&2
  exit 2
fi
JAR="$(cd "$(dirname "$JAR")" && pwd)/$(basename "$JAR")"

mkdir -p "$RUNDIR"
cd "$RUNDIR" || exit 1
printf 'eula=true\n' > eula.txt
if [ ! -f server.properties ]; then
  cat > server.properties <<'EOF'
level-name=astra-smoke
level-type=minecraft\:flat
level-seed=628394265279201
view-distance=4
simulation-distance=4
online-mode=false
spawn-protection=0
motd=AstraMC smoke boot
EOF
fi

LOG="$RUNDIR/smoke.log"
: > "$LOG"
PIPE="$RUNDIR/console.in"
rm -f "$PIPE"
mkfifo "$PIPE"
exec 3<>"$PIPE"

"$JAVA" "-Xms${HEAP}" "-Xmx${HEAP}" -jar "$JAR" --nogui < "$PIPE" > "$LOG" 2>&1 &
PID=$!
echo "java pid=$PID jar=$JAR rundir=$RUNDIR"

START=$(date +%s)
DONE=0
while true; do
  sleep 2
  NOW=$(date +%s); ELAPSED=$((NOW - START))
  if ! kill -0 "$PID" 2>/dev/null; then
    echo "PROCESS EXITED after ${ELAPSED}s"
    break
  fi
  if grep -q "Done (" "$LOG" 2>/dev/null; then
    DONE=1
    echo "BOOT COMPLETE after ${ELAPSED}s: $(grep 'Done (' "$LOG" | tail -1)"
    sleep 3
    echo "stop" >&3
    for _ in $(seq 1 30); do
      kill -0 "$PID" 2>/dev/null || break
      sleep 1
    done
    if kill -0 "$PID" 2>/dev/null; then
      echo "still alive after stop, SIGTERM"
      kill -15 "$PID" 2>/dev/null
      sleep 10
    fi
    if kill -0 "$PID" 2>/dev/null; then
      echo "SIGKILL fallback"
      kill -9 "$PID" 2>/dev/null
    fi
    break
  fi
  if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
    echo "TIMEOUT after ${ELAPSED}s"
    echo "stop" >&3 2>/dev/null
    sleep 10
    kill -15 "$PID" 2>/dev/null
    sleep 5
    kill -9 "$PID" 2>/dev/null
    break
  fi
done
wait "$PID" 2>/dev/null
STATUS=$?
exec 3>&-
echo "=== error scan ==="
grep -nE "ClassCastException" "$LOG" | head -5 || true
grep -nE "ERROR|Exception" "$LOG" | grep -vE "No key layers|StacklessClosedChannelException" | head -10 || true
if [ "$DONE" -ne 1 ]; then
  echo "SMOKE FAIL: server did not reach Done ("
  tail -30 "$LOG"
  exit 1
fi
if ! grep -q "AstraMC: config loaded" "$LOG"; then
  echo "SMOKE FAIL: AstraMC config loaded line missing"
  exit 1
fi
if grep -q "ClassCastException" "$LOG"; then
  echo "SMOKE FAIL: ClassCastException in log"
  exit 1
fi
echo "SMOKE PASS: Done + AstraMC config loaded + no ClassCastException (exit=$STATUS)"
