#!/bin/bash
# detached_build.sh — start applyAllPatches detached; poll separately.
export JAVA_HOME=/home/z/my-project/tools/jdk-21.0.12.1+1
export GRADLE_USER_HOME=/home/z/my-project/.gradle-home
export PATH=/home/z/my-project/tools/bin:$PATH
LOG=/home/z/my-project/logs/applyAll-detached.log
cd /home/z/my-project/server-fork/Folia
nohup ./gradlew applyAllPatches --no-daemon --console=plain > "$LOG" 2>&1 &
echo "STARTED PID $!"
echo $! > /home/z/my-project/logs/build.pid
