#!/usr/bin/env python3
"""apply_astramc.py — unified AstraMC source applier.

Applies AstraMC's universal plugin compatibility layer, spark excision,
AstraConfig installation, and always-on optimization ports onto a materialized
Folia ver/1.21.11 tree (after `./gradlew applyAllPatches`, before
`./gradlew createMojmapPaperclipJar`).

Idempotent: every edit carries an "AstraMC" marker; re-running skips done work.
All edits assert their anchors so upstream drift fails loudly.
"""
import argparse
import os
from pathlib import Path
import shutil
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_SRC = REPO_ROOT / "server-src"
PORTS_DIR = REPO_ROOT / "ports"

applied = 0
skipped = 0


def edit(base: Path, relpath: str, old: str, new: str) -> None:
    global applied, skipped
    p = base / relpath
    src = p.read_text(encoding="utf-8")

    # Idempotent: the full replacement block is the applied marker. Matching on
    # a short "AstraMC" line is unsafe because two distinct edits in the same
    # file can introduce the same comment (e.g. two no-op replacements).
    if new in src:
        skipped += 1
        return

    assert old in src, f"ANCHOR MISSING in {p}: {old[:100]!r}"
    p.write_text(src.replace(old, new, 1), encoding="utf-8")
    applied += 1


def copy_if_absent(src: Path, dst: Path, marker: str) -> None:
    global applied, skipped
    content = src.read_text(encoding="utf-8")
    if dst.exists():
        dst_content = dst.read_text(encoding="utf-8")
        if marker in dst_content:
            if dst_content == content:
                skipped += 1
                return
            # Canonical source updated: keep the installed copy in sync.
            dst.write_text(content, encoding="utf-8")
            applied += 1
            return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(content, encoding="utf-8")
    applied += 1


def purge_duplicate_sources(mc_dir: Path, ps_dir: Path) -> None:
    if not (mc_dir.is_dir() and ps_dir.is_dir()):
        return
    mc_files = {p.relative_to(mc_dir) for p in mc_dir.rglob("*") if p.is_file()}
    removed = 0
    for p in list(ps_dir.rglob("*")):
        if p.is_file() and p.relative_to(ps_dir) in mc_files:
            p.unlink()
            removed += 1
    if removed:
        print(f"purged {removed} duplicate sources from paper-server/src/main/java")


def apply_compat(ps_dir: Path, folia_server_dir: Path) -> None:
    global applied, skipped

    compat_edits = [
        (
            "io/papermc/paper/plugin/provider/type/paper/PaperPluginProviderFactory.java",
            '        // Folia start - block plugins not marked as supported\n'
            '        if (!configuration.isFoliaSupported()) {\n'
            '            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n'
            '        }\n'
            '        // Folia end - block plugins not marked as supported\n',
            '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n'
            '        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n'
            '        // AstraMC end - universal plugin compatibility\n',
        ),
        (
            "io/papermc/paper/plugin/provider/type/spigot/SpigotPluginProviderFactory.java",
            '        // Folia start - block plugins not marked as supported\n'
            '        if (!configuration.isFoliaSupported()) {\n'
            '            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n'
            '        }\n'
            '        // Folia end - block plugins not marked as supported\n',
            '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n'
            '        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n'
            '        // AstraMC end - universal plugin compatibility\n',
        ),
        (
            "org/bukkit/craftbukkit/util/CraftMagicNumbers.java",
            '        // Folia start - block plugins not marked as supported\n'
            '        if (!descriptionFile.isFoliaSupported()) {\n'
            '            throw new InvalidPluginException("Plugin " + descriptionFile.getFullName() + " is not marked as supporting regionised multithreading");\n'
            '        }\n'
            '        // Folia end - block plugins not marked as supported\n',
            '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n'
            '        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n'
            '        // AstraMC end - universal plugin compatibility\n',
        ),
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            "    public final io.papermc.paper.SparksFly spark;",
            "    public final io.papermc.paper.SparksFly spark; // AstraMC - spark removed (inert shell)",
        ),
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            "        this.spark = new io.papermc.paper.SparksFly(this); // Paper - spark",
            "        this.spark = new io.papermc.paper.SparksFly(); // AstraMC - spark removed (inert shell)",
        ),
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            "        this.spark.registerCommandBeforePlugins(this); // Paper - spark\n",
            "        // AstraMC - spark removed: registerCommandBeforePlugins is a no-op\n",
        ),
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            "        this.spark.registerCommandAfterPlugins(this); // Paper - spark\n",
            "        // AstraMC - spark removed: registerCommandAfterPlugins is a no-op\n",
        ),
    ]

    for rel, old, new in compat_edits:
        edit(ps_dir, rel, old, new)

    # CraftScheduler bridge
    handle_old = '''    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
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
    handle_new = '''    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        // AstraMC start - universal plugin compatibility: bridge legacy Bukkit scheduler onto region schedulers
        final org.bukkit.plugin.Plugin plugin = task.getOwner() != null ? task.getOwner() : uni$nullOwner();
        final long delayTicks = Math.max(0L, delay);
        final long periodTicks = task.getPeriod();
        final Uni$FoliaBridge bridge = new Uni$FoliaBridge(task);
        this.runners.put(task.getTaskId(), task);
        this.uni$bridges.put(task.getTaskId(), bridge);
        final java.util.function.Consumer<io.papermc.paper.threadedregions.scheduler.ScheduledTask> run =
            st -> this.uni$runOrSkip(task, bridge);
        synchronized (bridge) {
            if (task.getPeriod() == CraftTask.CANCEL) {
                this.runners.remove(task.getTaskId(), task);
                this.uni$bridges.remove(task.getTaskId(), bridge);
                return task;
            }
            final io.papermc.paper.threadedregions.scheduler.ScheduledTask scheduled;
            if (this.isAsyncScheduler || !task.isSync()) {
                if (periodTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runAtFixedRate(plugin, run,
                        Math.max(1L, delayTicks * 50L), Math.max(1L, periodTicks * 50L), java.util.concurrent.TimeUnit.MILLISECONDS);
                } else if (delayTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runDelayed(plugin, run,
                        delayTicks * 50L, java.util.concurrent.TimeUnit.MILLISECONDS);
                } else {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runNow(plugin, run);
                }
            } else {
                if (periodTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runAtFixedRate(plugin, run,
                        Math.max(1L, delayTicks), periodTicks);
                } else if (delayTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runDelayed(plugin, run, delayTicks);
                } else {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().run(plugin, run);
                }
            }
            bridge.scheduled = scheduled;
            if (task.getPeriod() == CraftTask.CANCEL) {
                this.uni$cancelFoliaBridge(bridge);
            }
        }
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

    private static final class Uni$FoliaBridge {
        final CraftTask task;
        volatile io.papermc.paper.threadedregions.scheduler.ScheduledTask scheduled;

        Uni$FoliaBridge(final CraftTask task) {
            this.task = task;
        }
    }

    private void uni$runOrSkip(final CraftTask task, final Uni$FoliaBridge bridge) {
        final boolean sync = task.isSync();
        if (sync) {
            this.currentTask = task;
        }
        try {
            if (task.getPeriod() == CraftTask.CANCEL) {
                this.uni$cancelFoliaBridge(bridge);
                return;
            }
            task.run();
        } finally {
            final long period = task.getPeriod();
            if (period <= CraftTask.NO_REPEATING) {
                this.runners.remove(task.getTaskId(), task);
                this.uni$bridges.remove(task.getTaskId(), bridge);
                if (period == CraftTask.CANCEL) {
                    this.uni$cancelFoliaBridge(bridge);
                }
            }
            if (sync && this.currentTask == task) {
                this.currentTask = null;
            }
        }
    }

    private void uni$cancelFoliaTask(final int taskId, final CraftTask task) {
        if (task != null) {
            task.cancel0();
        }
        final Uni$FoliaBridge bridge = this.uni$bridges.get(taskId);
        if (bridge != null) {
            this.uni$cancelFoliaBridge(bridge);
        }
    }

    private void uni$cancelFoliaBridge(final Uni$FoliaBridge bridge) {
        final io.papermc.paper.threadedregions.scheduler.ScheduledTask scheduled;
        synchronized (bridge) {
            scheduled = bridge.scheduled;
            if (scheduled == null) {
                return;
            }
            final io.papermc.paper.threadedregions.scheduler.ScheduledTask.CancelledState state = scheduled.cancel();
            switch (state) {
                case CANCELLED_BY_CALLER, CANCELLED_ALREADY, ALREADY_EXECUTED -> {
                    this.runners.remove(bridge.task.getTaskId(), bridge.task);
                    this.uni$bridges.remove(bridge.task.getTaskId(), bridge);
                }
                default -> {
                }
            }
        }
    }
    // AstraMC end - universal plugin compatibility
