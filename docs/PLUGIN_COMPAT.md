# AstraMC — Universal Plugin Compatibility

Status: **always-on in the fork** — no `compat.mode`, no `unipaper.yml`, no
restart switches. Paper, Spigot, Bukkit and Folia plugins all load from one
`plugins/` folder on a region-threaded server.

## What was changed

### 1. Plugin gate removal (3 load sites)

The three upstream Folia refusal checks are replaced by no-op comments in
`scripts/apply_astramc.py`:

- `PaperPluginProviderFactory` (paper-plugin.yml loader)
- `SpigotPluginProviderFactory` (Spigot plugin loader)
- `CraftMagicNumbers` (`-plugin.yml` description check)

Plugins are no longer rejected for missing `folia-supported: true`.

### 2. Bukkit scheduler bridge (`CraftScheduler`)

Legacy scheduler calls are translated onto Folia's region-aware schedulers:

| Bukkit request | Folia target |
|---|---|
| sync `runTask` / zero-delay | `GlobalRegionScheduler.run` |
| sync delayed | `GlobalRegionScheduler.runDelayed` (delay ≥ 1 tick) |
| sync repeating | `GlobalRegionScheduler.runAtFixedRate` (initial delay ≥ 1 tick) |
| async now / delayed / repeating | `AsyncScheduler.runNow` / `runDelayed` / `runAtFixedRate` (ticks converted to ms at 50 ms) |

Hardening details:

- Every bridged `CraftTask` keeps its underlying Folia `ScheduledTask` in
  `CraftScheduler.uni$bridges` keyed by task id.
- `cancelTask(int)` and `cancelTasks(Plugin)` cancel the Folia task as well as
  the CraftTask and clean both maps.
- `handle()` wraps scheduler submission in `try/catch` so a rejected task
  (e.g. racing a plugin disable) cannot leak `runners`/`uni$bridges` entries.
- `uni$runOrSkip` sets/clears `currentTask` around synchronous bridged runs and
  removes one-shot/cancelled entries in `finally`; a repeating task that
  cancels itself also cancels its Folia `ScheduledTask`.
- `getActiveWorkers()` merges the underlying async scheduler's workers instead
  of returning early for the sync scheduler.
- Tasks scheduled with no owning plugin use an internal synthetic owner handle
  rather than throwing.

### 3. Legacy synchronous teleport bridge

Stock Folia throws on `player.teleport(...)` / entity `teleport0` when called
off the owning region. AstraMC routes off-region calls through
`teleportAsync(location, cause, flags)` and returns `true` when the request was
accepted (or `false` if the entity is dead/invalid or scheduling rejects it);
on-region calls keep the region-local teleport path.

## Verified runtime evidence

- Synthetic legacy plugin probe (`AstraTest.jar`, compiled against the Folia
  API plus library jars like a normal plugin) booted on the built AstraMC jar:
  synchronous, asynchronous, repeating and cancelled scheduler tasks all ran on
  the expected paths; no `SHOULD-NOT-RUN` markers were emitted. The same probe
  exercised the dynamic manager: under synthetic 55 ms load the shed ladder
  descended block-entity budget → 64, tracking interval → 4 and view distance →
  5 (simulation knob skipped as disabled, fixed tracking range untouched), then
  restored in reverse.
- Real-plugin corpus on the built paperclip jar (JDK 21, flat world, 5 protocol
  bots): **WorldEdit 7.4.2, LuckPerms 5.5.95, Chunky 1.4.40, EssentialsX
  2.22.0 and Vault 1.7.3 all loaded and enabled**, all 5 bots joined, the
  server logged no errors/exceptions, and shutdown was clean. This run also
  caught a real bridge bug — Vault's `onDisable` calls
  `BukkitScheduler.cancelTasks(plugin)`, whose stock loop dereferences
  `task.getOwner()` on the internal null-owner cancellation sentinel; the
  bridge now compares with `plugin.equals(owner)` and the rerun is clean.
  WorldEdit is pinned to 7.4.2 because 7.4.3+ ships class-file version 69
  (Java 25) and the server/CI runtime is JDK 21.
- Built-in CI smoke gate (`.github/workflows/build.yml`) boots the paperclip
  jar on a fresh flat world and requires `Done (`, `AstraMC: config loaded`
  and no `ClassCastException`.
- Repo verification runners (need a built jar; plugin corpus needs downloaded
  jars):
  - `scripts/smoke_boot.sh <jar> <rundir>` — boot + config line + no
    `ClassCastException`.
  - `scripts/verify_ports.sh [jar]` — boot, join protocol bots, scan for
    `failed to tick` / `ClassCastException` / unexpected error lines.
  - `scripts/fetch_plugins.py --out plugins-corpus` — downloads
    WorldEdit 7.4.2 (newest JDK 21-compatible build), LuckPerms, Chunky,
    EssentialsX and Vault into a directory.
  - `scripts/corpus_test.sh <jar> <rundir> <plugins-dir>` — boots with all
    jars copied into `plugins/`, joins bots, and reports plugin-load and error
    lines.

## Guarantees & documented gaps

**Guaranteed**

- No plugin is rejected for missing `folia-supported`.
- Scheduler tasks are executed by the global-region scheduler (sync) or the
  async scheduler (async), and cancellation reaches the underlying Folia task.
- Off-region legacy synchronous teleports no longer throw
  `UnsupportedOperationException`.

**Documented gaps / semantics to know**

- Legacy sync scheduler tasks run on the **global region thread**, not on the
  calling plugin's entity/region (there is no single main thread under Folia).
  Code that assumes world/entity access from a global-region task should use
  the entity/region schedulers, as on Folia.
- `isQueued(taskId)` and `isCurrentlyRunning(taskId)` still inspect the legacy
  internal queue/task state; bridged Folia execution is not surfaced there.
- `getPendingTasks()` does not synthesize bridged Folia tasks; `runners` holds
  the CraftTask records while they are live.
- Paper's own APIs and plugins keep Paper/Folia semantics inherited from the
  fork; this bridge only fills legacy Bukkit scheduler/teleport calls.

## Notes on earlier evidence

Earlier versions of this document referenced real-plugin corpus logs and
screenshots which are not tracked in this repository. Those were removed
rather than presented as reproducible. The corpus result above was re-run
with the in-repo scripts (`scripts/fetch_plugins.py` + `scripts/corpus_test.sh`,
5 protocol bots via `scripts/bench/bot.js`) against the current built jar; the
scripts reproduce the check on demand.
