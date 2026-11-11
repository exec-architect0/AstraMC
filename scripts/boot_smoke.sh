#!/bin/bash
# boot_smoke.sh — minimal boot verification: start AstraMC, wait for Done, capture banner + errors.
export JAVA_HOME=/home/z/my-project/tools/jdk-21.0.12.1+1
RUN=/home/z/my-project/run-boot
LOG=$RUN/logs/latest.log
mkdir -p $RUN/logs
cd $RUN
echo "eula=true" > eula.txt
rm -f $LOG
nohup $JAVA_HOME/bin/java -Xms512M -Xmx2048M -jar /home/z/my-project/download/AstraMC-1.21.11-paperclip-mojmap.jar --nogui > $RUN/console.log 2>&1 &
echo $! > /tmp/boot.pid
for i in $(seq 1 55); do
  sleep 10
  if grep -q 'Done (' $LOG 2>/dev/null; then
    echo "BOOT COMPLETE at t+$((i*10))s"
    break
  fi
  if ! kill -0 $(cat /tmp/boot.pid) 2>/dev/null; then
    echo "PROCESS DIED at t+$((i*10))s"
    break
  fi
done
echo "=== banner ==="
grep -E 'This server is running|Starting minecraft server version' $LOG 2>/dev/null | head -2
echo "=== errors ==="
grep -cE 'ERROR|Exception' $LOG 2>/dev/null || true
grep -E 'ERROR' $LOG 2>/dev/null | head -5
echo "=== tail ==="
tail -3 $LOG 2>/dev/null
