# AstraMC — Port Inventory & Attribution

AstraMC is a GPLv3 fork of Folia (MC 1.21.11) whose architecture IS regional
multithreading (no modes, no switches) with native ports of the server-side
optimization mods selected for the 100-player Aternos target. Universal
legacy-plugin compatibility is always on (scheduler bridge), not a mode.

All ports are **native mechanism implementations inside the fork** (no Fabric
loader, no mixins). Core optimizations are **always-on invariants**; only
gameplay, tracking, and throttling knobs are exposed in `config/astramc.yml`.

## Ported as native mechanisms

| # | Upstream mod | License | Ported mechanism | Config key | Default |
|---|---|---|---|---|---|
| 1 | VMP (verymanyplayers) | MIT | Tracker sync staggering (`update-interval`, round-robin by entity id) + global tracking-range multiplier + per-entity-type range overrides | `tracking.update-interval` / `range-multiplier` / `per-entity-type` | 1 / 1.0 / {} |
| 2 | Krypton | LGPL-3.0 | Netty `FlushConsolidationHandler(256, true)` inlined at the head of every connection pipeline + eager compression setup (fewer syscall flushes under packet bursts) | (always on) | — |
| 3 | Lithium | LGPL-3.0 | GoalSelector empty-set fast paths (goal-less entities skip cleanup/update/tick loops entirely) | (always on) | — |
| 4 | ServerCore | MIT | Per-region block-entity tick budget: overloaded regions spread BE ticks across following ticks; removal checks still run every tick | `blockentities.max-ticks-per-region` | -1 (unlimited) |
| 5 | Alternate Current (Space Walker) | MIT | Engine **selection**: Paper ships the complete AC redstone engine; AstraMC makes it the default for every world via the ServerLevel hook | `redstone.implementation` | alternate-current |
| 6 | RecipeCooldown | MIT | Minimum delay between `ServerboundPlaceRecipe` packets per player (silent drop, no kick) | `recipes.place-cooldown-ms` | 0 (off) |
| 7 | RailOptimization | GPL-3.0 | Batched powered-rail lane updates (flat rails; always on) + minecart physics tuning (reduced empty-cart slowdown always on + configurable max-speed multiplier) | `rails.max-speed-multiplier` | 2.5 |
| 8 | FerriteCore | LGPL-3.0 | Canonical shared empty property map for property-less block states (thousands of instances at registry init). Note: the heavy blockstate table dedup is already native via Moonrise's `ZeroCollidingReferenceStateTable` | (always on) | — |
| 9 | Entity view distance class of mods | mixed | Per-entity-type tracking range overrides (blocks), independent of world view distance | `tracking.per-entity-type` | {} |
| 10 | Structure Layout Optimizer | MIT | Per-(template,rotation) memoization of zero-offset bounding boxes + jigsaw piece lists in SinglePoolElement (ConcurrentHashMap, region-thread safe) | (always on) | — |
| 11 | FastNoise (subset) | MIT | Zero-alloc int[] histogram replaces map+boxing in PalettedContainer.count hot path | (always on) | — |
| 12 | AstraMC original | GPLv3 | Universal plugin compatibility: `folia-supported` gate removed, Bukkit scheduler bridged onto region schedulers (sync->global region, async->async, cancellation included) | (always on) | — |

## Covered by the Folia/Moonrise baseline (no port needed)

- **Lithium** collision/entity-lookup/blockstate-access cores — already native
  via Moonrise (`collisions`, `blockstate_propertyaccess`, entity lookup patches).
