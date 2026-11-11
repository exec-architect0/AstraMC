#!/usr/bin/env python3
"""gen_fork_patches.py — regenerate the AstraMC folia-server paper-patches.

Patches apply on top of the paper-server checkout (after Folia's 0001-0007).
Targets the CURRENT materialized paper-server sources (checkout + 0001-0007),
so run this against a tree where applyAllPatches has materialized paper-server
at least once. Emits git-format patches with difflib-computed hunk headers
(never wrong arithmetic).
"""
import difflib, os

PS = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"
OUT = "/home/z/my-project/server-fork/Folia/folia-server/paper-patches/features"
BACKUP = "/home/z/my-project/fork-assets"

GATE_OLD = "        // Folia start - block plugins not marked as supported\n        if (!configuration.isFoliaSupported()) {"
GATE_NEW = ("        // Folia start - block plugins not marked as supported\n"
            "        // AstraMC start - compat mode allows legacy plugins\n"
            "        if (!configuration.isFoliaSupported() && !net.astramc.AstraMCConfig.get().compat().allowLegacyPlugins()) {\n"
            "        // AstraMC end")

MAGIC_OLD = "        // Folia start - block plugins not marked as supported\n        if (!descriptionFile.isFoliaSupported()) {"
MAGIC_NEW = ("        // Folia start - block plugins not marked as supported\n"
             "        // AstraMC start - compat mode allows legacy plugins\n"
             "        if (!descriptionFile.isFoliaSupported() && !net.astramc.AstraMCConfig.get().compat().allowLegacyPlugins()) {\n"
             "        // AstraMC end")

HANDLE_OLD = """    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        if (true) throw new UnsupportedOperationException(); // Folia - region threading
"""
HANDLE_NEW = """    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        // AstraMC start - compat-mode scheduler bridge
        if (net.astramc.AstraMCConfig.get().compat().allowLegacyPlugins()) {
            return this.astra$compatHandle(task, delay);
        }
        // AstraMC end
        if (true) throw new UnsupportedOperationException(); // Folia - region threading
"""

BRIDGE_OLD = """    private static void validate(final Plugin plugin, final Object task) {
"""
BRIDGE_NEW = """    // AstraMC start - legacy-plugin scheduler bridge: routes Bukkit scheduler
    // work through Folia's region-safe schedulers in compat mode. Sync tasks run
    // on the global region scheduler (single serial tick thread in compat mode
    // gives Paper-like ordering); async tasks run on the async scheduler with
    // tick delays converted at 50 ms/tick. Repeating tasks observe plugin
    // cancellation via the CraftTask period sentinel, so cancelTask(id) also
    // stops the Folia-side repetition.
    @SuppressWarnings({"unchecked", "rawtypes"})
    private CraftTask astra$compatHandle(final CraftTask task, final long delay) {
        final org.bukkit.plugin.Plugin owner = task.getOwner();
        final java.util.function.Consumer<io.papermc.paper.threadedregions.scheduler.ScheduledTask> body = scheduled -> {
            if (task.getPeriod() == CraftTask.CANCEL) {
                scheduled.cancel();
                return;
            }
            try {
                task.run();
            } catch (final Throwable throwable) {
                org.bukkit.Bukkit.getLogger().log(java.util.logging.Level.WARNING,
                    "AstraMC compat: scheduled task " + task.getTaskId() + " for " + task.getOwner() + " threw an exception", throwable);
            }
        };
        if (this.isAsyncScheduler || !task.isSync()) {
            final io.papermc.paper.threadedregions.scheduler.AsyncScheduler async = org.bukkit.Bukkit.getAsyncScheduler();
            final long initialMs = Math.max(0L, delay) * 50L;
            final long periodTicks = task.getPeriod();
            if (periodTicks > 0L) {
                async.runAtFixedRate(owner, body, initialMs, Math.max(1L, periodTicks) * 50L, java.util.concurrent.TimeUnit.MILLISECONDS);
            } else if (initialMs > 0L) {
                async.runDelayed(owner, body, initialMs, java.util.concurrent.TimeUnit.MILLISECONDS);
            } else {
                async.runNow(owner, body);
            }
            return task;
        }
        final io.papermc.paper.threadedregions.scheduler.GlobalRegionScheduler global = org.bukkit.Bukkit.getGlobalRegionScheduler();
        final long periodTicks = task.getPeriod();
        if (periodTicks > 0L) {
            global.runAtFixedRate(owner, body, Math.max(1L, delay), Math.max(1L, periodTicks));
        } else if (delay > 0L) {
            global.runDelayed(owner, body, Math.max(1L, delay));
        } else {
            global.execute(owner, () -> task.run());
        }
        return task;
    }
    // AstraMC end

    private static void validate(final Plugin plugin, final Object task) {
"""

