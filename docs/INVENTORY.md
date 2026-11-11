# Optimization Feature Inventory — Folia-Based Optimized Server Fork

> Living document. Status values: PLANNED → RESEARCHING → DESIGNING → IMPLEMENTING → TESTING → VERIFIED-NATIVE / SATISFIED-EXISTING / BLOCKED(documented).
> Every entry records provenance + license so reuse decisions are auditable (Master Directive §6, §7).

## A. In-scope optimization mods (from conversation research, verified Oct 2026)

| # | Mod | Mechanism (what work it makes cheaper) | Source | License | Target subsystem | Native plan | Status |
|---|-----|----------------------------------------|--------|---------|------------------|-------------|--------|
| 1 | Lithium | Rewrites game-logic hot paths: physics/collisions, mob AI goal selection, block ticking, fluid/scheduled-tick handling; vanilla-parity | github.com/CaffeineMC/lithium-fabric | LGPL-3.0 | world/entity ticking | Audit Paper/Folia equivalents (Paper ports several), port remaining high-value mixins as server patches; thread-safety audit per region threading | PLANNED |
| 2 | FerriteCore | Memory dedup: blockstate property table dedup, packed palette storage reduction, model/ingredient dedup → ~45% RAM cut claims | github.com/malte0811/FerriteCore | MIT | registries/heap | Port dedup structures; version-portable, low thread risk. High value at 2-4GB profiles | PLANNED |
| 3 | Krypton | Velocity-derived Netty handlers, flush consolidation, packet serialization micro-opts | github.com/astei/krypton | LGPL-3.0 | network stack | Paper has partial netty work; port flush consolidation + optimized handlers; audit vs Folia region-aware packet routing | PLANNED |
| 4 | C2ME | Multithreaded chunk gen/IO/loading via parallel worker pools | github.com/RelativityMC/C2ME-fabric | LGPL-3.0 | chunk system | **CONFLICT**: Folia = Paper chunk system (Moonrise rewrite) + region threads already parallelize gen/IO. Porting would fight the host architecture | SATISFIED-EXISTING (documented; revisit only if profiling shows gen bottleneck) |
| 5 | ScalableLux | Starlight fork: rewritten light engine, optional parallel light updates; key for heavy chunk gen | github.com/RelativityMC/ScalableLux | LGPL-3.0 | light engine | Port = HARD: light queries arrive from multiple region threads; Starlight's stateless design helps. Schedule after core M2 concurrency invariants | PLANNED (late M3/M4) |
| 6 | VMP | Area maps for nearby-player lookups/packet sends, cached entity trackers + fluid/ingredient lookups, custom chunk sending + packet rate limiting, per-player render distance, packet priority | github.com/RelativityMC/VMP-fabric | MIT | tracking/networking | Port area-map + tracker caching + per-player RD; covers much of View-Distance-Fix use case | PLANNED |
| 7 | ServerCore | Entity activation range, dynamic view/simulation distance w/ perf checks, villager lobotomization, mobcap/breeding caps, chunk tick distance | github.com/Wesley1808/ServerCore | MIT | entity ticking/config | Port as config + logic patches; Pufferfish-era DAB concepts public; verify region-thread safety of dynamic distance | PLANNED |
| 8 | Clumps | XP orb merging into single entities | github.com/jaredlll08/Clumps | MIT | entity logic | Smallest candidate → M1 "hello world" port | PLANNED (M1 candidate) |
| 9 | Fast Noise | Worldgen: optimizes block+biome data storage into chunks during generation; vanilla parity incl. datapacks | codeberg.org/ZenXArch/FastNoise (Modrinth: zfastnoise) | MPL-2.0 | worldgen | Port storage path; worldgen runs async — low thread risk. Keep MPL file notices | PLANNED |
| 10 | Structure Layout Optimizer | Jigsaw structure assembly optimizations (TelepathicGrunt) | github.com/TelepathicGrunt/StructureLayoutOptimizer | MIT | worldgen | Port; worldgen-thread only | PLANNED |
| 11 | Alternate Current | Efficient non-locational redstone dust power calculation; up to 30x lower dust MSPT | github.com/SpaceWalkerRS/alternate-current | MIT | redstone | Port; audit update propagation vs region ownership (redstone near region boundaries) | PLANNED |
| 12 | RailOptimization | Powered/activator rail state changes up to 4x faster | github.com/EasterGhost/RailOptimization | GPL-3.0 | rails/redstone | Port freely — fork is GPL-family; keep attribution | PLANNED |
| 13 | Disable Portal Checks | Single mixin into nether-portal destination logic: skips portal lookup/scans on entity transport. **Abandoned**: 1 version, 1.19.3–1.20.3, sources link = template repo | Modrinth: disable-portal-checks (jar inspected) | CC0-1.0 (embedded) | portal handling | Native config-gated implementation (portal lookup: vanilla / cached / disabled). CC0 permits direct translation; modern-version rewrite either way | DESIGNING |
| 14 | RecipeCooldown | Throttles client crafting-recipe request spam (anti-DoS + perf) | github.com/AmberIsFrozen/RecipeCooldown | MIT | network | Small native throttle in packet handler | PLANNED |
| 15 | View Distance Fix | Server rewrites chunk-cache radius packets so client computes fog at its own render distance | github.com/henkelmax/view-distance-fix | **NO LICENSE (ARR)** — code visible, reuse forbidden | network/packets | **CLEAN-ROOM ONLY**: implement radius-packet trick from spec, never from code. Alternatives: pvdc (MPL-2.0), VMP per-player RD | CLEAN-ROOM PLANNED |
| 16 | entity-view-distance | Reduces entity tracking distance per entity type | Modrinth: entity-view-distance | LGPL-3.0 | tracking | Fold into ServerCore/VMP tracking work | PLANNED |

