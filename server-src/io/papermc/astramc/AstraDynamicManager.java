package io.papermc.astramc;

import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.players.PlayerList;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * AstraDynamicManager — ServerCore-style closed-loop tuning for Folia.
 *
 * <p>Driven from the global region tick ({@code RegionizedServer.globalTick})
 * and fed by real per-region tick durations recorded at the scheduler's
 * {@code addTickTime} boundary (not the legacy single-thread smoothed field,
 * which has no Folia writer). Every {@code check-interval-ticks} it computes
 * the mean time per region tick over the elapsed interval and walks an
 * ordered shed/restore ladder of load-dependent values. Each knob is
 * individually enable/disable-able, pinnable with a fixed value, and bounded
 * by min/max with its own ramp interval.</p>
 */
public final class AstraDynamicManager {

    private static final Logger LOGGER = LoggerFactory.getLogger("AstraMC");

    private static final AtomicLong TICK_NANOS = new AtomicLong();
    private static final AtomicLong TICK_COUNT = new AtomicLong();
    private static final AtomicLong TICK_OVERLOAD_COUNT = new AtomicLong();
    private static volatile long overloadThresholdNanos = 40_000_000L;

    private static final int KNOB_BLOCK_ENTITY_BUDGET = 0;
    private static final int KNOB_SIMULATION_DISTANCE = 1;
    private static final int KNOB_TRACKING_UPDATE_INTERVAL = 2;
    private static final int KNOB_TRACKING_RANGE_MULTIPLIER = 3;
    private static final int KNOB_VIEW_DISTANCE = 4;
    private static final int KNOB_COUNT = 5;

    // Shed most direct tick relief first, visual range last. Restore the
    // least intrusive (visual) value first when load recovers.
    private static final int[] SHED_ORDER = {
        KNOB_BLOCK_ENTITY_BUDGET, KNOB_SIMULATION_DISTANCE, KNOB_TRACKING_UPDATE_INTERVAL,
        KNOB_TRACKING_RANGE_MULTIPLIER, KNOB_VIEW_DISTANCE
    };
    private static final int[] RESTORE_ORDER = {
        KNOB_VIEW_DISTANCE, KNOB_TRACKING_RANGE_MULTIPLIER, KNOB_TRACKING_UPDATE_INTERVAL,
        KNOB_SIMULATION_DISTANCE, KNOB_BLOCK_ENTITY_BUDGET
    };

    private static final double[] CURRENT = new double[KNOB_COUNT];
    private static final long[] ELAPSED_TICKS = new long[KNOB_COUNT];

    private static boolean initialised;
    private static long lastCheckServerTick = Long.MIN_VALUE;

    private AstraDynamicManager() {
    }

    /** Called on a region tick thread after a region tick completed. */
    public static void recordTick(final long totalNanos) {
        if (totalNanos > 0L) {
            TICK_NANOS.addAndGet(totalNanos);
            if (totalNanos > overloadThresholdNanos) {
                TICK_OVERLOAD_COUNT.incrementAndGet();
            }
        }
        TICK_COUNT.incrementAndGet();
    }

    /** Called once per global region tick. */
    public static void tick(final long serverTick) {
        final AstraConfig config = AstraConfig.get();
        final AstraConfig.Dynamic dynamic = config.dynamic();
        final MinecraftServer server = MinecraftServer.getServer();
        if (server == null) {
            return;
        }
        final PlayerList playerList = server.getPlayerList();
        if (playerList == null) {
            return;
        }

        if (!initialised) {
            initialise(config, dynamic, playerList);
            lastCheckServerTick = serverTick;
        }

        if (!dynamic.enabled) {
            // Master switch off: fixed pins (if any) were applied at init and
            // base config values remain effective; drop accumulated samples.
            TICK_NANOS.set(0L);
            TICK_COUNT.set(0L);
            TICK_OVERLOAD_COUNT.set(0L);
            return;
        }

        final long delta = serverTick - lastCheckServerTick;
        if (delta < dynamic.checkIntervalTicks) {
            return;
        }
        lastCheckServerTick = serverTick;

        for (int i = 0; i < KNOB_COUNT; i++) {
            ELAPSED_TICKS[i] += delta;
        }

        final long nanos = TICK_NANOS.getAndSet(0L);
        final long count = TICK_COUNT.getAndSet(0L);
        final long overloadedTicks = TICK_OVERLOAD_COUNT.getAndSet(0L);
        if (count <= 0L) {
            return;
        }

        final double mspt = (double) nanos / (double) count / 1_000_000.0D;
        final double target = dynamic.targetMspt;
        final double hysteresis = dynamic.hysteresisMs;
        // Mean MSPT catches broad load; the overloaded-tick share catches a
        // single lagging region whose cost would otherwise be diluted by idle
        // regions in Folia's parallel model. One bad tick in a ~16-region
        // window is tolerated so a lone GC pause does not ratchet tuning down.
        final boolean overloaded = mspt > target + hysteresis
            || (overloadedTicks > 0L && overloadedTicks * 16L >= count);

        if (overloaded) {
            for (final int id : SHED_ORDER) {
                if (!tryAdjust(id, true, config, dynamic)) {
                    continue;
                }
                break;
            }
        } else if (mspt < Math.max(2.0D, target - hysteresis)) {
            for (final int id : RESTORE_ORDER) {
                if (!tryAdjust(id, false, config, dynamic)) {
                    continue;
                }
                break;
            }
        }
    }

