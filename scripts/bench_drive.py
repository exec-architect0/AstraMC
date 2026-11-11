#!/usr/bin/env python3
"""bench_drive.py — self-service benchmark driver for AstraMC vs stock Paper.

Boots a server jar in a run dir, forceloads a flat area, summons N cows
(real AI + movement tick load), lets it settle, samples /tps three times,
then shuts down cleanly. Parses TPS/MSPT from the log.

Cows are spread over <clusters> distant cluster areas so Folia regionizes
them into separate tick threads (the multi-region scenario).

Usage: bench_drive.py <jar> <rundir> <label> <cows> [compat] [clusters]
"""
import os, re, subprocess, sys, time, random

JAVA = "/home/z/my-project/tools/jdk-21.0.12.1+1/bin/java"

def tail_log(path, since=0):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return ""

def wait_for(log, pattern, timeout, proc):
    start = time.time()
    mark = len(tail_log(log))
    while time.time() - start < timeout:
        data = tail_log(log)
        idx = data.find(pattern, mark if len(data) >= mark else 0)
        if idx != -1:
            return data
        if proc.poll() is not None:
            raise SystemExit(f"server died (exit {proc.returncode}) waiting for {pattern!r}; log tail:\n" + data[-1500:])
        time.sleep(2)
    raise SystemExit(f"timeout waiting for {pattern!r}")

def main():
    jar, rundir, label, cows = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    compat = len(sys.argv) > 5 and sys.argv[5] == "compat"
    clusters = int(sys.argv[6]) if len(sys.argv) > 6 else 1
    os.makedirs(rundir, exist_ok=True)
    with open(os.path.join(rundir, "eula.txt"), "w") as f:
        f.write("eula=true\n")
    with open(os.path.join(rundir, "server.properties"), "w") as f:
        f.write("level-type=minecraft\\:flat\nonline-mode=false\nview-distance=4\n"
                "simulation-distance=4\nspawn-protection=0\nmax-players=100\n")
    if compat:
        cfg = os.path.join(rundir, "config")
        os.makedirs(cfg, exist_ok=True)
        with open(os.path.join(cfg, "astramc.yml"), "w") as f:
            f.write("compat:\n  mode: compat\n")

    log = os.path.join(rundir, "server.log")
    with open(log, "w") as lf:
        proc = subprocess.Popen(
            [JAVA, "-Xms1400m", "-Xmx1400m", "-XX:+UseSerialGC", "-jar", jar, "--nogui"],
            stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT,
            cwd=rundir, text=True)

    wait_for(log, "Done (", 300, proc)
    print(f"[{label}] booted; forceloading", flush=True)

    def send(cmd):
        proc.stdin.write(cmd + "\n")
        proc.stdin.flush()

    # cluster centers: 600-block spacing so each cluster sits in a distinct
    # Folia region section (default section = 8x8 chunks = 128 blocks)
    centers = [(0, 0)] if clusters == 1 else [(600 * dx, 600 * dz) for dx, dz in
        ((0, 0), (1, 0), (0, 1), (1, 1), (-1, -1), (1, -1), (-1, 1), (-1, 0), (0, -1))[:clusters]]
    for cx, cz in centers:
        send(f"forceload add {cx - 40} {cz - 40} {cx + 40} {cz + 40}")
    time.sleep(6)

    # spawn cows in batches spread across clusters (y=-58, flat surface -60)
    noai = len(sys.argv) > 7 and sys.argv[7] == "noai"
    samples_n = int(sys.argv[8]) if len(sys.argv) > 8 else 6
    if len(sys.argv) > 7 and sys.argv[7] == "orbs":
        # Clumps port demo: mixed-value XP orbs in one tight pile. Vanilla only
        # merges EQUAL-value orbs; AstraMC clumps merges any-value within radius.
        rng = random.Random(42)
        spawned = 0
        batch = 250
        while spawned < cows:
            for _ in range(batch):
                cx, cz = centers[rng.randrange(len(centers))]
                x = cx + rng.randint(-6, 6)
                z = cz + rng.randint(-6, 6)
                val = rng.randint(1, 10)
                send(f"summon minecraft:experience_orb {x} -58 {z} {{Value:{val}}}")
            spawned += batch
            time.sleep(1.5)
            print(f"[{label}] spawned {min(spawned, cows)}/{cows}", flush=True)
    else:
        nbt = "{NoAI:1b}" if noai else ""
        rng = random.Random(42)
        spawned = 0
        batch = 250
        while spawned < cows:
            for _ in range(batch):
                cx, cz = centers[rng.randrange(len(centers))]
                x = cx + rng.randint(-36, 36)
                z = cz + rng.randint(-36, 36)
                send(f"summon minecraft:cow {x} -58 {z} {nbt}")
            spawned += batch
            time.sleep(1.5)
            print(f"[{label}] spawned {min(spawned, cows)}/{cows}", flush=True)
    print(f"[{label}] settling 40s", flush=True)
    time.sleep(40)

    samples = []
    for i in range(samples_n):
        send("tps")
        send("mspt")
        time.sleep(10)
    time.sleep(2)
    # ground truth: entity count via kill feedback (end of measurement)
    if len(sys.argv) > 7 and sys.argv[7] == "orbs":
        send("kill @e[type=minecraft:experience_orb]")
    else:
        send("kill @e[type=minecraft:cow]")
    time.sleep(8)
    send("stop")
    try:
        proc.wait(timeout=150)
    except subprocess.TimeoutExpired:
        proc.kill()

    data = tail_log(log)
    with open(f"/home/z/my-project/logs/bench-{label}.log", "w") as f:
        f.write(data)
    tps_lines = re.findall(r"\[tps\].*|\[TPS\].*|TPS from last.*", data)
    mspt_lines = re.findall(r".*[Mm][Ss][Pp][Tt].*", data)
    kill_lines = re.findall(r".*Killed .*|.*Removed .*", data)
    err_count = len(re.findall(r"ERROR", data))
    print(f"[{label}] RESULT errors={err_count}")
    for l in tps_lines[-9:]:
        print("  TPS:", l.strip()[:200])
    for l in mspt_lines[-6:]:
        print("  MSPT:", l.strip()[:200])
    for l in kill_lines[-2:]:
        print("  KILL:", l.strip()[:160])
    print(f"[{label}] done; log=/home/z/my-project/logs/bench-{label}.log")

if __name__ == "__main__":
    main()
