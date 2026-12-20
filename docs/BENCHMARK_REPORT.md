# AstraMC — Benchmark Report

**AstraMC 1.21.11** (Folia-native region threading + native optimization stack)
vs **stock Paper 1.21.11 build 133** for the 100-player free-tier server target.

Date: 2026-12-19 (headline cells) / 2026-12-20 (dynamic proof re-run) · Host:
i5-1230U, 12 logical CPUs, 7.4 GB RAM; **server cells pinned to 4 logical CPUs
with `taskset -c 0-3`** · JDK 21 (Temurin/Adoptium 21.0.x) · `-Xms1400m
-Xmx1400m`, no custom GC or JVM flags · flat world seed `628394265279201` ·
offline mode · view distance 6 / simulation distance 6.

- Paper jar: `paper-1.21.11-133.jar` (54,844,192 bytes, sha256
  `2b1e11c038d4ea44d7932c3bbd00c41b120f7e5b7824dd008fdc4dd18e5e8db1`).
- Astra headline jar: built from commit `b61e9b7`
  (55,105,813 bytes, sha256
  `6e1575627b95e3fcdaebc9925bc85caa24b5292ed14affc7086ba540a59329a9`).
- Astra current jar: same tree plus the null-safe `CraftScheduler.cancelTasks`
  owner check found by the Vault corpus run (55,108,669 bytes, sha256
  `931140a3321939a5d4cd3963716e3e110d8a951deb895c508d10396c65dcce8b`). The
  dynamic proof below was re-run with this jar.

## Methodology

- **Harness**: `scripts/bench/cell.py` + `scripts/bench/bot.js` (Node protocol
  bots, `minecraft-protocol@1.68.0`, MC 1.21.11, pinned in
  `scripts/bench/package-lock.json`). Each cell gets a fresh flat rundir;
  Paper's `libraries/` and `cache/` are symlinked from a seed directory to
  avoid downloads. Server console is piped, not a FIFO.
- **Bots**: 100 simultaneous offline protocol clients, staggered 100 ms,
  walking with periodic position updates, manual play-state keep-alive echo,
  and a spawn-position gate + 750 ms teleport settle so initial teleport
  movement does not trigger false `moved wrongly!` kicks.
- **Regions**: bots are teleported at spawn to **8 clusters spaced 2048 blocks
  apart** (12/13 bots per cluster), producing 8 distinct Folia regions
  (`Total regions: 8`).
- **Timing**: 20 s warmup after all bots have joined and been spread, then a
  **30 s load window** with `tps`/`mspt` sampled at 0 s, 10 s, 20 s.
  Ordering across the six headline cells is symmetric:
  paper-r1 → astra-auto-r1 → astra-t1-r1 → astra-t1-r2 → astra-auto-r2 →
  paper-r2.
- **Mode cells** (dynamic tuning off for the A/B/C headline cells):
  - `paper`: stock Paper build 133.
  - `astra-auto`: AstraMC with calculation-based threads. On 4 visible CPUs
    the config logs `threading.tick=4, worker=3, io=2, async=4, netty=4,
    chat=2/4`.
  - `astra-t1`: AstraMC with `threading.tick-threads: 1` (one region tick
    thread; Moonrise/Netty/async pools still follow their own calculation).
- **Metrics and why the two server families differ**:
  - Paper `/tps` reports `TPS from last 1m, 5m, 15m`; `/mspt` reports
    tick-times over 5s/10s/1m average and 1m max. `mspt_1m_max` includes the
    world-start / initial chunk-loading spike (2252–3010 ms) and is not a
    steady-state metric.
  - Folia-family `/tps` prints the **Server Health Report**: `Lowest/Median/
    Highest Region TPS`, `Total regions`, and a per-region list.
    `Utilisation: A% / B%` means **A = sum of per-region busy fractions
    (+ global tick)**, **B = tickThreads * 100**; it is not a mean per-thread
    percentage. With 8 regions, the report's mean per-region tick-time
    estimate is `A / (2 * 8)` ms (100% = 50 ms/tick at 20 TPS, includes the
    small global-tick share). "Peak listed region MSPT" is the MSPT of the
    highest-utilisation region printed in the report (the default table lists
    the top 3 by utilisation).
  - Folia-family `/mspt` reports legacy single-thread fields that no region
    thread writes on Folia, so it reads zeros and is **not** used as a metric.