'''
    cs = ps_dir / "org/bukkit/craftbukkit/scheduler/CraftScheduler.java"
    cs_src = cs.read_text(encoding="utf-8")
    if "Uni$FoliaBridge" not in cs_src:
        if "AstraMC start - universal plugin compatibility: bridge legacy" in cs_src:
            # Migrate bridge emitted by an earlier hermetic applier revision.
            start = cs_src.index(
                "    protected CraftTask handle(final CraftTask task, final long delay) { // Paper\n"
                "        // AstraMC start - universal plugin compatibility: bridge legacy"
            )
            marker = "    // AstraMC end - universal plugin compatibility\n"
            end = cs_src.index(marker, cs_src.index("private void uni$runOrSkip", start)) + len(marker)
            cs_src = cs_src[:start] + handle_new + cs_src[end:]
        else:
            assert handle_old in cs_src, "CraftScheduler handle anchor missing"
            cs_src = cs_src.replace(handle_old, handle_new, 1)
        cs.write_text(cs_src, encoding="utf-8")
        applied += 1
    else:
        skipped += 1

    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        "    final ConcurrentHashMap<Integer, CraftTask> runners = new ConcurrentHashMap<Integer, CraftTask>(); // Paper\n"
        "    /**\n"
        "     * The sync task that is currently running on the main thread.\n",
        "    final ConcurrentHashMap<Integer, CraftTask> runners = new ConcurrentHashMap<Integer, CraftTask>(); // Paper\n"
        "    // AstraMC start - universal plugin compatibility: underlying Folia ScheduledTask by task id\n"
        "    final ConcurrentHashMap<Integer, Uni$FoliaBridge> uni$bridges = new ConcurrentHashMap<Integer, Uni$FoliaBridge>();\n"
        "    // AstraMC end - universal plugin compatibility\n"
        "    /**\n"
        "     * The sync task that is currently running on the main thread.\n",
    )
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """        CraftTask task = this.runners.get(taskId);
        if (task != null) {
            task.cancel0();
        }
        task = new CraftTask(""",
        """        CraftTask task = this.runners.get(taskId);
        if (task != null) {
            // AstraMC start - cancel underlying Folia task and clean bridge maps
            this.uni$cancelFoliaTask(taskId, task);
            // AstraMC end - cancel underlying Folia task
        }
        task = new CraftTask(""",
    )
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """        for (CraftTask runner : this.runners.values()) {
            if (runner.getOwner().equals(plugin)) {
                runner.cancel0();
            }
        }
    }

    @Override
    public boolean isCurrentlyRunning(final int taskId) {""",
        """        for (CraftTask runner : this.runners.values()) {
            if (plugin.equals(runner.getOwner())) {
                // AstraMC start - cancel underlying Folia task and clean bridge maps
                this.uni$cancelFoliaTask(runner.getTaskId(), runner);
                // AstraMC end - cancel underlying Folia task
            }
        }
    }

    @Override
    public boolean isCurrentlyRunning(final int taskId) {""",
    )
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """                            if (task.getOwner().equals(plugin)) {
                                task.cancel0();
                                tasks.remove();
                                if (task.isSync()) {
                                    CraftScheduler.this.runners.remove(task.getTaskId());
                                }
                            }""",
        """                            if (plugin.equals(task.getOwner())) { // AstraMC - null-safe owner check
                                task.cancel0();
                                tasks.remove();
                                if (task.isSync()) {
                                    CraftScheduler.this.runners.remove(task.getTaskId());
                                }
                            }""",
    )
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """            if (taskPending.getTaskId() != -1 && taskPending.getOwner().equals(plugin)) {
""",
        """            if (taskPending.getTaskId() != -1 && plugin.equals(taskPending.getOwner())) { // AstraMC - null-safe owner check
""",
    )

    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """    @Override
    public List<BukkitWorker> getActiveWorkers() {
        // Paper start
        if (!isAsyncScheduler) {
            //noinspection TailRecursion
            return this.asyncScheduler.getActiveWorkers();
        }
        // Paper end
        final ArrayList<BukkitWorker> workers = new ArrayList<BukkitWorker>();""",
        """    @Override
    public List<BukkitWorker> getActiveWorkers() {
        final ArrayList<BukkitWorker> workers = new ArrayList<BukkitWorker>();
        // AstraMC start - bridged async tasks live in this scheduler's runners map
        if (!this.isAsyncScheduler) {
            workers.addAll(this.asyncScheduler.getActiveWorkers());
        }
        // AstraMC end - bridged async tasks live in this scheduler's runners map""",
    )

    edit(
        ps_dir,
        "org/bukkit/craftbukkit/scheduler/CraftScheduler.java",
        """            final io.papermc.paper.threadedregions.scheduler.ScheduledTask scheduled;
            if (this.isAsyncScheduler || !task.isSync()) {
                if (periodTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runAtFixedRate(plugin, run,
                        Math.max(1L, delayTicks * 50L), Math.max(1L, periodTicks * 50L), java.util.concurrent.TimeUnit.MILLISECONDS);
                } else if (delayTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runDelayed(plugin, run,
                        delayTicks * 50L, java.util.concurrent.TimeUnit.MILLISECONDS);
                } else {
                    scheduled = org.bukkit.Bukkit.getAsyncScheduler().runNow(plugin, run);
                }
            } else {
                if (periodTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runAtFixedRate(plugin, run,
                        Math.max(1L, delayTicks), periodTicks);
                } else if (delayTicks > 0) {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runDelayed(plugin, run, delayTicks);
                } else {
                    scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().run(plugin, run);
                }
            }
            bridge.scheduled = scheduled;""",
        """            final io.papermc.paper.threadedregions.scheduler.ScheduledTask scheduled;
            try {
                if (this.isAsyncScheduler || !task.isSync()) {
                    if (periodTicks > 0) {
                        scheduled = org.bukkit.Bukkit.getAsyncScheduler().runAtFixedRate(plugin, run,
                            Math.max(1L, delayTicks * 50L), Math.max(1L, periodTicks * 50L), java.util.concurrent.TimeUnit.MILLISECONDS);
                    } else if (delayTicks > 0) {
                        scheduled = org.bukkit.Bukkit.getAsyncScheduler().runDelayed(plugin, run,
                            delayTicks * 50L, java.util.concurrent.TimeUnit.MILLISECONDS);
                    } else {
                        scheduled = org.bukkit.Bukkit.getAsyncScheduler().runNow(plugin, run);
                    }
                } else {
                    if (periodTicks > 0) {
                        scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runAtFixedRate(plugin, run,
                            Math.max(1L, delayTicks), periodTicks);
                    } else if (delayTicks > 0) {
                        scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().runDelayed(plugin, run, delayTicks);
                    } else {
                        scheduled = org.bukkit.Bukkit.getGlobalRegionScheduler().run(plugin, run);
                    }
                }
            } catch (final RuntimeException ex) {
                // AstraMC - scheduling can reject a task racing plugin disable; never leak map entries
                this.runners.remove(task.getTaskId(), task);
                this.uni$bridges.remove(task.getTaskId(), bridge);
                throw ex;
            }
            bridge.scheduled = scheduled;""",
    )

    # SparksFly inert shell
    sparksfly_shell = '''package io.papermc.paper;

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
    sf = ps_dir / "io/papermc/paper/SparksFly.java"
    if "AstraMC start - spark removed" not in sf.read_text(encoding="utf-8"):
        sf.write_text(sparksfly_shell, encoding="utf-8")
        applied += 1
    else:
        skipped += 1

    # Exclude spark dependency in folia-server/build.gradle.kts
    bg = folia_server_dir / "build.gradle.kts"
    bg_src = bg.read_text(encoding="utf-8")
    if 'exclude(group = "me.lucko.spark")' not in bg_src:
        block = (
            '// AstraMC start - excise spark (profiler, not an optimizer; never bundled)\n'
            'configurations.all {\n'
            '    exclude(group = "me.lucko.spark")\n'
            '}\n'
            '// AstraMC end - excise spark\n\n'
        )
        anchor = "import java.time.Instant\n"
        if anchor in bg_src:
            bg_src = bg_src.replace(anchor, anchor + "\n" + block, 1)
        else:
            lines = bg_src.split("\n")
            last_imp = max((i for i, l in enumerate(lines[:40]) if l.startswith("import ")), default=-1)
            lines.insert(last_imp + 1, "\n" + block.rstrip("\n"))
            bg_src = "\n".join(lines)
        bg.write_text(bg_src, encoding="utf-8")
        applied += 1
    else:
        skipped += 1


