#!/bin/bash
# bench_headline.sh — focused 100-bot steady-state pair (af vs ab), longer cells.
set -u
JAR=/home/z/my-project/download/AstraMC-1.21.11-paperclip-mojmap.jar
RUN=/home/z/my-project/run
OUT=/home/z/my-project/bench-out
DATE=$(date +%Y%m%d-%H%M)
mkdir -p "$OUT"

run_one() {
  local label=$1 bots=$2 feats=$3 dur=$4
  rm -rf "$RUN/world" "$RUN/world_nether" "$RUN/world_the_end" "$RUN/usercache.json"
  mkdir -p "$RUN/config"
  if [ "$feats" = "off" ]; then
    cat > "$RUN/config/astramc.yml" <<'EOF'
clumps:
  enabled: false
portal:
  nether-mode: vanilla
tracking:
  range-multiplier: 1.0
  update-interval: 1
  per-entity-type: {}
rails:
  powered-fast: false
  optimized-physics: false
  max-speed-multiplier: 1.0
network:
  flush-consolidation: false
ai:
  fast-goals: false
blockentities:
  max-ticks-per-region: -1
recipes:
  place-cooldown-ms: 0
EOF
  else
    rm -f "$RUN/config/astramc.yml"
  fi
  echo "=== $label (bots=$bots feats=$feats dur=${dur}s) ==="
  bash /home/z/my-project/scripts/bench/cycle.sh "$JAR" "$RUN" "${label}-${bots}b" "$bots" "$dur" walk 1600m 2>&1 | grep -E "^bots:|util at|behind|done-line" | tail -12
  sleep 3
}

{
  run_one af 100 on 150
  run_one ab 100 off 150
} 2>&1 | tee "$OUT/headline-$DATE.log"
echo "SAVED: $OUT/headline-$DATE.log"
