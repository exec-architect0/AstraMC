# AstraMC 1.21.11

**AstraMC** is a region-threaded Minecraft server — a GPLv3 fork of
[Folia](https://github.com/PaperMC/Folia) for Minecraft 1.21.11 that combines
Folia's regional multithreading with a curated, natively implemented
optimization stack, calculation-based thread sizing, ServerCore-style dynamic
tuning, and **universal plugin compatibility out of the box**: Paper, Spigot,
Bukkit and Folia plugins all load from one `plugins/` folder. No modes, no
switches — regional multithreading *is* the architecture.

Built for one target: **a 100-player Aternos free-tier server as fast as
possible.**

## Is it better than Paper?

Yes — in paired cells with the same flat world, seed and 100 protocol-authentic
walking bots spread across 8 regions, 4 pinned CPUs, view/simulation distance 6,
dynamic tuning off (fresh rundir per cell, 20 s warmup, 30 s window, two reps):

| Metric | Paper 1.21.11 build 133 | AstraMC auto threads | AstraMC 1 region tick thread |
|---|---:|---:|---:|
| TPS (tail avg per rep; 20.00 cap) | 17.1, 17.5 | **20.00, 20.00** | **20.00, 20.00** |
| Tick time (MSPT) | 1m avg 44.2–48.8 ms; 5s avg 39.3–50.1 ms | region mean est. 2.86–2.88 ms; peak listed region 3.58–3.77 ms | region mean est. 2.73–2.90 ms; peak listed region 3.71–3.84 ms |
| `moved wrongly!` lines | 28, 1 | 0, 0 | 0, 0 |
| Bots joined / server errors | 100/100 / 0 | 100/100 / 0 | 100/100 / 0 |

- **Auto threads** on 4 CPUs calculate `tick=4, worker=3, io=2, async=4,
  netty=4, chat=2/4`; **single-thread** pins `threading.tick-threads: 1` while
  keeping every always-on optimization. Both stay at the 20 TPS cap against
  Paper's 17.1–17.5, with ~3 ms per-region tick time versus Paper's ~45 ms.
- Folia-family servers report per-region health on `/tps`; legacy
  `MinecraftServer` `/mspt` fields are never written under region threading.
  Mean region MSPT is derived from the report's summed utilisation (see report
  for the exact formula and denominators).
- Dynamic tuning was proven in a separate cell (vd/sd 10, 100 bots, target
  1 ms test config): the manager shed block-entity budget 1024 → 64,
  simulation distance 10 → 4, tracking interval 1 → 4, tracking range 1.0 → 0.5
  and view distance 10 → 5 in 17 s, recovered to 20.00 TPS, then restored the
  ladder in reverse after bots stopped. Full methodology, numbers, caveats and
  reproduction commands: [docs/BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md).

## Threading & dynamic tuning

- **All cores by calculation**, not compile-time constants: tick threads =
  logical CPUs; Moonrise workers = `max(1, cores-1)`; I/O = `max(2, cores/2)`;
  async = `max(4, cores)`; Netty = `max(4, cores)`; chat = `max(2, cores/4)` /
  `max(core, cores)`. Set any `threading.*` key in `config/astramc.yml` to pin
  it; `-1` means automatic.
- **ServerCore-style closed loop** (`AstraDynamicManager`): per-region tick
  durations are sampled at the scheduler boundary and aggregated on the global
  tick. Overload = mean MSPT above `target-mspt + hysteresis-ms` or ≥1/16 of
  sampled ticks above the threshold. Shed order is block-entity budget →
  simulation distance → tracking update interval → tracking range → view
  distance; restore is the exact reverse with a saturation invariant. Each knob
  has `enabled`, `fixed` (permanent pin), `min`, `max`, `step`, and
  `interval-ticks`; `dynamic.enabled` is the master switch. Defaults:
  `enabled: true`, target 35 ms, hysteresis 5 ms, check every 20 ticks.
- `config/astramc.yml` is generated commented on first boot and read once before
  plugin discovery. Details and full key table: [docs/PORTS.md](docs/PORTS.md).

## Universal plugin compatibility

