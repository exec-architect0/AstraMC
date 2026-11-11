#!/bin/bash
# poll_build.sh — report detached build status; args: none
LOG=/home/z/my-project/logs/paperclip-detached.log
PID=$(cat /home/z/my-project/logs/build.pid 2>/dev/null)
if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
  echo "RUNNING (pid $PID)"
else
  echo "NOT RUNNING"
fi
echo "--- last 6 lines ---"
tail -6 "$LOG" 2>/dev/null
grep -cE 'BUILD SUCCESSFUL' "$LOG" 2>/dev/null | grep -q 1 && echo "RESULT: SUCCESS"
grep -E 'BUILD FAILED|FAILURE:|exit code 137|macheDecompileJar FAILED' "$LOG" 2>/dev/null | head -3
find /tmp/my-project/build-state/gradle-home/caches/modules-2/files-2.1/org.vineflower -name '*.jar' 2>/dev/null | head -2
