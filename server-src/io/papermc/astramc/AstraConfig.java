package io.papermc.astramc;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.yaml.snakeyaml.Yaml;

/**
 * AstraMC native configuration (config/astramc.yml).
 *
 * <p>Loaded once during Main.main() before any plugin discovery. All values
 * have safe in-code defaults; a commented default file is written when the
 * file is missing. Values are intentionally not hot-reloadable: they are read
 * on tick threads by multiple regions, so a frozen immutable instance is the
 * thread-safety contract (region threads may read concurrently while the file
 * is edited).</p>
 *
 * <p>Sections mirror the upstream optimization mods ported natively per the
 * AstraMC porting plan (license attribution in docs/INVENTORY.md and
 * download/PORTS.md). AstraMC is Folia-native: regionized multithreading is
 * always on and all Paper/Spigot/Bukkit/Folia plugins load out of the box
 * (universal plugin compatibility is core behavior, not a configurable
 * mode).</p>
 */
public final class AstraConfig {

    private static final Logger LOGGER = LoggerFactory.getLogger("AstraMC");
    private static AstraConfig instance = new AstraConfig(
        Clumps.DEFAULTS, Portal.DEFAULTS, Tracking.DEFAULTS, Rails.DEFAULTS,
        Network.DEFAULTS, Ai.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS,
        Worldgen.DEFAULTS
    );

    /** XP orb merging (Clumps-inspired). */
    public final Clumps clumps;
    /** Nether portal transport mode (Disable-Portal-Checks-inspired). */
    public final Portal portal;
    /** Tracking range control (VMP/entity-view-distance-inspired). */
    public final Tracking tracking;
    /** Minecart rail tuning (RailOptimization-inspired). */
    public final Rails rails;
    /** Network pipeline tuning (Krypton-inspired). */
    public final Network network;
    /** Mob AI fast paths (Lithium-inspired). */
    public final Ai ai;
    /** Block entity tick budget (ServerCore-inspired). */
    public final BlockEntities blockEntities;
    /** Recipe packet pacing (RecipeCooldown-inspired). */
    public final Recipes recipes;
    /** World generation tuning (SLO/FastNoise-inspired). */
    public final Worldgen worldgen;

    private AstraConfig(
        final Clumps clumps, final Portal portal, final Tracking tracking, final Rails rails,
        final Network network, final Ai ai, final BlockEntities blockEntities, final Recipes recipes,
        final Worldgen worldgen
    ) {
        this.clumps = clumps;
        this.portal = portal;
        this.tracking = tracking;
        this.rails = rails;
        this.network = network;
        this.ai = ai;
        this.blockEntities = blockEntities;
        this.recipes = recipes;
        this.worldgen = worldgen;
    }

    public static AstraConfig get() {
        return instance;
    }

    // AstraMC start - section accessors (call sites may use either field or method style)
    public Clumps clumps() {
        return this.clumps;
    }

    public Portal portal() {
        return this.portal;
    }

    public Tracking tracking() {
        return this.tracking;
    }

    public Rails rails() {
        return this.rails;
    }

    public Network network() {
        return this.network;
    }

    public Ai ai() {
        return this.ai;
    }

    public BlockEntities blockEntities() {
        return this.blockEntities;
    }

    public Recipes recipes() {
        return this.recipes;
    }

