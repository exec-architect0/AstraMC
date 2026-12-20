#!/usr/bin/env python3
"""bench_drive.py — entity-load benchmark driver (console-driven, no bots).

Boots a server jar on a flat world, summons clustered entities (cows, NoAI
cows or XP orbs), waits to settle, samples /tps + /mspt from the console and
shuts down cleanly. Clusters are spaced 2048 blocks apart so Folia regionizes
them into separate tick threads.

Usage:
  bench_drive.py <jar> <rundir> <label> <count> [--kind cows|noai|orbs]
                 [--clusters N] [--settle S] [--samples N] [--interval S]
                 [--java JAVA_BIN] [--cpus 0-3] [--heap 1400m]
                 [--outdir DIR] [--seed-dir DIR] [--keep-rundir]

JAVA_BIN/env JAVA_HOME are honored. Output log+JSON go to --outdir
(default: <rundir>/../bench-out).
"""
import argparse
import datetime
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')


def strip_ansi(s):
    return ANSI.sub('', s)


def default_java():
    if os.environ.get('JAVA_BIN'):
        return os.environ['JAVA_BIN']
    java_home = os.environ.get('JAVA_HOME')
    if java_home and (Path(java_home) / 'bin' / 'java').exists():
        return str(Path(java_home) / 'bin' / 'java')
    return 'java'


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jar')
    ap.add_argument('rundir')
    ap.add_argument('label')
    ap.add_argument('count', type=int)
    ap.add_argument('--kind', choices=['cows', 'noai', 'orbs'], default='cows')
    ap.add_argument('--clusters', type=int, default=1)
    ap.add_argument('--spacing', type=int, default=2048)
    ap.add_argument('--settle', type=float, default=40.0)
    ap.add_argument('--samples', type=int, default=6)
    ap.add_argument('--interval', type=float, default=10.0)
    ap.add_argument('--vd', type=int, default=6)
    ap.add_argument('--sd', type=int, default=6)
    ap.add_argument('--heap', default='1400m')
    ap.add_argument('--java', default=default_java())
    ap.add_argument('--cpus', default='')
    ap.add_argument('--port', type=int, default=25570)
    ap.add_argument('--seed-dir', default=os.environ.get('ASTRA_SEED_DIR', ''))
    ap.add_argument('--outdir', default='')
    ap.add_argument('--keep-rundir', action='store_true')
    args = ap.parse_args()

    rundir = Path(args.rundir)
    outdir = Path(args.outdir) if args.outdir else rundir.parent / 'bench-out'
    if rundir.exists():
        shutil.rmtree(rundir)
    rundir.mkdir(parents=True)
    outdir.mkdir(parents=True, exist_ok=True)
    if args.seed_dir:
        for sub in ('libraries', 'cache'):
            src = Path(args.seed_dir) / sub
            if src.exists():
                os.symlink(src, rundir / sub)
    (rundir / 'eula.txt').write_text('eula=true\n')
    (rundir / 'server.properties').write_text(
        'level-name=world\nlevel-type=minecraft\\:flat\n'
        'level-seed=628394265279201\nonline-mode=false\n'
        f'view-distance={args.vd}\nsimulation-distance={args.sd}\n'
        f'spawn-protection=0\nmax-players=200\nserver-port={args.port}\n')
    log = rundir / 'server.log'
    cmd = (['taskset', '-c', args.cpus] if args.cpus else []) + [
        args.java, f'-Xms{args.heap}', f'-Xmx{args.heap}', '-jar', args.jar, '--nogui']
    env = os.environ.copy()
    env.pop('JAVA_TOOL_OPTIONS', None)
    lf = open(log, 'wb')
    proc = subprocess.Popen(cmd, cwd=rundir, stdin=subprocess.PIPE,
                            stdout=lf, stderr=subprocess.STDOUT, env=env)

    def log_text():
        try:
            return strip_ansi(log.read_text(errors='replace'))
        except FileNotFoundError:
            return ''

    def wait_for(pattern, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if pattern in log_text():
                return
            if proc.poll() is not None:
                raise SystemExit(f'server died (exit {proc.returncode}) waiting for {pattern!r}; '
                                 + log_text()[-1500:])
            time.sleep(1)
        raise SystemExit(f'timeout waiting for {pattern!r}')

    def send(c):
        try:
            proc.stdin.write((c + '\n').encode())
            proc.stdin.flush()
        except Exception:
            pass

    wait_for('Done (', 180)
    print(f'[{args.label}] booted; spawning {args.count} {args.kind} in {args.clusters} cluster(s)', flush=True)
    centers = [(0, 0)]
    if args.clusters > 1:
        cols = int(args.clusters ** 0.5 + 0.999)
        centers = [((i % cols) * args.spacing, (i // cols) * args.spacing)
                   for i in range(args.clusters)]
    rng = random.Random(42)
    spawned = 0
    batch = 250
    while spawned < args.count:
        n = min(batch, args.count - spawned)
        for _ in range(n):
            cx, cz = centers[rng.randrange(len(centers))]
            x = cx + rng.randint(-36, 36)
            z = cz + rng.randint(-36, 36)
            if args.kind == 'orbs':
                val = rng.randint(1, 10)
                send(f'summon minecraft:experience_orb {x} -58 {z} {{Value:{val}}}')
            elif args.kind == 'noai':
                send(f'summon minecraft:cow {x} -58 {z} {{NoAI:1b}}')
            else:
                send(f'summon minecraft:cow {x} -58 {z}')
        spawned += n
        time.sleep(1.0)
        print(f'[{args.label}] spawned {spawned}/{args.count}', flush=True)
    print(f'[{args.label}] settling {args.settle}s', flush=True)
    time.sleep(args.settle)

    samples = []
    for i in range(args.samples):
        before = log.stat().st_size
        send('tps')
        send('mspt')
        time.sleep(args.interval)
        with open(log, 'rb') as rf:
            rf.seek(before)
            raw = strip_ansi(rf.read().decode(errors='replace'))
        smp = {'i': i, 'raw': raw}
        mt = re.search(r'TPS from last 1m, 5m, 15m:\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', raw)
        if mt:
            smp.update(tps1m=float(mt.group(1)), tps5m=float(mt.group(2)),
                       tps15m=float(mt.group(3)))
        mm = re.search(r'◴\s*([\d.]+)/([\d.]+)/([\d.]+),\s*([\d.]+)/([\d.]+)/([\d.]+),\s*([\d.]+)/([\d.]+)/([\d.]+)', raw)
        if mm:
            v = [float(x) for x in mm.groups()]
            smp.update(mspt_5s_avg=v[0], mspt_10s_avg=v[3], mspt_1m_avg=v[6], mspt_1m_max=v[8])
        for key, pat in [('lowest_tps', r'Lowest Region TPS:\s*([\d.]+)'),
                         ('median_tps', r'Median Region TPS:\s*([\d.]+)'),
                         ('highest_tps', r'Highest Region TPS:\s*([\d.]+)'),
                         ('total_regions', r'Total regions:\s*(\d+)')]:
            m = re.search(pat, raw)
            if m:
                smp[key] = int(m.group(1)) if key == 'total_regions' else float(m.group(1))
        mu = re.search(r'Utilisation:\s*([\d.]+)%\s*/\s*([\d.]+)%', raw)
        if mu:
            smp['util_pct'] = float(mu.group(1))
            smp['util_max_pct'] = float(mu.group(2))
        samples.append(smp)
        print(f'[{args.label}] sample {i}: '
              + ', '.join(f'{k}={v}' for k, v in smp.items() if k != 'raw'), flush=True)

    # entity count feedback
    kind_filter = 'experience_orb' if args.kind == 'orbs' else 'cow'
    send(f'kill @e[type=minecraft:{kind_filter}]')
    time.sleep(5)
    send('stop')
    try:
        proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    lf.close()
    full = log_text()
    result = {
        'label': args.label, 'jar': os.path.basename(args.jar),
        'kind': args.kind, 'count': args.count, 'clusters': args.clusters,
        'samples': samples,
        'errors_count': len([l for l in full.splitlines()
                             if re.search(r'ERROR|Exception|ClassCastException', l)
                             and 'No key layers' not in l]),
        'server_exit': proc.returncode,
        'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
        'cmd': ' '.join(cmd),
    }
    shutil.copyfile(log, outdir / f'{args.label}.log')
    with open(outdir / f'{args.label}.json', 'w') as f:
        json.dump(result, f, indent=1)
    with open(outdir / 'results.jsonl', 'a') as f:
        f.write(json.dumps(result) + '\n')
    print(f"[{args.label}] done errors={result['errors_count']} exit={proc.returncode} "
          f"log={outdir / (args.label + '.log')}", flush=True)
    if not args.keep_rundir:
        shutil.rmtree(rundir, ignore_errors=True)


if __name__ == '__main__':
    main()
