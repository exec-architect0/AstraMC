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
 * is edited).</p>
 *
 * <p>Core performance optimizations (Krypton flush consolidation, Lithium goal
 * fast paths, FerriteCore canonical empty property map, RailOptimization lane
 * batching &amp; physics, SLO structure assembly cache, FastNoise zero-alloc
 * palette counting, Alternate Current redstone, and universal plugin
 * compatibility) are always-on invariants of AstraMC. This configuration only
 * exposes gameplay, tuning, and throttling knobs.</p>
 */
public final class AstraConfig {

    private static final Logger LOGGER = LoggerFactory.getLogger("AstraMC");
    private static AstraConfig instance = new AstraConfig(
        Tracking.DEFAULTS, Rails.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS
    );

    /** Tracking range & sync cadence tuning. */
    public final Tracking tracking;
    /** Minecart speed cap tuning. */
    public final Rails rails;
    /** Per-region block entity tick budget. */
    public final BlockEntities blockEntities;
    /** Recipe packet pacing. */
    public final Recipes recipes;

    private AstraConfig(
        final Tracking tracking, final Rails rails,
        final BlockEntities blockEntities, final Recipes recipes
    ) {
        this.tracking = tracking;
        this.rails = rails;
        this.blockEntities = blockEntities;
        this.recipes = recipes;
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
                    Tracking.DEFAULTS, Rails.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS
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
        final Map<String, Object> perTypeMap = section(trackingMap, "per-entity-type");
        final Map<String, Integer> overrides = new java.util.LinkedHashMap<>();
        for (final Map.Entry<String, Object> entry : perTypeMap.entrySet()) {
            if (entry.getValue() instanceof final Number n) {
                overrides.put(entry.getKey().toLowerCase(java.util.Locale.ROOT), n.intValue());
            }
        }
        instance = new AstraConfig(
            new Tracking(
                Map.copyOf(overrides),
                clamp(getDouble(trackingMap, "range-multiplier", Tracking.DEFAULTS.rangeMultiplier), 0.1D, 32.0D),
                (int) Math.min(1024, Math.max(1, getLong(trackingMap, "update-interval", Tracking.DEFAULTS.updateInterval)))
            ),
            new Rails(
                clamp(getDouble(railsMap, "max-speed-multiplier", Rails.DEFAULTS.maxSpeedMultiplier), 1.0D, 8.0D)
            ),
            new BlockEntities(
                (int) Math.min(Integer.MAX_VALUE, getLong(beMap, "max-ticks-per-region", BlockEntities.DEFAULTS.maxTicksPerRegion))
            ),
            new Recipes(
                (int) Math.min(60_000, Math.max(0, getLong(recipesMap, "place-cooldown-ms", Recipes.DEFAULTS.placeCooldownMs)))
            )
        );
        LOGGER.info(
            "AstraMC: config loaded (tracking.overrides={}, tracking.range-multiplier={}, tracking.update-interval={}, rails.max-speed-multiplier={}, blockentities.max-ticks-per-region={}, recipes.place-cooldown-ms={})",
            overrides.size(), instance.tracking.rangeMultiplier, instance.tracking.updateInterval,
            instance.rails.maxSpeedMultiplier, instance.blockEntities.maxTicksPerRegion,
            instance.recipes.placeCooldownMs
        );
    }

    private static void writeDefault(final Path file) {
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(file, """
                # AstraMC configuration.
                # Values are read once at startup; restart to apply changes.
                # Region threading, universal plugin compatibility, and core
                # performance optimizations are always enabled.

                tracking:
                  # Global multiplier applied to every entity tracking range.
                  # 1.0 = vanilla. Clamped to [0.1, 32.0].
                  range-multiplier: 1.0
                  # Stagger tracker position-sync across ticks round-robin by
                  # entity id. 1 = sync every tick (vanilla). Higher values spread
                  # tracker work; entity motion fidelity reduces accordingly.
                  # Clamped to [1, 1024].
                  update-interval: 1
                  # Per-entity-type tracking range overrides in blocks, keyed by
                  # entity type id, e.g.  minecraft:cow: 32. Overrides beat the
                  # global multiplier.
                  per-entity-type: {}

                rails:
                  # Speed cap multiplier applied to minecart max speed.
                  # Clamped to [1.0, 8.0].
                  max-speed-multiplier: 2.5

                blockentities:
                  # Per-region block entity tick budget: overloaded regions
                  # spread block entity ticks across following ticks (round
                  # robin); removal checks still run every tick.
                  # -1 = unlimited (vanilla).
                  max-ticks-per-region: -1

                recipes:
                  # Minimum delay (ms) between recipe-book placement packets
                  # per player; extra packets are silently dropped (never
                  # kicked). 0 = Paper's spam limiter only.
                  place-cooldown-ms: 0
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

    private static double clamp(final double value, final double min, final double max) {
        return Math.max(min, Math.min(max, value));
    }

    /** Minecart rail speed tuning. Immutable once loaded. */
    public record Rails(double maxSpeedMultiplier) {
        static final Rails DEFAULTS = new Rails(2.5D);
    }

    /** Block entity tick budget. Immutable once loaded. */
    public record BlockEntities(int maxTicksPerRegion) {
        static final BlockEntities DEFAULTS = new BlockEntities(-1);
    }

    /** Recipe packet pacing. Immutable once loaded. */
    public record Recipes(int placeCooldownMs) {
        static final Recipes DEFAULTS = new Recipes(0);
    }

    /** Tracking range & sync cadence control. */
    public static final class Tracking {
        static final Tracking DEFAULTS = new Tracking(Map.of(), 1.0D, 1);
        private final Map<String, Integer> raw;
        private final double rangeMultiplier;
        private final int updateInterval;
        private volatile Map<net.minecraft.world.entity.EntityType<?>, Integer> resolved;

        public Tracking(final Map<String, Integer> raw, final double rangeMultiplier, final int updateInterval) {
            this.raw = raw;
            this.rangeMultiplier = rangeMultiplier;
            this.updateInterval = updateInterval;
        }

        /** Raw entity-type-id -> range map as configured. */
        public Map<String, Integer> raw() {
            return this.raw;
        }

        /** Global tracking range multiplier (1.0 = vanilla). */
        public double rangeMultiplier() {
            return this.rangeMultiplier;
        }

        /** Tracker sync staggering interval (1 = every tick). */
        public int updateInterval() {
            return this.updateInterval;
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