- **Alternate Current / Eigencraft** — shipped inside Paper's redstone
  implementation selector; AstraMC flips the default (see #7).
- **C2ME** — chunk generation parallelism is inherent to Folia's chunk system.
- **ScalableLux / Starlight** — the light engine is Moonrise/Starlight native.
- **Structure Layout Optimizer** — Paper already caches
  `StructureStart.cachedBoundingBox`; the recompute hotspot is gone.

## Deferred (documented honestly)

- **Fast Noise (zfastnoise algorithm swap)** — vanilla 1.21.11 already skips
  zero-amplitude octaves at construction; replacing `ImprovedNoise` with the
  zfastnoise algorithms requires porting upstream source files, scheduled
  post-1.0. No behavioral difference; worldgen-only CPU delta.
- **Alternate Current full engine re-vendor** — unnecessary: Paper's built-in
  AC engine is the same upstream algorithm, already region-adapted by Folia.

## Not included (by decision)

- **Spark** — profiler, not an optimizer. AstraMC EXCISES it from the build
  (spark-paper/spark-api dependencies removed in folia-server/build.gradle.kts):
  nothing in the jar embeds, bundles, or reports to spark/lucko artifacts.
- **Ksyxis** (spawn-chunk removal), **Chunky Pregenerator** — excluded per
  project decision.
- **View Distance Fix** — All-Rights-Reserved license; excluded (net-clean
  room rule). The same practical effect is achievable via
  `server.properties` view/simulation distance + `tracking.range-multiplier`.

## Runtime defect found & fixed by our own benchmark campaign

- `LevelChunkSection` was missing Moonrise's `BlockCountingChunkSection`
  patch (lost in the decompile): sections failed to cast at block-ticking
  time (`ClassCastException` on first block-ticking chunk). Restored natively:
  interface + ticking-position list maintenance in `setBlockState`, rebuild in
  `recalcBlockCounts`, copy in the section copy constructor. A systemic audit
  of every `ca.spottedleaf.*` interface cast confirmed this was the only lost
  patch.

## Benchmark methodology & results (self-run)

Sandbox: 2 vCPU / 4 GB RAM, SerialGC 1400m, flat world, vd=4/sd=4, no plugins.
Load driven identically through each server console (`scripts/bench_drive.py`);
entity counts verified via `kill` feedback. Comparison baseline: stock Paper
1.21.11 build 132.

| Scenario | Stock Paper | AstraMC (compat, 1 tick thread) |
|---|---|---|
| 15,000 AI cows — time to reach full 20 TPS after boot | ~3.5 min | ~60 s |
| 15,000 AI cows — steady state | 20 TPS | 20 TPS @ 27–32 MSPT (~60% util) |
| 25,000 cows (over capacity) | ~1.9 TPS | ~2.0–2.1 TPS |
| 8,000 NoAI cows | 20 TPS | 20 TPS @ 42–45 MSPT |
| 3,000 mixed-value XP orbs, one pile | 2,939 entities left | **169 left (17x fewer)** @ 0.6 MSPT |

Notes:
- The sandbox exposes 2 cores, so both `compat` and `folia` modes run one tick
  thread here; multi-thread region scaling needs >=4-core hosts (Aternos free
  tier is ~2 shared vCPU, where compat mode is the correct default).
- Cow-AI steady state is Moonrise-optimized in both servers, hence parity; the
  AstraMC deltas show up in warmup time and in ported-mechanism workloads
  (orb farms, redstone, tracker-heavy player loads, recipe spam).
- Raw logs: `logs/bench-*.log`.

## M4 addendum — real-world legacy plugin compat (measured)

Downloaded from upstream releases and booted in `compat` mode
(logs/plugintest-compat.log):

- **Vault 1.7.3-b131** (legacy Bukkit, no folia-supported flag): loads,
  enables, registers economy/permission services.
- **EssentialsX 2.20.1**: loads, enables, generates configs. (Its
  "unsupported server version" line is Essentials' cosmetic fork-detection
  warning, common on all forks; the plugin enabled.)

Same plugins under `folia` mode (logs/plugintest-folia.log): both correctly
**refused** ("not marked as supporting Folia!") — stock Folia semantics are
preserved byte-for-byte when compat mode is off.

## M5 addendum — anti-xray

Paper's Async Anti-Xray engine ships intact in AstraMC (config:
`config/paper-world-defaults.yml` → `anticheat.anti-xray.engine-mode`,
1/2/3). Verified: engine-mode 2 boots clean and the chunk-send pipeline —
which runs through the restored `LevelChunkSection.write(ChunkPacketInfo)`
path — serializes chunks without error. Client-side visual verification is
part of the real-server test pass.