    public Worldgen worldgen() {
        return this.worldgen;
    }
    // AstraMC end - section accessors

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
                    Clumps.DEFAULTS, Portal.DEFAULTS, Tracking.DEFAULTS, Rails.DEFAULTS,
                    Network.DEFAULTS, Ai.DEFAULTS, BlockEntities.DEFAULTS, Recipes.DEFAULTS,
                    Worldgen.DEFAULTS
                );
                return;
            }
        } else {
            root = Map.of();
            writeDefault(file);
        }
        final Map<String, Object> clumpsMap = section(root, "clumps");
        final Map<String, Object> portalMap = section(root, "portal");
        final Map<String, Object> railsMap = section(root, "rails");
        final Map<String, Object> trackingMap = section(root, "tracking");
        final Map<String, Object> networkMap = section(root, "network");
        final Map<String, Object> aiMap = section(root, "ai");
        final Map<String, Object> beMap = section(root, "blockentities");
        final Map<String, Object> recipesMap = section(root, "recipes");
        final Map<String, Object> worldgenMap = section(root, "worldgen");
        final Map<String, Object> perTypeMap = section(trackingMap, "per-entity-type");
        final Map<String, Integer> overrides = new java.util.LinkedHashMap<>();
        for (final Map.Entry<String, Object> entry : perTypeMap.entrySet()) {
            if (entry.getValue() instanceof final Number n) {
                overrides.put(entry.getKey().toLowerCase(java.util.Locale.ROOT), n.intValue());
            }
        }
        instance = new AstraConfig(
            new Clumps(
                getBool(clumpsMap, "enabled", Clumps.DEFAULTS.enabled),
                clamp(getDouble(clumpsMap, "merge-radius", Clumps.DEFAULTS.mergeRadius), 0.0D, 8.0D),
                (int) Math.min(Integer.MAX_VALUE, Math.max(1, getLong(clumpsMap, "max-orb-value", Clumps.DEFAULTS.maxOrbValue)))
            ),
            new Portal(
                PortalMode.parse(getString(portalMap, "nether-mode", Portal.DEFAULTS.netherMode().id))
            ),
            new Tracking(
                Map.copyOf(overrides),
                clamp(getDouble(trackingMap, "range-multiplier", Tracking.DEFAULTS.rangeMultiplier), 0.1D, 32.0D),
                (int) Math.min(1024, Math.max(1, getLong(trackingMap, "update-interval", Tracking.DEFAULTS.updateInterval)))
            ),
            new Rails(
                getBool(railsMap, "powered-fast", Rails.DEFAULTS.poweredFast()),
                getBool(railsMap, "optimized-physics", Rails.DEFAULTS.optimizedPhysics()),
                clamp(getDouble(railsMap, "max-speed-multiplier", Rails.DEFAULTS.maxSpeedMultiplier), 1.0D, 8.0D)
            ),
            new Network(
                getBool(networkMap, "flush-consolidation", Network.DEFAULTS.flushConsolidation)
            ),
            new Ai(
                getBool(aiMap, "fast-goals", Ai.DEFAULTS.fastGoals)
            ),
            new BlockEntities(
                (int) Math.min(Integer.MAX_VALUE, getLong(beMap, "max-ticks-per-region", BlockEntities.DEFAULTS.maxTicksPerRegion))
            ),
            new Recipes(
                (int) Math.min(60_000, Math.max(0, getLong(recipesMap, "place-cooldown-ms", Recipes.DEFAULTS.placeCooldownMs)))
            ),
            new Worldgen(
                getBool(worldgenMap, "structure-assembly-cache", Worldgen.DEFAULTS.structureAssemblyCache),
                getBool(worldgenMap, "zero-alloc-palette-count", Worldgen.DEFAULTS.zeroAllocPaletteCount)
            )
        );
        LOGGER.info(
            "AstraMC: config loaded (clumps.enabled={}, portal.nether-mode={}, tracking.overrides={}, tracking.range-multiplier={}, tracking.update-interval={}, rails.powered-fast={}, rails.optimized-physics={}, rails.max-speed-multiplier={}, network.flush-consolidation={}, ai.fast-goals={}, blockentities.max-ticks-per-region={}, recipes.place-cooldown-ms={}, worldgen.structure-assembly-cache={}, worldgen.zero-alloc-palette-count={})",
            instance.clumps.enabled, instance.portal.netherMode().id, overrides.size(),
            instance.tracking.rangeMultiplier, instance.tracking.updateInterval,
            instance.rails.poweredFast(), instance.rails.optimizedPhysics(), instance.rails.maxSpeedMultiplier,
            instance.network.flushConsolidation, instance.ai.fastGoals,
            instance.blockEntities.maxTicksPerRegion, instance.recipes.placeCooldownMs,
            instance.worldgen.structureAssemblyCache, instance.worldgen.zeroAllocPaletteCount
        );
    }

    private static void writeDefault(final Path file) {
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(file, """
                # AstraMC native configuration.
                # Values are read once at startup; restart to apply changes.
                # AstraMC is region-threaded (Folia-native) with universal plugin
                # compatibility always on; these keys tune native optimization ports.

                clumps:
                  # Merge nearby XP orbs into fewer orbs (Clumps-inspired mechanism,
                  # native implementation). Reduces entity counts in farms.
                  enabled: true
                  # Search radius (blocks) for merge candidates. Keep small: large
                  # radii both cost more per scan and merge orbs players expect to
                  # stay separate. Clamped to [0.0, 8.0].
                  merge-radius: 0.5
                  # A merged orb never holds more than this much XP. Prevents
                  # unbounded single-orb values. Clamped to [1, 2147483647].
                  max-orb-value: 4000000

                portal:
                  # Nether portal teleport handling: vanilla = full destination
                  # search (portal creation, POI scans), fast = complete the
                  # teleport at scaled coordinates directly (no chunk-load
                  # bursts). Unknown values fall back to vanilla.
                  nether-mode: vanilla

                tracking:
                  # Global multiplier applied to every entity tracking range
                  # (VMP-inspired). 1.0 = vanilla. Clamped to [0.1, 32.0].
                  range-multiplier: 1.0
                  # Stagger tracker position-sync across ticks round-robin by
                  # entity id (VMP-inspired). 1 = sync every tick (vanilla).
                  # Higher values spread tracker work; entity motion fidelity
                  # reduces accordingly. Clamped to [1, 1024].
                  update-interval: 1
                  # Per-entity-type tracking range overrides in blocks, keyed by
                  # entity type id, e.g.  minecraft:cow: 32. Overrides beat the
                  # global multiplier.
                  per-entity-type: {}

                rails:
                  # Batched powered-rail power lanes (RailOptimization-inspired
                  # mechanism, native implementation): powers/depowers whole
                  # rail lanes with suppressed neighbor cascades, then fires
                  # only the edge updates. Same redstone semantics, fewer
                  # redundant block updates.
                  powered-fast: true
                  # Minecart physics tuning (RailOptimization-inspired): raises
                  # the speed cap and reduces empty-cart slowdown so long
                  # powered-rail lines hold speed.
                  optimized-physics: true
                  # Speed cap multiplier applied to minecart max speed.
                  # Clamped to [1.0, 8.0].
                  max-speed-multiplier: 2.5

                network:
                  # Netty flush consolidation at the head of every connection
                  # pipeline (Krypton-inspired): fewer syscall flushes under
                  # packet bursts. No observable latency change at these
                  # batch sizes.
                  flush-consolidation: true

                ai:
                  # Skip the goal selector loops entirely for entities that
                  # registered zero goals (Lithium-inspired fast path).
                  fast-goals: true

                blockentities:
                  # Per-region block entity tick budget: overloaded regions
                  # spread block entity ticks across following ticks (round
                  # robin); removal checks still run every tick.
                  # -1 = vanilla (no budget).
                  max-ticks-per-region: -1

                recipes:
                  # Minimum delay (ms) between recipe-book placement packets
                  # per player; extra packets are silently dropped (never
                  # kicked). 0 = vanilla (Paper's spam limiter only).
                  place-cooldown-ms: 0

                worldgen:
                  # Memoize deterministic structure-template lookups during
                  # jigsaw assembly (SLO-inspired): candidate bounding boxes
                  # and jigsaw block lists are cached per rotation instead of
                  # re-walking template data per candidate. Output identical.
                  structure-assembly-cache: true
                  # Zero-allocation palette block counting (FastNoise-
                  # inspired): counts non-empty blocks with a primitive array
                  # instead of a hash map. Output identical.
                  zero-alloc-palette-count: true

                # -----------------------------------------------------------------
                # Additional upstream (Paper/Folia) optimization keys that AstraMC
                # surfaces or validates (see download/PORTS.md):
                #   config/paper-world-defaults.yml -> misc.redstone-implementation:
                #       alternate_current = Alternate Current redstone engine
                #       (SpaceWalker's algorithm, shipped by Folia upstream;
                #       up to 30x lower redstone-dust MSPT, vanilla-parity).
                #   config/paper-world-defaults.yml -> anti-xray.enabled / engine-mode:
                #       Paper's anti-xray (engine modes 1/2) is present and
                #       region-thread-safe; enable per world as desired.
                # -----------------------------------------------------------------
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

    private static boolean getBool(final Map<String, Object> section, final String key, final boolean def) {
        final Object value = section.get(key);
        return value instanceof final Boolean b ? b : def;
    }

    private static double getDouble(final Map<String, Object> section, final String key, final double def) {
        final Object value = section.get(key);
        return value instanceof final Number n ? n.doubleValue() : def;
    }

    private static long getLong(final Map<String, Object> section, final String key, final long def) {
        final Object value = section.get(key);
        return value instanceof final Number n ? n.longValue() : def;
    }

    private static String getString(final Map<String, Object> section, final String key, final String def) {
        final Object value = section.get(key);
        return value instanceof final String s && !s.isBlank() ? s.trim().toLowerCase(java.util.Locale.ROOT) : def;
    }

    private static double clamp(final double value, final double min, final double max) {
        return Math.max(min, Math.min(max, value));
    }

    /** Clumps-inspired XP orb merging settings. Immutable once loaded. */
    public record Clumps(boolean enabled, double mergeRadius, int maxOrbValue) {
        static final Clumps DEFAULTS = new Clumps(true, 0.5D, 4_000_000);
    }

    /** Nether portal transport settings. Immutable once loaded. */
    public record Rails(boolean poweredFast, boolean optimizedPhysics, double maxSpeedMultiplier) {
        static final Rails DEFAULTS = new Rails(true, true, 2.5D);
    }

    public record Portal(PortalMode netherMode) {
        static final Portal DEFAULTS = new Portal(PortalMode.VANILLA);
    }

    /** Network pipeline settings (Krypton-inspired). Immutable once loaded. */
    public record Network(boolean flushConsolidation) {
        static final Network DEFAULTS = new Network(true);
    }

    /** Mob AI settings (Lithium-inspired). Immutable once loaded. */
    public record Ai(boolean fastGoals) {
        static final Ai DEFAULTS = new Ai(true);
    }

    /** Block entity tick budget (ServerCore-inspired). Immutable once loaded. */
    public record BlockEntities(int maxTicksPerRegion) {
        static final BlockEntities DEFAULTS = new BlockEntities(-1);
    }

    /** Recipe packet pacing (RecipeCooldown-inspired). Immutable once loaded. */
    public record Recipes(int placeCooldownMs) {
        static final Recipes DEFAULTS = new Recipes(0);
    }

    /** World generation tuning (SLO/FastNoise-inspired). Immutable once loaded. */
    public record Worldgen(boolean structureAssemblyCache, boolean zeroAllocPaletteCount) {
        static final Worldgen DEFAULTS = new Worldgen(true, true);
    }

    /** Tracking range control (VMP/entity-view-distance-inspired). */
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

    /** Nether portal transport modes. */
    public enum PortalMode {
        VANILLA("vanilla"),
        FAST("fast");

        /** Config identifier. */
        public final String id;

        PortalMode(final String id) {
            this.id = id;
        }

        /** Parses a config value; unknown values fall back to vanilla. */
        public static PortalMode parse(final String value) {
            for (final PortalMode mode : values()) {
                if (mode.id.equals(value)) {
                    return mode;
                }
            }
            return VANILLA;
        }
    }
}
