#!/bin/bash
# bench_run.sh — one benchmark repetition on one server (auto-run mode).
# Usage: bench_run.sh <server.jar> <rundir> <scenario> <count> <window_s> <label> [pregen_n]
# Scenarios: idle | chunkgen | items | orbs | mobs
# The MSPTProbe plugin self-drives the scenario from scenario.properties and
# shuts the server down; no console/FIFO is involved (console input is flaky).
# Appends one JSONL result to /home/z/my-project/run/bench/summary.jsonl
set -u
JAR="${1:?server jar}"; RUNDIR="${2:?rundir}"; SCEN="${3:-idle}"; COUNT="${4:-0}"; WINDOW="${5:-45}"; LABEL="${6:-run}"; PREGEN="${7:-8}"; FORCELOAD="${8:-0}"; SEED="${9:-12345}"
PROBE=/home/z/my-project/run/bench/MSPTProbe-1.0.0.jar
SUMMARY=/home/z/my-project/run/bench/summary.jsonl
JAVA_BIN=/home/z/my-project/tools/jdk-21.0.12.1+1/bin/java
BENCH=/home/z/my-project/run/bench
HEAP=1400

rm -rf "$RUNDIR"; mkdir -p "$RUNDIR/plugins/MSPTProbe"
cd "$RUNDIR" || exit 1
echo "eula=true" > eula.txt
cat > server.properties <<'EOF'
level-name=bench
level-seed=628394265279201
online-mode=false
view-distance=10
simulation-distance=10
spawn-protection=0
motd=bench
EOF
cat > "plugins/MSPTProbe/scenario.properties" <<EOF
label=$LABEL
scenario=$SCEN
count=$COUNT
radius=40
window=$WINDOW
pregen=$PREGEN
forceload=$FORCELOAD
seed=$SEED
delay=8
EOF
cp "$PROBE" plugins/MSPTProbe-1.0.0.jar

LOG="$RUNDIR/server.log"
T0=$(date +%s)
# stdin = /dev/null: console (jline) stays silent — jline's non-blocking reader
# churns threads+allocations against a FIFO pipe, polluting GC/alloc measurements.
# The probe self-drives via scenario.properties; no console needed.
"$JAVA_BIN" -Xms${HEAP}m -Xmx${HEAP}m -Xlog:gc:file="$RUNDIR/gc.log":time,uptime:filecount=0 \
  ${JAVA_EXTRA:-} \
  -jar "$JAR" --nogui < /dev/null > "$LOG" 2>&1 &
PID=$!

# wait for exit (auto-shutdown) up to 540s
STATUS=OK
while kill -0 $PID 2>/dev/null; do
  sleep 3
  NOW=$(date +%s)
  if [ $((NOW - T0)) -ge 540 ]; then
    STATUS=TIMEOUT; kill -9 $PID 2>/dev/null; break
  fi
done
TOTAL_SECS=$(( $(date +%s) - T0 ))

BOOT_SECS=$(grep -a "Done (" "$LOG" | head -1 | sed 's/.*Done (\([0-9.]*\)s).*/\1/')
[ -z "$BOOT_SECS" ] && BOOT_SECS=-1
REP_DONE=$(grep -ac "REP DONE" "$LOG")

RESULT=$(python3 - "$LABEL" "$SCEN" "$COUNT" "$BOOT_SECS" "$TOTAL_SECS" "$JAR" "$STATUS" "$REP_DONE" "$RUNDIR" <<'PYEOF'
import sys, json
label, scen, count, boot, total, jar, status, repdone, rundir = sys.argv[1:10]
srv = "astra" if ("universal" in jar.lower() or "astra" in jar.lower()) else "paper"
out = {"label": label, "server": srv, "scenario": scen, "count": int(count),
       "boot_secs": float(boot), "total_secs": int(total), "status": status,
       "rep_done": int(repdone), "jar": jar.split("/")[-1],
       "stamp": __import__("datetime").datetime.now().isoformat()}
try:
    with open(rundir + "/plugins/MSPTProbe/results.log") as f:
        lines = [l for l in f.read().splitlines() if l.strip()]
    out["mspt"] = json.loads(lines[-1]) if lines else None
    out["n_results"] = len(lines)
except Exception as e:
    out["mspt"] = None; out["results_err"] = str(e)
print(json.dumps(out))
PYEOF
)
echo "$RESULT" >> "$SUMMARY"
echo "REP-RESULT: $RESULT"
# keep logs for diagnosis; drop heavy world/cache data
mkdir -p /home/z/my-project/logs/bench/"$LABEL" 2>/dev/null
cp "$LOG" /home/z/my-project/logs/bench/"$LABEL"/server.log 2>/dev/null
cp "$RUNDIR/gc.log" /home/z/my-project/logs/bench/"$LABEL"/gc.log 2>/dev/null
rm -rf "$RUNDIR"
