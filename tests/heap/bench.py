#!/usr/bin/env python3
"""The cost of a tick of the operating system's reproducer (request 8).

tests/heap/note-map.amae keeps a map of 30 keys in a note and reads it into a
variable once per tick, with FILLER other blocks alive. It is compiled for
wasm and run by amae-wasm, the Amae reference host over lib/wasm.amae, with
AMAE_WASM_BENCH=1, which reports the instructions every call into the module
ran (its fuel). A tick is one timer event: amae_alloc, the copy of the event
into memory and amae_step.

    python3 tests/heap/bench.py [FILLER...]

prints the median instructions of a tick for every FILLER (0 and 3000 by
default) and fails when a tick with 3000 live filler blocks costs more than
MAX_RATIO times a tick with none, or more than MAX_TICK instructions. Before
the free lists and the shared values, a tick cost a median of 604,877
instructions with no filler and 5,828,276 with 3000 filler blocks; after,
8,711 with either (docs/design/no-copy.md, section 6).
"""
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent.parent
sys.path.insert(0, str(HARNESS / 'tests' / 'wasm'))
import programs  # noqa: E402 -- the wasm test helpers, found through the path set above

AMAE = HARNESS / 'tests' / 'wasm' / 'host-amae' / 'amae-wasm'
TICKS = 12
TIMER = '4'
MAX_RATIO = 1.5
MAX_TICK = 20000


def ticks(module, filler):
    """The instructions of every timer event of one run, and its output."""
    r = subprocess.run([str(AMAE), f'--env=FILLER={filler}', f'--env=TICKS={TICKS}',
                        str(module)], capture_output=True, text=True, timeout=3600,
                       env=dict(os.environ, AMAE_WASM_BENCH='1'))
    if r.returncode != 0 or f'ticks {TICKS}, keys 30, filler {filler},' not in r.stdout:
        raise SystemExit(f'note-map with {filler} filler blocks failed (exit {r.returncode}): '
                         f'{r.stdout[-500:]} {r.stderr[-1000:]}')
    fuel, spent = [], 0
    for line in r.stderr.splitlines():
        if m := re.search(r'bench (\d+) (\d+)', line):
            spent += int(m.group(1))
        elif m := re.search(r'event (\d+) (\d+)', line):
            if m.group(1) == TIMER:
                fuel.append(spent)
            spent = 0
    return fuel


def main(argv):
    fillers = [int(a) for a in argv] or [0, 3000]
    if not programs.tools_present():
        print(f'FAIL: the reference hosts are not built under {programs.BUILD}; run make wasm-hosts')
        return 1
    with tempfile.TemporaryDirectory(prefix='amae-heap-bench-') as d:
        module, result = programs.compile_program(HERE / 'note-map.amae', Path(d) / 'note-map')
        if module is None:
            print(f'FAIL: note-map does not compile: {result.stderr.decode()[-2000:]}')
            return 1
        medians = {}
        for filler in fillers:
            fuel = ticks(module, filler)
            medians[filler] = statistics.median(fuel)
            print(f'note-map, {filler} filler blocks: median {medians[filler]:,.0f} instructions per tick '
                  f'over {len(fuel)} ticks (min {min(fuel):,}, max {max(fuel):,})', flush=True)
    failures = []
    if 0 in medians and 3000 in medians:
        if medians[3000] > medians[0] * MAX_RATIO:
            failures.append(f'a tick with 3000 filler blocks costs {medians[3000]:,.0f} instructions, '
                            f'more than {MAX_RATIO} times the {medians[0]:,.0f} of a tick with none')
    for filler, median in medians.items():
        if median > MAX_TICK:
            failures.append(f'a tick with {filler} filler blocks costs {median:,.0f} instructions, '
                            f'more than {MAX_TICK:,}')
    for f in failures:
        print('FAIL: ' + f)
    print('heap bench: ' + ('FAIL' if failures else 'PASS'))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
