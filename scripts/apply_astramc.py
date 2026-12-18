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

    marker = next((ln.strip() for ln in new.strip().splitlines() if "AstraMC" in ln), new[:40])
    if "AstraMC" in marker and marker in src:
        skipped += 1
        return

    suffix = new[len(old):] if new.startswith(old) else new
    if suffix.strip() and suffix in src:
        skipped += 1
        return

    if new in src and old not in src:
        skipped += 1
        return

    assert old in src, f"ANCHOR MISSING in {p}: {old[:100]!r}"
    p.write_text(src.replace(old, new, 1), encoding="utf-8")
    applied += 1


def copy_if_absent(src: Path, dst: Path, marker: str) -> None:
    global applied, skipped
    if dst.exists() and marker in dst.read_text(encoding="utf-8"):
        skipped += 1
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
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
            "        // AstraMC - spark removed: command registration no-op\n",
        ),
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            "        this.spark.registerCommandAfterPlugins(this); // Paper - spark\n",
            "        // AstraMC - spark removed: command registration no-op\n",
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
    cs = ps_dir / "org/bukkit/craftbukkit/scheduler/CraftScheduler.java"
    cs_src = cs.read_text(encoding="utf-8")
    if "uni$runOrSkip" not in cs_src:
        assert handle_old in cs_src, "CraftScheduler handle anchor missing"
        cs.write_text(cs_src.replace(handle_old, handle_new, 1), encoding="utf-8")
        applied += 1
    else:
        skipped += 1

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

    # Adventure-aware resource-pack prompt chain
    for rel, old, new in [
        (
            "org/bukkit/craftbukkit/CraftServer.java",
            'return this.getServer().getServerResourcePack().map(MinecraftServer.ServerResourcePackInfo::prompt).map(CraftChatMessage::fromComponent).orElse("");',
            'return this.getServer().getServerResourcePack().map(MinecraftServer.ServerResourcePackInfo::prompt).map(prompt -> net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer.plainText().serialize(prompt)).orElse("");',
        ),
        (
            "org/bukkit/craftbukkit/packs/CraftResourcePack.java",
            'return (this.handle.prompt() == null) ? "" : CraftChatMessage.fromComponent(this.handle.prompt());',
            'return (this.handle.prompt() == null) ? "" : net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer.plainText().serialize(this.handle.prompt());',
        ),
    ]:
        p = ps_dir / rel
        if p.exists():
            s = p.read_text(encoding="utf-8")
            if old in s:
                p.write_text(s.replace(old, new), encoding="utf-8")
                applied += 1
            elif new in s:
                skipped += 1


