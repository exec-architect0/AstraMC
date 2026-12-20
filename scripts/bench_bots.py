#!/usr/bin/env python3
"""bench_bots.py — CLI alias for scripts/bench/cell.py.

Kept as a stable entry point; all arguments are forwarded to cell.py.
Example:
  python3 scripts/bench_bots.py --kind paper --jar paper.jar --label paper-r1 \
      --rundir /tmp/run-paper --outdir bench-out --cpus 0-3 --bots 100 \
      --clusters 8 --cluster-spacing 2048 --vd 6 --sd 6
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CELL = os.path.join(HERE, 'bench', 'cell.py')

if __name__ == '__main__':
    os.execv(sys.executable, [sys.executable, CELL] + sys.argv[1:])
