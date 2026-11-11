#!/bin/bash
# AstraMC smoke boot — validates the paperclip JAR actually boots a server.
# Usage: smoke_boot.sh <paperclip.jar> <rundir> <timeout_s>
# Boot evidence = "Done (" in log; then graceful stop via console FIFO.
set -u
JAR="${1:?jar}"; RUNDIR="${2:?rundir}"; TIMEOUT="${3:-540}"
JAVA_BIN="${JAVA_BIN:-/home/z/my-project/tools/jdk-21.0.12.1+1/bin/java}"
HEAP="${HEAP:-1400}"

mkdir -p "$RUNDIR"; cd "$RUNDIR" || exit 1
[ -f eula.txt ] || echo "eula=true" > eula.txt
# light load for smoke: small distances
if [ ! -f server.properties ]; then
cat > server.properties <<'EOF'
level-name=astra-smoke
view-distance=4
simulation-distance=4
motd=AstraMC smoke boot
online-mode=false
EOF
fi
# reduce paper defaults churn on first boot (file may not exist yet; Folia regenerates)
FIFO="$RUNDIR/console.in"
[ -p "$FIFO" ] || mkfifo "$FIFO"

LOG="$RUNDIR/smoke.log"
: > "$LOG"

# hold FIFO open read-write (O_RDWR open never blocks), start server reading from it
exec 3<>"$FIFO"
"$JAVA_BIN" -Xms${HEAP}m -Xmx${HEAP}m -jar "$JAR" --nogui < "$FIFO" > "$LOG" 2>&1 &
PID=$!
echo "java pid=$PID jar=$JAR rundir=$RUNDIR"

START=$(date +%s)
DONE_LINE=""
while true; do
  sleep 5
  NOW=$(date +%s); ELAPSED=$((NOW-START))
  if ! kill -0 $PID 2>/dev/null; then
    echo "PROCESS EXITED after ${ELAPSED}s"; break
  fi
  if grep -q "Done (" "$LOG" 2>/dev/null; then
    DONE_LINE=$(grep "Done (" "$LOG" | tail -1)
    echo "BOOT COMPLETE after ${ELAPSED}s: $DONE_LINE"
    # tick for a few seconds, then graceful stop
    sleep 10
    echo "stop" >&3
    sleep 20
    if kill -0 $PID 2>/dev/null; then
      echo "still alive after stop, SIGTERM"; kill -15 $PID; sleep 10
    fi
    if kill -0 $PID 2>/dev/null; then
      echo "SIGKILL fallback"; kill -9 $PID
    fi
    break
  fi
  if [ $ELAPSED -ge $TIMEOUT ]; then
    echo "TIMEOUT after ${ELAPSED}s — stopping"
    echo "stop" >&3; sleep 15
    kill -0 $PID 2>/dev/null && { kill -15 $PID; sleep 8; kill -9 $PID 2>/dev/null; }
    break
  fi
done
exec 3>&-
echo "=== last 40 log lines ==="
tail -40 "$LOG"
# failure evidence scan
echo "=== error scan ==="
grep -iE "exception|error|failed to|fatal" "$LOG" | grep -viE "0 errors|errorfree|error-less" | head -20 || echo "(none matched)"
