#!/usr/bin/env python3
"""astra_ports_v3.py — third-wave AstraMC optimization ports (run after
applyAllPatches + astra_apply_compat.py + astra_ports_v2.py, before rebuild).

Ports:
  - SLO (Structure Layout Optimizer, MIT): memoize deterministic ZERO-offset
    template lookups in SinglePoolElement — candidate bounding boxes (O(template
    size) reduction per candidate) and jigsaw block lists (transform+alloc per
    candidate). Pure memoization: output identical. Region-thread safe via
    ConcurrentHashMap (pools are shared registry objects touched by parallel
    worldgen threads).
  - FastNoise (MPL-2.0, "skip 0 count in block counting paletted container"):
    zero-allocation palette counting in PalettedContainer.count() — primitive
    array instead of Int2IntOpenHashMap. Output identical (0-count entries were
    never emitted by the map version either).

Idempotent: "AstraMC start" markers; anchors assert loudly.
"""
import os
import shutil
import sys

MC = "/home/z/my-project/server-fork/Folia/folia-server/src/minecraft/java"
PS = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"
PORTS = "/home/z/my-project/scripts/astra-ports"

applied = skipped = 0


def edit(relpath, old, new, base=None):
    global applied, skipped
    p = os.path.join(base or MC, relpath)
    with open(p) as f:
        src = f.read()
    marker = next((ln.strip() for ln in new.strip().splitlines() if "AstraMC start" in ln), new[:40])
    if "AstraMC start" in marker and marker in src:
        skipped += 1
        return
    if new in src and old not in src:
        skipped += 1
        return
    assert old in src, f"ANCHOR MISSING in {relpath}: {old[:80]!r}"
    src = src.replace(old, new, 1)
    with open(p, "w") as f:
        f.write(src)
    applied += 1


def copy_if_absent(src, dst, marker):
    global applied, skipped
    with open(dst) as f:
        if marker in f.read():
            skipped += 1
            return
    shutil.copyfile(src, dst)
    applied += 1


