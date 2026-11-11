#!/usr/bin/env python3
"""astra_export_patches.py — export AstraMC universal-compat edits as a durable feature patch.

Reconstructs pre-edit states by reversing the known string edits, diffs them
against the current materialized sources, and writes
folia-server/paper-patches/features/0008-AstraMC-universal-plugin-compat.patch
(git-diff format, a/ b/ prefixes relative to the paper-server module root).
"""
import subprocess, os, tempfile

JAVA = "/home/z/my-project/server-fork/Folia/paper-server/src/main/java"
UPSTREAM = "/home/z/my-project/server-fork/Folia/.gradle/caches/paperweight/upstreams/paper/paper-server/src/main/java"
OUT = "/home/z/my-project/server-fork/Folia/folia-server/paper-patches/features/0008-AstraMC-universal-plugin-compat.patch"

# (relpath, [(old, new), ...]) — exactly the edits installed this session
EDITS = {
    "io/papermc/paper/plugin/provider/type/paper/PaperPluginProviderFactory.java": [
        ('        // Folia start - block plugins not marked as supported\n        if (!configuration.isFoliaSupported()) {\n            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n        }\n        // Folia end - block plugins not marked as supported\n',
         '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ],
    "io/papermc/paper/plugin/provider/type/spigot/SpigotPluginProviderFactory.java": [
        ('        // Folia start - block plugins not marked as supported\n        if (!configuration.isFoliaSupported()) {\n            throw new RuntimeException("Could not load plugin \'" + configuration.getDisplayName() + "\' as it is not marked as supporting Folia!");\n        }\n        // Folia end - block plugins not marked as supported\n',
         '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ],
    "org/bukkit/craftbukkit/util/CraftMagicNumbers.java": [
        ('        // Folia start - block plugins not marked as supported\n        if (!descriptionFile.isFoliaSupported()) {\n            throw new InvalidPluginException("Plugin " + descriptionFile.getFullName() + " is not marked as supporting regionised multithreading");\n        }\n        // Folia end - block plugins not marked as supported\n',
         '        // AstraMC start - universal plugin compatibility: all Paper/Spigot/Bukkit/Folia plugins load under region threading\n        // (folia-supported gate removed; legacy API access is routed safely by the AstraMC compat layer)\n        // AstraMC end - universal plugin compatibility\n'),
    ],
    "org/bukkit/craftbukkit/CraftServer.java": [
        ("    public final io.papermc.paper.SparksFly spark;",
         "    public final io.papermc.paper.SparksFly spark; // AstraMC - spark removed (inert shell)"),
        ("        this.spark = new io.papermc.paper.SparksFly(this); // Paper - spark",
         "        this.spark = new io.papermc.paper.SparksFly(); // AstraMC - spark removed (inert shell)"),
        ("        this.spark.registerCommandBeforePlugins(this); // Paper - spark\n",
         "        // AstraMC - spark removed: command registration no-op\n"),
        ("        this.spark.registerCommandAfterPlugins(this); // Paper - spark\n",
         "        // AstraMC - spark removed: command registration no-op\n"),
    ],
    "org/bukkit/craftbukkit/scheduler/CraftScheduler.java": [
        ("scheduleAtFixedRate(getAsyncScheduler", "runAtFixedRate(getAsyncScheduler"),
    ],
}

# CraftScheduler handle replacement (block-level)
HANDLE_OLD = '''    protected CraftTask handle(final CraftTask task, final long delay) { // Paper
        if (true) throw new UnsupportedOperationException(); // Folia - region threading
        // Paper start
        if (!this.isAsyncScheduler && !task.isSync()) {
            this.asyncScheduler.handle(task, delay);
            return task;
        }
        // Paper end
        task.setNextRun(this.currentTick + delay);
        this.addTask(task);
        return task;
    }
'''

def reverse(path, subs, extra_blocks=()):
    with open(path) as f:
        src = f.read()
    # reverse block-level first (if marker present)
    for marker_start, old_block in extra_blocks:
        if marker_start in src:
            # find the block from marker to the closing end marker
            i = src.index(marker_start)
            endm = "// AstraMC end"
            j = src.index(endm, i)
            j = src.index("\n", j) + 1
            src = src[:i] + old_block + src[j:]
    for old, new in subs:
        src = src.replace(new, old)
    return src

def main():
    work = tempfile.mkdtemp(prefix="astra-patch-")
    pre_dir = os.path.join(work, "pre")
    files = list(EDITS.keys()) + ["io/papermc/paper/SparksFly.java"]
    # materialize pre-edit tree
    for rel in files:
        dst = os.path.join(pre_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if rel == "io/papermc/paper/SparksFly.java":
            with open(os.path.join(UPSTREAM, rel)) as f:
                pre = f.read()
        elif rel == "org/bukkit/craftbukkit/scheduler/CraftScheduler.java":
            with open(os.path.join(JAVA, rel)) as f:
                src = f.read()
            # extract current new handle block, rebuild old one
            i = src.index("    protected CraftTask handle(final CraftTask task, final long delay) { // Paper")
            j = src.index("// AstraMC end - universal plugin compatibility", i)
            # extend j past the uni$runOrSkip wrapper block end
            j = src.index("// AstraMC end - universal plugin compatibility\n", j)
            j = src.index("\n", j) + 1
            new_block = src[i:j]
            # verify new block contains what we installed
            assert "uni$runOrSkip" in new_block
            src2 = src[:i] + HANDLE_OLD + src[j:]
            # also reverse the async method-name fix (runAtFixedRate etc. came from HANDLE block already)
            with open(dst, "w") as f:
                f.write(src2)
            continue
        else:
            subs = EDITS[rel]
            cur = os.path.join(JAVA, rel)
            with open(cur) as f:
                src = f.read()
            for old, new in subs:
                assert new in src, f"current state mismatch in {rel}"
                src = src.replace(new, old, 1)  # count=1: identical no-op lines restore in order
            pre = src
        with open(dst, "w") as f:
            f.write(pre)

    # build git-style diff via a temp git repo
    repo = os.path.join(work, "repo")
    os.makedirs(repo)
    env = dict(os.environ, GIT_AUTHOR_NAME="AstraMC", GIT_AUTHOR_EMAIL="astra@local",
               GIT_COMMITTER_NAME="AstraMC", GIT_COMMITTER_EMAIL="astra@local")
    def g(*args, cwd=repo, check=True):
        return subprocess.run(["git"] + list(args), cwd=cwd, env=env, check=check,
                              capture_output=True, text=True)
    g("init")
    # copy pre tree as index (a), current tree as worktree (b)
    subprocess.run(["cp", "-r", os.path.join(pre_dir, "."), repo])
    g("add", "-A")
    g("commit", "-qm", "pre")
    for rel in files:
        subprocess.run(["cp", os.path.join(JAVA, rel), os.path.join(repo, rel)], check=True)
    d = g("diff", "--no-color", "--", *files, check=True)
    diff = d.stdout
    header = """From 0000000000000000000000000000000000000000 Mon Sep 17 00:00:00 2001
From: AstraMC <astra@local>
Date: Sun, 19 Oct 2026 00:00:00 -0800
Subject: [PATCH] AstraMC universal plugin compatibility

Opens the folia-supported gate (all Paper/Spigot/Bukkit/Folia plugins load
under region threading), bridges the legacy Bukkit scheduler onto Folia
region schedulers (sync -> GlobalRegionScheduler, async -> AsyncScheduler),
and removes the bundled spark profiler (spark is an external profiler, not
an optimizer; AstraMC never bundles one).
"""
    with open(OUT, "w") as f:
        f.write(header + diff + "\n")
    print(f"wrote {OUT}: {len(diff.splitlines())} diff lines across {len(files)} files")

if __name__ == "__main__":
    main()
