#!/bin/bash
# resume_pipeline.sh — full pipeline neutralization for AstraMC (ver/1.21.11)
# v2: + JST shim install (was pending TODO), + patch-set snapshot before emptying
#     (patch sets are inputs for preapply_patchset.py — never lose them again),
#     + gradle.properties guard, rebrand guard.
# Idempotent: safe to re-run.
set -e
ROOT=/home/z/my-project
FORK=$ROOT/server-fork/Folia
WORK=$ROOT/logs/d10-work
CACHE=$FORK/folia-server/.gradle/caches/paperweight
PAYLOAD=$ROOT/decompileJar.prepatched.jar

echo "== 0. gradle.properties (low-mem build profile)"
mkdir -p "$ROOT/.gradle-home"
cat > "$ROOT/.gradle-home/gradle.properties" <<'EOF'
org.gradle.jvmargs=-Xmx768m -XX:+UseSerialGC -Dfile.encoding=UTF-8
org.gradle.daemon=false
org.gradle.workers.max=1
org.gradle.parallel=false
org.gradle.caching=true
EOF

echo "== 1. Re-zip tree2 -> payload (tree2 is the authoritative newest tree)"
mkdir -p "$WORK/repack"
cd "$WORK/tree2"
rm -f "$WORK/repack-payload.zip"
zip -q -r -X "$WORK/repack-payload.zip" .
mv -f "$WORK/repack-payload.zip" "$PAYLOAD"
ls -la "$PAYLOAD"

echo "== 2. Pre-seed taskCache/decompileJar.jar with payload"
mkdir -p "$CACHE/taskCache"
cp -f "$PAYLOAD" "$CACHE/taskCache/decompileJar.jar"

echo "== 3. Install shim over vineflower (backup .orig)"
VF=$(find "$ROOT/.gradle-home/caches/modules-2/files-2.1/org.vineflower" -name "vineflower-1.11.2.jar" 2>/dev/null | head -1)
if [ -n "$VF" ]; then
  echo "   vineflower at: $VF"
  [ -f "$VF.orig" ] || cp "$VF" "$VF.orig"
  cp -f "$ROOT/scripts/vineflower-shim.jar" "$VF"
else
  echo "   WARN: vineflower jar not in gradle-home yet (bootstrap run needed first)"
fi

echo "== 3b. Install shim over jst-cli-bundle (backup .orig)"
JST=$(find "$ROOT/.gradle-home/caches/modules-2/files-2.1/io.papermc.jst" -name "jst-cli-bundle-*.jar" 2>/dev/null | head -1)
if [ -n "$JST" ]; then
  echo "   jst at: $JST"
  [ -f "$JST.orig" ] || cp "$JST" "$JST.orig"
  cp -f "$ROOT/scripts/jst-shim.jar" "$JST"
else
  echo "   WARN: jst jar not in gradle-home yet (bootstrap run needed first)"
fi

echo "== 4. Neutralize mache artifact (empty patches/, backup .orig)"
MACHE=$(find "$ROOT/.gradle-home/caches/modules-2/files-2.1/io.papermc" -name "mache-1.21.11+build.1.zip" 2>/dev/null | head -1)
if [ -n "$MACHE" ]; then
  echo "   mache at: $MACHE"
  if [ ! -f "$MACHE.orig" ]; then
    cp "$MACHE" "$MACHE.orig"
    mkdir -p "$WORK/mache-neutralize" && rm -rf "$WORK/mache-neutralize"
    mkdir -p "$WORK/mache-neutralize"
    unzip -q "$MACHE.orig" -d "$WORK/mache-neutralize"
    rm -rf "$WORK/mache-neutralize/patches"
    (cd "$WORK/mache-neutralize" && zip -q -r -X /tmp/mache-neutralized.zip .)
    cp -f /tmp/mache-neutralized.zip "$MACHE"
  else
    echo "   already neutralized (orig backup present)"
  fi
else
  echo "   WARN: mache zip not in gradle-home yet (bootstrap run needed first)"
fi

echo "== 5. install_prepatched.sh (payload -> mache/base, empty upstream patches, move folia minecraft-patches)"
bash "$ROOT/scripts/install_prepatched.sh"

echo "== 6. Empty-dir substitution for Folia legacy patch dirs"
rm -rf "$FORK/folia-server/minecraft-patches"
mkdir -p "$FORK/folia-server/minecraft-patches/sources" \
         "$FORK/folia-server/minecraft-patches/resources" \
         "$FORK/folia-server/minecraft-patches/features"

echo "== 7. Init script hook: snapshot + empty patch sets after every CheckoutRepo"
cat > "$ROOT/scripts/neutralize.init.gradle.kts" <<'EOF'
gradle.projectsEvaluated {
    gradle.taskGraph.whenReady {
        allTasks.forEach { t ->
            if (t.javaClass.simpleName.contains("CheckoutRepo")) {
                t.doLast {
                    val up = java.io.File("/home/z/my-project/server-fork/Folia/.gradle/caches/paperweight/upstreams/paper/paper-server/patches")
                    val snap = java.io.File("/home/z/my-project/logs/d10-work/fresh-patches-snapshot.tar.gz")
                    if (up.exists() && !snap.exists()) {
                        val pb = ProcessBuilder("tar", "czf", snap.absolutePath, "-C", up.absolutePath, ".")
                        pb.inheritIO().start().waitFor()
                        println("UP-SNAPSHOT: upstream patch sets archived to " + snap.absolutePath)
                    }
                    listOf("sources", "features").forEach { sub ->
                        val d = java.io.File(up, sub)
                        if (d.exists()) d.deleteRecursively()
                        d.mkdirs()
                    }
                    val fp = java.io.File("/home/z/my-project/server-fork/Folia/folia-server/minecraft-patches")
                    listOf("sources", "resources", "features").forEach { sub ->
                        val d = java.io.File(fp, sub)
                        if (d.exists()) d.deleteRecursively()
                        d.mkdirs()
                    }
                    println("UP-NEUTRALIZE: emptied upstream + folia-server patch sets after checkout")
                }
            }
        }
    }
}
EOF

echo "== DONE — pipeline neutralized. Next: applyAllPatches with --init-script"
