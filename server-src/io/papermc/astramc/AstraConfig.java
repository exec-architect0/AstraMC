package io.papermc.astramc;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.yaml.snakeyaml.Yaml;

/**
 * AstraMC core configuration (config/astramc.yml).
 *
 * <p>Loaded once during Main.main() before any plugin discovery. All values
 * have safe in-code defaults; a commented default file is written when the
 * file is missing. Values are intentionally not hot-reloadable: they are read
 * on tick threads by multiple regions, so a frozen immutable instance is the
 * thread-safety contract (region threads may read concurrently while the file
 * is edited). Runtime-managed values (thread counts and the ServerCore-style
 * dynamic ladder) are computed from CPU topology and live region tick time;
 * configured values always win and are the only way to pin them.</p>
 *
 * <p>Core performance optimizations (Krypton flush consolidation, Lithium goal
 * fast paths, FerriteCore canonical empty property map, RailOptimization lane
 * batching, SLO structure assembly caches, FastNoise zero-alloc palette
 * counting, Alternate Current redstone, and universal plugin compatibility)
 * are always-on invariants of AstraMC. Vanilla-behaviour-modifying tuning
 * (recipe placement cooldown, minecart speed/empty-cart slowdown) defaults to
 * exact vanilla no-op values.</p>
 */
public final class AstraConfig {

    private static final Logger LOGGER = LoggerFactory.getLogger("AstraMC");
    private static AstraConfig instance = new AstraConfig(
        Tracking.DEFAULTS, Rails.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS,
        Threading.DEFAULTS, Dynamic.DEFAULTS
    );

    /** Tracking range & sync cadence tuning. */
    public final Tracking tracking;
    /** Minecart physics tuning (vanilla no-op by default). */
    public final Rails rails;
    /** Per-region block entity tick budget. */
    public final BlockEntities blockEntities;
    /** Recipe packet pacing (vanilla no-op by default). */
    public final Recipes recipes;
    /** Calculation-based thread sizing for all server thread pools. */
    public final Threading threading;
    /** ServerCore-style closed-loop runtime tuning of load-dependent values. */
    public final Dynamic dynamic;

    private AstraConfig(
        final Tracking tracking, final Rails rails,
        final BlockEntities blockEntities, final Recipes recipes,
        final Threading threading, final Dynamic dynamic
    ) {
        this.tracking = tracking;
        this.rails = rails;
        this.blockEntities = blockEntities;
        this.recipes = recipes;
        this.threading = threading;
        this.dynamic = dynamic;
    }

    public static AstraConfig get() {
        return instance;
    }

    public Tracking tracking() {
        return this.tracking;
    }

    public Rails rails() {
        return this.rails;
    }

    public BlockEntities blockEntities() {
        return this.blockEntities;
    }

    public Recipes recipes() {
        return this.recipes;
    }

    public Threading threading() {
        return this.threading;
    }

    public Dynamic dynamic() {
        return this.dynamic;
    }

