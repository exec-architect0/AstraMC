# AstraMC 1.21.11

**AstraMC** is a region-threaded Minecraft server — a GPLv3 fork of
[Folia](https://github.com/PaperMC/Folia) for Minecraft 1.21.11 that keeps
regional multithreading as the architecture (no modes, no single-thread
fallback switch), uses all logical cores by calculation, adapts load-dependent
values over the server's lifetime, and loads Paper/Spigot/Bukkit/Folia plugins
from one `plugins/` folder.

## Architecture

### 1. Regional multithreading is not optional

Worlds are split into independently ticking regions (Folia's regioniser,
Moonrise chunk system). AstraMC removes Folia's conservative default thread
cap: `TickRegions.getTickThreads` now takes its value from
`AstraConfig.Threading`, which defaults to **all logical processors** instead
of Folia's `cores/2` collapsed to `1` on small hosts or `/4` on larger ones.
The same calculation-based sizing covers Moonrise chunk workers/I/O, the Folia
async scheduler, Netty event loop and the chat executor:

| Pool | Automatic value | Config key (`config/astramc.yml`) |
|---|---|---|
| Tick region threads | `cores` | `threading.tick-threads` |
| Moonrise chunk workers | `max(1, cores - 1)` | `threading.worker-threads` |
| Moonrise I/O threads | `max(2, cores / 2)` | `threading.io-threads` |
| Folia async scheduler | `max(4, cores)` | `threading.async-threads` |
| Netty event loop | `max(4, cores)` | `threading.netty-threads` |
| Chat executor | core `max(2, cores / 4)`, max `max(core, cores)` | `threading.chat-core-threads` / `threading.chat-max-threads` |

Precedence: explicit `astramc.yml` value wins; otherwise tick, worker, I/O and
chat honour a legacy Folia/Paper setting when set (e.g.
`threaded-regions.threads`), and fall back to the calculation. Async and Netty
use their AstraMC key or the calculation (the legacy `spigot.yml`
`netty-threads` key is replaced). `-1` means automatic. All counts are
pin-able from `config/astramc.yml`; nothing is a fixed compile-time constant.

### 2. Closed-loop dynamic tuning (ServerCore-style)

`AstraDynamicManager` (called from the global tick thread) tunes five
load-dependent values over the server's lifetime:

1. `block-entity-budget` (per-region tick budget, default ramp `64..1024`, step 64, 300 ticks)
2. `simulation-distance` (`4..10`, step 1, 300 ticks)
3. `tracking-update-interval` (`1..4`, step 1, 600 ticks; higher = cheaper)
4. `tracking-range-multiplier` (`0.5..1.0`, step 0.1, 600 ticks)
5. `view-distance` (`5..10`, step 1, 3000 ticks)

**Feedback source.** Every region tick is sampled at the scheduler's
`addTickTime` boundary with `TickTime.tickLength() +
intermediateTaskExecutionTime()` (`AstraDynamicManager.recordTick`). Legacy
`MinecraftServer.tickTimes*` fields have no region-thread writer on Folia, so
the manager aggregates these per-region samples itself rather than reading the
legacy smoothed tick time. Every `dynamic.check-interval-ticks` the manager
computes mean MSPT and counts over-threshold ticks:

- **Shed** when mean MSPT > `target-mspt + hysteresis-ms`, or when at least
  1/16 of sampled ticks exceeded the threshold (so one lagging region is not
  hidden by its idle neighbours).
- **Restore** when mean MSPT < `max(2.0, target-mspt - hysteresis-ms)`.
- Ordered ladder: shed `block-entity-budget` → `simulation-distance` →
  `tracking-update-interval` → `tracking-range-multiplier` → `view-distance`;
  restore in reverse. A harsher rung engages only once every earlier rung is
  saturated at its harshest value, and a milder rung restores only after every
  harsher rung is fully restored. Disabled or pinned knobs do not block the
  ladder.

**User controls.** `dynamic.enabled` is the master switch. Each knob under
`dynamic.settings` has:

- `enabled: true|false` — fully opt this knob out of auto-tuning;
- `fixed: <number>` — pin a permanent value (any number ≥ 0; clamped only to
  the setting's hard bounds, and deliberately ignores the auto-tuning
  `min`/`max` range); applied at initialisation even when the master switch or
  the knob itself is otherwise passive;
- `min` / `max` — bounds for automatic ramping;
- `step` and `interval-ticks` — ramp size and minimum ticks between changes.

Defaults: `enabled: true`, `target-mspt: 35.0`, `hysteresis-ms: 5.0`,
`check-interval-ticks: 20`. Defaults are chosen as production starting values,
not benchmarks: view/simulation distance start at the server properties and a
loaded server walks the ladder down and back up as load changes.

### 3. Always-on native optimization stack

Core optimizations are code invariants, not toggles: Krypton-style flush
consolidation + compression ordering, Lithium goal-selector empty-set fast
paths, FerriteCore canonical empty property map, RailOptimization powered-rail
lane batching, SLO structure-assembly caches, FastNoise zero-allocation palette
counting, Alternate Current as the default redstone engine, VMP-style tracking
staggering/range multiplier/per-type ranges, ServerCore-style block-entity
budgets, and Folia-specific hot-path work (cached scheduler snapshots, COW
player iteration, reusable connection tick scratch buffers, `HandlerList`
membership-version caching, lazy in-progress tick data, listener-free tick
event skipping, receiver-only time packets). Vanilla-behaviour-changing knobs
(`rails.*`, `recipes.place-cooldown-ms`, `tracking.*`) default to exact no-op
values. Full ledger: [docs/PORTS.md](docs/PORTS.md).

### 4. Universal plugin compatibility (always on)

Folia's three `folia-supported` load gates are removed; Paper, Spigot, Bukkit
and Folia plugins load from the same folder. The legacy Bukkit scheduler is
bridged onto Folia's global-region and async schedulers with underlying
`ScheduledTask` tracking and cancellation, and off-region synchronous teleports
are routed through region-aware `teleportAsync` instead of throwing. There is
no `compat.mode`, no `unipaper.yml`, and no restart switch. Details and
documented region-context semantics:
[docs/PLUGIN_COMPAT.md](docs/PLUGIN_COMPAT.md).

### 5. GC policy

No JVM flag recommendations, no collector profiles, no launch modes. The fork
keeps allocation work low in code (pooling/reuse, zero-allocation hot paths,
memoization) and the runner may choose any GC.

## Configuration

`config/astramc.yml` is generated with explanatory comments on first boot and
read once in `Main.main()` before plugin discovery; a restart applies edits.
Values are validated/clamped defensively and malformed YAML falls back to
in-code defaults with a logged error. See [docs/PORTS.md](docs/PORTS.md) for
the full key reference.

## Build & verification

```bash
git clone --filter=blob:none --branch ver/1.21.11 https://github.com/PaperMC/Folia.git server-fork/Folia
cd server-fork/Folia
./gradlew applyAllPatches --no-daemon --console=plain
cd ../..
python3 scripts/apply_astramc.py --fork-dir server-fork/Folia
cd server-fork/Folia
./gradlew createMojmapPaperclipJar --no-daemon --console=plain
```

The unified applier is idempotent (full replacement blocks are the applied
markers) and fails loudly if an upstream anchor drifts. CI
(`.github/workflows/build.yml`) runs exactly this sequence on JDK 21, then
boots the built jar and gates on `Done (`, `AstraMC: config loaded` and no
`ClassCastException`.

## Benchmarks

Current paired measurements against stock Paper 1.21.11 build 133 (same flat
world, 100 protocol-authentic walking bots in 8 clusters of 12/13, vd/sd 6,
4 pinned CPUs, dynamic off for the A/B/C cells) and the dynamic-ladder proof
cell live in [docs/BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md). Reproduce
with `scripts/bench_headline.sh` and `scripts/bench/cell.py`; bot sources are
pinned in `scripts/bench/`.

## Status

Boot-verified, join-verified with protocol-authentic bots, single-thread and
multi-thread benchmark cells run on the current fork, dynamic shed/restore
ladder runtime-verified, synthetic legacy-plugin scheduler probe verified, and
CI green for the redesign commit. Deferred items (FastNoise algorithm swap,
VMP area maps/per-player render distance) and out-of-scope items (Disable
Portal Checks, View Distance Fix, Spark, Ksyxis, Chunky) are recorded in
[docs/INVENTORY.md](docs/INVENTORY.md) and [docs/PORTS.md](docs/PORTS.md).
