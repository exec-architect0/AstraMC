#!/bin/bash
# boot_smoke.sh — compatibility alias for scripts/smoke_boot.sh.
# Usage: boot_smoke.sh <paperclip.jar> <rundir> [timeout_s]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
JAR="${1:-${ASTRA_JAR:-}}"
if [ -z "$JAR" ]; then
  echo "usage: boot_smoke.sh <paperclip.jar> <rundir> [timeout_s]" >&2
  exit 2
fi
if [ "$#" -ge 1 ]; then
  exec bash "$HERE/smoke_boot.sh" "$@"
else
  exec bash "$HERE/smoke_boot.sh" "$JAR" "${2:?rundir required}" "${3:-300}"
fi