    private static void initialise(final AstraConfig config, final AstraConfig.Dynamic dynamic,
                                   final PlayerList playerList) {
        initialised = true;
        TICK_NANOS.set(0L);
        TICK_COUNT.set(0L);
        TICK_OVERLOAD_COUNT.set(0L);
        overloadThresholdNanos = Math.max(1L, (long) ((dynamic.targetMspt + dynamic.hysteresisMs) * 1_000_000.0D));

        final int serverView = playerList.getViewDistance();
        CURRENT[KNOB_VIEW_DISTANCE] = serverView > 0 ? serverView : dynamic.viewDistance.max;
        final int serverSimulation = playerList.getSimulationDistance();
        CURRENT[KNOB_SIMULATION_DISTANCE] = serverSimulation > 0 ? serverSimulation : dynamic.simulationDistance.max;
        CURRENT[KNOB_TRACKING_RANGE_MULTIPLIER] = config.tracking.configuredRangeMultiplier();
        CURRENT[KNOB_TRACKING_UPDATE_INTERVAL] = config.tracking.configuredUpdateInterval();
        final int configuredBudget = config.blockEntities.configuredMaxTicksPerRegion();
        CURRENT[KNOB_BLOCK_ENTITY_BUDGET] = configuredBudget > 0
            ? configuredBudget : dynamic.blockEntityBudget.max;

        boolean changed = false;
        for (int id = 0; id < KNOB_COUNT; id++) {
            final AstraConfig.Dynamic.Knob knob = knob(dynamic, id);
            if (knob == null || !knob.enabled) {
                continue;
            }
            if (knob.hasFixed) {
                // Pins are already clamped to the setting's hard bounds at load
                // and intentionally bypass the dynamic min/max ramp bounds.
                CURRENT[id] = knob.fixed;
                apply(id, CURRENT[id], config, playerList);
                ELAPSED_TICKS[id] = 0L;
                changed = true;
            } else if (dynamic.enabled) {
                final double clamped = clamp(CURRENT[id], knob.min, knob.max);
                CURRENT[id] = clamped;
                // Always push the effective value: block-entity budget maps
                // configured -1 (unlimited) to the calculated knob max.
                apply(id, CURRENT[id], config, playerList);
                ELAPSED_TICKS[id] = knob.intervalTicks; // allow first adjustment immediately on load
            }
        }

        LOGGER.info(
            "AstraMC dynamic: enabled={} target={}ms view={} sim={} tracking-range={} tracking-interval={} be-budget={}",
            dynamic.enabled, dynamic.targetMspt,
            Math.round(CURRENT[KNOB_VIEW_DISTANCE]),
            Math.round(CURRENT[KNOB_SIMULATION_DISTANCE]),
            round6(CURRENT[KNOB_TRACKING_RANGE_MULTIPLIER]),
            Math.round(CURRENT[KNOB_TRACKING_UPDATE_INTERVAL]),
            Math.round(CURRENT[KNOB_BLOCK_ENTITY_BUDGET])
        );
        if (changed) {
            LOGGER.info("AstraMC dynamic: applied initial pins/clamps");
        }
    }

    private static boolean isAdjustable(final int id, final AstraConfig.Dynamic dynamic) {
        final AstraConfig.Dynamic.Knob knob = knob(dynamic, id);
        return knob != null && knob.enabled && !knob.hasFixed;
    }