- **Cell caveats**: 30 s cell after warmup; shared host; TPS is capped at
  20.00. Joins, bot summary, `moved wrongly!` counts and server errors are
  checked per cell.

## Results — headline paired cells

All six headline cells: 100/100 bots joined, 0 server errors (benign flat-world
`No key layers in MapLike[{}]` messages excluded), 0 disconnected, 0
`keepalive` failures, ~6.4–6.5k keep-alives and ~112–122k movement packets sent
per ~77–84 s bot session. Every server exited cleanly (`server_exit=0`, no
force-kills). `moved wrongly!` lines: Paper r1 **28**, Paper r2 **1**; AstraMC
all four cells **0**.

### Paper 1.21.11 build 133

| Cell | Joined | TPS 1m (samples) | Tail avg TPS 1m | MSPT 5s (samples) | Tail avg MSPT 5s | MSPT 1m avg (samples) | Tail avg MSPT 1m |
|---|---:|---|---:|---|---:|---|---:|
| paper-r1 | 100/100 | 16.4, 16.9, 17.3 | 17.1 | 48.1, 50.1, 45.8 | 47.95 ms | 47.6, 48.1, 48.8 | 48.45 ms |
| paper-r2 | 100/100 | 16.7, 17.3, 17.7 | 17.5 | 41.3, 39.3, 42.0 | 40.65 ms | 45.3, 44.2, 44.3 | 44.25 ms |

(Tail avg = mean of the last two samples, matching `bench_aggregate.py`.)

### AstraMC — calculation-based threads (`astra-auto`)

| Cell | Tick/worker/io/async/netty/chat | Joined | Lowest Region TPS (samples) | Tail avg TPS | Util sum (of 400%, samples) | Mean region MSPT est. (samples; tail avg) | Peak listed region MSPT (samples; tail avg) |
|---|---|---:|---|---:|---|---|---|
| astra-auto-r1 | 4 / 3 / 2 / 4 / 4 / 2-4 | 100/100 | 20.0, 20.0, 20.0 | 20.0 | 75.8, 47.3, 44.2 | 4.74, 2.96, 2.76 ms; **2.86 ms** | 5.44, 3.55, 3.60 ms; **3.58 ms** |
| astra-auto-r2 | 4 / 3 / 2 / 4 / 4 / 2-4 | 100/100 | 20.0, 20.0, 20.0 | 20.0 | 52.8, 46.9, 45.2 | 3.30, 2.93, 2.83 ms; **2.88 ms** | 3.91, 3.75, 3.79 ms; **3.77 ms** |

### AstraMC — single region tick thread (`threading.tick-threads: 1`)

| Cell | Joined | Lowest Region TPS (samples) | Tail avg TPS | Util sum (of 100%, samples) | Mean region MSPT est. (samples; tail avg) | Peak listed region MSPT (samples; tail avg) |
|---|---:|---|---:|---|---|---|
| astra-t1-r1 | 100/100 | 20.0, 20.0, 20.0 | 20.0 | 51.4, 49.7, 43.2 | 3.21, 3.11, 2.70 ms; **2.90 ms** | 4.00, 4.03, 3.65 ms; **3.84 ms** |
| astra-t1-r2 | 100/100 | 19.93, 20.0, 20.0 | 20.0 | 48.6, 43.9, 43.3 | 3.04, 2.74, 2.71 ms; **2.73 ms** | 3.93, 3.71, 3.72 ms; **3.71 ms** |

`scripts/bench_aggregate.py` summary over the paired cells:

| Mode | Reps | Joined | TPS | MSPT (5s) | MSPT (1m) | Peak region MSPT | Mean region MSPT est. | Utilisation sum |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| paper | 2 | 100 | 17.30 (17.10..17.50) | 44.30 (40.65..47.95) ms | 46.35 (44.25..48.45) ms | n/a | n/a | n/a |
| astra-auto | 2 | 100 | 20.00 (20.00..20.00) | n/a | n/a | 3.67 (3.58..3.77) ms | 2.87 (2.86..2.88) ms | 45.90% (45.75..46.05)% |
| astra-t1 | 2 | 100 | 20.00 (20.00..20.00) | n/a | n/a | 3.78 (3.71..3.84) ms | 2.81 (2.73..2.90) ms | 45.03% (43.60..46.45)% |

