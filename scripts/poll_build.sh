#!/bin/bash
# poll_build.sh — report progress of a build started by detached_build.sh.
#
# Env: ROOT (repo root), LOG (default $ROOT/logs/build.log),
#      PID_FILE (default $ROOT/logs/build.pid)
set -u
ROOT="${ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LOG="${LOG:-$ROOT/logs/build.log}"
PID_FILE="${PID_FILE:-$ROOT/logs/build.pid}"
PID="$(cat "$PID_FILE" 2>/dev/null || true)"

if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
  echo "RUNNING (pid $PID)"
else
  echo "NOT RUNNING"
fi
echo "--- last 8 lines ---"
tail -8 "$LOG" 2>/dev/null || echo "(no log at $LOG)"
if [ -n "$PID" ] && ! kill -0 "$PID" 2>/dev/null; then
  if grep -q 'BUILD SUCCESSFUL' "$LOG" 2>/dev/null &&
     ls "$ROOT"/server-fork/Folia/folia-server/build/libs/*paperclip*.jar >/dev/null 2>&1; then
    echo "RESULT: SUCCESS"
  else
    echo "RESULT: FAILED"
  fi
fi
grep -E 'BUILD FAILED|FAILURE:|AssertionError|^.*error:' "$LOG" 2>/dev/null | head -5 || true
ls -la "$ROOT"/server-fork/Folia/folia-server/build/libs/*paperclip*.jar 2>/dev/null || true
