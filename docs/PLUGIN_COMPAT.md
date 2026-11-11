# UniversalPaper — Plugin Compatibility Layer (M4)

Status: **functional** — dual-mode fork, config-gated (`config/unipaper.yml` → `compat.mode`).

## How it works

### Mode switch (`compat.mode`)

| Mode | Behavior |
|---|---|
| `folia` (default) | Strict Folia: plugins must declare `folia-supported: true`; regionized multi-thread tick. |
| `compat` | Single serial tick thread (`TickRegions.getTickThreads` → 1); legacy plugins allowed; Bukkit scheduler bridged. |

Enforcement gates (3 sites) are patched at the fork level
(`patches/unipaper/0008-UniversalPaper-compat-plugin-gate.patch`):
`CraftMagicNumbers`, `PaperPluginProviderFactory`, `SpigotPluginProviderFactory` — all check
`!UniPaperConfig.get().compat().allowLegacyPlugins()`.

### Scheduler bridge (`0009-UniversalPaper-compat-scheduler-bridge.patch`)

`CraftScheduler.handle()` in compat mode routes through `uni$compatHandle`:

| Bukkit request | Folia target | Notes |
|---|---|---|
| `runTask` / `scheduleSyncDelayedTask` (delay 0) | `GlobalRegionScheduler.execute` | Runs on the global region; in compat mode the global region is the serial tick thread → Paper-like semantics. |
| sync delayed (delay > 0) | `GlobalRegionScheduler.runDelayed` | delay ticks, min 1. |
| sync repeating | `GlobalRegionScheduler.runAtFixedRate` | initial delay clamped to ≥1 tick. |
| async (all forms) | Folia `AsyncScheduler` | tick → 50 ms conversion (`TimeUnit.MILLISECONDS`). |

**Cancellation (improved over the first implementation):** every bridged task is registered in
`CraftScheduler.uni$compatTasks` (`ConcurrentHashMap<Integer, ScheduledTask>`):

- `cancelTask(int)` — cancels the mapped `ScheduledTask`.
- `cancelTasks(Plugin)` — cancels all mapped tasks owned by the plugin.
- `BukkitTask.cancel()` — the repeating task's run wrapper observes `CraftTask.period < NO_REPEATING`
  and self-cancels the `ScheduledTask`.
- One-shot tasks remove themselves from the map on completion.

### Verified evidence (test fixture `scripts/testplugin/UniPaperCompatTest`)

Legacy plugin (no `folia-supported`):

- `compat.mode=folia` → refused: `"Could not load plugin 'UniPaperCompatTest v1.0.0' as it is not marked as supporting Folia!"` — Folia behavior preserved.
- `compat.mode=compat` → plugin ENABLED + `getScheduler().runTask` executed on
  `"Folia Region Scheduler Thread #0"` + clean `Done`.

Both boots generated all worlds and shut down cleanly (`RegionShutdownThread` full save).

## Guarantees & known gaps

**Guaranteed (single serial tick thread in compat mode):**

- Bukkit API "main thread" semantics: sync scheduler tasks, events, and world access see a
  single-threaded tick loop, matching Paper.
- Plugin enable/disable ordering, event registration, and command registration behave like Paper
  (Bukkit/CraftBukkit code paths are Folia-patched but not region-split in ways visible to a
  single-thread tick).

**Documented gaps (checked against CraftScheduler code):**

- `isQueued(taskId)` / `isCurrentlyRunning(taskId)` do not see bridged tasks (they inspect the
  internal vanilla queue only). Legacy plugins relying on these for *control flow* (rare; typical
  usage is cancel-then-check) will observe `false` for bridged tasks.
- `getPendingTasks()` does not include bridged tasks.
- Async `CraftAsyncTask` worker introspection (`getActiveWorkers`) reports Paper's internal async
  scheduler, not Folia's `AsyncScheduler` workers.
- Tasks scheduled *before* `compat` config is read are impossible (config loads first in
  `Main.main` before any plugin code runs).

**Recommendation for maximum fidelity:** run heavy legacy plugins in `compat` mode; Folia-native
plugins keep working in both modes.

## Corpus

The compatibility fixture lives at `scripts/testplugin/` (source + prebuilt jar) and is the
regression gate for the bridge: it must be REFUSED in `folia` mode and ENABLED + execute a
scheduler task in `compat` mode on every release build.
