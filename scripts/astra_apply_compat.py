#!/usr/bin/env python3
"""astra_apply_compat.py — apply AstraMC universal-compat layer to the MATERIALIZED
paper-server sources (run after applyAllPatches, before createMojmapPaperclipJar).

Edits:
1. folia-supported gate removed at 3 sites (all Paper/Spigot/Bukkit/Folia plugins load).
2. CraftScheduler.handle bridge: sync -> GlobalRegionScheduler, async -> AsyncScheduler.
3. Spark excision: SparksFly.java -> inert shell; CraftServer call sites no-oped.
Idempotent: skips edits already present.
"""
import os

BASE = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"

GATE_OLD = None  # patterns per file below

EDITS = [
    # (relpath, old, new)
    ("io/papermc/paper/plugin/provider/type/paper/PaperPluginProviderFactory.java",
     '        // Folia start - block plugins not marked as supported\n        if (!configuration.isFoliaSupported()) {\n            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n        }\n        // Folia end - block plugins not marked as supported\n',
     '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ("io/papermc/paper/plugin/provider/type/spigot/SpigotPluginProviderFactory.java",
     '        // Folia start - block plugins not marked as supported\n        if (!configuration.isFoliaSupported()) {\n            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n        }\n        // Folia end - block plugins not marked as supported\n',
     '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ("org/bukkit/craftbukkit/util/CraftMagicNumbers.java",
     '        // Folia start - block plugins not marked as supported\n        if (!descriptionFile.isFoliaSupported()) {\n            throw new InvalidPluginException("Plugin " + descriptionFile.getFullName() + " is not marked as supporting regionised multithreading");\n        }\n        // Folia end - block plugins not marked as supported\n',
     '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ("org/bukkit/craftbukkit/CraftServer.java",
     "    public final io.papermc.paper.SparksFly spark;",
     "    public final io.papermc.paper.SparksFly spark; // AstraMC - spark removed (inert shell)"),
    ("org/bukkit/craftbukkit/CraftServer.java",
     "        this.spark = new io.papermc.paper.SparksFly(this); // Paper - spark",
     "        this.spark = new io.papermc.paper.SparksFly(); // AstraMC - spark removed (inert shell)"),
    ("org/bukkit/craftbukkit/CraftServer.java",
     "        this.spark.registerCommandBeforePlugins(this); // Paper - spark\n",
     "        // AstraMC - spark removed: command registration no-op\n"),
    ("org/bukkit/craftbukkit/CraftServer.java",
     "        this.spark.registerCommandAfterPlugins(this); // Paper - spark\n",
     "        // AstraMC - spark removed: command registration no-op\n"),
]

SPARKSFLY_SHELL = '''package io.papermc.paper;

import org.bukkit.Server;

// AstraMC start - spark removed: spark is an external profiler, not an optimizer.
// AstraMC never bundles a profiler; this inert shell keeps historical call sites
// compiling with zero profiler behavior. Attach an external profiler if needed.
public final class SparksFly {
    public SparksFly() {
    }

    public SparksFly(final Server server) {
    }

    public static boolean isPluginPreferred() {
        return true;
    }

    public static boolean isPluginEnabled(final Server server) {
        return false;
    }

    public void registerCommandBeforePlugins(final Server server) {
    }

    public void registerCommandAfterPlugins(final Server server) {
    }

    public void enableEarlyIfRequested() {
    }

    public void enableBeforePlugins() {
    }

    public void enableAfterPlugins(final Server server) {
    }

    public void disable() {
    }

    public void tickStart() {
    }

    public void tickEnd(final double ms) {
    }

    public void executeMainThreadTasks() {
    }
}
// AstraMC end - spark removed
'''

HANDLE_OLD = '''    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        if (true) throw new UnsupportedOperationException(); // Folia - region threading
        // Paper start
        if (!this.isAsyncScheduler && !task.isSync()) {
            this.asyncScheduler.handle(task, delay);
            return task;
        }
        // Paper end
        task.setNextRun(this.currentTick + delay);
        this.addTask(task);
        return task;
    }
'''