    /**
     * ServerCore's ladder invariant: harsher rungs only engage once every
     * earlier rung is saturated at its harshest value, and milder rungs only
     * restore once every harsher rung is fully restored. Disabled or
     * permanently pinned knobs do not block the ladder.
     */
    private static boolean ladderAllows(final int id, final boolean shed, final AstraConfig.Dynamic dynamic) {
        final double epsilon = 1.0E-9D;
        if (shed) {
            for (final int prev : SHED_ORDER) {
                if (prev == id) {
                    return true;
                }
                if (!isAdjustable(prev, dynamic)) {
                    continue;
                }
                final AstraConfig.Dynamic.Knob knob = knob(dynamic, prev);
                final double value = CURRENT[prev];
                final boolean saturated = harsherIsLower(prev)
                    ? value <= knob.min + epsilon
                    : value >= knob.max - epsilon;
                if (!saturated) {
                    return false;
                }
            }
            return false;
        }
        for (int i = SHED_ORDER.length - 1; i >= 0; i--) {
            final int next = SHED_ORDER[i];
            if (next == id) {
                return true;
            }
            if (!isAdjustable(next, dynamic)) {
                continue;
            }
            final AstraConfig.Dynamic.Knob knob = knob(dynamic, next);
            final double value = CURRENT[next];
            final boolean restored = harsherIsLower(next)
                ? value >= knob.max - epsilon
                : value <= knob.min + epsilon;
            if (!restored) {
                return false;
            }
        }
        return false;
    }

    private static boolean tryAdjust(final int id, final boolean shed,
                                     final AstraConfig config, final AstraConfig.Dynamic dynamic) {
        if (!isAdjustable(id, dynamic)) {
            return false;
        }
        final AstraConfig.Dynamic.Knob knob = knob(dynamic, id);
        if (ELAPSED_TICKS[id] < knob.intervalTicks) {
            return false;
        }
        if (!ladderAllows(id, shed, dynamic)) {
            return false;
        }
        final double current = CURRENT[id];
        final double epsilon = 1.0E-9D;
        final double next;
        if (harsherIsLower(id)) {
            if (shed) {
                if (current <= knob.min + epsilon) {
                    return false;
                }
                next = Math.max(knob.min, current - knob.step);
            } else {
                if (current >= knob.max - epsilon) {
                    return false;
                }
                next = Math.min(knob.max, current + knob.step);
            }
        } else {
            if (shed) {
                if (current >= knob.max - epsilon) {
                    return false;
                }
                next = Math.min(knob.max, current + knob.step);
            } else {
                if (current <= knob.min + epsilon) {
                    return false;
                }
                next = Math.max(knob.min, current - knob.step);
            }
        }
        final double rounded = round6(clamp(next, knob.min, knob.max));
        if (Math.abs(rounded - current) < epsilon) {
            return false;
        }
        CURRENT[id] = rounded;
        ELAPSED_TICKS[id] = 0L;
        apply(id, rounded, config, MinecraftServer.getServer().getPlayerList());
        LOGGER.info("AstraMC dynamic: {} {} -> {}", shed ? "shed" : "restore", knobName(id), rounded);
        return true;
    }

    private static void apply(final int id, final double value, final AstraConfig config, final PlayerList playerList) {
        switch (id) {
            case KNOB_VIEW_DISTANCE -> playerList.setViewDistance((int) Math.round(value));
            case KNOB_SIMULATION_DISTANCE -> playerList.setSimulationDistance((int) Math.round(value));
            case KNOB_TRACKING_RANGE_MULTIPLIER -> config.tracking.setDynamicRangeMultiplier(value);
            case KNOB_TRACKING_UPDATE_INTERVAL -> config.tracking.setDynamicUpdateInterval((int) Math.round(value));
            case KNOB_BLOCK_ENTITY_BUDGET -> config.blockEntities.setDynamicMaxTicksPerRegion((int) Math.round(value));
            default -> {
            }
        }
    }

    private static boolean harsherIsLower(final int id) {
        return id != KNOB_TRACKING_UPDATE_INTERVAL;
    }

    private static AstraConfig.Dynamic.Knob knob(final AstraConfig.Dynamic dynamic, final int id) {
        return switch (id) {
            case KNOB_VIEW_DISTANCE -> dynamic.viewDistance;
            case KNOB_SIMULATION_DISTANCE -> dynamic.simulationDistance;
            case KNOB_TRACKING_RANGE_MULTIPLIER -> dynamic.trackingRangeMultiplier;
            case KNOB_TRACKING_UPDATE_INTERVAL -> dynamic.trackingUpdateInterval;
            case KNOB_BLOCK_ENTITY_BUDGET -> dynamic.blockEntityBudget;
            default -> null;
        };
    }

    private static String knobName(final int id) {
        return switch (id) {
            case KNOB_VIEW_DISTANCE -> "view-distance";
            case KNOB_SIMULATION_DISTANCE -> "simulation-distance";
            case KNOB_TRACKING_RANGE_MULTIPLIER -> "tracking-range-multiplier";
            case KNOB_TRACKING_UPDATE_INTERVAL -> "tracking-update-interval";
            case KNOB_BLOCK_ENTITY_BUDGET -> "block-entity-budget";
            default -> "unknown";
        };
    }

    private static double clamp(final double value, final double min, final double max) {
        return Math.max(min, Math.min(max, value));
    }

    private static double round6(final double value) {
        return Math.round(value * 1_000_000.0D) / 1_000_000.0D;
    }
}
