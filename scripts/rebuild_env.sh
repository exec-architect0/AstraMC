#!/bin/bash
# rebuild_env.sh — clone Folia ver/1.21.11, materialize patches, apply the
# AstraMC unified patch set, and build the paperclip jar.
#
# Usage: rebuild_env.sh [stage]   stage in {clone,patches,build,all} (default all)
#
# Env:
#   ROOT           repo root (default: parent of this script's directory)
#   FORK           Folia tree (default: $ROOT/server-fork/Folia)
#   JAVA_HOME      JDK 21 home (or set JAVA_BIN; otherwise java on PATH must be 21)
#   GRADLE_ARGS    extra gradle args (default: --no-daemon --console=plain)
#   FOLIA_REPO     upstream git URL (default: https://github.com/PaperMC/Folia.git)
#   FOLIA_BRANCH   upstream branch (default: ver/1.21.11)
set -euo pipefail
ROOT="${ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
FORK="${FORK:-$ROOT/server-fork/Folia}"
FOLIA_REPO="${FOLIA_REPO:-https://github.com/PaperMC/Folia.git}"
FOLIA_BRANCH="${FOLIA_BRANCH:-ver/1.21.11}"
GRADLE_ARGS="${GRADLE_ARGS:---no-daemon --console=plain}"
stage="${1:-all}"

if [ -n "${JAVA_BIN:-}" ] && [ -z "${JAVA_HOME:-}" ]; then
  JAVA_HOME="$(cd "$(dirname "$JAVA_BIN")/.." && pwd)"
  export JAVA_HOME
fi
JAVA="${JAVA_BIN:-${JAVA_HOME:+$JAVA_HOME/bin/java}}"
JAVA="${JAVA:-java}"
if ! "$JAVA" -version 2>&1 | grep -qE 'version "21[."]'; then
  echo "ERROR: JDK 21 required (set JAVA_HOME or JAVA_BIN). Found: $("$JAVA" -version 2>&1 | head -1)" >&2
  exit 1
fi

if [ "$stage" = "clone" ] || [ "$stage" = "all" ]; then
  echo "== STAGE clone: $FORK ($FOLIA_BRANCH)"
  if [ ! -d "$FORK/.git" ]; then
    mkdir -p "$(dirname "$FORK")"
    git clone --filter=blob:none --branch "$FOLIA_BRANCH" "$FOLIA_REPO" "$FORK" 2>&1 | tail -1
  else
    echo "   already cloned: $(git -C "$FORK" log --oneline -1)"
  fi
  # paperweight commits into patch repos; only set local identity when absent
  if [ -z "$(git -C "$FORK" config user.name || true)" ]; then
    git -C "$FORK" config user.name "AstraMC Build"
    git -C "$FORK" config user.email "build@astramc.local"
  fi
fi

if [ "$stage" = "patches" ] || [ "$stage" = "all" ]; then
  echo "== STAGE patches: applyAllPatches + apply_astramc.py"
  [ -d "$FORK/.git" ] || { echo "ERROR: fork missing at $FORK (run clone stage)" >&2; exit 2; }
  (cd "$FORK" && ./gradlew applyAllPatches $GRADLE_ARGS)
  python3 "$ROOT/scripts/apply_astramc.py" --fork-dir "$FORK"
fi

if [ "$stage" = "build" ] || [ "$stage" = "all" ]; then
  echo "== STAGE build: createMojmapPaperclipJar"
  [ -d "$FORK/folia-server" ] || { echo "ERROR: fork not materialized (run patches stage)" >&2; exit 2; }
  (cd "$FORK" && ./gradlew createMojmapPaperclipJar $GRADLE_ARGS)
  ls -la "$FORK"/folia-server/build/libs/*paperclip*.jar
fi
echo "rebuild_env: stage '$stage' complete"