def main():
    # 0. AstraConfig (with worldgen section) — supersedes v2's copy if older
    copy_if_absent(
        os.path.join(PORTS, "AstraConfig.java.full"),
        os.path.join(MC, "io/papermc/astramc/AstraConfig.java"),
        "structureAssemblyCache",
    )

    # 1. SLO: per-element caches (fields)
    edit(
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """    protected final Either<Identifier, StructureTemplate> template;
    protected final Holder<StructureProcessorList> processors;
    protected final Optional<LiquidSettings> overrideLiquidSettings;""",
        """    protected final Either<Identifier, StructureTemplate> template;
    protected final Holder<StructureProcessorList> processors;
    protected final Optional<LiquidSettings> overrideLiquidSettings;
    // AstraMC start - SLO-inspired structure assembly caches: pure memoization of
    // deterministic BlockPos.ZERO lookups (palette choice in getJigsaws is seeded
    // by Mth.getSeed(ZERO), so the result is a pure function of (template, rotation)).
    private final java.util.concurrent.ConcurrentHashMap<Rotation, BoundingBox> uni$zeroBoundingBoxCache = new java.util.concurrent.ConcurrentHashMap<>();
    private final java.util.concurrent.ConcurrentHashMap<Rotation, java.util.List<JigsawBlockInfo>> uni$zeroJigsawsCache = new java.util.concurrent.ConcurrentHashMap<>();
    // AstraMC end - SLO-inspired structure assembly caches""",
    )

    # 2. SLO: jigsaw block list cache (hot candidate loop passes BlockPos.ZERO)
    edit(
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """        List<JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
        Util.shuffle(jigsaws, random);
        sortBySelectionPriority(jigsaws);
        return jigsaws;""",
        """        // AstraMC start - SLO-inspired jigsaw block cache: the candidate loop calls this
        // with BlockPos.ZERO for every candidate x rotation; cache the ZERO-offset result
        // per rotation and shuffle a copy (same distribution, no per-candidate template walk).
        if (pos.equals(BlockPos.ZERO) && io.papermc.astramc.AstraConfig.get().worldgen().structureAssemblyCache()) {
            java.util.List<JigsawBlockInfo> uniBase = this.uni$zeroJigsawsCache.get(rotation);
            if (uniBase == null) {
                uniBase = this.getTemplate(structureTemplateManager).getJigsaws(BlockPos.ZERO, rotation);
                this.uni$zeroJigsawsCache.put(rotation, uniBase);
            }
            List<JigsawBlockInfo> jigsaws = new java.util.ArrayList<>(uniBase);
            Util.shuffle(jigsaws, random);
            sortBySelectionPriority(jigsaws);
            return jigsaws;
        }
        // AstraMC end - SLO-inspired jigsaw block cache
        List<JigsawBlockInfo> jigsaws = this.getTemplate(structureTemplateManager).getJigsaws(pos, rotation);
        Util.shuffle(jigsaws, random);
        sortBySelectionPriority(jigsaws);
        return jigsaws;""",
    )

    # 3. SLO: bounding box cache (template bbox reduction is O(template size))
    edit(
        "net/minecraft/world/level/levelgen/structure/pools/SinglePoolElement.java",
        """    public BoundingBox getBoundingBox(StructureTemplateManager structureTemplateManager, BlockPos pos, Rotation rotation) {
        StructureTemplate template = this.getTemplate(structureTemplateManager);
        return template.getBoundingBox(new StructurePlaceSettings().setRotation(rotation), pos);
    }""",
        """    public BoundingBox getBoundingBox(StructureTemplateManager structureTemplateManager, BlockPos pos, Rotation rotation) {
        // AstraMC start - SLO-inspired bounding box cache: template bbox reduction walks all
        // palette entries; the candidate loop repeats it with BlockPos.ZERO per rotation.
        if (pos.equals(BlockPos.ZERO) && io.papermc.astramc.AstraConfig.get().worldgen().structureAssemblyCache()) {
            BoundingBox uniCached = this.uni$zeroBoundingBoxCache.get(rotation);
            if (uniCached == null) {
                uniCached = this.getTemplate(structureTemplateManager).getBoundingBox(new StructurePlaceSettings().setRotation(rotation), BlockPos.ZERO);
                this.uni$zeroBoundingBoxCache.put(rotation, uniCached);
            }
            return uniCached;
        }
        // AstraMC end - SLO-inspired bounding box cache
        StructureTemplate template = this.getTemplate(structureTemplateManager);
        return template.getBoundingBox(new StructurePlaceSettings().setRotation(rotation), pos);
    }""",
    )

    # 4. FastNoise: zero-alloc palette counting
    edit(
        "net/minecraft/world/level/chunk/PalettedContainer.java",
        """    public void count(PalettedContainer.CountConsumer<T> countConsumer) {
        if (this.data.palette.getSize() == 1) {
            countConsumer.accept(this.data.palette.valueFor(0), this.data.storage.getSize());
        } else {
            Int2IntOpenHashMap map = new Int2IntOpenHashMap();
            this.data.storage.getAll(id -> map.addTo(id, 1));
            map.int2IntEntrySet().forEach(idEntry -> countConsumer.accept(this.data.palette.valueFor(idEntry.getIntKey()), idEntry.getIntValue()));
        }
    }""",
        """    public void count(PalettedContainer.CountConsumer<T> countConsumer) {
        if (this.data.palette.getSize() == 1) {
            countConsumer.accept(this.data.palette.valueFor(0), this.data.storage.getSize());
        } else {
            // AstraMC start - FastNoise-inspired zero-alloc palette counting: primitive
            // array instead of Int2IntOpenHashMap; zero-count entries are skipped (the
            // map version never emitted them either). Output identical.
            final int uniPaletteSize = this.data.palette.getSize();
            final int[] uniCounts = new int[uniPaletteSize];
            this.data.storage.getAll(id -> uniCounts[id]++);
            for (int uniId = 0; uniId < uniPaletteSize; uniId++) {
                if (uniCounts[uniId] != 0) {
                    countConsumer.accept(this.data.palette.valueFor(uniId), uniCounts[uniId]);
                }
            }
            // AstraMC end - FastNoise-inspired zero-alloc palette counting
        }
    }""",
    )

    # 5. Alternate Current redstone engine ON by default (Folia upstream ships the
    #    engine; vanilla-parity algorithm, up to 30x lower redstone-dust MSPT).
    #    Vanilla behavior remains one config key away (misc.redstone-implementation).
    edit(
        "io/papermc/paper/configuration/WorldConfiguration.java",
        "        public RedstoneImplementation redstoneImplementation = RedstoneImplementation.VANILLA;",
        """        // AstraMC start - Alternate Current redstone engine by default (vanilla-parity,
        // up to 30x lower redstone-dust MSPT); set vanilla to restore stock behavior.
        public RedstoneImplementation redstoneImplementation = RedstoneImplementation.ALTERNATE_CURRENT;
        // AstraMC end - Alternate Current redstone engine by default""",
        base=PS,
    )

    print(f"ports v3: {applied} applied, {skipped} already present")
    if applied == 0 and skipped == 0:
        print("WARN: nothing matched — check anchors", file=sys.stderr)


if __name__ == "__main__":
    main()