def patch_file(src_path, replacements):
    p = os.path.join(PS, src_path)
    with open(p, encoding="utf-8") as f:
        orig = f.read()
    new = orig
    for old, repl in replacements:
        if old not in new:
            raise SystemExit(f"ANCHOR NOT FOUND in {src_path}:\n{old[:120]}...")
        if new.count(old) != 1:
            raise SystemExit(f"ANCHOR NOT UNIQUE ({new.count(old)}x) in {src_path}")
        new = new.replace(old, repl)
    if new == orig:
        raise SystemExit(f"NO CHANGE for {src_path}")
    rel = "src/main/java/" + src_path
    diff = difflib.unified_diff(
        orig.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile="a/" + rel, tofile="b/" + rel, n=3)
    return "diff --git a/" + rel + " b/" + rel + "\n" + "".join(diff)

def main():
    gate = patch_file("io/papermc/paper/plugin/provider/type/paper/PaperPluginProviderFactory.java", [(GATE_OLD, GATE_NEW)])
    gate += patch_file("io/papermc/paper/plugin/provider/type/spigot/SpigotPluginProviderFactory.java", [(GATE_OLD, GATE_NEW)])
    gate += patch_file("org/bukkit/craftbukkit/util/CraftMagicNumbers.java", [(MAGIC_OLD, MAGIC_NEW)])

    bridge = patch_file("org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
                        [(HANDLE_OLD, HANDLE_NEW), (BRIDGE_OLD, BRIDGE_NEW)])

    header = ("From 0000000000000000000000000000000000000000 Mon Sep 17 00:00:00 2001\n"
              "From: AstraMC <dev@astramc.local>\n"
              "Date: Mon, 19 Oct 2026 00:00:00 +0000\n"
              "Subject: [PATCH] {title}\n\n{body}\n")

    gate_patch = header.format(
        title="AstraMC compat: allow legacy plugins when compat mode enabled",
        body="Gates all three Folia plugin enforcement sites (paper plugin factory,\nspigot plugin factory, CraftMagicNumbers) behind AstraMCConfig.compat().\nIn folia mode behaviour is byte-identical to stock Folia.") + gate
    bridge_patch = header.format(
        title="AstraMC compat: Bukkit scheduler bridge to region-safe schedulers",
        body="Routes Bukkit scheduler work through Folia's global region scheduler\n(sync) and async scheduler (async) when compat mode is enabled. Ticks\nconvert at 50ms; repeating tasks observe CraftTask cancellation.") + bridge

    os.makedirs(OUT, exist_ok=True)
    os.makedirs(BACKUP, exist_ok=True)
    for name, content in [
        ("0008-AstraMC-compat-plugin-gate.patch", gate_patch),
        ("0100-AstraMC-compat-scheduler-bridge.patch", bridge_patch),
    ]:
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(content)
        with open(os.path.join(BACKUP, name), "w", encoding="utf-8") as f:
            f.write(content)
        print(f"wrote {name} ({len(content.splitlines())} lines)")
    print("PATCH GENERATION OK")

if __name__ == "__main__":
    main()
