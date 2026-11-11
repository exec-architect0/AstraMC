#!/usr/bin/env python3
"""bench_aggregate.py — aggregate summary.jsonl into the M2 comparison table."""
import json, statistics, sys

SUM = "/home/z/my-project/run/bench/summary.jsonl"
reps = []
with open(SUM) as f:
    for line in f:
        r = json.loads(line)
        if r.get("mspt"):
            reps.append(r)

# group: (server, scenario) -> list of metrics
groups = {}
for r in reps:
    m = r["mspt"]
    key = (r["server"], r["scenario"])
    groups.setdefault(key, []).append({
        "p50": m["p50"], "p95": m["p95"], "p99": m["p99"],
        "mean": m["mean"], "max": m["max"],
        "gcCount": m["gcCountDelta"], "gcTime": m["gcTimeDeltaMs"],
        "boot": r["boot_secs"], "ticks": m["ticks"],
    })

print(f"{'scenario':10s} {'metric':6s} {'astra':>10s} {'paper':>10s} {'delta':>8s}  (astra vs paper, n=2)")
print("-" * 62)
summary = {}
for scen in ["idle", "chunkgen", "items", "orbs", "mobs"]:
    a = groups.get(("astra", scen), [])
    p = groups.get(("paper", scen), [])
    if not a or not p:
        continue
    row = {}
    for metric in ["p50", "p95", "p99", "mean", "gcTime"]:
        am = statistics.mean(x[metric] for x in a)
        pm = statistics.mean(x[metric] for x in p)
        d = (am - pm) / pm * 100 if pm else 0
        row[metric] = (am, pm, d)
        print(f"{scen:10s} {metric:6s} {am:10.3f} {pm:10.3f} {d:+7.1f}%")
    ab = statistics.mean(x["boot"] for x in a)
    pb = statistics.mean(x["boot"] for x in p)
    row["boot"] = (ab, pb, (ab - pb) / pb * 100)
    print(f"{scen:10s} {'boot':6s} {ab:10.2f} {pb:10.2f} {row['boot'][2]:+7.1f}%")
    print("-" * 62)
    summary[scen] = row

with open("/home/z/my-project/run/bench/aggregate.json", "w") as f:
    json.dump(summary, f, indent=1)
print("wrote aggregate.json")