HANDLE_NEW = '''    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        // AstraMC start - universal plugin compatibility: bridge legacy Bukkit scheduler onto region schedulers
        if (this.isAsyncScheduler || !task.isSync()) {
            final org.bukkit.plugin.Plugin plugin = task.getOwner() != null ? task.getOwner() : uni$nullOwner();
            final long delayTicks = Math.max(0L, delay);
            final long periodTicks = task.getPeriod();
            if (periodTicks > 0) {
                org.bukkit.Bukkit.getAsyncScheduler().runAtFixedRate(plugin, st -> this.uni$runOrSkip(task),
                    Math.max(1L, delayTicks * 50L), Math.max(1L, periodTicks * 50L), java.util.concurrent.TimeUnit.MILLISECONDS);
            } else if (delayTicks > 0) {
                org.bukkit.Bukkit.getAsyncScheduler().runDelayed(plugin, st -> this.uni$runOrSkip(task),
                    delayTicks * 50L, java.util.concurrent.TimeUnit.MILLISECONDS);
            } else {
                org.bukkit.Bukkit.getAsyncScheduler().runNow(plugin, st -> this.uni$runOrSkip(task));
            }
        } else {
            final org.bukkit.plugin.Plugin plugin = task.getOwner() != null ? task.getOwner() : uni$nullOwner();
            final long delayTicks = Math.max(0L, delay);
            final long periodTicks = task.getPeriod();
            if (periodTicks > 0) {
                org.bukkit.Bukkit.getGlobalRegionScheduler().runAtFixedRate(plugin, st -> this.uni$runOrSkip(task),
                    Math.max(1L, delayTicks), periodTicks);
            } else if (delayTicks > 0) {
                org.bukkit.Bukkit.getGlobalRegionScheduler().runDelayed(plugin, st -> this.uni$runOrSkip(task), delayTicks);
            } else {
                org.bukkit.Bukkit.getGlobalRegionScheduler().execute(plugin, () -> this.uni$runOrSkip(task));
            }
        }
        this.runners.put(task.getTaskId(), task);
        return task;
        // AstraMC end - universal plugin compatibility
    }

    // AstraMC start - universal plugin compatibility: bridge execution wrapper
    private static volatile org.bukkit.plugin.Plugin uni$nullPluginHandle;
    private static org.bukkit.plugin.Plugin uni$nullOwner() {
        org.bukkit.plugin.Plugin p = uni$nullPluginHandle;
        if (p == null) {
            p = (org.bukkit.plugin.Plugin) java.lang.reflect.Proxy.newProxyInstance(
                CraftScheduler.class.getClassLoader(), new Class<?>[]{org.bukkit.plugin.Plugin.class},
                (proxy, method, args) -> {
                    switch (method.getName()) {
                        case "getName": return "AstraMC-Internal";
                        case "getLogger": return java.util.logging.Logger.getLogger("AstraMC-Internal");
                        case "toString": return "AstraMCInternalTask";
                        case "isEnabled": return Boolean.TRUE;
                        default: return null;
                    }
                });
            uni$nullPluginHandle = p;
        }
        return p;
    }

    private void uni$runOrSkip(final CraftTask task) {
        if (task.getPeriod() == CraftTask.CANCEL) {
            this.runners.remove(task.getTaskId(), task);
            return;
        }
        try {
            task.run();
        } finally {
            if (task.getPeriod() <= CraftTask.NO_REPEATING) {
                this.runners.remove(task.getTaskId(), task);
            }
        }
    }
    // AstraMC end - universal plugin compatibility
'''

