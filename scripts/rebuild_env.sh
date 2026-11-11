#!/bin/bash
# rebuild_env.sh — idempotent environment reconstruction after sandbox reset.
# Usage: rebuild_env.sh [stage]   stage in {1=jdk+clone+gradle-home, 2=bootstrap, 3=neutralize}
set -e
ROOT=/home/z/my-project
FORK=$ROOT/server-fork/Folia
export JAVA_HOME=$ROOT/tools/jdk-21.0.12.1+1
export GRADLE_USER_HOME=$ROOT/.gradle-home

stage="${1:-all}"

if [ "$stage" = "1" ] || [ "$stage" = "all" ]; then
  echo "== STAGE 1: JDK + clone + gradle-home"
  if [ ! -x "$JAVA_HOME/bin/javac" ]; then
    mkdir -p $ROOT/tools
    curl -sL -o $ROOT/tools/jdk21.tar.gz "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse"
    tar -xzf $ROOT/tools/jdk21.tar.gz -C $ROOT/tools/ && rm -f $ROOT/tools/jdk21.tar.gz
  fi
  $JAVA_HOME/bin/javac -version
  if [ ! -d "$Folia" ] && [ ! -d "$FORK" ]; then
    mkdir -p $ROOT/server-fork
    git clone --filter=blob:none --branch ver/1.21.11 https://github.com/PaperMC/Folia.git $FORK 2>&1 | tail -1
  fi
  cd $FORK
  git config user.email "dev@universalpaper.local"; git config user.name "UniversalPaper"
  git log --oneline -1
  mkdir -p $ROOT/.gradle-home
  cat > $ROOT/.gradle-home/gradle.properties <<'EOF'
org.gradle.jvmargs=-Xmx768m -XX:+UseSerialGC -Dfile.encoding=UTF-8
org.gradle.daemon=false
org.gradle.workers.max=1
org.gradle.parallel=false
org.gradle.caching=true
EOF
  echo "STAGE1 DONE"
fi

if [ "$stage" = "2" ] || [ "$stage" = "all" ]; then
  echo "== STAGE 2: bootstrap run-0 (expected FAIL at macheDecompileJar exit 137; materializes caches)"
  cd $FORK
  timeout 560 ./gradlew applyAllPatches --no-daemon --console=plain > $ROOT/logs/bootstrap-run0.log 2>&1 || true
  rg -N "macheDecompileJar FAILED|exit code 137" $ROOT/logs/bootstrap-run0.log | head -2 || echo "WARN: unexpected bootstrap outcome"
  find $ROOT/.gradle-home/caches/modules-2/files-2.1/org.vineflower -name "vineflower-1.11.2.jar" | head -1
  echo "STAGE2 DONE"
fi

if [ "$stage" = "3" ] || [ "$stage" = "all" ]; then
  echo "== STAGE 3: neutralize pipeline (resume_pipeline steps, timeout-safe sizes)"
  CACHE=$FORK/folia-server/.gradle/caches/paperweight
  # 3.1 shim vineflower
  VF=$(find $ROOT/.gradle-home/caches/modules-2/files-2.1/org.vineflower -name "vineflower-1.11.2.jar" | head -1)
  [ -f "$VF.orig" ] || cp "$VF" "$VF.orig"
  cp -f $ROOT/scripts/vineflower-shim.jar "$VF"; echo "  vineflower shim OK"
  # 3.2 neutralize mache
  MACHE=$(find $ROOT/.gradle-home/caches/modules-2/files-2.1/io.papermc -name "mache-1.21.11+build.1.zip" | head -1)
  if [ ! -f "$MACHE.orig" ]; then
    cp "$MACHE" "$MACHE.orig"
    mkdir -p $ROOT/logs/d10-work/mache-neutralize && rm -rf $ROOT/logs/d10-work/mache-neutralize/*
    unzip -q "$MACHE.orig" -d $ROOT/logs/d10-work/mache-neutralize
    rm -rf $ROOT/logs/d10-work/mache-neutralize/patches
    (cd $ROOT/logs/d10-work/mache-neutralize && zip -q -r -X /tmp/mache-neutralized.zip .)
    cp -f /tmp/mache-neutralized.zip "$MACHE"
  fi
  echo "  mache neutralized: $(unzip -l "$MACHE" | grep -c 'patches/' || true) patch entries"
  # 3.3 seed taskCache + mache/base from tree2 payload (reuse existing prepatched payload if present)
  if [ ! -f $ROOT/decompileJar.prepatched.jar ]; then
    (cd $ROOT/logs/d10-work/tree2 && zip -q -r -X /tmp/payload.zip .) && cp /tmp/payload.zip $ROOT/decompileJar.prepatched.jar
  fi
  mkdir -p $CACHE/taskCache $CACHE/mache/base
  cp -f $ROOT/decompileJar.prepatched.jar $CACHE/taskCache/decompileJar.jar
  [ -f $CACHE/mache/base/sources.zip.orig ] || cp $CACHE/mache/base/sources.zip $CACHE/mache/base/sources.zip.orig 2>/dev/null || true
  cp -f $ROOT/decompileJar.prepatched.jar $CACHE/mache/base/sources.zip
  rm -rf $CACHE/mache/base/sources && cp -r $ROOT/logs/d10-work/tree2 $CACHE/mache/base/sources
  echo "  payload seeded: $(find $CACHE/mache/base/sources -name '*.java' | wc -l) files"
  # 3.4 empty upstream patch stages (with backups)
  UP=$FORK/.gradle/caches/paperweight/upstreams/paper/paper-server/patches
  WORK=$ROOT/logs/d10-work
  [ -f $WORK/backup-sources-patches.tar.gz ] || tar czf $WORK/backup-sources-patches.tar.gz -C $UP sources
  [ -f $WORK/backup-features-patches.tar.gz ] || tar czf $WORK/backup-features-patches.tar.gz -C $UP features
  rm -rf $UP/sources $UP/features; mkdir -p $UP/sources $UP/features
  # 3.5 move folia minecraft-patches aside + empty dirs
  [ -f $WORK/backup-folia-minecraft-patches.tar.gz ] || tar czf $WORK/backup-folia-minecraft-patches.tar.gz -C $FORK/folia-server minecraft-patches
  if [ -d $FORK/folia-server/minecraft-patches ]; then
    rm -rf $FORK/folia-server/minecraft-patches.preapplied
    mv $FORK/folia-server/minecraft-patches $FORK/folia-server/minecraft-patches.preapplied
  fi
  rm -rf $FORK/folia-server/minecraft-patches
  mkdir -p $FORK/folia-server/minecraft-patches/sources $FORK/folia-server/minecraft-patches/resources $FORK/folia-server/minecraft-patches/features
  echo "  patch stages neutralized"
  echo "STAGE3 DONE (JST shim installs after first setupMacheSources failure, or pre-seed below)"
fi
echo "rebuild_env: stage '$stage' complete"
