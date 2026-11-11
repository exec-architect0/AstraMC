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

Fabric-server optimizations re-implemented in-tree (no Fabric runtime): rails & minecart physics, Krypton-style network flush consolidation, Lithium-style AI, ServerCore-style block-entity budgets, VMP-style tracking, FerriteCore-style blockstate dedup, Clumps orb merging, FastNoise worldgen fill, Alternate Current redstone, SLO structure assembly, and more — every one config-gated via `config/astra.yml` (or always-on where marked). The full ledger with mechanisms and licenses: [docs/PORTS.md](docs/PORTS.md).

**GC policy:** no JVM flags, no collector profiles, no launch modes — allocation work is minimized *in code* (pooling, zero-alloc hot paths, caching). The runner picks any GC.

## Running

```bash
java -jar AstraMC-1.21.11-paperclip-mojmap.jar
```

Drop it in as a custom jar (Aternos: "custom jar" upload), accept the EULA, boot. Grab the current build from [Releases](https://github.com/exec-architect0/AstraMC/releases).

## Building from source

The fork is produced from upstream Folia ver/1.21.11 plus the appliers in `scripts/` (no decompiled tree is committed — the build regenerates it via paperweight):

```bash
scripts/rebuild_env.sh          # stage 1: JDK 21 + Folia clone + gradle home; stage 2: bootstrap
scripts/resume_pipeline.sh      # JST shim install (required after bootstrap)
cd server-fork/Folia
./gradlew applyAllPatches --no-daemon --console=plain \
    --init-script /home/z/my-project/scripts/neutralize.init.gradle.kts
python3 scripts/astra_apply_compat.py
python3 scripts/astra_ports_v2.py && python3 scripts/astra_ports_v3.py && python3 scripts/astra_ports_v4.py
./gradlew createMojmapPaperclipJar --no-daemon --console=plain
```

`ports/` holds the payload sources the appliers splice in (`AstraConfig.java.full`, rail/physics payloads, `AstraFlushConsolidator`); `server-src/` mirrors the classes that land in the fork.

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