## Findings

1. **AstraMC beats stock Paper in every loaded headline cell, including with
   one region tick thread.** At 100 walking bots in 8 regions (vd/sd 6, 4
   pinned CPUs), Paper performs at 16.4–17.7 TPS with 1m MSPT 44.2–48.8 ms,
   while AstraMC holds 20.00 TPS tail averages in all four cells (lowest
   single region reading 19.93). With
   `threading.tick-threads: 1` AstraMC's per-region mean tick-time estimate is
   ~2.7–3.2 ms and utilisation sum 43–51% of a single thread's budget; summed
   across 8 regions that is still roughly half of Paper's 44–49 ms tick time,
   showing the win is also in less work, not only in thread count.
2. **Calculation-based threading uses the available cores.** On the 4 pinned
   CPUs, `threading.*` auto-calculates tick=4, worker=3, io=2, async=4,
   netty=4, chat=2/4 (from `AstraConfig` formulas, not hardcoded site values).
   Both auto cells hit 20.00 TPS across all regions; the utilisation sum of
   44–76% of 400% shows work spread over the 8 regions / 4 threads (with
   lower first-sample values settling as chunks/players stabilise).
3. **Server behaviour integrity under load**: AstraMC produced zero
   `moved wrongly!` lines versus Paper's 28 and 1, zero server errors, 100/100
   joins, zero bot disconnects and clean shutdown in every cell.
4. **Variance**: Paper's identical paired cells drifted 17.1 → 17.5 tail TPS
   and 48.45 → 44.25 ms MSPT (shared host). The Astra results were at the
   20 TPS cap in all cells, so the TPS gap is a floor: Paper is limited by tick
   time while Astra is not.
5. **Why Folia `/mspt` is not quoted**: region ticks write per-region
   `TickData`, not the legacy single-thread `MinecraftServer.tickTimes*`
   fields; `/mspt` therefore reports 0.0/0.0/0.0 on AstraMC. Per-region
   utilisation/MSPT comes from `/tps` (Server Health Report). The mean region
   MSPT figure is derived from the summed utilisation denominator as noted;
   the peak figure comes directly from the listed top region line.

## Dynamic ladder runtime proof

Cell `repo-dynamic`, run through the in-repo harness (`scripts/bench/cell.py`
+ `scripts/bench/bot.js`): AstraMC default auto threads
(tick=4/worker=3/io=2/async=4/netty=4/chat=2/4), 4 pinned CPUs, **vd/sd 10**
(initial values), 8 clusters @2048, 100 bots, dynamic tuning **on**, 5 s
warmup, 30 s load window, then bots stopped and 30 s recovery window. To
exercise the full ladder inside 30 s, the test config overrides `target-mspt:
1.0`, `hysteresis-ms: 0.0`, `check-interval-ticks: 10` and sets every knob's
`interval-ticks: 10` (shipped defaults are target 35 ms, hysteresis 5 ms,
check 20 ticks, knob intervals 300–3000 ticks). All five knobs are enabled; no
fixed pins.

- Init log: `enabled=true target=1.0ms view=10 sim=10 tracking-range=1.0
  tracking-interval=1 be-budget=1024`.
- **Shed** (14:47:07–14:47:24, 17 s): `block-entity-budget` 1024 → 64 (steps
  of 64) → `simulation-distance` 10 → 4 → `tracking-update-interval` 1 → 4 →
  `tracking-range-multiplier` 1.0 → 0.5 (steps of 0.1) → `view-distance`
  10 → 5. 36 shed lines in total including bounce steps.
- **Load result**: the first sample (whose health-report window still covered
  the transitional/pre-shed period) read 18.27 lowest region TPS / 18.59
  median / 86.3% util sum with peak listed region MSPT 14.97 ms. The next two
  samples after the shed ladder completed hit **20.00 TPS**
  lowest/median/highest with util sum 45.6% then 41.2%, and peak listed
  region MSPT 4.11 then 3.39 ms.