def apply_core_optimizations(mc_dir: Path, ps_dir: Path) -> None:
    paper_api_dir = ps_dir.parents[3] / "paper-api/src/main/java"
    # 0. AstraConfig (unified core configuration) + Main.main() initialization hook
    copy_if_absent(
        SERVER_SRC / "io/papermc/astramc/AstraConfig.java",
        mc_dir / "io/papermc/astramc/AstraConfig.java",
        "AstraMC core configuration",
    )
    copy_if_absent(
        SERVER_SRC / "io/papermc/astramc/AstraDynamicManager.java",
        mc_dir / "io/papermc/astramc/AstraDynamicManager.java",
        "AstraDynamicManager",
    )
    edit(
        mc_dir,
        "net/minecraft/server/Main.java",
        "        SharedConstants.tryDetectVersion();",
        "        SharedConstants.tryDetectVersion();\n"
        "        io.papermc.astramc.AstraConfig.init(); // AstraMC - load core config",
    )

    # 1. RailOptimization: powered-rail lane batching (always-on for flat lanes)
    copy_if_absent(
        PORTS_DIR / "PoweredRailBlock.java.ported",
        mc_dir / "net/minecraft/world/level/block/PoweredRailBlock.java",
        "uni$fastUpdateState",
    )

    # 2. RailOptimization: minecart physics — speed cap multiplier (always-on)
    edit(
        mc_dir,
        "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart.java",
        """    protected double getMaxSpeed(ServerLevel level) {
        return this.behavior.getMaxSpeed(level);
    }""",
        """    protected double getMaxSpeed(ServerLevel level) {
        // AstraMC start - RailOptimization-inspired physics tuning: speed cap multiplier (always-on)
        return this.behavior.getMaxSpeed(level) * io.papermc.astramc.AstraConfig.get().rails().maxSpeedMultiplier();
        // AstraMC end - RailOptimization-inspired physics tuning
    }""",
    )

    # 3. RailOptimization: minecart physics — reduced empty-cart slowdown (opt-in, 0.0 = vanilla)
    edit(
        mc_dir,
        "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart.java",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        Vec3 vec3 = speed.multiply(slowdownFactor, 0.0, slowdownFactor);""",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        // AstraMC start - RailOptimization-inspired physics tuning (opt-in; 0.0 = vanilla)
        final double uniSlowdownFloor = io.papermc.astramc.AstraConfig.get().rails().emptySlowdownFloor();
        if (!this.isVehicle() && uniSlowdownFloor > 0.0D) {
            slowdownFactor = Math.max(slowdownFactor, uniSlowdownFloor);
        }
        // AstraMC end - RailOptimization-inspired physics tuning
        Vec3 vec3 = speed.multiply(slowdownFactor, 0.0, slowdownFactor);""",
    )

    # 4. Krypton: inline Netty FlushConsolidationHandler(256, true) at pipeline head (always-on)
    edit(
        mc_dir,
        "net/minecraft/network/Connection.java",
        """    public void configurePacketHandler(ChannelPipeline pipeline) {
        pipeline.addLast("hackfix", new ChannelOutboundHandlerAdapter() {""",
        """    public void configurePacketHandler(ChannelPipeline pipeline) {
        // AstraMC start - Krypton-inspired flush consolidation (always-on, unified into core networking)
        pipeline.addFirst("astra-flush-consolidation", new io.netty.handler.flush.FlushConsolidationHandler(256, true));
        // AstraMC end - Krypton-inspired flush consolidation
        pipeline.addLast("hackfix", new ChannelOutboundHandlerAdapter() {""",
    )

    # 5. Krypton: eager setupCompression after enqueueing set-compression packet (always-on)
    edit(
        mc_dir,
        "net/minecraft/server/network/ServerLoginPacketListenerImpl.java",
        """            if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
                this.connection
                    .send(
                        new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()),
                        PacketSendListener.thenRun(() -> this.connection.setupCompression(this.server.getCompressionThreshold(), true))
                    );
            }""",
        """            if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
                // AstraMC start - Krypton-inspired flush consolidation: compression pipeline setup
                // runs inline right after enqueueing the set-compression packet so subsequent writes
                // never bypass the compression encoder while flushes are consolidated.
                this.connection.send(new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()));
                this.connection.setupCompression(this.server.getCompressionThreshold(), true);
                // AstraMC end - Krypton-inspired flush consolidation compression ordering
            }""",
    )

    # 6. Lithium: goal selector empty-set fast paths (always-on)
    edit(
        mc_dir,
        "net/minecraft/world/entity/ai/goal/GoalSelector.java",
        """    public void tick() {
        ProfilerFiller profilerFiller = Profiler.get();
        profilerFiller.push("goalCleanup");""",
        """    public void tick() {
        // AstraMC start - Lithium-inspired empty goal set fast path
        if (this.availableGoals.isEmpty()) {
            return;
        }
        // AstraMC end - Lithium-inspired empty goal set fast path
        ProfilerFiller profilerFiller = Profiler.get();
        profilerFiller.push("goalCleanup");""",
    )
    edit(
        mc_dir,
        "net/minecraft/world/entity/ai/goal/GoalSelector.java",
        """    public void tickRunningGoals(boolean tickAllRunning) {
        ProfilerFiller profilerFiller = Profiler.get();
        profilerFiller.push("goalTick");""",
        """    public void tickRunningGoals(boolean tickAllRunning) {
        // AstraMC start - Lithium-inspired empty goal set fast path
        if (this.availableGoals.isEmpty()) {
            return;
        }
        // AstraMC end - Lithium-inspired empty goal set fast path
        ProfilerFiller profilerFiller = Profiler.get();
        profilerFiller.push("goalTick");""",
    )

    # 7. ServerCore: per-region block entity tick budget + RegionizedWorldData per-region fields
    edit(
        mc_dir,
        "net/minecraft/world/level/Level.java",
        """        for (int i = 0; i < blockEntityTickers.size(); i++) { // Paper - Disable tick limiters // Folia - regionised ticking
            TickingBlockEntity tickingBlockEntity = blockEntityTickers.get(i); // Folia - regionised ticking
            // Spigot end
            if (tickingBlockEntity.isRemoved()) {
                toRemove.add(tickingBlockEntity); // Paper - Fix MC-117075; use removeAll
            } else if (runsNormally && this.shouldTickBlocksAt(tickingBlockEntity.getPos())) {
                tickingBlockEntity.tick();
                // Paper start - rewrite chunk system
                if ((++tickedEntities & 7) == 0) {
                    ((ca.spottedleaf.moonrise.patches.chunk_system.level.ChunkSystemLevel)(Level)(Object)this).moonrise$midTickTasks();
                }
                // Paper end - rewrite chunk system
            }
        }""",
        """        // AstraMC start - ServerCore-inspired per-region block entity tick budget
        // Overloaded regions spread block entity ticks across following ticks
        // (round-robin window over the ticker list); removal checks still run
        // for every ticker every tick. budget <= 0 = unlimited.
        final int uniBeBudget = io.papermc.astramc.AstraConfig.get().blockEntities().maxTicksPerRegion();
        final boolean uniBudgeted = uniBeBudget > 0 && blockEntityTickers.size() > uniBeBudget;
        final int uniBeCursor = uniBudgeted ? regionizedWorldData.astraBeTickCursor : 0;
        final int uniBeSize = blockEntityTickers.size();
        for (int i = 0; i < uniBeSize; i++) {
            TickingBlockEntity tickingBlockEntity = blockEntityTickers.get(i);
            if (tickingBlockEntity.isRemoved()) {
                toRemove.add(tickingBlockEntity);
            } else if (runsNormally && this.shouldTickBlocksAt(tickingBlockEntity.getPos())) {
                if (!uniBudgeted) {
                    tickingBlockEntity.tick();
                    if ((++tickedEntities & 7) == 0) {
                        this.moonrise$midTickTasks();
                    }
                } else {
                    int uniRel = i - uniBeCursor;
                    if (uniRel < 0) {
                        uniRel += uniBeSize;
                    }
                    if (uniRel < uniBeBudget) {
                        tickingBlockEntity.tick();
                        if ((++tickedEntities & 7) == 0) {
                            this.moonrise$midTickTasks();
                        }
                    }
                }
            }
        }

        if (uniBudgeted) {
            regionizedWorldData.astraBeTickCursor = (uniBeCursor + uniBeBudget) % Math.max(1, uniBeSize);
        }
        // AstraMC end - ServerCore-inspired per-region block entity tick budget""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        "    public int currentPrimedTnt = 0; // Spigot",
        "    public int currentPrimedTnt = 0; // Spigot\n"
        "    public int astraBeTickCursor = 0; // AstraMC - per-region BE tick budget rotation\n"
        "    public int astraTrackerTickCounter = 0; // AstraMC - tracker sync stagger rotation",
    )

    # 8. FerriteCore: canonical shared empty property map (always-on)
    edit(
        mc_dir,
        "net/minecraft/world/level/block/state/StateHolder.java",
        """    protected final MapCodec<S> propertiesCodec;

    // Paper start - optimise blockstate property access""",
        """    protected final MapCodec<S> propertiesCodec;
    // AstraMC start - FerriteCore-inspired canonical empty property map
    // Property-less states otherwise each allocate an identical empty map at
    // registry init; share one canonical instance. Never mutated in place:
    // makeNeighbourValues copies, populateNeighbours nulls, getValues reads.
    private static final Reference2ObjectArrayMap<Property<?>, Comparable<?>> CANONICAL_EMPTY_VALUES = new Reference2ObjectArrayMap<>();
    // AstraMC end - FerriteCore-inspired canonical empty property map

    // Paper start - optimise blockstate property access""",
    )
    edit(
        mc_dir,
        "net/minecraft/world/level/block/state/StateHolder.java",
        """    protected StateHolder(O owner, Reference2ObjectArrayMap<Property<?>, Comparable<?>> values, MapCodec<S> propertiesCodec) {
        this.owner = owner;
        this.values = values;""",
        """    protected StateHolder(O owner, Reference2ObjectArrayMap<Property<?>, Comparable<?>> values, MapCodec<S> propertiesCodec) {
        this.owner = owner;
        // AstraMC start - FerriteCore-inspired canonical empty property map
        if (values.isEmpty()) {
            values = CANONICAL_EMPTY_VALUES;
        }
        // AstraMC end - FerriteCore-inspired canonical empty property map
        this.values = values;""",
    )

    # 9. VMP: tracking range multiplier + per-entity-type overrides + sync staggering
    edit(
        mc_dir,
        "net/minecraft/server/level/ChunkMap.java",
        """            EntityType<?> type = entity.getType();
            int i = type.clientTrackingRange() * 16;
            i = org.spigotmc.TrackingRange.getEntityTrackingRange(entity, i); // Spigot
            if (i != 0) {""",
        """            EntityType<?> type = entity.getType();
            int i = type.clientTrackingRange() * 16;
            i = org.spigotmc.TrackingRange.getEntityTrackingRange(entity, i); // Spigot
            // AstraMC start - VMP/entity-view-distance-inspired tracking range control
            final Integer uniRangeOverride = io.papermc.astramc.AstraConfig.get().tracking().resolved().get(type);
            if (uniRangeOverride != null) {
                i = uniRangeOverride;
            } else {
                final double uniMult = io.papermc.astramc.AstraConfig.get().tracking().rangeMultiplier();
                if (uniMult != 1.0D) {
                    i = Math.max(0, (int)Math.round(i * uniMult));
                }
            }
            // AstraMC end - VMP/entity-view-distance-inspired tracking range control
            if (i != 0) {""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/level/ChunkMap.java",
        """        for (int i = 0, len = totalEntities = trackerEntities.size(); i < len; ++i) { // Folia - region threading
            final Entity entity = trackerEntitiesRaw[i];
            final ChunkMap.TrackedEntity tracker = ((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerEntity)entity).moonrise$getTrackedEntity();
            if (tracker == null) {
                continue;
            }
            ((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerTrackedEntity)tracker).moonrise$tick(nearbyPlayers.getChunk(entity.chunkPosition())); // Folia - region threading
            if (((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerTrackedEntity)tracker).moonrise$hasPlayers()
                || ((ca.spottedleaf.moonrise.patches.chunk_system.entity.ChunkSystemEntity)entity).moonrise$getChunkStatus().isOrAfter(FullChunkStatus.ENTITY_TICKING)) {
                tracker.serverEntity.sendChanges();
            }
        }""",
        """        // AstraMC start - VMP-inspired tracker sync staggering (round-robin by entity id)
        final int uniInterval = io.papermc.astramc.AstraConfig.get().tracking().updateInterval();
        for (int i = 0, len = totalEntities = trackerEntities.size(); i < len; ++i) { // Folia - region threading
            final Entity entity = trackerEntitiesRaw[i];
            final ChunkMap.TrackedEntity tracker = ((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerEntity)entity).moonrise$getTrackedEntity();
            if (tracker == null) {
                continue;
            }
            ((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerTrackedEntity)tracker).moonrise$tick(nearbyPlayers.getChunk(entity.chunkPosition())); // Folia - region threading
            final boolean uniSend = uniInterval <= 1
                || (worldData.astraTrackerTickCounter + entity.getId()) % uniInterval == 0;
            if (uniSend && (((ca.spottedleaf.moonrise.patches.entity_tracker.EntityTrackerTrackedEntity)tracker).moonrise$hasPlayers()
                || ((ca.spottedleaf.moonrise.patches.chunk_system.entity.ChunkSystemEntity)entity).moonrise$getChunkStatus().isOrAfter(FullChunkStatus.ENTITY_TICKING))) {
                tracker.serverEntity.sendChanges();
            }
        }

        if (uniInterval > 1) {
            worldData.astraTrackerTickCounter++;
        }
        // AstraMC end - VMP-inspired tracker sync staggering""",
    )

    # 10. RecipeCooldown: per-player pacing field + silent-drop guard
    edit(
        mc_dir,
        "net/minecraft/server/network/ServerGamePacketListenerImpl.java",
        """    private final TickThrottler recipeSpamPackets = new TickThrottler(io.papermc.paper.configuration.GlobalConfiguration.get().spamLimiter.recipeSpamIncrement, io.papermc.paper.configuration.GlobalConfiguration.get().spamLimiter.recipeSpamLimit);""",
        """    private final TickThrottler recipeSpamPackets = new TickThrottler(io.papermc.paper.configuration.GlobalConfiguration.get().spamLimiter.recipeSpamIncrement, io.papermc.paper.configuration.GlobalConfiguration.get().spamLimiter.recipeSpamLimit);
    public long astraLastRecipePlaceMs = 0L; // AstraMC - RecipeCooldown-inspired per-player pacing""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/network/ServerGamePacketListenerImpl.java",
        """        PacketUtils.ensureRunningOnSameThread(packet, this, this.player.level());
        this.player.resetLastActionTime();
        if (!this.player.isSpectator() && this.player.containerMenu.containerId == packet.containerId()) {""",
        """        PacketUtils.ensureRunningOnSameThread(packet, this, this.player.level());
        // AstraMC start - RecipeCooldown-inspired minimum interval between recipe placements
        final long uniNowMs = System.nanoTime() / 1_000_000L;
        final int uniCooldown = io.papermc.astramc.AstraConfig.get().recipes().placeCooldownMs();
        if (uniCooldown > 0 && uniNowMs - this.astraLastRecipePlaceMs < uniCooldown) {
            return; // silently drop (never kick) - RecipeCooldown semantics
        }
        this.astraLastRecipePlaceMs = uniNowMs;
        // AstraMC end - RecipeCooldown-inspired minimum interval between recipe placements
        this.player.resetLastActionTime();
        if (!this.player.isSpectator() && this.player.containerMenu.containerId == packet.containerId()) {""",
    )

    # 11. SLO: per-element caches in SinglePoolElement (always-on for BlockPos.ZERO)
    edit(
        mc_dir,
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """    protected final Either<Identifier, StructureTemplate> template;
    protected final Holder<StructureProcessorList> processors;
    protected final Optional<LiquidSettings> overrideLiquidSettings;""",
        """    protected final Either<Identifier, StructureTemplate> template;
    protected final Holder<StructureProcessorList> processors;
    protected final Optional<LiquidSettings> overrideLiquidSettings;
    // AstraMC start - SLO-inspired structure assembly caches: pure memoization of
    // deterministic BlockPos.ZERO lookups (palette choice in getJigsaws is seeded
    // by Mth.getSeed(ZERO), so the result is a pure function of (template, rotation)).
    private final java.util.concurrent.ConcurrentHashMap<Rotation, BoundingBox> uni$zeroBoundingBoxCache = new java.util.concurrent.ConcurrentHashMap<>();
    private final java.util.concurrent.ConcurrentHashMap<Rotation, java.util.List<StructureTemplate.JigsawBlockInfo>> uni$zeroJigsawsCache = new java.util.concurrent.ConcurrentHashMap<>();
    // AstraMC end - SLO-inspired structure assembly caches""",
    )
    edit(
        mc_dir,
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """        List<StructureTemplate.JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
        Util.shuffle(jigsaws, random);
        sortBySelectionPriority(jigsaws);
        return jigsaws;""",
        """        // AstraMC start - SLO-inspired jigsaw block cache (always-on)
        if (pos.equals(BlockPos.ZERO)) {
            java.util.List<StructureTemplate.JigsawBlockInfo> uniBase = this.uni$zeroJigsawsCache.get(rotation);
            if (uniBase == null) {
                uniBase = this.getTemplate(structureTemplateManager).getJigsaws(BlockPos.ZERO, rotation);
                this.uni$zeroJigsawsCache.put(rotation, uniBase);
            }
            List<StructureTemplate.JigsawBlockInfo> jigsaws = new java.util.ArrayList<>(uniBase);
            Util.shuffle(jigsaws, random);
            sortBySelectionPriority(jigsaws);
            return jigsaws;
        }
        // AstraMC end - SLO-inspired jigsaw block cache
        List<StructureTemplate.JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
        Util.shuffle(jigsaws, random);
        sortBySelectionPriority(jigsaws);
        return jigsaws;""",
    )
    edit(
        mc_dir,
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """    public BoundingBox getBoundingBox(StructureTemplateManager structureTemplateManager, BlockPos pos, Rotation rotation) {
        StructureTemplate template = this.getTemplate(structureTemplateManager);
        return template.getBoundingBox(new StructurePlaceSettings().setRotation(rotation), pos);
    }""",
        """    public BoundingBox getBoundingBox(StructureTemplateManager structureTemplateManager, BlockPos pos, Rotation rotation) {
        // AstraMC start - SLO-inspired bounding box cache (always-on)
        if (pos.equals(BlockPos.ZERO)) {
            BoundingBox uniCached = this.uni$zeroBoundingBoxCache.get(rotation);
            if (uniCached == null) {
                uniCached = this.getTemplate(structureTemplateManager).getBoundingBox(new StructurePlaceSettings().setRotation(rotation), BlockPos.ZERO);
                this.uni$zeroBoundingBoxCache.put(rotation, uniCached);
            }
            return uniCached;
        }
        // AstraMC end - SLO-inspired bounding box cache
        StructureTemplate template = this.getTemplate(structureTemplateManager);
        return template.getBoundingBox(new StructurePlaceSettings().setRotation(rotation), pos);
    }""",
    )

    # 12. FastNoise: zero-alloc palette counting (always-on)
    edit(
        mc_dir,
        "net/minecraft/world/level/chunk/PalettedContainer.java",
        """    public void count(PalettedContainer.CountConsumer<T> countConsumer) {
        if (this.data.palette.getSize() == 1) {
            countConsumer.accept(this.data.palette.valueFor(0), this.data.storage.getSize());
        } else {
            Int2IntOpenHashMap map = new Int2IntOpenHashMap();
            this.data.storage.getAll(id -> map.addTo(id, 1));
            map.int2IntEntrySet().forEach(idEntry -> countConsumer.accept(this.data.palette.valueFor(idEntry.getIntKey()), idEntry.getIntValue()));
        }
    }""",
        """    public void count(PalettedContainer.CountConsumer<T> countConsumer) {
        if (this.data.palette.getSize() == 1) {
            countConsumer.accept(this.data.palette.valueFor(0), this.data.storage.getSize());
        } else {
            // AstraMC start - FastNoise-inspired zero-alloc palette counting (always-on)
            final int uniPaletteSize = this.data.palette.getSize();
            final int[] uniCounts = new int[uniPaletteSize];
            this.data.storage.getAll(id -> uniCounts[id]++);
            for (int uniId = 0; uniId < uniPaletteSize; uniId++) {
                if (uniCounts[uniId] != 0) {
                    countConsumer.accept(this.data.palette.valueFor(uniId), uniCounts[uniId]);
                }
            }
            // AstraMC end - FastNoise-inspired zero-alloc palette counting
        }
    }""",
    )

    # 13. Alternate Current redstone engine ON by default
    edit(
        ps_dir,
        "io/papermc/paper/configuration/WorldConfiguration.java",
        "        public RedstoneImplementation redstoneImplementation = RedstoneImplementation.VANILLA;",
        "        // AstraMC start - Alternate Current redstone engine by default (vanilla-parity,\n"
        "        // up to 30x lower redstone-dust MSPT); set vanilla to restore stock behavior.\n"
        "        public RedstoneImplementation redstoneImplementation = RedstoneImplementation.ALTERNATE_CURRENT;\n"
        "        // AstraMC end - Alternate Current redstone engine by default",
    )

    # 14. Calculation-based thread sizing for all Folia/Moonrise/Netty/chat/async pools
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegions.java",
        """    private static int getTickThreads(final GlobalConfiguration.ThreadedRegions config) {
        int tickThreads;
        if (config.threads <= 0) {
            tickThreads = OSNuma.getNativeInstance().getTotalCores() / 2;
            if (tickThreads <= 4) {
                tickThreads = 1;
            } else {
                tickThreads =  tickThreads / 4;
            }
        } else {
            tickThreads = config.threads;
        }

        return tickThreads;
    }""",
        """    private static int getTickThreads(final GlobalConfiguration.ThreadedRegions config) {
        // AstraMC start - calculation-based tick thread sizing
        // Defaults to all logical processors (computed in AstraConfig);
        // config/astramc.yml threading.tick-threads pins it explicitly.
        return io.papermc.astramc.AstraConfig.get().threading().tickThreads(config.threads);
        // AstraMC end - calculation-based tick thread sizing
    }""",
    )
    edit(
        ps_dir,
        "ca/spottedleaf/moonrise/common/util/MoonriseCommon.java",
        """        int workerThreads = configWorkerThreads;

        if (workerThreads <= 0) {
            workerThreads = defaultWorkerThreads;
        }

        final int ioThreads = Math.max(1, configIoThreads);""",
        """        // AstraMC start - calculation-based Moonrise worker sizing
        final io.papermc.astramc.AstraConfig.Threading astraThreading = io.papermc.astramc.AstraConfig.get().threading();
        int workerThreads = astraThreading.workerThreads(configWorkerThreads);
        final int ioThreads = Math.max(1, astraThreading.ioThreads(configIoThreads));
        // AstraMC end - calculation-based Moonrise worker sizing""",
    )
    edit(
        ps_dir,
        "io/papermc/paper/threadedregions/scheduler/FoliaAsyncScheduler.java",
        "    private final Executor executors = new ThreadPoolExecutor(Math.max(4, Runtime.getRuntime().availableProcessors() / 2), Integer.MAX_VALUE,",
        "    // AstraMC start - calculation-based async scheduler sizing\n"
        "    private final Executor executors = new ThreadPoolExecutor(io.papermc.astramc.AstraConfig.get().threading().asyncThreads(), Integer.MAX_VALUE,\n"
        "    // AstraMC end - calculation-based async scheduler sizing",
    )
    edit(
        ps_dir,
        "org/spigotmc/SpigotConfig.java",
        """    private static void nettyThreads() {
        int count = SpigotConfig.getInt("settings.netty-threads", 4);
        System.setProperty("io.netty.eventLoopThreads", Integer.toString(count));""",
        """    private static void nettyThreads() {
        // AstraMC start - calculation-based Netty event loop sizing
        int count = io.papermc.astramc.AstraConfig.get().threading().nettyThreads();
        System.setProperty("io.netty.eventLoopThreads", Integer.toString(count));
        // AstraMC end - calculation-based Netty event loop sizing""",
    )
    edit(
        ps_dir,
        "io/papermc/paper/configuration/GlobalConfiguration.java",
        """                int _chatExecutorMaxSize = (this.chatExecutorMaxSize <= 0) ? Integer.MAX_VALUE : this.chatExecutorMaxSize; // This is somewhat dumb, but, this is the default, do we cap this?;
                int _chatExecutorCoreSize = Math.max(this.chatExecutorCoreSize, 0);""",
        """                // AstraMC start - calculation-based chat executor sizing
                final io.papermc.astramc.AstraConfig.Threading astraThreading = io.papermc.astramc.AstraConfig.get().threading();
                int _chatExecutorCoreSize = astraThreading.chatCoreThreads(this.chatExecutorCoreSize);
                int _chatExecutorMaxSize = astraThreading.chatMaxThreads(this.chatExecutorMaxSize, _chatExecutorCoreSize);
                // AstraMC end - calculation-based chat executor sizing""",
    )

    # 15. ServerCore-style dynamic feedback: global tick hook + real region tick sampler
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedServer.java",
        """        ++this.tickCount;
        // expire invalid click command callbacks""",
        """        ++this.tickCount;
        io.papermc.astramc.AstraDynamicManager.tick(this.tickCount); // AstraMC - ServerCore-style dynamic ladder
        // expire invalid click command callbacks""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegionScheduler.java",
        """            synchronized (this) {
                this.currentTickData = null;
                this.currentTickingThread = null;
                this.tickTimes5s.addDataFrom(time);""",
        """            synchronized (this) {
                this.astraCurrentTickActive = false; // AstraMC - lazy in-progress tick data
                this.currentTickingThread = null;
                // AstraMC start - feed dynamic ladder with real region tick durations
                io.papermc.astramc.AstraDynamicManager.recordTick(time.tickLength() + time.intermediateTaskExecutionTime());
                // AstraMC end - feed dynamic ladder with real region tick durations
                this.tickTimes5s.addDataFrom(time);""",
    )

    # 16. Deep Folia scheduler/region hot-path work: cached scheduler snapshots & COW player iteration
    edit(
        ps_dir,
        "io/papermc/paper/threadedregions/EntityScheduler.java",
        """    public static final class EntitySchedulerTickList {

        private static final EntityScheduler[] ENTITY_SCHEDULER_ARRAY = new EntityScheduler[0];

        private final ReferenceList<EntityScheduler> entitySchedulers = new ReferenceList<>(ENTITY_SCHEDULER_ARRAY);

        public boolean add(final EntityScheduler scheduler) {
            synchronized (this) {
                return this.entitySchedulers.add(scheduler);
            }
        }

        public void remove(final EntityScheduler scheduler) {
            synchronized (this) {
                this.entitySchedulers.remove(scheduler);
            }
        }

        public EntityScheduler[] getAllSchedulers() {
            EntityScheduler[] ret = new EntityScheduler[this.entitySchedulers.size()];
            synchronized (this) {
                if (ret.length != this.entitySchedulers.size()) {
                    ret = new EntityScheduler[this.entitySchedulers.size()];
                }
                System.arraycopy(this.entitySchedulers.getRawDataUnchecked(), 0, ret, 0, this.entitySchedulers.size());
                return ret;
            }
        }
    }""",
        """    public static final class EntitySchedulerTickList {

        private static final EntityScheduler[] ENTITY_SCHEDULER_ARRAY = new EntityScheduler[0];

        private final ReferenceList<EntityScheduler> entitySchedulers = new ReferenceList<>(ENTITY_SCHEDULER_ARRAY);
        // AstraMC start - cache region scheduler snapshot across ticks (invalidated on add/remove)
        private volatile EntityScheduler[] astraSnapshot = ENTITY_SCHEDULER_ARRAY;
        private volatile boolean astraSnapshotDirty = true;
        // AstraMC end - cache region scheduler snapshot across ticks

        public boolean add(final EntityScheduler scheduler) {
            synchronized (this) {
                final boolean ret = this.entitySchedulers.add(scheduler);
                this.astraSnapshotDirty = true;
                return ret;
            }
        }

        public void remove(final EntityScheduler scheduler) {
            synchronized (this) {
                this.entitySchedulers.remove(scheduler);
                this.astraSnapshotDirty = true;
            }
        }

        public EntityScheduler[] getAllSchedulers() {
            // AstraMC start - allocation-free tick path when membership unchanged
            if (!this.astraSnapshotDirty) {
                return this.astraSnapshot;
            }
            synchronized (this) {
                if (!this.astraSnapshotDirty) {
                    return this.astraSnapshot;
                }
                final int size = this.entitySchedulers.size();
                final EntityScheduler[] ret = size == 0 ? ENTITY_SCHEDULER_ARRAY : new EntityScheduler[size];
                if (size != 0) {
                    System.arraycopy(this.entitySchedulers.getRawDataUnchecked(), 0, ret, 0, size);
                }
                this.astraSnapshot = ret;
                this.astraSnapshotDirty = false;
                return ret;
            }
            // AstraMC end - allocation-free tick path when membership unchanged
        }
    }""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/MinecraftServer.java",
        """            // run all player packets
            for (ServerPlayer player : new java.util.ArrayList<>(region.world.getCurrentWorldData().getLocalPlayers())) {
                PacketProcessor packetProcessor = ((org.bukkit.craftbukkit.entity.CraftPlayer)player.getBukkitEntity()).packetProcessor;
                while (ca.spottedleaf.moonrise.common.util.TickThread.isTickThreadFor(player) && packetProcessor.executeSinglePacket());
            }""",
        """            // run all player packets
            // AstraMC start - COW snapshot iteration removes per-tick ArrayList copy
            for (ServerPlayer player : region.world.getCurrentWorldData().getLocalPlayers()) {
                PacketProcessor packetProcessor = ((org.bukkit.craftbukkit.entity.CraftPlayer)player.getBukkitEntity()).packetProcessor;
                while (ca.spottedleaf.moonrise.common.util.TickThread.isTickThreadFor(player) && packetProcessor.executeSinglePacket());
            }
            // AstraMC end - COW snapshot iteration removes per-tick ArrayList copy""",
    )

    # 18. Deep Folia runtime hot-path work: zero-alloc connection ticks, listener-version cache,
    # lazy in-progress tick data, and reusable task metadata
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedServer.java",
        """    private final CopyOnWriteArrayList<ServerLevel> worlds = new CopyOnWriteArrayList<>();
    private final CopyOnWriteArrayList<Connection> connections = new CopyOnWriteArrayList<>();""",
        """    private final CopyOnWriteArrayList<ServerLevel> worlds = new CopyOnWriteArrayList<>();
    private final CopyOnWriteArrayList<Connection> connections = new CopyOnWriteArrayList<>();
    // AstraMC start - reusable connection tick snapshot (global tick thread only)
    private final ArrayList<Connection> astraConnectionTickScratch = new ArrayList<>();
    // AstraMC end - reusable connection tick snapshot""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedServer.java",
        """    private void tickConnections() {
        final List<Connection> connections = new ArrayList<>(this.connections);
        Collections.shuffle(connections); // shuffle to prevent people from "gaming" the server by re-logging
        for (final Connection conn : connections) {""",
        """    private void tickConnections() {
        // AstraMC start - reuse snapshot buffer instead of allocating every global tick
        if (this.connections.isEmpty()) {
            return;
        }
        final List<Connection> connections = this.astraConnectionTickScratch;
        connections.clear();
        connections.addAll(this.connections);
        Collections.shuffle(connections); // shuffle to prevent people from "gaming" the server by re-logging
        for (int astraIndex = 0, astraSize = connections.size(); astraIndex < astraSize; astraIndex++) {
            final Connection conn = connections.get(astraIndex);""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        """    // connections
    public final List<Connection> connections = new ArrayList<>();""",
        """    // connections
    public final List<Connection> connections = new ArrayList<>();
    // AstraMC start - reusable connection tick snapshot (owning region tick thread only)
    private final ArrayList<Connection> astraConnectionTickScratch = new ArrayList<>();
    // AstraMC end - reusable connection tick snapshot""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        """    public boolean hasPhysicsEvent = true; // Paper
    public boolean hasEntityMoveEvent = false; // Paper""",
        """    public boolean hasPhysicsEvent = true; // Paper
    public boolean hasEntityMoveEvent = false; // Paper
    // AstraMC start - HandlerList membership version cache for per-tick event-presence flags
    private long astraListenerVersion = Long.MIN_VALUE;
    private boolean astraHasInventoryMoveItemEvent = false;
    // AstraMC end - HandlerList membership version cache""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        """    public void updateTickData() {
        this.tickData = this.world.tickData;
        this.hasPhysicsEvent = org.bukkit.event.block.BlockPhysicsEvent.getHandlerList().getRegisteredListeners().length > 0; // Paper - BlockPhysicsEvent
        this.hasEntityMoveEvent = io.papermc.paper.event.entity.EntityMoveEvent.getHandlerList().getRegisteredListeners().length > 0; // Paper - Add EntityMoveEvent
        this.skipHopperEvents = this.world.paperConfig().hopper.disableMoveEvent || org.bukkit.event.inventory.InventoryMoveItemEvent.getHandlerList().getRegisteredListeners().length == 0; // Paper - Perf: Optimize Hoppers
        // always subtract from server init so that the tick starts at zero, allowing us to cast to int without much worry
        this.lagCompensationTick = (System.nanoTime() - MinecraftServer.SERVER_INIT) / TickRegionScheduler.TIME_BETWEEN_TICKS;
    }""",
        """    public void updateTickData() {
        this.tickData = this.world.tickData;
        // AstraMC start - only re-read handler lists when listener membership changed
        final long astraVersion = org.bukkit.event.HandlerList.getListenerVersion();
        if (astraVersion != this.astraListenerVersion) {
            this.astraListenerVersion = astraVersion;
            this.hasPhysicsEvent = org.bukkit.event.block.BlockPhysicsEvent.getHandlerList().getRegisteredListeners().length > 0; // Paper - BlockPhysicsEvent
            this.hasEntityMoveEvent = io.papermc.paper.event.entity.EntityMoveEvent.getHandlerList().getRegisteredListeners().length > 0; // Paper - Add EntityMoveEvent
            this.astraHasInventoryMoveItemEvent = org.bukkit.event.inventory.InventoryMoveItemEvent.getHandlerList().getRegisteredListeners().length > 0;
        }
        this.skipHopperEvents = this.world.paperConfig().hopper.disableMoveEvent || !this.astraHasInventoryMoveItemEvent; // Paper - Perf: Optimize Hoppers
        // AstraMC end - only re-read handler lists when listener membership changed
        // always subtract from server init so that the tick starts at zero, allowing us to cast to int without much worry
        this.lagCompensationTick = (System.nanoTime() - MinecraftServer.SERVER_INIT) / TickRegionScheduler.TIME_BETWEEN_TICKS;
    }""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        """    public void tickConnections() {
        final List<Connection> connections = new ArrayList<>(this.connections);
        Collections.shuffle(connections);
        for (final Connection conn : connections) {""",
        """    public void tickConnections() {
        // AstraMC start - reuse snapshot buffer instead of allocating every region tick
        if (this.connections.isEmpty()) {
            return;
        }
        final List<Connection> connections = this.astraConnectionTickScratch;
        connections.clear();
        connections.addAll(this.connections);
        Collections.shuffle(connections);
        for (int astraIndex = 0, astraSize = connections.size(); astraIndex < astraSize; astraIndex++) {
            final Connection conn = connections.get(astraIndex);""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """    private static final java.util.Set<String> EVENT_TYPES = java.util.concurrent.ConcurrentHashMap.newKeySet();""",
        """    private static final java.util.Set<String> EVENT_TYPES = java.util.concurrent.ConcurrentHashMap.newKeySet();

    // AstraMC start - global listener membership version for cached event-presence checks
    private static final java.util.concurrent.atomic.AtomicLong LISTENER_VERSION = new java.util.concurrent.atomic.AtomicLong();
    public static long getListenerVersion() {
        return LISTENER_VERSION.get();
    }
    private static void bumpListenerVersion() {
        LISTENER_VERSION.incrementAndGet();
    }
    // AstraMC end - global listener membership version""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """                synchronized (h) {
                    for (List<RegisteredListener> list : h.handlerslots.values()) {
                        list.clear();
                    }
                    h.handlers = null;
                }
            }
        }
    }""",
        """                synchronized (h) {
                    for (List<RegisteredListener> list : h.handlerslots.values()) {
                        list.clear();
                    }
                    h.handlers = null;
                }
            }
        }
        bumpListenerVersion(); // AstraMC - cached event-presence flags refresh
    }""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """        handlers = null;
        handlerslots.get(listener.getPriority()).add(listener);
    }""",
        """        handlers = null;
        handlerslots.get(listener.getPriority()).add(listener);
        bumpListenerVersion(); // AstraMC - cached event-presence flags refresh
    }""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """    public synchronized void unregister(@NotNull RegisteredListener listener) {
        if (handlerslots.get(listener.getPriority()).remove(listener)) {
            handlers = null;
        }
    }""",
        """    public synchronized void unregister(@NotNull RegisteredListener listener) {
        if (handlerslots.get(listener.getPriority()).remove(listener)) {
            handlers = null;
            bumpListenerVersion(); // AstraMC - cached event-presence flags refresh
        }
    }""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """        if (changed) handlers = null;
    }

    /**
     * Remove a specific listener from this handler
     *
     * @param listener listener to remove
     */""",
        """        if (changed) {
            handlers = null;
            bumpListenerVersion(); // AstraMC - cached event-presence flags refresh
        }
    }

    /**
     * Remove a specific listener from this handler
     *
     * @param listener listener to remove
     */""",
    )
    edit(
        paper_api_dir,
        "org/bukkit/event/HandlerList.java",
        """        if (changed) handlers = null;
    }

    /**
     * Bake HashMap and ArrayLists to 2d array - does nothing if not necessary
     */""",
        """        if (changed) {
            handlers = null;
            bumpListenerVersion(); // AstraMC - cached event-presence flags refresh
        }
    }

    /**
     * Bake HashMap and ArrayLists to 2d array - does nothing if not necessary
     */""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegionScheduler.java",
        """        protected TickTime currentTickData;""",
        """        // AstraMC start - in-progress tick kept as primitives; TickTime allocated only for reports/finished ticks
        protected boolean astraCurrentTickActive;
        protected long astraCurrentPrevTickStart;
        protected long astraCurrentScheduledStart;
        protected long astraCurrentTickStart;
        protected long astraCurrentTickStartCPU;
        // AstraMC end - lazy in-progress tick data""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegionScheduler.java",
        """                this.currentTickData = new TickTime(
                    lastTickStart, scheduledStart, tickStart, cpuStart,
                    TimeUtil.DEADLINE_NOT_SET, TimeUtil.DEADLINE_NOT_SET,
                    intermediateTaskTime, intermediateTaskTimeCPU,
                    MEASURE_CPU_TIME
                );
                this.currentTickingThread = Thread.currentThread();""",
        """                // AstraMC start - lazy in-progress TickTime allocation
                this.astraCurrentTickActive = true;
                this.astraCurrentPrevTickStart = lastTickStart;
                this.astraCurrentScheduledStart = scheduledStart;
                this.astraCurrentTickStart = tickStart;
                this.astraCurrentTickStartCPU = cpuStart;
                // AstraMC end - lazy in-progress TickTime allocation
                this.currentTickingThread = Thread.currentThread();""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegionScheduler.java",
        """            synchronized (this) {
                this.currentTickData = null;
                this.currentTickingThread = null;""",
        """            synchronized (this) {
                this.astraCurrentTickActive = false; // AstraMC - lazy in-progress tick data
                this.currentTickingThread = null;""",
    )
    edit(
        mc_dir,
        "io/papermc/paper/threadedregions/TickRegionScheduler.java",
        """        private TickTime adjustCurrentTickData(final long tickEnd) {
            final TickTime currentTickData = this.currentTickData;
            if (currentTickData == null) {
                return null;
            }

            final long cpuEnd = MEASURE_CPU_TIME ? THREAD_MX_BEAN.getThreadCpuTime(this.currentTickingThread.threadId()) : 0L;

            return new TickTime(
                currentTickData.previousTickStart(), currentTickData.scheduledTickStart(),
                currentTickData.tickStart(), currentTickData.tickStartCPU(),
                tickEnd, cpuEnd, 0L, 0L, // TODO
                MEASURE_CPU_TIME
            );
        }""",
        """        private TickTime adjustCurrentTickData(final long tickEnd) {
            // AstraMC start - materialize in-progress TickTime only when a report is requested
            if (!this.astraCurrentTickActive) {
                return null;
            }

            final long cpuEnd = MEASURE_CPU_TIME ? THREAD_MX_BEAN.getThreadCpuTime(this.currentTickingThread.threadId()) : 0L;

            return new TickTime(
                this.astraCurrentPrevTickStart, this.astraCurrentScheduledStart,
                this.astraCurrentTickStart, this.astraCurrentTickStartCPU,
                tickEnd, cpuEnd, 0L, 0L, // TODO
                MEASURE_CPU_TIME
            );
            // AstraMC end - materialize in-progress TickTime only when a report is requested
        }""",
    )

    # 18b. More hot-path work: empty-region/connection fast paths, no-listener tick event skip,
    # and on-demand time packet allocation
    edit(
        mc_dir,
        "net/minecraft/server/MinecraftServer.java",
        """        this.server.spark.tickStart(); // Paper - spark
        new com.destroystokyo.paper.event.server.ServerTickStartEvent((int)region.getCurrentTick()).callEvent(); // Paper - Server Tick Events // Folia - region threading""",
        """        this.server.spark.tickStart(); // Paper - spark
        // AstraMC start - skip per-region tick event allocation when nobody is listening
        if (com.destroystokyo.paper.event.server.ServerTickStartEvent.getHandlerList().getRegisteredListeners().length != 0) {
            new com.destroystokyo.paper.event.server.ServerTickStartEvent((int)region.getCurrentTick()).callEvent(); // Paper - Server Tick Events // Folia - region threading
        }
        // AstraMC end - skip per-region tick event allocation when nobody is listening""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/MinecraftServer.java",
        """        long endTime = System.nanoTime();
        long remaining = scheduledEnd - endTime; // Folia - region ticking
        new com.destroystokyo.paper.event.server.ServerTickEndEvent((int)io.papermc.paper.threadedregions.RegionizedServer.getCurrentTick(), ((double)(endTime - startTime) / 1000000D), remaining).callEvent(); // Folia - region ticking
        // Paper end - Server Tick Events""",
        """        long endTime = System.nanoTime();
        long remaining = scheduledEnd - endTime; // Folia - region ticking
        // AstraMC start - skip per-region tick event allocation when nobody is listening
        if (com.destroystokyo.paper.event.server.ServerTickEndEvent.getHandlerList().getRegisteredListeners().length != 0) {
            new com.destroystokyo.paper.event.server.ServerTickEndEvent((int)io.papermc.paper.threadedregions.RegionizedServer.getCurrentTick(), ((double)(endTime - startTime) / 1000000D), remaining).callEvent(); // Folia - region ticking
        }
        // AstraMC end - skip per-region tick event allocation when nobody is listening
        // Paper end - Server Tick Events""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/MinecraftServer.java",
        """            final boolean doDaylight = level.getGameRules().get(GameRules.ADVANCE_TIME);
            final long dayTime = level.getDayTime();
            long worldTime = level.getGameTime();
            final ClientboundSetTimePacket worldPacket = new ClientboundSetTimePacket(worldTime, dayTime, doDaylight);
            for (Player entityhuman : level.getLocalPlayers()) { // Folia - region threading
                if (!(entityhuman instanceof ServerPlayer) || (io.papermc.paper.threadedregions.RegionizedServer.getCurrentTick() + entityhuman.getId()) % 20 != 0) { // Folia - region threading
                    continue;
                }
                ServerPlayer entityplayer = (ServerPlayer) entityhuman;
                long playerTime = entityplayer.getPlayerTime();
                boolean relativeTime = entityplayer.relativeTime;
                ClientboundSetTimePacket packet = ((relativeTime || !doDaylight) && playerTime == dayTime) ? worldPacket :
                    new ClientboundSetTimePacket(worldTime, playerTime, relativeTime && doDaylight);""",
        """            final boolean doDaylight = level.getGameRules().get(GameRules.ADVANCE_TIME);
            final long dayTime = level.getDayTime();
            long worldTime = level.getGameTime();
            // AstraMC start - build time packets only for players actually receiving them
            for (Player entityhuman : level.getLocalPlayers()) { // Folia - region threading
                if (!(entityhuman instanceof ServerPlayer) || (io.papermc.paper.threadedregions.RegionizedServer.getCurrentTick() + entityhuman.getId()) % 20 != 0) { // Folia - region threading
                    continue;
                }
                ServerPlayer entityplayer = (ServerPlayer) entityhuman;
                long playerTime = entityplayer.getPlayerTime();
                boolean relativeTime = entityplayer.relativeTime;
                ClientboundSetTimePacket packet = ((relativeTime || !doDaylight) && playerTime == dayTime) ? new ClientboundSetTimePacket(worldTime, dayTime, doDaylight) :
                    new ClientboundSetTimePacket(worldTime, playerTime, relativeTime && doDaylight);""",
    )

    # 17. Universal plugin compatibility: legacy synchronous teleport bridge
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/entity/CraftEntity.java",
        """    protected boolean teleport0(Location location, TeleportCause cause, TeleportFlag... flags) {
        // Folia start - region threading
        if (true) {
            throw new UnsupportedOperationException("Must use teleportAsync while in region threading");
        }
        // Folia end - region threading
        Entity entity = this.getHandle();
        if (!entity.isAlive() || !entity.valid) {
            return false;
        }

        final Set<net.minecraft.world.entity.Relative> relativeFlags = EnumSet.noneOf(net.minecraft.world.entity.Relative.class);
        for (final TeleportFlag flag : flags) {
            if (flag instanceof TeleportFlag.Relative relativeFlag) {
                relativeFlags.add(deltaRelativeToNMS(relativeFlag));
            }
        }

        return this.entity.teleport(new TeleportTransition(
            ((CraftWorld) location.getWorld()).getHandle(),
            CraftLocation.toVec3(location),
            Vec3.ZERO,
            location.getYaw(),
            location.getPitch(),
            relativeFlags,
            TeleportTransition.DO_NOTHING,
            cause
        )) != null;
    }""",
        """    protected boolean teleport0(Location location, TeleportCause cause, TeleportFlag... flags) {
        // AstraMC start - universal plugin compatibility: legacy synchronous teleport
        // is routed through Folia's region-aware async teleport. On the owning region
        // the region-local path completes synchronously; off-region the request is
        // scheduled on the entity's scheduler instead of throwing.
        Entity entity = this.getHandle();
        if (!entity.isAlive() || !entity.valid) {
            return false;
        }

        if (!org.bukkit.Bukkit.isOwnedByCurrentRegion(this)) {
            try {
                this.teleportAsync(location, cause, flags);
                return true;
            } catch (final RuntimeException ex) {
                return false;
            }
        }

        final Set<net.minecraft.world.entity.Relative> relativeFlags = EnumSet.noneOf(net.minecraft.world.entity.Relative.class);
        for (final TeleportFlag flag : flags) {
            if (flag instanceof TeleportFlag.Relative relativeFlag) {
                relativeFlags.add(deltaRelativeToNMS(relativeFlag));
            }
        }

        final TeleportTransition transition = new TeleportTransition(
            ((CraftWorld) location.getWorld()).getHandle(),
            CraftLocation.toVec3(location),
            Vec3.ZERO,
            location.getYaw(),
            location.getPitch(),
            relativeFlags,
            TeleportTransition.DO_NOTHING,
            cause
        );
        return entity.teleportAsync(
            transition,
            Entity.TELEPORT_FLAG_LOAD_CHUNK | Entity.TELEPORT_FLAG_TELEPORT_PASSENGERS,
            null
        );
        // AstraMC end - universal plugin compatibility
    }""",
    )
    edit(
        ps_dir,
        "org/bukkit/craftbukkit/entity/CraftPlayer.java",
        """    protected boolean teleport0(Location location, org.bukkit.event.player.PlayerTeleportEvent.TeleportCause cause, io.papermc.paper.entity.TeleportFlag... flags) {
        // Folia start - region threading
        if (true) {
            throw new UnsupportedOperationException("Must use teleportAsync while in region threading");
        }
        // Folia end - region threading
        if (this.getHandle().connection == null) {""",
        """    protected boolean teleport0(Location location, org.bukkit.event.player.PlayerTeleportEvent.TeleportCause cause, io.papermc.paper.entity.TeleportFlag... flags) {
        // AstraMC start - universal plugin compatibility: legacy sync player teleport off owning region
        if (!org.bukkit.Bukkit.isOwnedByCurrentRegion(this)) {
            try {
                this.teleportAsync(location, cause, flags);
                return true;
            } catch (final RuntimeException ex) {
                return false;
            }
        }
        // AstraMC end - universal plugin compatibility
        if (this.getHandle().connection == null) {""",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply AstraMC patches to a materialized Folia tree.")
    parser.add_argument(
        "--fork-dir",
        default=os.environ.get("ASTRA_FORK_DIR", str(REPO_ROOT / "server-fork" / "Folia")),
        help="Path to the Folia fork checkout (default: <repo>/server-fork/Folia)",
    )
    args = parser.parse_args()

    fork_dir = Path(args.fork_dir).resolve()
    mc_dir = fork_dir / "folia-server/src/minecraft/java"
    ps_dir = fork_dir / "paper-server/src/main/java"
    folia_server_dir = fork_dir / "folia-server"

    if not mc_dir.is_dir() or not ps_dir.is_dir():
        sys.exit(f"Materialized Folia source trees not found under {fork_dir} (run ./gradlew applyAllPatches first)")

    purge_duplicate_sources(mc_dir, ps_dir)
    apply_compat(ps_dir, folia_server_dir)
    apply_core_optimizations(mc_dir, ps_dir)

    print(f"AstraMC apply complete: {applied} applied, {skipped} already present")


if __name__ == "__main__":
    main()