## B. Reference implementations / patch mines (not bundled — sources of ports & ideas)

| Project | Role | State | License | Notes |
|---------|------|-------|---------|-------|
| PaperMC/Folia | **Foundation** | Active; branches ver/1.19.4→26.3.x + dev/1.21.1 | GPL family | Baseline target branch: probe then lock (Java 21 constraint → 1.21.x line) |
| LuminolMC/Luminol | Patch mine (Folia fork w/ ported optims) | **Archived Jul 2026; canonical repo 404s** — mine the fork network (ingilying/Luminol + 52 forks) | GPL family | Use patches as ideas; do not adopt obsolete base (Directive §5.2) |
| Winds-Studio/Leaf | Patch mine (active Paper fork: async pathfinding, async mob spawning, async entity tracker, perf blending) | Active (26.3 branches) | GPL family | Cherry-pick source for Workstream B |
| PaperMC/Paper | Reference (Moonrise chunk system, native optims) | Active | GPL family | Baseline comparator for benchmarks |
| Folia For All (Modrinth jPIVbCDg) | Compat mechanism reference | Active jar; **ARR, no source** → REA target | ARR | Proves legacy-plugin shim demand; design native compat layer instead |
| REA (Reverse Engineering Anything) | RE tooling (Directive §6) | **TO VERIFY** | TBD | Locate + validate before first RE operation |

## C. Explicitly out of scope (with reasons — Directive §2.2)

| Item | Reason |
|------|--------|
| Chunky Pregenerator | Bulk pre-generation = shifting gameplay work to prep phase — banned by §2.2; also user-excluded |
| Ksyxis | Removes spawn chunks = vanilla behavior change; also user-excluded |
| Spark | Profiler = development diagnostic only, not bundled optimization; permitted as temp diagnostic tool |
| Sodium/EntityCulling/etc. client mods | Client-side; out of server scope |

## D. Compatibility targets

| Ecosystem | Expectation |
|-----------|-------------|
| Folia plugins | First-class (native platform) |
| Paper plugins | Work per intended behavior; `folia-supported` respected |
| Bukkit/Spigot legacy | Compat layer; corpus-tested; gaps tracked openly (§8.4) |

## E. Anti-xray (Directive §10) — sub-inventory

- Research baseline: Paper anti-xray docs (docs.papermc.io/paper/anti-xray) + implementation at target version
- Known attack surfaces to evaluate: A exposed ores / transparent boundaries; B range-extension & update-radius leakage; C seed reversal (document limits honestly); D config/version gaps (height limits, block registries, TE handling); E CPU/network/client cost scaling; F Folia concurrency interactions (per-region packet prep, no cross-region races)
- Deliverable: configurable per-world system, effective-when-enabled, near-zero-overhead-when-disabled, evidence-backed improvement vs Paper reference