- **Restore** (14:48:16–14:48:39): reverse order — `view-distance` 5 → 10 →
  `tracking-range-multiplier` 0.5 → 1.0 → `tracking-update-interval` 4 → 1 →
  `simulation-distance` 4 → 10 → `block-entity-budget` 64 → 1024. Under the
  aggressive 1 ms target, two transient view-distance re-sheds occurred while
  restoring and each was restored again; final state returned to `view=10
  sim=10 tracking-range=1.0 tracking-interval=1 be-budget=1024` (36 shed / 36
  restore log lines including these bounce steps). Recovery samples read
  19.80 lowest TPS immediately after the bots stopped, then 20.00 while the
  restore logs ran to completion (peak listed region MSPT 2.90 ms). Bots
  joined 100/100, disconnected 0, errors 0, `moved wrongly!` 0, clean exit.
- The default `config/astramc.yml` can disable the whole manager
  (`dynamic.enabled: false`), disable any knob, pin any knob with `fixed`,
  and set its `min`/`max`/`step`/`interval-ticks` (range and step are
  user-editable; see `docs/PORTS.md`). This cell used only the shipped knob
  ranges with faster test intervals.

## Prior numbers removed

An earlier version of this report and README carried numbers from a different
sandbox (Paper build 132, 2 cores, `threaded-regions.threads`, old orb-merge
and cow-AI runs). Their raw logs and harnesses are not present in this
repository and the associated mechanisms (e.g. orb merging/Clumps) are no
longer in the fork, so those claims are withdrawn rather than mixed with the
current reproducible results above.

## Reproducing

Requirements: JDK 21 (`JAVA_HOME` or `JAVA_BIN`), Node + pinned bot
dependencies, stock Paper 1.21.11 jar, built AstraMC paperclip jar.

```bash
# 1. Bot protocol dependency (pins minecraft-protocol 1.68.0)
(cd scripts/bench && npm ci)

# 2. Point at the two jars (and optionally a dir containing Paper's
#    libraries/ and cache/ so every fresh rundir symlinks instead of downloading)
export JAVA_HOME=/path/to/jdk-21
export PAPER_JAR=/path/to/paper-1.21.11-133.jar
export ASTRA_JAR=$PWD/server-fork/Folia/folia-server/build/libs/folia-paperclip-1.21.11-R0.1-SNAPSHOT-mojmap.jar
export SEED_DIR=/path/to/seed-with-libraries-and-cache   # optional
export OUT_DIR=/tmp/astramc-bench
export CPUS=0-3

# 3. Paired headline cells (Paper, Astra auto, Astra tick-threads=1; 2 reps)
scripts/bench_headline.sh
# writes $OUT_DIR/results.jsonl, per-cell logs and JSON, aggregate.md/.json
```

Single dynamic-ladder proof cell (use `scripts/bench/cell.py` directly; the
`--astra-yml` file is appended under the generated `dynamic:` section, so its
keys are indented two spaces):

```bash
cat > /tmp/dyn-test.yml <<'EOF'
  target-mspt: 1.0
  hysteresis-ms: 0.0
  check-interval-ticks: 10
  settings:
    view-distance:
      interval-ticks: 10
    simulation-distance:
      interval-ticks: 10
    tracking-range-multiplier:
      interval-ticks: 10
    tracking-update-interval:
      interval-ticks: 10
    block-entity-budget:
      interval-ticks: 10
EOF
python3 scripts/bench/cell.py --kind astra --jar "$ASTRA_JAR" --label dynamic-proof \
  --rundir /tmp/astramc-dyn --outdir /tmp/astramc-bench-dyn \
  --cpus 0-3 --bots 100 --clusters 8 --cluster-spacing 2048 \
  --vd 10 --sd 10 --warmup 5 --duration 30 --sample-interval 10 \
  --dynamic on --recovery 30 --astra-yml /tmp/dyn-test.yml \
  --java "$JAVA_HOME/bin/java"
```

The applier-built and Paper jars are version-specific; substitute your local
paths. `scripts/bench_matrix.sh` runs a bot-count matrix with the same cell
driver and aggregator. Raw artifacts from the runs above were retained locally
outside the repository; the numbers in this report are the full summary of
those six paired cells plus the dynamic cell.
