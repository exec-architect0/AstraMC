# AstraMC — Port Inventory & Attribution

AstraMC is a GPLv3 fork of Folia (Minecraft 1.21.11) whose architecture **is**
regional multithreading and universal plugin loading — there are no modes and
no switches. The optimization stack is implemented natively in-tree by
`scripts/apply_astramc.py` onto the materialized Folia tree (no Fabric runtime,
no mixin loader, no `unipaper.yml`).

Core performance mechanisms are **always-on** code invariants. Knobs that
change gameplay or throttling are exposed in `config/astramc.yml`; those that
can alter vanilla behaviour default to exact no-op values. Thread counts and
the load-dependent ladder are calculation-based and can be pinned or bounded in
the same config file.

## Ported as native mechanisms

| # | Origin (license) | Native mechanism in AstraMC | Config key | Default |
|---|---|---|---|---|
| 1 | VMP (MIT) | Tracker sync staggering round-robin by entity id, global tracking-range multiplier, per-entity-type range overrides | `tracking.update-interval` / `tracking.range-multiplier` / `tracking.per-entity-type` | `1` / `1.0` / `{}` |
| 2 | Krypton (LGPL-3.0) | `FlushConsolidationHandler(256, true)` at the head of every connection pipeline + eager compression ordering after the set-compression packet (fewer syscall flushes under bursts) | always-on | — |
| 3 | Lithium (LGPL-3.0) | `GoalSelector` empty-goal-set fast paths in `tick()` / `tickRunningGoals()` (goal-less entities skip cleanup/update loops) | always-on | — |
| 4 | ServerCore (MIT) | Per-region block-entity tick budget in `Level.tickBlockEntities`: overloaded regions spread block-entity ticking across following ticks using a per-region round-robin cursor; removal checks still run for every ticker every tick | `blockentities.max-ticks-per-region` (also manager knob `dynamic.settings.block-entity-budget`) | `-1` (unlimited; with dynamic enabled the knob starts at `1024`) |
| 5 | Alternate Current / Space Walker (MIT) | Paper's built-in Alternate Current engine selected as the default for every world (`WorldConfiguration.Misc.redstoneImplementation`) | `config/paper-world-defaults.yml` → `misc.redstone-implementation` (`vanilla` restores stock) | `alternate-current` |
| 6 | RecipeCooldown (MIT) | Minimum delay between recipe-place packets per player; excess packets silently dropped, never kicked | `recipes.place-cooldown-ms` | `0` (vanilla no-op) |
| 7 | RailOptimization (GPL-3.0) | Batched powered-rail lane state updates (`ports/PoweredRailBlock.java.ported`, always-on) + minecart physics tuning: configurable max-speed multiplier and empty-cart slowdown floor | `rails.max-speed-multiplier` / `rails.empty-slowdown-floor` | `1.0` / `0.0` (both vanilla no-op) |
| 8 | FerriteCore (LGPL-3.0) | Canonical shared empty property map for property-less block states in `StateHolder` (never mutated in place) | always-on | — |
| 9 | entity-view-distance (LGPL-3.0) | Per-entity-type tracking range overrides in blocks, independent of world view distance (same `ChunkMap` hook as #1) | `tracking.per-entity-type` | `{}` |
| 10 | Structure Layout Optimizer (MIT) | Per-(element, rotation) memoization of `BlockPos.ZERO` bounding boxes and jigsaw block lists in `SinglePoolElement` (`ConcurrentHashMap`, backend thread-safe) | always-on | — |
| 11 | FastNoise (subset; Modrinth `zfastnoise`, MPL-2.0) | Zero-allocation `int[]` histogram replaces map + boxing in `PalettedContainer.count` (`Int2IntOpenHashMap` removed from hot path) | always-on | — |
| 12 | AstraMC original (GPLv3) | Universal plugin compatibility: `folia-supported` gates removed at all three plugin loaders, Bukkit scheduler bridged onto Folia region schedulers with underlying `ScheduledTask` tracking/cancellation and active-worker merging, legacy synchronous teleport routed through region-aware `teleportAsync` | always-on (see `docs/PLUGIN_COMPAT.md`) | — |
| 13 | AstraMC original (GPLv3) | Calculation-based thread sizing for every server pool: tick regions, Moonrise chunk workers/I/O, Folia async scheduler, Netty event loop, chat executor core/max. Explicit `astramc.yml` value wins, then legacy Folia/Paper config value, else the CPU-derived calculation | `threading.*` | `-1` (auto) |
| 14 | AstraMC original (GPLv3), ServerCore-style design | Closed-loop dynamic manager driven by real per-region tick durations recorded at the scheduler boundary: ordered shed/restore ladder over block-entity budget, simulation distance, tracking update interval, tracking range multiplier and view distance; per-knob `enabled`, `fixed`, `min`, `max`, `step`, `interval-ticks`; shed order BE → sim → tracker interval → tracking range → view, restore in reverse | `dynamic.*` | `enabled: true`, target `35 ms`, hysteresis `5 ms`, check every `20` ticks |
| 15 | AstraMC original (GPLv3) | Deep Folia hot-path work: cached region-scheduler snapshots and copy-on-write player iteration, reusable per-thread connection tick scratch buffers, `HandlerList` membership-version cache so per-tick event-presence flags are not recomputed every tick, lazy primitive in-progress tick data materialised only when a report is requested, per-region tick-event allocation skipped when no listeners exist, time packets built only for players actually receiving them | always-on | — |

## Covered by the Paper/Folia/Moonrise baseline (no port needed)

- **Lithium** collision, entity-lookup and blockstate-access cores are already
  native via Moonrise (`collisions`, `blockstate_propertyaccess`, entity lookup
  patches).
- **C2ME** — chunk generation parallelism is inherent to Folia's region/chunk
  system.
- **ScalableLux / Starlight** — the light engine ships native via
  Moonrise/Starlight.
- **Alternate Current full engine re-vendor** — unnecessary: Paper's built-in
  engine is the upstream algorithm, already region-adapted; AstraMC only flips
  the default (#5).
- **Spark-style profiling** — intentionally not an optimization; removed (see
  below).

## Deferred / not ported

- **Fast Noise worldgen algorithm swap** — vanilla 1.21.11 skips zero-amplitude
  octaves at construction; swapping `ImprovedNoise` for zfastnoise's algorithms
  requires vendoring upstream source files. Only the zero-alloc palette counter
  subset (#11) is ported.
- **View Distance Fix** — All-Rights-Reserved reference; excluded under the
  clean-room rule. Equivalent server-side tuning is available via
  `server.properties` view/simulation distance and
  `tracking.range-multiplier`.
- **Disable Portal Checks** — upstream abandoned, and skipping portal lookup
  changes vanilla gameplay; not ported.
- **VMP area maps / custom chunk sending / per-player render distance** — only
  the tracking range/stagger/per-type mechanisms (#1, #9) were ported.

## Not included (by decision)

- **Spark** — profiler, not an optimizer. AstraMC excises it from the build
  (plugins/dependencies removed in `folia-server/build.gradle.kts`, `SparksFly`
  replaced by an inert no-op shell); nothing bundles or reports to
  spark/lucko artifacts.
- **Ksyxis** (spawn-chunk removal), **Chunky Pregenerator** — excluded per
  project decision (spawn chunk radius was also removed from vanilla in
  1.21.11).

## Configuration (`config/astramc.yml`)

Generated with comments on first boot (`AstraConfig.writeDefault`), read once
in `Main.main()` before plugin discovery; values are not hot-reloadable.
Runtime-managed values (thread counts are computed at load; dynamic knobs are
mutated only on the global tick thread) have volatile effective fields read by
region threads.

- `threading.tick-threads`: default all logical cores.
- `threading.worker-threads`: `max(1, cores - 1)`.
- `threading.io-threads`: `max(2, cores / 2)`.
- `threading.async-threads`: `max(4, cores)`.
- `threading.netty-threads`: `max(4, cores)`.
- `threading.chat-core-threads` / `chat-max-threads`: `max(2, cores / 4)` /
  `max(core, cores)`.
- Every threading key accepts an explicit positive value to override (chat
  core accepts `0`; `-1` means auto).
- Legacy Folia/Paper thread settings remain honoured next for tick, worker,
  I/O and chat pools when the AstraMC value is auto; async and Netty are sized
  directly by their AstraMC keys (`threading.async-threads`,
  `threading.netty-threads`).

### Dynamic ladder

`dynamic.enabled` is the master switch; each knob in `dynamic.settings` has
its own `enabled`, `fixed`, `min`, `max`, `step`, `interval-ticks`.

| Knob | Default range | Step | Interval | Shed direction | Restore direction |
|---|---|---:|---:|---|---|
| `block-entity-budget` | `64..1024` | 64 | 300 ticks | lower | higher |
| `simulation-distance` | `4..10` | 1 | 300 ticks | lower | higher |
| `tracking-update-interval` | `1..4` | 1 | 600 ticks | higher | lower |
| `tracking-range-multiplier` | `0.5..1.0` | 0.1 | 600 ticks | lower | higher |
| `view-distance` | `5..10` | 1 | 3000 ticks | lower | higher |

- Feedback: `AstraDynamicManager.recordTick` is called at the scheduler's
  `addTickTime` boundary with `TickTime.tickLength() +
  intermediateTaskExecutionTime()` per region. The global tick driver aggregates
  them every `check-interval-ticks`: mean MSPT across sampled region ticks, plus
  a per-tick overload counter for ticks above
  `target-mspt + hysteresis-ms`. Overload triggers when mean MSPT >
  target + hysteresis **or** at least 1/16 of sampled ticks exceeded the
  threshold (so a single lagging region is not diluted by idle regions).
- Restore triggers when mean MSPT < `max(2.0, target - hysteresis)`.
- Ladder invariant: a harsher rung engages only after every earlier rung is
  saturated at its harshest value; a milder rung restores only after every
  harsher rung is fully restored. Disabled or pinned knobs do not block the
  ladder.
- A setting with `fixed: <value>` (any number ≥ 0) is pinned at load, clamped
  only to the setting's hard bounds — `min`/`max` bound auto-tuning only — and
  is applied once on initialisation.
- Feedback source note: Folia's per-region scheduler prices each tick as
  work / in-game-tick length; legacy `MinecraftServer.tickTimes*` fields have no
  region-thread writer, so `/mspt` reports zeros on Folia-family servers. The
  dynamic manager and benchmark harness use per-region health reports
  (`/tps` Server Health Report) instead.
- When `dynamic.enabled` is false, configured values stay effective and any
  `fixed` pins are still applied at initialisation per knob.

## Compatibility & verification

- Runtime probe: synthetic legacy plugin (`AstraTest.jar`, compiled against
  the Folia API + library jars like a normal plugin) verifying synchronous,
  asynchronous, repeating and cancelled scheduler tasks plus the dynamic ladder
  shed/restore order under synthetic 55 ms load. Real-plugin corpus
  (`scripts/fetch_plugins.py` + `scripts/corpus_test.sh`): WorldEdit 7.4.2,
  LuckPerms 5.5.95, Chunky 1.4.40, EssentialsX 2.22.0 and Vault 1.7.3 all
  load and enable, 5/5 bots join, zero errors, clean shutdown. See
  `docs/PLUGIN_COMPAT.md`.
- CI (`.github/workflows/build.yml`): clean clone of Folia `ver/1.21.11`,
  `applyAllPatches`, `apply_astramc.py`, `createMojmapPaperclipJar`, then boots
  the resulting paperclip jar and gates on `Done (`, `AstraMC: config loaded`
  and no `ClassCastException`.
- Script-level smoke/corpus runners: `scripts/smoke_boot.sh`,
  `scripts/verify_ports.sh`, `scripts/corpus_test.sh` plus `scripts/fetch_plugins.py`
  for downloading a real-plugin corpus.
- Benchmark methodology and current measurements live in
  `docs/BENCHMARK_REPORT.md`.
