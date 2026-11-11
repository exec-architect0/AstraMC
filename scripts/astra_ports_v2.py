#!/usr/bin/env python3
"""astra_ports_v2.py — land ALL remaining AstraMC optimization ports into the
materialized trees (run after applyAllPatches + astra_apply_compat.py, before
createMojmapPaperclipJar).

Ports (each config-gated in config/astramc.yml via io.papermc.astramc.AstraConfig):
  - RailOptimization (GPL-3.0): powered-rail lane batching  [staged files copied]
                                + minecart physics tuning (max speed, empty-cart slowdown)
  - Krypton (LGPL): FlushConsolidationHandler(256, autoflush) at pipeline head
  - Lithium (LGPL): GoalSelector empty-set fast paths
  - ServerCore (MIT): per-region block-entity tick budget (round-robin window)
  - VMP (MIT): tracking range multiplier + per-entity-type overrides + sync staggering
  - FerriteCore (LGPL): canonical shared empty property map for property-less states
  - RecipeCooldown (MIT): per-player minimum interval between recipe placements
    (silent drop, default off)

Idempotent: every edit carries an "AstraMC start" marker; re-running skips done work.
All edits assert their anchors so drift fails loudly instead of silently corrupting.
"""
import os
import shutil
import sys

MC = "/home/z/my-project/server-fork/Folia/folia-server/src/minecraft/java"
PS = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"
PORTS = "/home/z/my-project/scripts/astra-ports"

applied = skipped = 0


def edit(relpath, old, new, base=MC):
    global applied, skipped
    p = os.path.join(base, relpath)
    with open(p) as f:
        src = f.read()
    marker = new.strip().splitlines()[1].strip() if len(new.strip().splitlines()) > 1 else new[:40]
    if "AstraMC start" in marker and marker in src:
        skipped += 1
        return
    # Idempotence v2: for field-insertion edits the anchor (`old`) is the first
    # line of `new` and therefore REMAINS in src after application, so the
    # original guard (new in src AND old not in src) never trips and the edit
    # re-applies forever. Detect by the inserted suffix instead.
    suffix = new[len(old):] if new.startswith(old) else new
    if suffix.strip() and suffix in src:
        skipped += 1
        return
    if new in src and old not in src:
        skipped += 1
        return
    assert old in src, f"ANCHOR MISSING in {relpath}: {old[:80]!r}"
    src = src.replace(old, new, 1)
    with open(p, "w") as f:
        f.write(src)
    applied += 1


def copy_if_absent(src, dst, marker):
    global applied, skipped
    with open(dst) as f:
        if marker in f.read():
            skipped += 1
            return
    shutil.copyfile(src, dst)
    applied += 1


def main():
    # 0. AstraConfig (full: rails + network + ai + blockentities + recipes + tracking)
    copy_if_absent(
        os.path.join(PORTS, "AstraConfig.java.full"),
        os.path.join(MC, "io/papermc/astramc/AstraConfig.java"),
        "blockentities.max-ticks-per-region",
    )

    # 1. RailOptimization: powered-rail lane port (staged file)
    copy_if_absent(
        os.path.join(PORTS, "PoweredRailBlock.java.ported"),
        os.path.join(MC, "net/minecraft/world/level/block/PoweredRailBlock.java"),
        "uni$fastUpdateState",
    )

    # 2. RailOptimization: minecart physics — speed cap multiplier
    edit(
        "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart.java",
        """    protected double getMaxSpeed(ServerLevel level) {
        return this.behavior.getMaxSpeed(level);
    }""",
        """    protected double getMaxSpeed(ServerLevel level) {
        // AstraMC start - RailOptimization-inspired physics tuning: speed cap multiplier
        double uniBase = this.behavior.getMaxSpeed(level);
        if (io.papermc.astramc.AstraConfig.get().rails().optimizedPhysics()) {
            uniBase *= io.papermc.astramc.AstraConfig.get().rails().maxSpeedMultiplier();
        }
        return uniBase;
        // AstraMC end - RailOptimization-inspired physics tuning
    }""",
    )

    # 3. RailOptimization: minecart physics — reduced empty-cart slowdown
    edit(
        "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart.java",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        Vec3 vec3 = speed.multiply(slowdownFactor, 0.0, slowdownFactor);""",
        """    protected Vec3 applyNaturalSlowdown(Vec3 speed) {
        double slowdownFactor = this.behavior.getSlowdownFactor();
        // AstraMC start - RailOptimization-inspired physics tuning: reduced empty-cart slowdown
        if (io.papermc.astramc.AstraConfig.get().rails().optimizedPhysics() && !this.isVehicle()) {
            slowdownFactor = Math.max(slowdownFactor, 0.997D);
        }
        // AstraMC end - RailOptimization-inspired physics tuning
        Vec3 vec3 = speed.multiply(slowdownFactor, 0.0, slowdownFactor);""",
    )

    # 4. Krypton: flush consolidation at pipeline head (single site: both flows)
    edit(
        "net/minecraft/network/Connection.java",
        """    public void configurePacketHandler(ChannelPipeline pipeline) {
        pipeline.addLast("hackfix", new ChannelOutboundHandlerAdapter() {""",
        """    public void configurePacketHandler(ChannelPipeline pipeline) {
        // AstraMC start - Krypton-inspired flush consolidation (fewer syscall flushes under packet bursts)
        if (io.papermc.astramc.AstraConfig.get().network().flushConsolidation()) {
            pipeline.addFirst("astra-flush-consolidation", new io.papermc.astramc.network.AstraFlushConsolidator());
        }
        // AstraMC end - Krypton-inspired flush consolidation
        pipeline.addLast("hackfix", new ChannelOutboundHandlerAdapter() {""",
    )

    # 5. Lithium: goal selector empty-set fast paths
    edit(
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

    # 6. ServerCore: per-region block entity tick budget
    edit(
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
            // for every ticker every tick. budget <= 0 = vanilla.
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

    # 6b. RegionizedWorldData: per-region rotation fields
    edit(
        "io/papermc/paper/threadedregions/RegionizedWorldData.java",
        """    public int currentPrimedTnt = 0; // Spigot""",
        """    public int currentPrimedTnt = 0; // Spigot
    public int astraBeTickCursor = 0; // AstraMC - per-region BE tick budget rotation
    public int astraTrackerTickCounter = 0; // AstraMC - tracker sync stagger rotation""",
    )

    # 7. FerriteCore: canonical shared empty property map
    edit(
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

    # 8. VMP: tracking range multiplier + per-entity-type overrides
    edit(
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

    # 9. VMP: tracker sync staggering (round-robin by entity id)
    edit(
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

    print(f"ports v2: {applied} applied, {skipped} already present")
    if applied == 0 and skipped == 0:
        print("WARN: nothing matched — check anchors", file=sys.stderr)


if __name__ == "__main__":
    main()
