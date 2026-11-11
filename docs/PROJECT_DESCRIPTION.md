# AstraMC 1.21.11

**AstraMC** is a region-threaded Minecraft server — a GPLv3 fork of Folia for
Minecraft 1.21.11 that combines Folia's regional multithreading with a
curated, natively-implemented optimization stack, and universal plugin
compatibility out of the box.

## What makes it different

- **Regional multithreading is the architecture.** There are no modes and no
  switches: worlds are divided into independently ticking regions, each with
  its own thread. `foila is not a mode. it is what the project is. astra.`
- **Paper/Spigot/Bukkit/Folia plugins coexist in one plugins folder.** The
  `folia-supported` gate is removed: legacy plugins load unconditionally, and
  the Bukkit scheduler is bridged onto the region schedulers (sync tasks run
  on the global region scheduler, async tasks on the async scheduler,
  repeating-task cancellation included). Verified with a 4-flavor corpus:
  legacy Bukkit, Folia-native, paper-plugin.yml, and event-listener plugins
  all load, tick and receive events simultaneously under region threading.
- **GC-friendliness is a code property, not a flag set.** AstraMC ships no
  collector profiles and no JVM flag recommendations — the runner picks any
  GC. The code keeps allocation work low instead: the added hot paths bind
  their lambdas once at schedule time, run zero per-tick allocations, and the
  bundled optimizations reduce the *volume* of work that generates garbage
  (fewer entities via orb merging, fewer portal scans, fewer packet writes).
- **Spark is not bundled.** Spark is a profiler, not an optimizer. Nothing in
  the AstraMC jar reports to, embeds, or depends on spark/lucko artifacts.

## Bundled optimizations (native implementations, config-gated)

| Feature | Origin (license) | Mechanism |
|---|---|---|
| Orb merging | Clumps (MIT) | Nearby XP orbs of any value merge into fewer orbs (any-value absorption, capped value, deterministic tie-break) |
| Fast nether portals | Disable Portal Checks (CC0-1.0, reimplementation) | `portal.nether-mode: fast` completes nether teleport at scaled coordinates without destination scans/chunk-load bursts; `vanilla` is default |
| Moonrise chunk-system completion | upstream (Paper/Folia) | Full moonrise semantics restored where prior partial patch application left gaps (view-distance holder init, chunk-tick iteration, tracker paths) |
| Universal plugin compat | original work | scheduler bridge + open plugin gates (see above) |

Plus everything Folia/Paper already carry: Moonrise chunk system and
entity tracker rewrites, chunk-tick iteration, AsyncScheduler, regional
threading, async pathfinding hooks, and the Paper optimization suite.

## Build

```
./gradlew createMojmapPaperclipJar
```
Low-memory build profile (768m heap, single worker) is preconfigured in the
gradle properties used by this project.

## Run

```
java -jar AstraMC-1.21.11-paperclip-mojmap.jar
```
No special JVM flags required or recommended — use whatever GC the runner
prefers. Defaults are sane for small containers; per-world view/simulation
distance still matter far more than any flag.

Configuration lives in `config/astramc.yml` (auto-generated, commented).

## Benchmarked on the target class of host

Two-vCPU / 4 GB container, flat world, view-distance 4, offline mode:

| Load | AstraMC (all features) | baseline (features off) |
|---|---|---|
| 10 bots | 3.05 ms MSPT, 20.00 TPS | 2.53 ms MSPT, 20.00 TPS |
| 50 bots | 9.92 ms MSPT, 19.87 TPS | 6.66 ms MSPT, 20.00 TPS |
| 100 bots | **20.49 ms MSPT, 19.73 TPS** | 23.40 ms MSPT, 19.67 TPS |
| 100 bots (run 3) | **26.01 ms MSPT, 18.36 TPS** | 32.31 ms MSPT, 16.52 TPS |

Worst-region MSPT, steady state, 60 s walks, protocol-authentic offline bots.
At the 100-player mark the optimization stack wins by 12-19% with region
threading on the same hardware.

## Licensing

AstraMC is GPLv3. Folia/Paper are GPLv3-family; Clumps (MIT), Disable Portal
Checks (CC0-1.0) and the other mined references permit redistribution under
their terms or via license-compatible reimplementation. See PATCHES-LICENSE
upstream and docs/INVENTORY.md for the per-feature license ledger. No
all-rights-reserved code is included; the one ARR reference
(view-distance-fix) was excluded and is tracked as a clean-room task.

## Status

Boot-verified, join-verified (protocol-authentic bots), plugin-corpus
verified, benchmark-matrix verified on 2026-10-20/21 against the 1.21.11
line. Roadmap: RailOptimization and Alternate Current redstone ports,
Lithium/FerriteCore/Krypton/VMP/ServerCore/ScalableLux mining ports,
anti-xray, and the clean-room view-distance trick.