def main():
    # Purge duplicate classes: files present in BOTH the tree2-materialized
    # src/minecraft/java and the working paper-server/src/main/java. With patch
    # sets neutralized, filterPaperServerFromPaper copies the FULL paper upstream
    # (incl. moonrise/threadedregions) -> duplicates. tree2 is authoritative.
    import shutil
    A = "/home/z/my-project/server-fork/Folia/folia-server/src/minecraft/java"
    B = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"
    if os.path.isdir(A) and os.path.isdir(B):
        tree_a = set()
        for root, _, files in os.walk(A):
            for f in files:
                tree_a.add(os.path.relpath(os.path.join(root, f), A))
        n = 0
        for root, _, files in os.walk(B):
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), B)
                if rel in tree_a:
                    os.remove(os.path.join(root, f))
                    n += 1
        if n:
            print(f"purged {n} duplicate sources from paper-server/src/main/java")

    applied = skipped = 0
    for rel, old, new in EDITS:
        p = os.path.join(BASE, rel)
        with open(p) as f:
            src = f.read()
        if new in src and old not in src:
            skipped += 1
            continue
        assert old in src, f"anchor missing in {rel}: {old[:60]!r}"
        src = src.replace(old, new, 1)
        with open(p, "w") as f:
            f.write(src)
        applied += 1

    # CraftScheduler bridge (CraftServer's two no-op comments share text: handle count=1 each)
    cs = os.path.join(BASE, "org/bukkit/craftbukkit/scheduler/CraftScheduler.java")
    with open(cs) as f:
        src = f.read()
    if "uni$runOrSkip" not in src:
        assert HANDLE_OLD in src, "CraftScheduler handle anchor missing"
        src = src.replace(HANDLE_OLD, HANDLE_NEW, 1)
        with open(cs, "w") as f:
            f.write(src)
        applied += 1
    else:
        skipped += 1

    # SparksFly shell (idempotent: check marker)
    sf = os.path.join(BASE, "io/papermc/paper/SparksFly.java")
    with open(sf) as f:
        src = f.read()
    if "AstraMC start - spark removed" not in src:
        with open(sf, "w") as f:
            f.write(SPARKSFLY_SHELL)
        applied += 1
    else:
        skipped += 1

    # Materialized build.gradle.kts: spark excision (build.gradle.kts.patch is
    # re-applied by paperweight on each setup; edit the working file here instead)
    bg = "/home/z/my-project/server-fork/Folia/folia-server/build.gradle.kts"
    with open(bg) as f:
        src = f.read()
    if 'exclude(group = "me.lucko.spark")' not in src:
        block = ('// AstraMC start - excise spark (profiler, not an optimizer; never bundled)\n'
                 'configurations.all {\n'
                 '    exclude(group = "me.lucko.spark")\n'
                 '}\n'
                 '// AstraMC end - excise spark\n\n')
        anchor = 'import java.time.Instant\n'
        if anchor in src:
            src = src.replace(anchor, anchor + '\n' + block, 1)
        else:
            # fallback: after the last top-of-file import line
            lines = src.split('\n')
            last_imp = max((i for i, l in enumerate(lines[:40]) if l.startswith('import ')), default=-1)
            lines.insert(last_imp + 1, '\n' + block.rstrip('\n'))
            src = '\n'.join(lines)
        with open(bg, "w") as f:
            f.write(src)
        applied += 1
    else:
        skipped += 1

    # CraftServer/CraftResourcePack resource-pack prompt chain (adventure-aware)
    n += 0
    for rel, old, new in [
        ("org/bukkit/craftbukkit/CraftServer.java",
         'return this.getServer().getServerResourcePack().map(MinecraftServer.ServerResourcePackInfo::prompt).map(CraftChatMessage::fromComponent).orElse("");',
         'return this.getServer().getServerResourcePack().map(MinecraftServer.ServerResourcePackInfo::prompt).map(prompt -> net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer.plainText().serialize(prompt)).orElse("");'),
        ("org/bukkit/craftbukkit/packs/CraftResourcePack.java",
         'return (this.handle.prompt() == null) ? "" : CraftChatMessage.fromComponent(this.handle.prompt());',
         'return (this.handle.prompt() == null) ? "" : net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer.plainText().serialize(this.handle.prompt());'),
    ]:
        p = os.path.join(BASE, rel)
        if os.path.exists(p):
            with open(p) as f:
                s = f.read()
            if old in s:
                s = s.replace(old, new)
                with open(p, "w") as f:
                    f.write(s)
                applied += 1
            elif new in s:
                skipped += 1

    print(f"compat layer: {applied} applied, {skipped} already present")

if __name__ == "__main__":
    main()
