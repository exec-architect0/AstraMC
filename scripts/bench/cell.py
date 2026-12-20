#!/usr/bin/env python3
"""cell.py — run one reproducible AstraMC/Paper benchmark cell.

Boots a server jar in a fresh flat-world directory, joins authentic protocol
bots (scripts/bench/bot.js, minecraft-protocol 1.68.0, MC 1.21.11), optionally
spreads them across distant Folia regions via console /tp, samples /tps and
/mspt during a load window, optionally stops the bots and samples a recovery
window (for dynamic-tuning verification), then shuts down cleanly.

Exit is 0 even when the server had errors; inspect the JSON result fields
(joined, errors_count, moved_wrongly_count, samples, dynamic_log, ...).

Folia metrics (from /tps -> Server Health Report):
  - lowest/median/highest_tps: region TPS summary
  - peak_region_mspt: max MSPT among the top-utilisation regions listed
    (default /tps lists the top 3)
  - util_pct / util_max_pct: header "Utilisation: A% / B%"; A is the sum of
    per-region busy fractions (+ global tick), B is tickThreads*100. It is
    NOT an average per-thread percentage.
  - region_mspt_avg_est: util_pct / (2 * total_regions), i.e. mean per-region
    tick time estimated from A at 20 TPS (100% = 50 ms/tick budget). It
    includes the small global-region share, so treat it as an estimate.
Paper metrics (from /tps + /mspt):
  - tps1m/5m/15m and tick-times 5s/10s/1m avg/max.

Folia /mspt reports legacy single-thread fields that Folia never writes
(0.0/0.0/0.0); do not use it as a cross-server metric.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')


def strip_ansi(s):
    return ANSI.sub('', s)


def read_text(p):
    try:
        return Path(p).read_text(errors='replace')
    except FileNotFoundError:
        return ''


def wait_log(path, pred, timeout, proc=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        data = read_text(path)
        if pred(data):
            return data
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(
                f'server exited early rc={proc.returncode}\n' + read_text(path)[-3000:])
        time.sleep(0.5)
    raise RuntimeError(f'timeout waiting for log pattern in {path}')


def default_java():
    if os.environ.get('JAVA_BIN'):
        return os.environ['JAVA_BIN']
    java_home = os.environ.get('JAVA_HOME')
    if java_home:
        candidate = Path(java_home) / 'bin' / 'java'
        if candidate.exists():
            return str(candidate)
    return 'java'


def default_bot_script():
    return str(Path(__file__).resolve().with_name('bot.js'))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--kind', choices=['paper', 'astra'], required=True)
    ap.add_argument('--jar', required=True)
    ap.add_argument('--label', required=True)
    ap.add_argument('--rundir', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--cpus', default='', help='taskset CPU list for the server, e.g. 0-3')
    ap.add_argument('--port', type=int, default=25570)
    ap.add_argument('--bots', type=int, default=100)
    ap.add_argument('--clusters', type=int, default=1,
                    help='spread bots across N /tp clusters (Folia regions at spacing >=2048)')
    ap.add_argument('--cluster-spacing', type=int, default=512)
    ap.add_argument('--warmup', type=float, default=20)
    ap.add_argument('--duration', type=float, default=30)
    ap.add_argument('--sample-interval', type=float, default=10)
    ap.add_argument('--tick-threads', type=int, default=-1,
                    help='AstraMC threading.tick-threads; -1 = calculation-based default')
    ap.add_argument('--dynamic', choices=['on', 'off'], default='off')
    ap.add_argument('--astra-yml', default='',
                    help='file with extra YAML lines appended under the generated astramc.yml')
    ap.add_argument('--recovery', type=float, default=0,
                    help='after the load window stop bots and sample this many seconds')
    ap.add_argument('--vd', type=int, default=4)
    ap.add_argument('--sd', type=int, default=4)
    ap.add_argument('--heap', default='1400m')
    ap.add_argument('--bot-stagger', type=int, default=100)
    ap.add_argument('--bot-script', default=default_bot_script())
    ap.add_argument('--node', default=os.environ.get('NODE_BIN', 'node'))
    ap.add_argument('--java', default=default_java())
    ap.add_argument('--seed-dir', default=os.environ.get('ASTRA_SEED_DIR', ''),
                    help='directory whose libraries/ and cache/ are symlinked into the rundir')
    ap.add_argument('--keep-rundir', action='store_true')
    args = ap.parse_args()

    rundir = Path(args.rundir)
    outdir = Path(args.outdir)
    if rundir.exists():
        shutil.rmtree(rundir)
    rundir.mkdir(parents=True)
    outdir.mkdir(parents=True, exist_ok=True)
    if args.seed_dir:
        sd = Path(args.seed_dir)
        for sub in ('libraries', 'cache'):
            src = sd / sub
            if src.exists():
                os.symlink(src, rundir / sub)
    (rundir / 'eula.txt').write_text('eula=true\n')
    (rundir / 'server.properties').write_text(
        'level-name=world\n'
        'level-type=minecraft\\:flat\n'
        'level-seed=628394265279201\n'
        'online-mode=false\n'
        f'view-distance={args.vd}\n'
        f'simulation-distance={args.sd}\n'
        'spawn-protection=0\n'
        'max-players=200\n'
        f'server-port={args.port}\n'
        f'motd=bench-{args.label}\n')
    if args.kind == 'astra':
        cfgdir = rundir / 'config'
        cfgdir.mkdir(exist_ok=True)
        tick_threads = args.tick_threads if args.tick_threads > 0 else -1
        yml = (f'threading:\n  tick-threads: {tick_threads}\n'
               f'dynamic:\n  enabled: {"true" if args.dynamic == "on" else "false"}\n')
        if args.astra_yml:
            yml += Path(args.astra_yml).read_text()
        (cfgdir / 'astramc.yml').write_text(yml)

    log = rundir / 'server.log'
    cmd = []
    if args.cpus:
        cmd += ['taskset', '-c', args.cpus]
    cmd += [args.java, f'-Xms{args.heap}', f'-Xmx{args.heap}', '-jar', args.jar, '--nogui']
    env = os.environ.copy()
    env.pop('JAVA_TOOL_OPTIONS', None)
    lf = open(log, 'wb')
    boot_t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=rundir, stdin=subprocess.PIPE,
                            stdout=lf, stderr=subprocess.STDOUT, env=env)
    try:
        wait_log(log, lambda d: 'Done (' in strip_ansi(d), 180, proc)
    except Exception:
        proc.kill()
        lf.close()
        raise
    boot_secs = time.time() - boot_t0
    print(f'[{args.label}] booted in {boot_secs:.1f}s', flush=True)

    botlog = rundir / 'bots.log'
    bf = open(botlog, 'wb')
    bot_proc = None
    bots_stopped = False
    if args.bots > 0:
        bot_proc = subprocess.Popen([
            args.node, args.bot_script,
            '--host', '127.0.0.1', '--port', str(args.port),
            '--count', str(args.bots), '--duration', '3600',
            '--prefix', 'bt', '--stagger', str(args.bot_stagger),
            '--interval', '50', '--radius', '1.5'
        ], stdout=bf, stderr=subprocess.STDOUT)

    def stop_bots():
        nonlocal bots_stopped
        if bots_stopped:
            return
        bots_stopped = True
        if bot_proc is not None:
            try:
                bot_proc.send_signal(signal.SIGTERM)
                bot_proc.wait(timeout=10)
            except Exception:
                try:
                    bot_proc.kill()
                    bot_proc.wait(timeout=5)
                except Exception:
                    pass
        try:
            bf.close()
        except Exception:
            pass

    join_deadline = time.time() + args.bots * args.bot_stagger / 1000.0 / 8.0 + 90
    joined = 0
    while args.bots > 0 and time.time() < join_deadline:
        data = strip_ansi(read_text(log))
        joined = len(re.findall(r'logged in with entity id', data))
        if joined >= args.bots:
            break
        time.sleep(1)
    data = strip_ansi(read_text(log))
    joined = len(re.findall(r'logged in with entity id', data))
    print(f'[{args.label}] joined={joined}/{args.bots}', flush=True)
    time.sleep(2)

    def send(cmdline):
        try:
            proc.stdin.write((cmdline + '\n').encode())
            proc.stdin.flush()
        except Exception as e:
            print('stdin write failed', e, flush=True)

    # Flat world surface feet position is y=-60.
    if args.clusters > 1 and args.bots > 0:
        centers = []
        n = args.clusters
        cols = int(n ** 0.5 + 0.999)
        for c in range(n):
            centers.append(((c % cols) * args.cluster_spacing,
                            (c // cols) * args.cluster_spacing))
        for i in range(args.bots):
            c = i % args.clusters
            cx, cz = centers[c]
            slot = i // args.clusters
            side = 5
            bx = cx + ((slot % side) - 2) * 4
            bz = cz + (((slot // side) % side) - 2) * 4
            send(f'tp bt{i} {bx} -60 {bz}')
        time.sleep(5)

    send('tps')
    time.sleep(max(0.5, args.warmup))
    samples = []

    def collect_sample(si, phase, interval):
        before = log.stat().st_size
        send('tps')
        send('mspt')
        time.sleep(interval)
        with open(log, 'rb') as rf:
            rf.seek(before)
            after = strip_ansi(rf.read().decode(errors='replace'))
        smp = {'i': si, 'phase': phase, 'raw': after}
        mt = re.search(r'TPS from last 1m, 5m, 15m:\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', after)
        if mt:
            smp['tps1m'] = float(mt.group(1))
            smp['tps5m'] = float(mt.group(2))
            smp['tps15m'] = float(mt.group(3))
        mm = re.search(
            r'◴\s*([\d.]+)/([\d.]+)/([\d.]+),\s*([\d.]+)/([\d.]+)/([\d.]+),\s*([\d.]+)/([\d.]+)/([\d.]+)',
            after)
        if mm:
            vals = [float(x) for x in mm.groups()]
            smp['mspt_5s_avg'] = vals[0]
            smp['mspt_10s_avg'] = vals[3]
            smp['mspt_1m_avg'] = vals[6]
            smp['mspt_1m_max'] = vals[8]
        for key, pat in [('lowest_tps', r'Lowest Region TPS:\s*([\d.]+)'),
                         ('median_tps', r'Median Region TPS:\s*([\d.]+)'),
                         ('highest_tps', r'Highest Region TPS:\s*([\d.]+)'),
                         ('total_regions', r'Total regions:\s*(\d+)')]:
            m = re.search(pat, after)
            if m:
                smp[key] = int(m.group(1)) if key == 'total_regions' else float(m.group(1))
        mu = re.search(r'Utilisation:\s*([\d.]+)%\s*/\s*([\d.]+)%', after)
        if mu:
            smp['util_pct'] = float(mu.group(1))
            smp['util_max_pct'] = float(mu.group(2))
        region_lines = re.findall(
            r'([\d.]+)% util at ([\d.]+) MSPT at ([\d.]+) TPS', after)
        if region_lines:
            smp['regions_reported'] = [
                {'util_pct': float(u), 'mspt': float(ms), 'tps': float(t)}
                for u, ms, t in region_lines]
            # /tps lists only the highest-utilisation regions, so this is the
            # peak region MSPT rather than a mean.
            smp['peak_region_mspt'] = max(r['mspt'] for r in smp['regions_reported'])
        if ('util_pct' in smp and smp.get('total_regions', 0) > 0):
            # Utilisation% is the sum of per-region busy fractions (+ global
            # tick); at 20 TPS, 100% = 50 ms/tick budget for one region.
            smp['region_tick_ms_total_est'] = round(smp['util_pct'] / 2.0, 3)
            smp['region_mspt_avg_est'] = round(
                smp['util_pct'] / (2.0 * smp['total_regions']), 3)
        samples.append(smp)
        extra = ('' if any(k in smp for k in ('tps1m', 'lowest_tps'))
                 else f' [raw_len={len(after)}]')
        print(f'[{args.label}] sample {si} ({phase}): '
              + ', '.join(f'{k}={v}' for k, v in smp.items()
                          if k not in ('raw', 'i', 'phase', 'regions_reported'))
              + extra, flush=True)

    n_samples = max(1, int(args.duration // args.sample_interval))
    for si in range(n_samples):
        collect_sample(si, 'load', args.sample_interval)
    if args.recovery > 0:
        stop_bots()
        time.sleep(min(3.0, args.recovery / 4.0))
        rec_samples = max(1, int(args.recovery // args.sample_interval))
        for ri in range(rec_samples):
            collect_sample(n_samples + ri, 'recovery', args.sample_interval)
    else:
        stop_bots()

    bot_summary = None
    bot_lines = [l for l in read_text(botlog).splitlines() if l.strip()]
    for line in reversed(bot_lines):
        try:
            j = json.loads(line)
            if j.get('event') == 'summary':
                bot_summary = j
                break
        except Exception:
            pass

    full = strip_ansi(read_text(log))
    dyn = re.findall(r'AstraMC dynamic: .*', full)
    moved_wrongly = len(re.findall(r'moved wrongly!', full))
    all_err = re.findall(r'^.*(?:ERROR|Exception|ClassCastException).*$', full, re.M)
    errors = [e for e in all_err
              if 'No key layers' not in e
              and 'StacklessClosedChannelException' not in e]
    send('stop')
    force_killed = False
    try:
        proc.wait(timeout=90)
    except subprocess.TimeoutExpired:
        force_killed = True
        proc.kill()
        proc.wait()
    lf.close()
    exit_code = proc.returncode

    result = {
        'label': args.label, 'kind': args.kind, 'jar': os.path.basename(args.jar),
        'bots': args.bots, 'clusters': args.clusters, 'cpus': args.cpus,
        'warmup_s': args.warmup, 'duration_s': args.duration,
        'sample_interval_s': args.sample_interval,
        'tick_threads': args.tick_threads, 'dynamic': args.dynamic,
        'cluster_spacing': args.cluster_spacing,
        'astra_yml': os.path.basename(args.astra_yml) if args.astra_yml else '',
        'recovery_s': args.recovery, 'force_killed': force_killed,
        'vd': args.vd, 'sd': args.sd, 'heap': args.heap,
        'boot_secs': round(boot_secs, 3), 'joined': joined,
        'samples': samples, 'bot_summary': bot_summary,
        'dynamic_log': dyn, 'errors_count': len(errors), 'errors_sample': errors[:10],
        'moved_wrongly_count': moved_wrongly,
        'benign_no_key_layers': sum('No key layers' in e for e in all_err),
        'server_exit': exit_code,
        'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
        'cmd': ' '.join(cmd),
    }
    shutil.copyfile(log, outdir / f'{args.label}.log')
    shutil.copyfile(botlog, outdir / f'{args.label}.bots.log')
    with open(outdir / 'results.jsonl', 'a') as f:
        f.write(json.dumps(result) + '\n')
    with open(outdir / f'{args.label}.json', 'w') as f:
        json.dump(result, f, indent=1)
    if not args.keep_rundir:
        shutil.rmtree(rundir, ignore_errors=True)

    def avg(key, tail=True, phase='load'):
        vals = [s[key] for s in samples if key in s and s.get('phase', 'load') == phase]
        if tail and len(vals) > 1:
            vals = vals[len(vals) // 2:]
        return round(sum(vals) / len(vals), 2) if vals else None

    rec = ''
    if args.recovery > 0:
        rec = (f" recovery_mspt={avg('region_mspt_avg_est', phase='recovery')}"
               f" recovery_peak_mspt={avg('peak_region_mspt', phase='recovery')}"
               f" recovery_low_tps={avg('lowest_tps', phase='recovery')}")
    if args.kind == 'paper':
        detail = f"paper_tps1m={avg('tps1m')} paper_mspt5s={avg('mspt_5s_avg')} paper_mspt1m={avg('mspt_1m_avg')}"
    else:
        detail = (f"low_tps={avg('lowest_tps')} med_tps={avg('median_tps')} "
                  f"high_tps={avg('highest_tps')} regions={avg('total_regions')} "
                  f"peak_mspt={avg('peak_region_mspt')} "
                  f"region_mspt_avg={avg('region_mspt_avg_est')} util_sum={avg('util_pct')}")
    print(f"[{args.label}] DONE joined={joined}/{args.bots} errs={len(errors)} "
          f"{detail} exit={exit_code} force_killed={force_killed}{rec}", flush=True)


if __name__ == '__main__':
    main()
