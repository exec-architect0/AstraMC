#!/usr/bin/env python3
"""bench_bots.py — 100-walking-bot benchmark (the M5 headline scenario).

Boots a server jar (flat world, vd=4, offline, max-players=200), joins N
protocol bots that walk continuously, samples /tps (and /mspt where present)
from the console during the load window, then shuts down and prints the
sample series + a compact verdict.

Usage: bench_bots.py <jar> <rundir> <label> <bots> [duration_s]
"""
import os, re, subprocess, sys, time

JAVA = "/home/z/my-project/tools/jdk-21.0.12.1+1/bin/java"
BOT = "/home/z/my-project/scripts/bench/bot.py"

def read_log(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return ""

def wait_for(log, pattern, timeout, proc):
    start = time.time()
    while time.time() - start < timeout:
        data = read_log(log)
        if pattern in data:
            return data
        if proc.poll() is not None:
            raise SystemExit(f"server died (exit {proc.returncode}) waiting for {pattern!r}:\n" + data[-1500:])
        time.sleep(2)
    raise SystemExit(f"timeout waiting for {pattern!r}")

def main():
    jar, rundir, label = sys.argv[1], sys.argv[2], sys.argv[3]
    bots = int(sys.argv[4]); duration = int(sys.argv[5]) if len(sys.argv) > 5 else 150
    os.makedirs(rundir, exist_ok=True)
    with open(os.path.join(rundir, "eula.txt"), "w") as f:
        f.write("eula=true\n")
    with open(os.path.join(rundir, "server.properties"), "w") as f:
        f.write("level-type=minecraft\\:flat\nlevel-seed=628394265279201\nonline-mode=false\n"
                "view-distance=4\nsimulation-distance=4\nspawn-protection=0\nmax-players=200\nmotd=" + label + "\n")
    log = os.path.join(rundir, "server.log")
    with open(log, "w") as lf:
        proc = subprocess.Popen(
            [JAVA, "-Xms1400m", "-Xmx1400m", "-XX:+UseSerialGC", "-jar", jar, "--nogui"],
            stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT,
            cwd=rundir, text=True)
    wait_for(log, "Done (", 300, proc)
    print(f"[{label}] booted; launching {bots} bots for {duration}s", flush=True)

    bot_out = os.path.join(rundir, "bots.out")
    with open(bot_out, "w") as bf:
        bp = subprocess.Popen(
            ["python3", BOT, "127.0.0.1", "25565", str(bots), "--walk",
             "--duration", str(duration), "--prefix", "bb_"],
            stdout=bf, stderr=subprocess.STDOUT)

    def send(cmd):
        try:
            proc.stdin.write(cmd + "\n")
            proc.stdin.flush()
        except Exception:
            pass

    t0 = time.time()
    while time.time() - t0 < duration + 20 and bp.poll() is None:
        send("tps")
        send("mspt")
        time.sleep(15)
    bp.wait(timeout=60)
    time.sleep(3)
    send("stop")
    try:
        proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()

    data = read_log(log)
    with open(f"/home/z/my-project/logs/bench-{label}.log", "w") as f:
        f.write(data)
    with open(bot_out) as f:
        bots_json = f.read().strip().splitlines()
    print(f"[{label}] BOTS:", bots_json[-1][:220] if bots_json else "none")
    tps = re.findall(r"TPS from last 1m, 5m, 15m: ([\d.]+),", data)
    mspt = re.findall(r"at ([\d.]+) MSPT at ([\d.]+) TPS", data)
    errs = len(re.findall(r"ERROR", data))
    cantheep = len(re.findall(r"Can't keep up", data))
    print(f"[{label}] TPS samples: {tps}")
    print(f"[{label}] MSPT samples: {[m[0] for m in mspt]}")
    print(f"[{label}] errors={errs} cantkeepup={cantheep}")
    print(f"[{label}] done; log=/home/z/my-project/logs/bench-{label}.log")

if __name__ == "__main__":
    main()
