#!/bin/bash
# corpus_test.sh — legacy-compat corpus #2: events + BukkitRunnable + teleport
# under region threading, with walking bots generating PlayerMoveEvents.
set -u
ROOT=/home/z/my-project
RUN=$ROOT/run-corpus
JAR=$ROOT/download/AstraMC-1.21.11-paperclip-mojmap.jar
LOG=$ROOT/logs/corpus-test.log

rm -rf "$RUN" && mkdir -p "$RUN/plugins"
cd "$RUN"
printf 'eula=true\n' > eula.txt
printf 'level-type=minecraft\\:flat\nonline-mode=false\nview-distance=4\nsimulation-distance=4\nmax-players=100\nspawn-protection=0\n' > server.properties
cp "$ROOT/scripts/testplugin/AstraLegacyTest.jar" "$ROOT/scripts/testplugin/build/AstraCompatCorpus.jar" "$RUN/plugins/"

setsid java -Xms1536M -Xmx1536M -jar "$JAR" nogui < /dev/null > "$LOG" 2>&1 & disown
SRV=$!
for i in $(seq 1 150); do grep -q "Done (" "$LOG" 2>/dev/null && break; kill -0 $SRV 2>/dev/null || { echo BOOT-DEAD; tail -20 "$LOG" | sed 's/>//g'; exit 1; }; sleep 1; done
echo "booted"
# bots named corpus_probe to satisfy the teleport fixture; walkers generate move events
python3 "$ROOT/scripts/bench/bot.py" 127.0.0.1 25565 1 --duration 100 --prefix corpus > /dev/null 2>&1 &
python3 "$ROOT/scripts/bench/bot.py" 127.0.0.1 25565 3 --duration 90 --walk --prefix mv > /dev/null 2>&1 &
sleep 95
pkill -f "bench/bot.py" 2>/dev/null
sleep 2
echo "=== corpus evidence ==="
grep -E "CORPUS-ENABLED|MOVE-EVENT|BLOCK-BREAK-EVENT|BUKKIT-RUNNABLE|LEGACY-TELEPORT-OK|ASYNC-API-CALL" "$LOG" | sed 's/>//g' | head -10
echo "=== errors ==="
grep -cE "ERROR" "$LOG" || true
grep -E "ERROR" "$LOG" | grep -v "No key layers" | head -4 | cut -c1-180
TICKFAIL=$(grep -c "failed to tick" "$LOG" || true)
echo "tickfail=$TICKFAIL"
kill -9 $SRV 2>/dev/null; wait $SRV 2>/dev/null
echo "CORPUS-DONE"
