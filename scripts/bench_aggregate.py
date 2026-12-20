#!/usr/bin/env python3
"""bench_aggregate.py — aggregate cell.py results.jsonl into a paired summary.

Usage:
  bench_aggregate.py [results.jsonl] [-o aggregate.json] [--md report.md]

Each cell is classified as:
  paper          kind=paper
  astra-t<N>     kind=astra with explicit tick_threads=<N> > 0
  astra-auto     kind=astra with tick_threads<=0 (calculation-based default)
Repetitions sharing (kind, tick_threads, dynamic, bots, clusters, vd, sd, cpus)
are averaged; the Markdown table reports the mean and min..max across reps.
"""
import argparse
import json
import os
import re
import statistics
import sys


def cell_mode(r):
    if r.get('kind') == 'paper':
        return 'paper'
    tt = int(r.get('tick_threads', -1))
    return f'astra-t{tt}' if tt > 0 else 'astra-auto'


def tail_avg(r, key, phase='load'):
    vals = [s[key] for s in r.get('samples', [])
            if key in s and s.get('phase', 'load') == phase]
    if len(vals) > 1:
        vals = vals[len(vals) // 2:]
    return statistics.mean(vals) if vals else None


def extract(r, phase='load'):
    out = {
        'label': r.get('label'),
        'kind': r.get('kind'),
        'mode': cell_mode(r),
        'joined': r.get('joined'),
        'bots': r.get('bots'),
        'clusters': r.get('clusters'),
        'cluster_spacing': r.get('cluster_spacing'),
        'cpus': r.get('cpus'),
        'vd': r.get('vd'),
        'sd': r.get('sd'),
        'dynamic': r.get('dynamic'),
        'errors_count': r.get('errors_count'),
        'moved_wrongly_count': r.get('moved_wrongly_count'),
        'server_exit': r.get('server_exit'),
        'force_killed': r.get('force_killed'),
        'timestamp': r.get('timestamp'),
    }
    for key in ('tps1m', 'tps5m', 'tps15m', 'mspt_5s_avg', 'mspt_10s_avg',
                'mspt_1m_avg', 'mspt_1m_max', 'lowest_tps', 'median_tps',
                'highest_tps', 'util_pct', 'util_max_pct', 'total_regions',
                'peak_region_mspt', 'region_mspt_avg_est', 'region_tick_ms_total_est'):
        v = tail_avg(r, key, phase)
        if v is None and key == 'peak_region_mspt':
            # older results.jsonl labelled the top listed region's MSPT as
            # region_mspt_avg
            v = tail_avg(r, 'region_mspt_avg', phase)
        if v is None and key == 'region_mspt_avg_est':
            u = tail_avg(r, 'util_pct', phase)
            regs = tail_avg(r, 'total_regions', phase)
            if u is not None and regs:
                v = u / (2.0 * regs)
        if v is not None:
            out[key] = round(v, 3)
    return out


def fmt_stats(vals, digits=2, suffix=''):
    vals = [v for v in vals if v is not None]
    if not vals:
        return 'n/a'
    mean = statistics.mean(vals)
    if len(vals) == 1:
        return f'{mean:.{digits}f}{suffix}'
    return f'{mean:.{digits}f} ({min(vals):.{digits}f}..{max(vals):.{digits}f}){suffix}'


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument('results', nargs='?',
                    default=os.environ.get('ASTRA_BENCH_RESULTS',
                                           os.path.join(root, 'bench-out', 'results.jsonl')))
    ap.add_argument('-o', '--json-out', default='')
    ap.add_argument('--md', default='')
    ap.add_argument('--phase', default='load', choices=['load', 'recovery'])
    args = ap.parse_args()

    if not os.path.exists(args.results):
        sys.exit(f'results file not found: {args.results}')
    rows = []
    with open(args.results) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append(r)
    if not rows:
        sys.exit('no results')

    extracted = [extract(r, args.phase) for r in rows]
    groups = {}
    for r in extracted:
        key = (r['mode'], r.get('bots'), r.get('clusters'),
               r.get('cluster_spacing'), r.get('cpus'), r.get('vd'),
               r.get('sd'), r.get('dynamic'))
        groups.setdefault(key, []).append(r)

    md = []
    md.append('# Benchmark aggregate')
    md.append('')
    md.append(f'Source: `{args.results}` · cells: {len(rows)} · phase: `{args.phase}`')
    md.append('')
    md.append('| Mode | Config | Reps | Joined | TPS | MSPT (5s) | MSPT (1m) | Peak region MSPT | Mean region MSPT est. | Utilisation sum |')
    md.append('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    summary = {'cells': extracted, 'groups': {}}
    for key in sorted(groups, key=lambda k: (k[0], k[1] or 0)):
        mode, bots, clusters, spacing, cpus, vd, sd, dynamic = key
        rs = groups[key]
        cfg = f'bots={bots} clusters={clusters}@{spacing} cpus={cpus} vd={vd} sd={sd} dyn={dynamic}'
        if mode == 'paper':
            tps = fmt_stats([r.get('tps1m') for r in rs])
            mspt5 = fmt_stats([r.get('mspt_5s_avg') for r in rs], suffix=' ms')
            mspt1 = fmt_stats([r.get('mspt_1m_avg') for r in rs], suffix=' ms')
            reg = 'n/a'
            mean_reg = 'n/a'
            util = 'n/a'
        else:
            tps = fmt_stats([r.get('lowest_tps') for r in rs])
            mspt5 = 'n/a'
            mspt1 = 'n/a'
            reg = fmt_stats([r.get('peak_region_mspt') for r in rs], suffix=' ms')
            mean_reg = fmt_stats([r.get('region_mspt_avg_est') for r in rs], suffix=' ms')
            util = fmt_stats([r.get('util_pct') for r in rs], suffix='%')
        joined = fmt_stats([r.get('joined') for r in rs], digits=0)
        md.append(f'| {mode} | {cfg} | {len(rs)} | {joined} | {tps} | {mspt5} | {mspt1} | {reg} | {mean_reg} | {util} |')
        summary['groups'][f'{mode}:{cfg}'] = {
            'reps': len(rs),
            'tps': [r.get('lowest_tps', r.get('tps1m')) for r in rs],
            'mspt_5s_avg': [r.get('mspt_5s_avg') for r in rs],
            'mspt_1m_avg': [r.get('mspt_1m_avg') for r in rs],
            'peak_region_mspt': [r.get('peak_region_mspt') for r in rs],
            'region_mspt_avg_est': [r.get('region_mspt_avg_est') for r in rs],
            'util_pct': [r.get('util_pct') for r in rs],
            'moved_wrongly_count': [r.get('moved_wrongly_count') for r in rs],
            'errors_count': [r.get('errors_count') for r in rs],
        }
    md_text = '\n'.join(md) + '\n'
    print(md_text)
    if args.json_out:
        with open(args.json_out, 'w') as f:
            json.dump(summary, f, indent=1)
        print(f'wrote {args.json_out}')
    if args.md:
        with open(args.md, 'w') as f:
            f.write(md_text)
        print(f'wrote {args.md}')


if __name__ == '__main__':
    main()