Folia's `folia-supported` gates are removed at all three plugin loaders: Paper,
Spigot, Bukkit and Folia plugins load unconditionally from one folder. The
legacy Bukkit scheduler is bridged onto the global-region and async schedulers
(including underlying `ScheduledTask` tracking/cancellation and merged active
workers), and off-region synchronous teleports route through Folia's
region-aware `teleportAsync` instead of throwing. There is no `compat.mode` and
no `unipaper.yml`. Verified with a synthetic legacy-plugin runtime probe
(sync/async/repeat/cancel tasks), a real-plugin corpus (WorldEdit, LuckPerms,
Chunky, EssentialsX and Vault all load/enable with 5/5 bots joined and no
errors), and the CI boot gate. The corpus is reproducible with
`scripts/fetch_plugins.py` and `scripts/corpus_test.sh`.
Details and known semantics: [docs/PLUGIN_COMPAT.md](docs/PLUGIN_COMPAT.md).

## Native optimization stack

Always-on code invariants re-implemented natively in-tree (no Fabric runtime):
powered-rail lane batching, Krypton-style flush consolidation + compression
ordering, Lithium-style AI goal empty-set fast paths, ServerCore-style
block-entity budgets, VMP-style tracker staggering/range multiplier/per-type
ranges, FerriteCore canonical empty property map, SLO jigsaw/bounding-box
caches, FastNoise zero-allocation palette counting, Alternate Current redstone
as default, and Folia hot-path work (scheduler snapshots, COW player iteration,
connection tick scratch buffers, listener-version caching, lazy in-progress tick
data, listener-free tick-event skip, receiver-only time packets). Knobs that
change vanilla gameplay/behaviour (`tracking.*`, `rails.*`,
`recipes.place-cooldown-ms`) default to exact no-op values (`range-multiplier`
1.0, speed multiplier 1.0, slowdown floor 0.0, cooldown 0). Full ledger:
[docs/PORTS.md](docs/PORTS.md).

**GC policy:** no JVM flags, no collector profiles, no launch modes —
allocation work is minimized *in code* (pooling, reuse, zero-alloc hot paths,
memoization). The runner picks any GC.

## Running

```bash
java -jar AstraMC-1.21.11-paperclip-mojmap.jar
```

Drop the built jar in as a custom jar (Aternos: "custom jar" upload), accept
the EULA, boot. Configuration is created at `config/astramc.yml`.

## Building from source

The fork is produced from upstream Folia ver/1.21.11 plus the appliers in
`scripts/` (no decompiled tree is committed — the build regenerates it via
paperweight):

```bash
git clone --filter=blob:none --branch ver/1.21.11 https://github.com/PaperMC/Folia.git server-fork/Folia
cd server-fork/Folia
./gradlew applyAllPatches --no-daemon --console=plain
cd ../..
python3 scripts/apply_astramc.py --fork-dir server-fork/Folia
cd server-fork/Folia
./gradlew createMojmapPaperclipJar --no-daemon --console=plain
```

`ports/` holds `PoweredRailBlock.java.ported`; `server-src/` holds
`io.papermc.astramc.AstraConfig` and `AstraDynamicManager`. Both are applied by
`scripts/apply_astramc.py` (idempotent, fails loudly on anchor drift). CI
(`.github/workflows/build.yml`) runs the same sequence on JDK 21 and gates on
server boot, the config-loaded log line and absence of `ClassCastException`.

## Repo map

| Path | Contents |
|---|---|
| `docs/PROJECT_DESCRIPTION.md` | Architecture: threading, dynamic tuning, compat, GC policy |
| `docs/PORTS.md` | Optimization port ledger, config keys, dynamic ladder reference |
| `docs/BENCHMARK_REPORT.md` | Current paired benchmark methodology, numbers, dynamic proof, repro |
| `docs/PLUGIN_COMPAT.md` | Always-on compat layer, bootstrap bridge, guarantees/gaps |
| `docs/INVENTORY.md` | Optimization mod inventory & port status |
| `server-src/` | Astra's own Java sources (`io.papermc.astramc`) |
| `ports/` | Patch payloads consumed by the applier |
| `scripts/` | Unified applier, env rebuild, smoke/verify/corpus checks, benchmark harness (`scripts/bench/`) |

## License

GNU GPLv3 — see [LICENSE](LICENSE). AstraMC inherits Folia/Paper's GPL
licensing for upstream code; the optimization ports are clean-room
re-implementations inspired by MIT/LGPL/MPL/GPL-licensed mods, credited
per-port in [docs/PORTS.md](docs/PORTS.md).
