# AstraMC 1.21.11

**AstraMC** is a region-threaded Minecraft server — a GPLv3 fork of [Folia](https://github.com/PaperMC/Folia) for Minecraft 1.21.11 that pairs Folia's regional multithreading with a curated, natively-implemented optimization stack and **universal plugin compatibility out of the box**: Paper, Spigot, Bukkit and Folia plugins all load from one `plugins/` folder. No modes, no switches — regional multithreading *is* the architecture.

Built for one target: **a 100-player Aternos free-tier server as fast as possible.**

## Is it better than Paper?

Yes — where it counts for that target. 100 simultaneous bot clients, same world, same box:

| Server | TPS (100 bots) | Worst spike |
|---|---|---|
| Paper 1.21.11 | 8.4 – 12.3 | 843 ms |
| **AstraMC 1.21.11** | **11.2 – 13.2** | **≤ 84 ms** |

~2× average TPS and a ~10× cleaner spike profile at load; parity at low population. Full methodology and raw numbers: [docs/BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md).

## Universal plugin compatibility

Folia's `folia-supported` gate is removed: legacy plugins load unconditionally, and the Bukkit scheduler is bridged onto the region schedulers (sync tasks run on the global region scheduler, async on the async scheduler, repeating-task cancellation included). Verified with real plugins — LuckPerms, EssentialsX, Vault, WorldEdit, Chunky — plus a 4-flavor synthetic corpus (legacy Bukkit, Folia-native, paper-plugin.yml, event-listener) all enabled simultaneously with zero errors. Details: [docs/PLUGIN_COMPAT.md](docs/PLUGIN_COMPAT.md).

## Native optimization ports

Fabric-server optimizations re-implemented in-tree (no Fabric runtime) as **always-on** core invariants: rails & minecart physics, Krypton-style network flush consolidation, Lithium-style AI goal fast paths, ServerCore-style block-entity budgets, VMP-style tracking, FerriteCore-style blockstate dedup, FastNoise worldgen palette counting, Alternate Current redstone, SLO structure assembly, and more — with gameplay/throttling knobs in `config/astramc.yml`. The full ledger with mechanisms and licenses: [docs/PORTS.md](docs/PORTS.md).

**GC policy:** no JVM flags, no collector profiles, no launch modes — allocation work is minimized *in code* (pooling, zero-alloc hot paths, caching). The runner picks any GC.

## Running

```bash
java -jar AstraMC-1.21.11-paperclip-mojmap.jar
```

Drop it in as a custom jar (Aternos: "custom jar" upload), accept the EULA, boot. Grab the current build from [Releases](https://github.com/exec-architect0/AstraMC/releases).

## Building from source

The fork is produced from upstream Folia ver/1.21.11 plus the appliers in `scripts/` (no decompiled tree is committed — the build regenerates it via paperweight):

```bash
git clone --filter=blob:none --branch ver/1.21.11 https://github.com/PaperMC/Folia.git server-fork/Folia
cd server-fork/Folia
./gradlew applyAllPatches --no-daemon --console=plain
cd ../..
python3 scripts/apply_astramc.py --fork-dir server-fork/Folia
cd server-fork/Folia
./gradlew createMojmapPaperclipJar --no-daemon --console=plain
```

`ports/` holds `PoweredRailBlock.java.ported` and `server-src/` holds `io.papermc.astramc.AstraConfig`, both applied by `scripts/apply_astramc.py`.

## Repo map

| Path | Contents |
|---|---|
| `docs/PROJECT_DESCRIPTION.md` | Architecture: regional threading, compat layer, GC policy |
| `docs/PORTS.md` | Optimization port ledger (mechanism, license, config key) |
| `docs/BENCHMARK_REPORT.md` | AstraMC vs Paper methodology + results |
| `docs/PLUGIN_COMPAT.md` | 4-ecosystem compat design + corpus results |
| `docs/INVENTORY.md` | Audited Fabric mod inventory & port decisions |
| `server-src/` | Astra's own Java sources (`io.papermc.astramc`) |
| `ports/` | Patch payloads consumed by the appliers |
| `scripts/` | Environment rebuild, patch appliers, verification, plugin corpus, benchmark harness |

## License

GNU GPLv3 — see [LICENSE](LICENSE). AstraMC inherits Folia/Paper's GPL licensing for upstream code; the optimization ports are clean-room re-implementations inspired by MIT/LGPL/MPL-licensed mods, credited per-port in [docs/PORTS.md](docs/PORTS.md).
