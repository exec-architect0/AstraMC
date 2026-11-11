#!/bin/bash
# verify_ports.sh — hot-swap all port classes into the runtime jar, boot, bot-verify.
set -u
ROOT=/home/z/my-project
JDK=$ROOT/tools/jdk
V=$ROOT/run/versions/1.21.11/folia-1.21.11.jar
T2=$ROOT/logs/d10-work/tree2
OUT=/tmp/portcheck
RUN=$ROOT/run
LOG=$ROOT/logs/ports-boot.log
LIBCP=$(find "$RUN/libraries" -name '*.jar' | tr '\n' ':')

echo "[1/4] compile port set..."
rm -rf "$OUT" && mkdir -p "$OUT"
cd "$T2"
$JDK/bin/javac --release 21 -nowarn -proc:none -cp "$V:$LIBCP" -d "$OUT" \
  io/papermc/astramc/AstraConfig.java \
  net/minecraft/network/Connection.java \
  net/minecraft/world/entity/ai/goal/GoalSelector.java \
  net/minecraft/world/level/block/entity/AbstractFurnaceBlockEntity.java \
  net/minecraft/world/level/levelgen/structure/placement/RandomSpreadStructurePlacement.java \
  net/minecraft/world/entity/vehicle/minecart/NewMinecartBehavior.java \
  net/minecraft/world/entity/vehicle/minecart/OldMinecartBehavior.java \
  net/minecraft/world/level/block/RedStoneWireBlock.java \
  net/minecraft/world/level/redstone/ExperimentalRedstoneUtils.java 2>&1 | grep -vE "^Note:" | head -10
[ $? -ne 0 ] && { echo COMPILE-FAIL; exit 1; }
N=$(find "$OUT" -name '*.class' | wc -l)
echo "    compiled $N classes"

echo "[2/4] swapping into runtime jar..."
cd "$OUT" && "$JDK/bin/jar" uf "$V" $(find . -name '*.class' | sed 's|^\./||') && echo "    swapped"

echo "[3/4] booting..."
cd "$RUN"
java -Xms1536M -Xmx1536M -cp "$V:$LIBCP" org.bukkit.craftbukkit.Main nogui < /dev/null > "$LOG" 2>&1 &
SRV=$!
DONE=""
for i in $(seq 1 100); do
  grep -qE "Done \(" "$LOG" 2>/dev/null && { DONE=yes; break; }
  kill -0 $SRV 2>/dev/null || break
  sleep 1
done
[ "$DONE" = yes ] || { echo FAILED-TO-BOOT; tail -30 "$LOG" | sed 's/>//g'; kill -9 $SRV 2>/dev/null; exit 1; }
echo "    boot OK: $(grep -oE 'Done \([0-9.]+s\)' "$LOG" | head -1)"
grep "AstraMC: config loaded" "$LOG" | sed 's/>//g' | head -1

echo "[4/4] bots (1 probe + 4 walkers)..."
python3 "$ROOT/scripts/bench/bot.py" 127.0.0.1 25565 1 --duration 20 --prefix probe 2>&1 | tail -1
python3 "$ROOT/scripts/bench/bot.py" 127.0.0.1 25565 4 --duration 25 --walk --prefix walker 2>&1 | tail -1
sleep 5
TICKFAIL=$(grep -c "failed to tick" "$LOG" || true)
CCE=$(grep -c "ClassCastException" "$LOG" || true)
ERRS=$(grep -cE "ERROR" "$LOG" || true)
echo "    tickfail=$TICKFAIL cce=$CCE errlines=$ERRS"
grep -E "ERROR" "$LOG" | grep -v "No key layers" | head -5 | cut -c1-200
kill -9 $SRV 2>/dev/null; wait $SRV 2>/dev/null
echo "PORTS-VERDICT: tickfail=$TICKFAIL cce=$CCE errlines=$ERRS"
