# Optimization Feature Inventory — Folia-Based Optimized Server Fork

> Living document. Status values: PLANNED → RESEARCHING → DESIGNING → IMPLEMENTING → TESTING → VERIFIED-NATIVE / SATISFIED-EXISTING / DEFERRED / REJECTED.
> Every entry records provenance + license so reuse decisions are auditable.

## A. In-scope optimization mods

| # | Mod | Mechanism (what work it makes cheaper) | Source | License | Target subsystem | Native implementation in AstraMC | Status |
|---|-----|----------------------------------------|--------|---------|------------------|-----------------------------------|--------|
| 1 | Lithium | Hot-path rewrites: physics/collisions, mob AI goal selection, block ticking, fluid/scheduled ticks | github.com/CaffeineMC/lithium-fabric | LGPL-3.0 | world/entity ticking | Native goal-selector fast paths in `GoalSelector.tick()` / `tickRunningGoals()` (empty goal sets skip work). Collision, entity-lookup and blockstate-access cores come from Paper/Moonrise. | VERIFIED-NATIVE (ported subset) |
| 2 | FerriteCore | Memory dedup: blockstate property tables, palette storage, model dedup | github.com/malte0811/FerriteCore | MIT | registries/heap | Canonical shared empty property map in `StateHolder` for property-less block states; heavier blockstate tables already use Moonrise's reference table. | VERIFIED-NATIVE (ported subset) |
| 3 | Krypton | Velocity-derived Netty handlers, flush consolidation, packet serialization | github.com/astei/krypton | LGPL-3.0 | network stack | Inline `FlushConsolidationHandler(256, true)` at connection pipeline head + eager compression setup ordering after set-compression. | VERIFIED-NATIVE |
| 4 | C2ME | Multithreaded chunk generation/IO/loading | github.com/RelativityMC/C2ME-fabric | LGPL-3.0 | chunk system | Chunk generation/IO parallelism is inherent to Moonrise + Folia region/chunk workers; AstraMC sizes the pools from CPU topology. No separate port. | SATISFIED-EXISTING |
| 5 | ScalableLux | Starlight-fork rewritten light engine, parallel light updates | github.com/RelativityMC/ScalableLux | LGPL-3.0 | light engine | Light engine is the Moonrise/Starlight-native implementation shipped in the Paper/Folia baseline. | SATISFIED-EXISTING |
| 6 | VMP | Area maps, tracker caching, custom chunk sending, per-player render distance, rate limits | github.com/RelativityMC/VMP-fabric | MIT | tracking/networking | Tracker sync staggering round-robin (`tracking.update-interval`), global tracking range multiplier (`tracking.range-multiplier`), per-entity-type ranges. Area maps/custom chunk sending/per-player render distance not ported. | VERIFIED-NATIVE (tracking subset) |
| 7 | ServerCore | Dynamic view/sim distance from performance, block-entity budgets, entity activation, mobcaps | github.com/Wesley1808/ServerCore | MIT | entity ticking/config | Per-region block-entity tick budget with round-robin cursor (`blockentities.max-ticks-per-region`) and closed-loop dynamic ladder (`AstraDynamicManager`) fed by real per-region tick durations, with per-knob enable/fixed/min/max/step/interval. Activation range / villager lobotomization / mobcaps not ported. | VERIFIED-NATIVE (budget + dynamic subset) |
| 8 | Fast Noise | Worldgen storage path optimizations; palette counting | codeberg.org/ZenXArch/FastNoise (Modrinth: zfastnoise) | MPL-2.0 | worldgen | Zero-allocation `int[]` histogram in `PalettedContainer.count` replaces map/boxing. Full `ImprovedNoise` algorithm swap deferred (vanilla 1.21.11 already skips zero-amplitude octaves). | VERIFIED-NATIVE (palette-count subset) |
| 10 | Structure Layout Optimizer | Jigsaw structure assembly optimizations | github.com/TelepathicGrunt/StructureLayoutOptimizer | MIT | worldgen | Per-(element, rotation) `ConcurrentHashMap` caches for `BlockPos.ZERO` bounding boxes and jigsaw block lists in `SinglePoolElement`. | VERIFIED-NATIVE |
| 11 | Alternate Current | Non-locational redstone dust power calculation | github.com/SpaceWalkerRS/alternate-current | MIT | redstone | Paper's built-in Alternate Current engine selected as the world default via `WorldConfiguration.Misc.redstoneImplementation`. Re-vendoring the upstream source is unnecessary. | VERIFIED-NATIVE (default toggled) |
| 12 | RailOptimization | Powered/activator rail state updates, minecart physics tuning | github.com/EasterGhost/RailOptimization | GPL-3.0 | rails/redstone | Natively ported `PoweredRailBlock` lane batching (`ports/PoweredRailBlock.java.ported`); minecart speed multiplier and empty-cart slowdown floor configurable. Gameplay-affecting defaults are exact vanilla no-ops (`1.0`, `0.0`). | VERIFIED-NATIVE |
| 13 | Disable Portal Checks | Skips portal destination lookups/scans on entity transport | Modrinth: disable-portal-checks | CC0-1.0 | portal handling | Not ported: upstream abandoned and skipping portal checks changes vanilla gameplay allocation/visibility semantics. | REJECTED (out of scope) |
| 14 | RecipeCooldown | Throttles client crafting-recipe request spam | github.com/AmberIsFrozen/RecipeCooldown | MIT | network | Per-player minimum delay before a recipe-place packet is accepted; excess silently dropped, never kicked. Default `0` = vanilla no-op. | VERIFIED-NATIVE (opt-in) |
| 15 | View Distance Fix | Server rewrites chunk-cache radius packets for client-side fog | github.com/henkelmax/view-distance-fix | **NO LICENSE (ARR)** | network/packets | Not ported; no code viewed/used. Server-side alternatives are `view-distance`/`simulation-distance` and `tracking.range-multiplier`. | REJECTED (ARR) |
| 16 | entity-view-distance | Per-entity-type entity tracking distance | Modrinth: entity-view-distance | LGPL-3.0 | tracking | Per-entity-type tracking range overrides in `tracking.per-entity-type`, sharing the VMP tracking hook. | VERIFIED-NATIVE (folded into tracking) |