    /** Loads {@code config/astramc.yml}, writing a commented default when absent. */
    public static void init() {
        final Path file = Path.of("config", "astramc.yml");
        final Map<String, Object> root;
        if (Files.isRegularFile(file)) {
            try {
                final Object parsed = new Yaml().load(Files.newInputStream(file));
                root = parsed instanceof final Map<?, ?> m ? castMap(m) : Map.of();
            } catch (final IOException | org.yaml.snakeyaml.error.YAMLException ex) {
                LOGGER.error("AstraMC: failed to parse {} — falling back to in-code defaults", file, ex);
                instance = new AstraConfig(
                    Tracking.DEFAULTS, Rails.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS,
                    Threading.DEFAULTS, Dynamic.DEFAULTS
                );
                return;
            }
        } else {
            root = Map.of();
            writeDefault(file);
        }

        final Map<String, Object> trackingMap = section(root, "tracking");
        final Map<String, Object> railsMap = section(root, "rails");
        final Map<String, Object> beMap = section(root, "blockentities");
        final Map<String, Object> recipesMap = section(root, "recipes");
        final Map<String, Object> threadingMap = section(root, "threading");
        final Map<String, Object> dynamicMap = section(root, "dynamic");
        final Map<String, Object> dynamicSettingsMap = section(dynamicMap, "settings");
        final Map<String, Object> perTypeMap = section(trackingMap, "per-entity-type");
        final Map<String, Integer> overrides = new java.util.LinkedHashMap<>();
        for (final Map.Entry<String, Object> entry : perTypeMap.entrySet()) {
            if (entry.getValue() instanceof final Number n) {
                overrides.put(entry.getKey().toLowerCase(java.util.Locale.ROOT), n.intValue());
            }
        }

        final Tracking tracking = new Tracking(
            Map.copyOf(overrides),
            clamp(getDouble(trackingMap, "range-multiplier", Tracking.DEFAULTS.configuredRangeMultiplier), 0.1D, 32.0D),
            (int) clampLong(getLong(trackingMap, "update-interval", Tracking.DEFAULTS.configuredUpdateInterval), 1L, 1024L)
        );
        final Rails rails = new Rails(
            clamp(getDouble(railsMap, "max-speed-multiplier", Rails.DEFAULTS.maxSpeedMultiplier), 1.0D, 8.0D),
            clamp(getDouble(railsMap, "empty-slowdown-floor", Rails.DEFAULTS.emptySlowdownFloor), 0.0D, 1.0D)
        );
        final BlockEntities blockEntities = new BlockEntities(
            (int) clampLong(getLong(beMap, "max-ticks-per-region", BlockEntities.DEFAULTS.configuredMaxTicksPerRegion), -1L, Integer.MAX_VALUE)
        );
        final Recipes recipes = new Recipes(
            (int) clampLong(getLong(recipesMap, "place-cooldown-ms", Recipes.DEFAULTS.placeCooldownMs), 0L, 60_000L)
        );
        final Threading threading = new Threading(
            parseAutoInt(threadingMap, "tick-threads", -1),
            parseAutoInt(threadingMap, "worker-threads", -1),
            parseAutoInt(threadingMap, "io-threads", -1),
            parseAutoInt(threadingMap, "async-threads", -1),
            parseAutoInt(threadingMap, "netty-threads", -1),
            parseAutoOrZero(threadingMap, "chat-core-threads", -1),
            parseAutoInt(threadingMap, "chat-max-threads", -1)
        );
        final Dynamic dynamic = new Dynamic(
            getBoolean(dynamicMap, "enabled", Dynamic.DEFAULTS.enabled),
            clamp(getDouble(dynamicMap, "target-mspt", Dynamic.DEFAULTS.targetMspt), 1.0D, 1000.0D),
            clamp(getDouble(dynamicMap, "hysteresis-ms", Dynamic.DEFAULTS.hysteresisMs), 0.0D, 500.0D),
            (int) clampLong(getLong(dynamicMap, "check-interval-ticks", Dynamic.DEFAULTS.checkIntervalTicks), 1L, 1200L),
            parseKnob(section(dynamicSettingsMap, "view-distance"), Dynamic.Knob.VIEW_DEFAULTS, 2.0D, 32.0D),
            parseKnob(section(dynamicSettingsMap, "simulation-distance"), Dynamic.Knob.SIMULATION_DEFAULTS, 2.0D, 32.0D),
            parseKnob(section(dynamicSettingsMap, "tracking-range-multiplier"), Dynamic.Knob.TRACKING_RANGE_DEFAULTS, 0.1D, 32.0D),
            parseKnob(section(dynamicSettingsMap, "tracking-update-interval"), Dynamic.Knob.TRACKING_INTERVAL_DEFAULTS, 1.0D, 1024.0D),
            parseKnob(section(dynamicSettingsMap, "block-entity-budget"), Dynamic.Knob.BLOCK_ENTITY_DEFAULTS, 1.0D, (double) Integer.MAX_VALUE)
        );

        instance = new AstraConfig(tracking, rails, blockEntities, recipes, threading, dynamic);
        LOGGER.info(
            "AstraMC: config loaded (tracking.overrides={}, tracking.range-multiplier={}, tracking.update-interval={}, "
                + "rails.max-speed-multiplier={}, rails.empty-slowdown-floor={}, blockentities.max-ticks-per-region={}, "
                + "recipes.place-cooldown-ms={}, threading.tick={}, threading.worker={}, threading.io={}, "
                + "threading.async={}, threading.netty={}, threading.chat={}/{}, dynamic.enabled={}, dynamic.target-mspt={}, "
                + "dynamic.view-distance=[{}..{}], dynamic.simulation-distance=[{}..{}], dynamic.tracking-range=[{}..{}], "
                + "dynamic.tracking-interval=[{}..{}], dynamic.block-entity-budget=[{}..{}])",
            overrides.size(), tracking.rangeMultiplier(), tracking.updateInterval(),
            rails.maxSpeedMultiplier, rails.emptySlowdownFloor, blockEntities.maxTicksPerRegion(),
            recipes.placeCooldownMs, threading.tickThreads(), threading.workerThreads(), threading.ioThreads(),
            threading.asyncThreads(), threading.nettyThreads(), threading.chatCoreThreads(), threading.chatMaxThreads(),
            dynamic.enabled, dynamic.targetMspt,
            dynamic.viewDistance.min(), dynamic.viewDistance.max(),
            dynamic.simulationDistance.min(), dynamic.simulationDistance.max(),
            dynamic.trackingRangeMultiplier.min(), dynamic.trackingRangeMultiplier.max(),
            dynamic.trackingUpdateInterval.min(), dynamic.trackingUpdateInterval.max(),
            dynamic.blockEntityBudget.min(), dynamic.blockEntityBudget.max()
        );
    }

