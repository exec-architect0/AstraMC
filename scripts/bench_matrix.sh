#!/bin/bash
# bench_matrix.sh — full benchmark matrix: AstraMC-full vs AstraMC-baseline
# (features off) x bots {10,50,100}. Writes summary to bench-out/matrix-<date>.md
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
# AstraMC feature-off baseline (ALL native optimization ports disabled)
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
  echo "=== $label (bots=$bots feats=$feats) ==="
  bash /home/z/my-project/scripts/bench/cycle.sh "$JAR" "$RUN" "${label}-${bots}b" "$bots" "$dur" walk 1600m 2>&1 | grep -E "^bots:|MSPT|util|done-line|behind" | head -8
  sleep 2
}

{
  echo "# AstraMC benchmark matrix — $DATE"
  echo "# 2 vCPU / 4GB box, flat world, vd=4, sd=4, offline"
  BOTLIST="${@:-10 50 100}"
  for bots in $BOTLIST; do run_one af"$bots" "$bots" on 45; done
  for bots in $BOTLIST; do run_one ab"$bots" "$bots" off 45; done
} 2>&1 | tee "$OUT/matrix-$DATE.log"
echo "SAVED: $OUT/matrix-$DATE.log"