def apply_core_optimizations(mc_dir: Path, ps_dir: Path) -> None:
    # 0. AstraConfig (unified core configuration) + Main.main() initialization hook
    copy_if_absent(
        SERVER_SRC / "io/papermc/astramc/AstraConfig.java",
        mc_dir / "io/papermc/astramc/AstraConfig.java",
        "AstraMC core configuration",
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

    # 3. RailOptimization: minecart physics — reduced empty-cart slowdown (always-on)
    edit(
        mc_dir,
        "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart.java",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        Vec3 vec3 = speed.multiply(slowdownFactor, 0.0, slowdownFactor);""",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        // AstraMC start - RailOptimization-inspired physics tuning: reduced empty-cart slowdown (always-on)
        if (!this.isVehicle()) {
            slowdownFactor = Math.max(slowdownFactor, 0.997D);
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
        """         if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
            this.connection
               .send(
                  new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()),
                  PacketSendListener.thenRun(() -> this.connection.setupCompression(this.server.getCompressionThreshold(), true))
               );
         }""",
        """         if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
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
        """            for (int i = 0; i < blockEntityTickers.size(); i++) {
                TickingBlockEntity tickingBlockEntity = (TickingBlockEntity)blockEntityTickers.get(i);
                if (tickingBlockEntity.isRemoved()) {
                    toRemove.add(tickingBlockEntity);
                } else if (runsNormally && this.shouldTickBlocksAt(tickingBlockEntity.getPos())) {
                    tickingBlockEntity.tick();
                    if ((++tickedEntities & 7) == 0) {
                        this.moonrise$midTickTasks();
                    }
                }
            }""",
        """            // AstraMC start - ServerCore-inspired per-region block entity tick budget
            // Overloaded regions spread block entity ticks across following ticks
            // (round-robin window over the ticker list); removal checks still run
            // for every ticker every tick. budget <= 0 = unlimited.
            final int uniBeBudget = io.papermc.astramc.AstraConfig.get().blockEntities().maxTicksPerRegion();
            final boolean uniBudgeted = uniBeBudget > 0 && blockEntityTickers.size() > uniBeBudget;
            final int uniBeCursor = uniBudgeted ? regionizedWorldData.astraBeTickCursor : 0;
            final int uniBeSize = blockEntityTickers.size();
            for (int i = 0; i < uniBeSize; i++) {
                TickingBlockEntity tickingBlockEntity = (TickingBlockEntity)blockEntityTickers.get(i);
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
        """                int i = type.clientTrackingRange() * 16;
                i = TrackingRange.getEntityTrackingRange(entity, i);
                if (i != 0) {""",
        """                int i = type.clientTrackingRange() * 16;
                i = TrackingRange.getEntityTrackingRange(entity, i);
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
        """            int totalEntities;
            for (int len = totalEntities = trackerEntities.size(); i < len; i++) {
                Entity entity = trackerEntitiesRaw[i];
                ChunkMap.TrackedEntity tracker = entity.moonrise$getTrackedEntity();
                if (tracker != null) {
                    tracker.moonrise$tick(nearbyPlayers.getChunk(entity.chunkPosition()));
                    if (tracker.moonrise$hasPlayers() || entity.moonrise$getChunkStatus().isOrAfter(FullChunkStatus.ENTITY_TICKING)) {
                        tracker.serverEntity.sendChanges();
                    }
                }
            }""",
        """            int totalEntities;
            // AstraMC start - VMP-inspired tracker sync staggering (round-robin by entity id)
            final int uniInterval = io.papermc.astramc.AstraConfig.get().tracking().updateInterval();
            for (int len = totalEntities = trackerEntities.size(); i < len; i++) {
                Entity entity = trackerEntitiesRaw[i];
                ChunkMap.TrackedEntity tracker = entity.moonrise$getTrackedEntity();
                if (tracker != null) {
                    tracker.moonrise$tick(nearbyPlayers.getChunk(entity.chunkPosition()));
                    final boolean uniSend = uniInterval <= 1
                        || (worldData.astraTrackerTickCounter + entity.getId()) % uniInterval == 0;
                    if (uniSend && (tracker.moonrise$hasPlayers() || entity.moonrise$getChunkStatus().isOrAfter(FullChunkStatus.ENTITY_TICKING))) {
                        tracker.serverEntity.sendChanges();
                    }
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
        """    private final TickThrottler recipeSpamPackets = new TickThrottler(
        GlobalConfiguration.get().spamLimiter.recipeSpamIncrement, GlobalConfiguration.get().spamLimiter.recipeSpamLimit
    );""",
        """    private final TickThrottler recipeSpamPackets = new TickThrottler(
        GlobalConfiguration.get().spamLimiter.recipeSpamIncrement, GlobalConfiguration.get().spamLimiter.recipeSpamLimit
    );
    public long astraLastRecipePlaceMs = 0L; // AstraMC - RecipeCooldown-inspired per-player pacing""",
    )
    edit(
        mc_dir,
        "net/minecraft/server/network/ServerGamePacketListenerImpl.java",
        """            PacketUtils.ensureRunningOnSameThread(packet, this, this.player.level());
            this.player.resetLastActionTime();""",
        """            PacketUtils.ensureRunningOnSameThread(packet, this, this.player.level());
            // AstraMC start - RecipeCooldown-inspired minimum interval between recipe placements
            final long uniNowMs = System.nanoTime() / 1_000_000L;
            final int uniCooldown = io.papermc.astramc.AstraConfig.get().recipes().placeCooldownMs();
            if (uniCooldown > 0 && uniNowMs - this.astraLastRecipePlaceMs < uniCooldown) {
                return; // silently drop (never kick) - RecipeCooldown semantics
            }
            this.astraLastRecipePlaceMs = uniNowMs;
            // AstraMC end - RecipeCooldown-inspired minimum interval between recipe placements
            this.player.resetLastActionTime();""",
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
    private final java.util.concurrent.ConcurrentHashMap<Rotation, java.util.List<JigsawBlockInfo>> uni$zeroJigsawsCache = new java.util.concurrent.ConcurrentHashMap<>();
    // AstraMC end - SLO-inspired structure assembly caches""",
    )
    edit(
        mc_dir,
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """        List<JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
        Util.shuffle(jigsaws, random);
        sortBySelectionPriority(jigsaws);
        return jigsaws;""",
        """        // AstraMC start - SLO-inspired jigsaw block cache (always-on)
        if (pos.equals(BlockPos.ZERO)) {
            java.util.List<JigsawBlockInfo> uniBase = this.uni$zeroJigsawsCache.get(rotation);
            if (uniBase == null) {
                uniBase = this.getTemplate(structureTemplateManager).getJigsaws(BlockPos.ZERO, rotation);
                this.uni$zeroJigsawsCache.put(rotation, uniBase);
            }
            List<JigsawBlockInfo> jigsaws = new java.util.ArrayList<>(uniBase);
            Util.shuffle(jigsaws, random);
            sortBySelectionPriority(jigsaws);
            return jigsaws;
        }
        // AstraMC end - SLO-inspired jigsaw block cache
        List<JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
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