## B. Reference implementations / sources consulted (not bundled)

| Project | Role | License | Notes |
|---------|------|---------|-------|
| PaperMC/Folia | **Foundation** | GPL family | Fork base; `ver/1.21.11`, materialized via paperweight, AstraMC applied by `scripts/apply_astramc.py` |
| PaperMC/Paper | Upstream baseline & native optimizations | GPL family | Comparator in benchmarks; source of Moonrise/Paper optimizations retained in the fork |
| ServerCore | Dynamic-manager design reference | MIT | Adapted (not copied) as the closed-loop ladder in `AstraDynamicManager`; Fabric-specific code not included |
| VMP / Lithium / Krypton / FerriteCore / RailOptimization / FastNoise / SLO / Alternate Current / RecipeCooldown | Optimization references | per table above | Native clean-room mechanism ports; attribution recorded above |

## C. Explicitly out of scope

| Item | Reason |
|------|--------|
| Spark | Profiler, not an optimizer; excised from the build (no bundled/reporting dependency). Use an external profiler when diagnosing. |
| Ksyxis | Removes spawn chunks = vanilla world-behaviour change; also removed from vanilla 1.21.11 (`spawnChunkRadius` gamerule gone). |
| Chunky Pregenerator | Bulk pre-generation shifts work to a prep phase rather than optimizing steady-state ticking. |
| Disable Portal Checks | Gameplay-affecting shortcut with abandoned upstream; not ported. |
| View Distance Fix | ARR reference; clean-room alternative not implemented. |
| Sodium / EntityCulling / client mods | Client-side; outside server scope. |

## D. Compatibility targets

| Ecosystem | Expectation | State |
|-----------|-------------|-------|
| Folia plugins | Native platform; region threading | Inherited from Folia, with AstraMC threading/dynamic optimizations |
| Paper plugins | Load and run under Folia behaviour; `folia-supported` respected | Gate removed so all load; Paper APIs retained; scheduler/teleport bridge fills legacy Bukkit calls. See `docs/PLUGIN_COMPAT.md` for documented region-context semantics |
| Bukkit/Spigot legacy plugins | Load unconditionally; legacy scheduler/teleport bridged | Always-on bridge in `CraftScheduler` + `CraftPlayer`/entity teleport paths; synthetic probe verified; real-plugin corpus passed on the built jar (WorldEdit 7.4.2, LuckPerms 5.5.95, Chunky 1.4.40, EssentialsX 2.22.0, Vault 1.7.3: all enabled, 5/5 bots, zero errors, clean shutdown) via `scripts/fetch_plugins.py` + `scripts/corpus_test.sh` |

## E. Anti-xray

Paper/Folia's native Async Anti-Xray engine is inherited unchanged by the fork
(`config/paper-world-defaults.yml` → `anticheat.anti-xray`, engine-modes 1/2/3).
AstraMC does not add custom anti-xray code. Dedicated per-mode runtime
validation against the current build is not recorded in this repository yet;
treat anti-xray validation as an open verification item rather than a claimed
result.

## F. Threading / runtime architecture entries (AstraMC original, GPLv3)

| Feature | Mechanism | Config | State |
|---------|-----------|--------|-------|
| Calculation-based thread sizing | Tick regions = all logical CPUs; Moonrise workers = `max(1, cores-1)`; IO = `max(2, cores/2)`; async = `max(4, cores)`; Netty = `max(4, cores)`; chat = `max(2, cores/4)` / `max(core, cores)`. Explicit `astramc.yml` wins, then legacy Folia/Paper config, then calculation | `threading.*` | VERIFIED-NATIVE |
| Closed-loop dynamic ladder | Per-region tick durations sampled at scheduler boundary; mean MSPT + overloaded-tick-share overload detection; ordered shed/restore over 5 knobs with per-knob enable/fixed/min/max/step/interval and saturation invariant | `dynamic.*` | VERIFIED-NATIVE |
| Deep Folia hot paths | Cached scheduler snapshots / COW iteration, reusable connection tick scratch buffers, `HandlerList` membership-version cache, lazy in-progress `TickTime` primitives, event-listener empty skip, receiver-only time packets | always-on | VERIFIED-NATIVE |