    private static void writeDefault(final Path file) {
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(file, """
                # AstraMC configuration.
                # Values are read once at startup; restart to apply changes.
                # Region threading, universal plugin compatibility, and core
                # performance optimizations are always enabled. Vanilla
                # gameplay-changing values default to no-op values; the only
                # way to pin or disable calculation-based tuning is this file.

                threading:
                  # Calculation-based thread sizing. -1 = compute from logical
                  # processors; explicit values override the calculation.
                  # tick-threads uses all logical processors by default.
                  tick-threads: -1
                  # Moonrise chunk worker threads (default max(1, cores-1)).
                  worker-threads: -1
                  # Moonrise I/O threads (default max(2, cores/2)).
                  io-threads: -1
                  # Folia async scheduler core threads (default max(4, cores)).
                  async-threads: -1
                  # Netty event loop threads (default max(4, cores)).
                  netty-threads: -1
                  # Chat executor threads (default core max(2, cores/4), max max(core, cores)).
                  chat-core-threads: -1
                  chat-max-threads: -1

                tracking:
                  # Global multiplier applied to every entity tracking range.
                  # 1.0 = vanilla. Clamped to [0.1, 32.0]. Runtime-managed by
                  # dynamic.settings.tracking-range-multiplier when enabled.
                  range-multiplier: 1.0
                  # Stagger tracker position-sync across ticks round-robin by
                  # entity id. 1 = sync every tick (vanilla). Higher values spread
                  # tracker work; entity motion fidelity reduces accordingly.
                  # Clamped to [1, 1024]. Runtime-managed when enabled.
                  update-interval: 1
                  # Per-entity-type tracking range overrides in blocks, keyed by
                  # entity type id, e.g.  minecraft:cow: 32. Overrides beat the
                  # global multiplier.
                  per-entity-type: {}

                rails:
                  # Speed cap multiplier applied to minecart max speed.
                  # 1.0 = vanilla no-op. Clamped to [1.0, 8.0].
                  max-speed-multiplier: 1.0
                  # Reduced empty-cart slowdown floor (RailOptimization tuning).
                  # 0.0 = vanilla no-op; 0.997 = old tuning. Clamped to [0.0, 1.0].
                  empty-slowdown-floor: 0.0

                blockentities:
                  # Per-region block entity tick budget: overloaded regions
                  # spread block entity ticks across following ticks (round
                  # robin); removal checks still run every tick.
                  # -1 = unlimited (vanilla fallback); >0 pins a budget.
                  # Runtime-managed by dynamic.settings.block-entity-budget
                  # when enabled (starts from the knob max, default 1024).
                  max-ticks-per-region: -1

                recipes:
                  # Minimum delay (ms) between recipe-book placement packets
                  # per player; extra packets are silently dropped (never
                  # kicked). 0 = Paper's spam limiter only (vanilla no-op).
                  place-cooldown-ms: 0

                dynamic:
                  # ServerCore-style closed-loop auto-tuning driven by real
                  # per-region tick reports (aggregate MSPT across regions).
                  # enabled is the master auto-tune switch. Each setting below
                  # can be individually disabled, pinned with fixed >= 0 (fixed
                  # values are honoured within the setting's hard bounds, even
                  # outside min/max), and bounded by min/max. Values ramp one step per interval-ticks
                  # only while the corresponding overload/underload condition
                  # persists (target-mspt +/- hysteresis-ms).
                  enabled: true
                  target-mspt: 35.0
                  hysteresis-ms: 5.0
                  check-interval-ticks: 20
                  settings:
                    view-distance:
                      enabled: true
                      # -1 = dynamic; >= 0 pins this value permanently.
                      fixed: -1
                      min: 5
                      max: 10
                      step: 1
                      interval-ticks: 3000
                    simulation-distance:
                      enabled: true
                      fixed: -1
                      min: 4
                      max: 10
                      step: 1
                      interval-ticks: 300
                    tracking-range-multiplier:
                      enabled: true
                      fixed: -1
                      min: 0.5
                      max: 1.0
                      step: 0.1
                      interval-ticks: 600
                    tracking-update-interval:
                      enabled: true
                      fixed: -1
                      min: 1
                      max: 4
                      step: 1
                      interval-ticks: 600
                    block-entity-budget:
                      enabled: true
                      fixed: -1
                      min: 64
                      max: 1024
                      step: 64
                      interval-ticks: 300
                """);
        } catch (final IOException ex) {
            LOGGER.warn("AstraMC: could not write default config to {}", file, ex);
        }
    }

    // ---- typed extraction helpers (never throw on malformed input) ----

    @SuppressWarnings("unchecked")
    private static Map<String, Object> castMap(final Map<?, ?> m) {
        return (Map<String, Object>) m;
    }

    private static Map<String, Object> section(final Map<String, Object> root, final String key) {
        final Object value = root.get(key);
        return value instanceof final Map<?, ?> m ? castMap(m) : Map.of();
    }

    private static double getDouble(final Map<String, Object> section, final String key, final double def) {
        final Object value = section.get(key);
        return value instanceof final Number n ? n.doubleValue() : def;
    }

    private static long getLong(final Map<String, Object> section, final String key, final long def) {
        final Object value = section.get(key);
        return value instanceof final Number n ? n.longValue() : def;
    }

    private static boolean getBoolean(final Map<String, Object> section, final String key, final boolean def) {
        final Object value = section.get(key);
        return value instanceof final Boolean b ? b : def;
    }

    private static int parseAutoInt(final Map<String, Object> section, final String key, final int def) {
        final long raw = getLong(section, key, def);
        if (raw <= 0L) {
            return -1;
        }
        return (int) Math.min(1024L, raw);
    }

    private static int parseAutoOrZero(final Map<String, Object> section, final String key, final int def) {
        final long raw = getLong(section, key, def);
        if (raw < 0L) {
            return -1;
        }
        return (int) Math.min(1024L, raw);
    }

    private static Dynamic.Knob parseKnob(final Map<String, Object> section, final Dynamic.Knob def,
                                          final double hardMin, final double hardMax) {
        final boolean enabled = getBoolean(section, "enabled", def.enabled());
        final double min = clamp(getDouble(section, "min", def.min()), hardMin, hardMax);
        final double max = clamp(getDouble(section, "max", def.max()), min, hardMax);
        double step = getDouble(section, "step", def.step());
        if (!(step > 0.0D) || Double.isNaN(step)) {
            step = def.step();
        }
        final int interval = (int) clampLong(getLong(section, "interval-ticks", def.intervalTicks()), 1L, 1_000_000L);
        final Object fixedRaw = section.get("fixed");
        final boolean hasFixed = fixedRaw instanceof Number n && n.doubleValue() >= 0.0D;
        // A pinned value is honoured within the setting's hard bounds even when
        // it lies outside the dynamic ramp range; min/max only bound auto-tuning.
        final double fixed = hasFixed ? clamp(((Number) fixedRaw).doubleValue(), hardMin, hardMax) : -1.0D;
        return new Dynamic.Knob(enabled, hasFixed, fixed, min, max, step, interval);
    }

    private static double clamp(final double value, final double min, final double max) {
        return Math.max(min, Math.min(max, value));
    }

    private static long clampLong(final long value, final long min, final long max) {
        return Math.max(min, Math.min(max, value));
    }

    /** Minecart rail speed tuning. Vanilla no-op defaults. Immutable once loaded. */
    public record Rails(double maxSpeedMultiplier, double emptySlowdownFloor) {
        static final Rails DEFAULTS = new Rails(1.0D, 0.0D);
    }

    /** Block entity tick budget with a runtime-managed effective value. */
    public static final class BlockEntities {
        static final BlockEntities DEFAULTS = new BlockEntities(-1);
        private final int configuredMaxTicksPerRegion;
        private volatile int maxTicksPerRegion;

        public BlockEntities(final int maxTicksPerRegion) {
            this.configuredMaxTicksPerRegion = maxTicksPerRegion;
            this.maxTicksPerRegion = maxTicksPerRegion;
        }

        /** Effective per-region budget read by Level.tickBlockEntities. */
        public int maxTicksPerRegion() {
            return this.maxTicksPerRegion;
        }

        /** Configured fallback value (-1 = unlimited). */
        public int configuredMaxTicksPerRegion() {
            return this.configuredMaxTicksPerRegion;
        }

        /** Runtime value applied by the dynamic ladder (global tick thread only). */
        public void setDynamicMaxTicksPerRegion(final int value) {
            this.maxTicksPerRegion = value;
        }
    }

    /** Recipe packet pacing. Vanilla no-op default. Immutable once loaded. */
    public record Recipes(int placeCooldownMs) {
        static final Recipes DEFAULTS = new Recipes(0);
    }

    /** Calculation-based thread counts for all server thread pools. */
    public static final class Threading {
        static final Threading DEFAULTS = new Threading(-1, -1, -1, -1, -1, -1, -1);

        private final int cores;
        private final int configuredTickThreads;
        private final int configuredWorkerThreads;
        private final int configuredIoThreads;
        private final int configuredAsyncThreads;
        private final int configuredNettyThreads;
        private final int configuredChatCoreThreads;
        private final int configuredChatMaxThreads;
        private final int autoTickThreads;
        private final int autoWorkerThreads;
        private final int autoIoThreads;
        private final int autoAsyncThreads;
        private final int autoNettyThreads;
        private final int autoChatCoreThreads;
        private final int autoChatMaxThreads;

        public Threading(final int tickThreads, final int workerThreads, final int ioThreads,
                         final int asyncThreads, final int nettyThreads,
                         final int chatCoreThreads, final int chatMaxThreads) {
            this.cores = Math.max(1, Runtime.getRuntime().availableProcessors());
            this.configuredTickThreads = tickThreads > 0 ? Math.min(1024, tickThreads) : -1;
            this.configuredWorkerThreads = workerThreads > 0 ? Math.min(1024, workerThreads) : -1;
            this.configuredIoThreads = ioThreads > 0 ? Math.min(1024, ioThreads) : -1;
            this.configuredAsyncThreads = asyncThreads > 0 ? Math.min(1024, asyncThreads) : -1;
            this.configuredNettyThreads = nettyThreads > 0 ? Math.min(1024, nettyThreads) : -1;
            this.configuredChatCoreThreads = chatCoreThreads >= 0 ? Math.min(1024, chatCoreThreads) : -1;
            this.configuredChatMaxThreads = chatMaxThreads > 0 ? Math.min(1024, chatMaxThreads) : -1;

            this.autoTickThreads = this.cores;
            this.autoWorkerThreads = Math.max(1, this.cores - 1);
            this.autoIoThreads = Math.max(2, this.cores / 2);
            this.autoAsyncThreads = Math.max(4, this.cores);
            this.autoNettyThreads = Math.max(4, this.cores);
            this.autoChatCoreThreads = Math.max(2, this.cores / 4);
            this.autoChatMaxThreads = Math.max(this.autoChatCoreThreads, this.cores);
        }

        public int cores() {
            return this.cores;
        }

        public int tickThreads() {
            return this.configuredTickThreads > 0 ? this.configuredTickThreads : this.autoTickThreads;
        }

        /** Explicit AstraMC override, then explicit Folia config, then calculation. */
        public int tickThreads(final int legacyConfig) {
            if (this.configuredTickThreads > 0) {
                return this.configuredTickThreads;
            }
            if (legacyConfig > 0) {
                return legacyConfig;
            }
            return this.autoTickThreads;
        }

        public int workerThreads() {
            return this.configuredWorkerThreads > 0 ? this.configuredWorkerThreads : this.autoWorkerThreads;
        }

        public int workerThreads(final int legacyConfig) {
            if (this.configuredWorkerThreads > 0) {
                return this.configuredWorkerThreads;
            }
            if (legacyConfig > 0) {
                return legacyConfig;
            }
            return this.autoWorkerThreads;
        }

        public int ioThreads() {
            return this.configuredIoThreads > 0 ? this.configuredIoThreads : this.autoIoThreads;
        }

        public int ioThreads(final int legacyConfig) {
            if (this.configuredIoThreads > 0) {
                return this.configuredIoThreads;
            }
            if (legacyConfig > 0) {
                return legacyConfig;
            }
            return this.autoIoThreads;
        }

        public int asyncThreads() {
            return this.configuredAsyncThreads > 0 ? this.configuredAsyncThreads : this.autoAsyncThreads;
        }

        public int nettyThreads() {
            return this.configuredNettyThreads > 0 ? this.configuredNettyThreads : this.autoNettyThreads;
        }

        public int chatCoreThreads() {
            return this.configuredChatCoreThreads >= 0 ? this.configuredChatCoreThreads : this.autoChatCoreThreads;
        }

        public int chatCoreThreads(final int legacyConfig) {
            if (this.configuredChatCoreThreads >= 0) {
                return this.configuredChatCoreThreads;
            }
            if (legacyConfig >= 0) {
                return legacyConfig;
            }
            return this.autoChatCoreThreads;
        }

        public int chatMaxThreads() {
            return this.configuredChatMaxThreads > 0 ? this.configuredChatMaxThreads : this.autoChatMaxThreads;
        }

        public int chatMaxThreads(final int legacyConfig, final int coreThreads) {
            int max;
            if (this.configuredChatMaxThreads > 0) {
                max = this.configuredChatMaxThreads;
            } else if (legacyConfig > 0) {
                max = legacyConfig;
            } else {
                max = this.autoChatMaxThreads;
            }
            return Math.max(coreThreads, max);
        }
    }

    /** ServerCore-style dynamic ladder configuration. */
    public static final class Dynamic {
        static final Dynamic DEFAULTS = new Dynamic(
            true, 35.0D, 5.0D, 20,
            Knob.VIEW_DEFAULTS, Knob.SIMULATION_DEFAULTS, Knob.TRACKING_RANGE_DEFAULTS,
            Knob.TRACKING_INTERVAL_DEFAULTS, Knob.BLOCK_ENTITY_DEFAULTS
        );

        public final boolean enabled;
        public final double targetMspt;
        public final double hysteresisMs;
        public final int checkIntervalTicks;
        public final Knob viewDistance;
        public final Knob simulationDistance;
        public final Knob trackingRangeMultiplier;
        public final Knob trackingUpdateInterval;
        public final Knob blockEntityBudget;

        public Dynamic(final boolean enabled, final double targetMspt, final double hysteresisMs,
                       final int checkIntervalTicks, final Knob viewDistance, final Knob simulationDistance,
                       final Knob trackingRangeMultiplier, final Knob trackingUpdateInterval,
                       final Knob blockEntityBudget) {
            this.enabled = enabled;
            this.targetMspt = targetMspt;
            this.hysteresisMs = hysteresisMs;
            this.checkIntervalTicks = checkIntervalTicks;
            this.viewDistance = viewDistance;
            this.simulationDistance = simulationDistance;
            this.trackingRangeMultiplier = trackingRangeMultiplier;
            this.trackingUpdateInterval = trackingUpdateInterval;
            this.blockEntityBudget = blockEntityBudget;
        }

        public static final class Knob {
            static final Knob VIEW_DEFAULTS = new Knob(true, false, -1.0D, 5.0D, 10.0D, 1.0D, 3000);
            static final Knob SIMULATION_DEFAULTS = new Knob(true, false, -1.0D, 4.0D, 10.0D, 1.0D, 300);
            static final Knob TRACKING_RANGE_DEFAULTS = new Knob(true, false, -1.0D, 0.5D, 1.0D, 0.1D, 600);
            static final Knob TRACKING_INTERVAL_DEFAULTS = new Knob(true, false, -1.0D, 1.0D, 4.0D, 1.0D, 600);
            static final Knob BLOCK_ENTITY_DEFAULTS = new Knob(true, false, -1.0D, 64.0D, 1024.0D, 64.0D, 300);

            public final boolean enabled;
            public final boolean hasFixed;
            public final double fixed;
            public final double min;
            public final double max;
            public final double step;
            public final int intervalTicks;

            public Knob(final boolean enabled, final boolean hasFixed, final double fixed,
                        final double min, final double max, final double step, final int intervalTicks) {
                this.enabled = enabled;
                this.hasFixed = hasFixed;
                this.fixed = fixed;
                this.min = min;
                this.max = max;
                this.step = step;
                this.intervalTicks = intervalTicks;
            }

            public boolean enabled() {
                return this.enabled;
            }

            public boolean hasFixed() {
                return this.hasFixed;
            }

            public double fixed() {
                return this.fixed;
            }

            public double min() {
                return this.min;
            }

            public double max() {
                return this.max;
            }

            public double step() {
                return this.step;
            }

            public int intervalTicks() {
                return this.intervalTicks;
            }
        }
    }

    /** Tracking range & sync cadence control with dynamic runtime values. */
    public static final class Tracking {
        static final Tracking DEFAULTS = new Tracking(Map.of(), 1.0D, 1);
        private final Map<String, Integer> raw;
        private final double configuredRangeMultiplier;
        private final int configuredUpdateInterval;
        private volatile double rangeMultiplier;
        private volatile int updateInterval;
        private volatile Map<net.minecraft.world.entity.EntityType<?>, Integer> resolved;

        public Tracking(final Map<String, Integer> raw, final double rangeMultiplier, final int updateInterval) {
            this.raw = raw;
            this.configuredRangeMultiplier = rangeMultiplier;
            this.configuredUpdateInterval = updateInterval;
            this.rangeMultiplier = rangeMultiplier;
            this.updateInterval = updateInterval;
        }

        /** Raw entity-type-id -> range map as configured. */
        public Map<String, Integer> raw() {
            return this.raw;
        }

        /** Effective global tracking range multiplier (1.0 = vanilla). */
        public double rangeMultiplier() {
            return this.rangeMultiplier;
        }

        /** Configured fallback multiplier. */
        public double configuredRangeMultiplier() {
            return this.configuredRangeMultiplier;
        }

        /** Effective tracker sync staggering interval (1 = every tick). */
        public int updateInterval() {
            return this.updateInterval;
        }

        /** Configured fallback sync interval. */
        public int configuredUpdateInterval() {
            return this.configuredUpdateInterval;
        }

        /** Runtime value applied by the dynamic ladder (global tick thread only). */
        public void setDynamicRangeMultiplier(final double value) {
            this.rangeMultiplier = value;
        }

        /** Runtime value applied by the dynamic ladder (global tick thread only). */
        public void setDynamicUpdateInterval(final int value) {
            this.updateInterval = value;
        }

        /**
         * Resolves the raw map to EntityType keys. Lazy + cached because the
         * entity-type registry does not exist at config load time (Main.main);
         * first real use happens long after bootstrap.
         */
        public Map<net.minecraft.world.entity.EntityType<?>, Integer> resolved() {
            Map<net.minecraft.world.entity.EntityType<?>, Integer> map = this.resolved;
            if (map == null) {
                synchronized (this) {
                    if (this.resolved == null) {
                        final Map<net.minecraft.world.entity.EntityType<?>, Integer> built = new java.util.HashMap<>();
                        for (final Map.Entry<String, Integer> entry : this.raw.entrySet()) {
                            net.minecraft.world.entity.EntityType.byString(entry.getKey())
                                .ifPresent(type -> built.put(type, entry.getValue()));
                        }
                        this.resolved = Map.copyOf(built);
                    }
                    map = this.resolved;
                }
            }
            return map;
        }
    }
}
