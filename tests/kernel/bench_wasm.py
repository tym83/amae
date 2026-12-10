#!/usr/bin/env python3
"""bench-wasm: lib/wasm.amae on hosted (docs/design/kernel.md, sections 4 and 8).

1. Instructions per second on the shared/wasm mix: every case of the
   operating system's module set that returns a value, run by amae-wasm with
   AMAE_WASM_BENCH=1, which reports the fuel each call spent (one unit per
   instruction, the size of bulk operations) and its nanoseconds.
2. The fuel of one pass: what the interpreter runs in 80 ms at that rate, a
   fifth of the 100 ms left for slower runs of the same machine.
3. The latency of one shell event: a compiled Amae shell receives fifteen
   lines from the user as letters; the median of the deliveries (amae_alloc,
   the copy into memory, amae_step and the settling of the debt), and the
   instructions an event runs, which carry the latency to another target.
4. gs_match per pass for 64 modules. The relations kernel runs gs_match as
   its own compiled code, not as a module in the interpreter, so the program
   is compiled natively by bin/tc: it matches 64 modules to four processors
   of sixteen slices, once with no passes and once with GS_PASSES passes; the
   difference per pass, in milliseconds.

`--record` writes the numbers into tests/limits.json. Without it the bench
prints them and compares with what is recorded. It fails when a case gives a
wrong answer, when the recorded fuel per pass would take longer than 100 ms at
the measured rate, or when nothing is recorded yet.
"""
import json
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent.parent
sys.path.insert(0, str(HARNESS / 'tests' / 'wasm'))
import programs  # noqa: E402 -- the wasm test helpers

OS = HARNESS / 'tests' / 'wasm' / 'os'
AMAE = HARNESS / 'tests' / 'wasm' / 'host-amae' / 'amae-wasm'
LIMITS = HARNESS / 'tests' / 'limits.json'
BENCH = re.compile(r'bench (\d+) (\d+)')
PASS_SECONDS = 0.1
# the recorded fuel per pass leaves a fifth of the 100 ms for slower runs
HEADROOM = 0.8
GS_PASSES = 5
EPOCH = 1000
KEYS = ('wasm_interp_hosted_instructions_per_second', 'wasm_interp_fuel_per_pass',
        'wasm_interp_hosted_shell_event_ms', 'wasm_interp_shell_event_fuel', 'kernel_hosted_gs_match_64_ms')

failures = []


def check(name, condition, detail=''):
    print(f'{"PASS" if condition else "FAIL"} {name}' + ('' if condition else f': {detail}'), flush=True)
    if not condition:
        failures.append(name)
    return condition


def prebuild():
    """Builds the host program now, so no timed call pays for it."""
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader('amae_wasm', str(AMAE))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('amae_wasm', loader))
    loader.exec_module(module)
    module.program()


def mix():
    """(instructions, seconds, calls) over the returning cases of shared/wasm."""
    sys.path.insert(0, str(OS))
    import runner
    samples = []
    plain_process, plain_invoke = runner.process, runner.Suite.invoke
    seen = []

    def process(argv, timeout=15):
        code, output = plain_process(argv, timeout)
        seen.append(output)
        return code, output

    def invoke(self, engine, wasm, case):
        seen.clear()
        result = plain_invoke(self, engine, wasm, case)
        found = BENCH.search(seen[-1]) if seen else None
        if case['outcome'] == 'ok' and found:
            samples.append(tuple(map(int, found.groups())))
        return result
    runner.process = process
    runner.Suite.invoke = invoke
    runner.Suite.snapshot = lambda self, item, source, original: None
    os.environ.update({'WAT2WASM': str(programs.tool('wat2wasm')), 'WASM_VALIDATE': str(programs.tool('wasm-validate')),
                       'AMAE_BIN': str(AMAE), 'AMAE_WASM_BENCH': '1'})
    try:
        with tempfile.TemporaryDirectory(prefix='amae-bench-wasm-') as d:
            suite = runner.Suite('amae', d)
            for item in suite.expected['modules']:
                if item.get('outcome') == 'reject':
                    continue
                try:
                    suite.module(item)
                except runner.Failure as e:
                    check(f'{item["file"]} answers as expected', False, e)
    finally:
        os.environ.pop('AMAE_WASM_BENCH')
    return sum(f for f, _ in samples), sum(n for _, n in samples) / 1e9, len(samples)


def compile_bench(name, work):
    module, result = programs.compile_program(HERE / 'bench' / name, work / Path(name).stem)
    if module is None:
        raise SystemExit(f'bench-wasm: {name} does not compile: {result.stderr.decode()[-2000:]}')
    return module


def program(module, options):
    """(stdout, [(fuel, ns) per amae_step call], exit code) of a program run."""
    r = subprocess.run([str(AMAE), *options, str(module)], capture_output=True, text=True, timeout=600,
                       env=dict(os.environ, AMAE_WASM_BENCH='1'))
    steps = [tuple(map(int, m.groups())) for m in BENCH.finditer(r.stderr)]
    return r.stdout, steps, r.returncode, r.stderr


def letter(kind, sender, receiver, body=b'', seq=1):
    """A letter as the letters runtime writes it (tests/letters/run.py)."""
    return struct.pack('<BBBBIQQ', 1, kind, len(sender), len(receiver), 0, EPOCH, seq) + sender + receiver + body


def shell(work):
    """The median nanoseconds of one shell event, and the number of events."""
    module = compile_bench('shell.amae', work)
    hello = letter(1, b'', b'', bytes([4]) + b'user')
    lines = [letter(2, b'user', b'shell', json.dumps(f'ls {k}').encode(), seq=2 + k) for k in range(15)]
    out, steps, code, err = program(module, ['--presence=2:1', f'--budget={10 ** 9}', f'--letter=2:{hello.hex()}',
                                             *[f'--letter=2:{x.hex()}' for x in lines]])
    answered = out.count('shell: ls ')
    check(f'the shell answers 15 lines ({answered} answered, exit {code})', code == 0 and answered == 15,
          (out[-500:], err[-500:]))
    # every event but the start: amae_alloc, the copy, amae_step, the settling
    events, fuel, spent = [], [], 0
    for line in err.splitlines():
        if m := BENCH.search(line):
            spent += int(m.group(1))
        elif m := re.search(r'event (\d+) (\d+)', line):
            if m.group(1) != '1':
                events.append(int(m.group(2)))
                fuel.append(spent)
            spent = 0
    if not events:
        return 0, 0, 0
    return statistics.median(events), statistics.median(fuel), len(events)


def gs_match(work):
    """Milliseconds of one gs_match pass for 64 modules, compiled natively."""
    binary = work / 'gs-match-native'
    subprocess.run([str(HARNESS / 'bin' / 'tc'), str(HERE / 'bench' / 'gs-match.amae'), '-o', str(binary)],
                   check=True, capture_output=True)
    took = {}
    for passes in (0, GS_PASSES):
        best = None
        for _ in range(3):
            started = time.monotonic()
            r = subprocess.run([str(binary)], capture_output=True, text=True, timeout=600,
                               env=dict(os.environ, GS_REPEAT=str(passes),
                                        AMAE_HISTORY=str(work / f'gs-history-{passes}')))
            seconds = time.monotonic() - started
            best = seconds if best is None else min(best, seconds)
        check(f'gs_match with {passes} passes ends ({r.stdout.strip()})',
              r.returncode == 0 and f'{passes} passes' in r.stdout
              and (passes == 0 or '64 of 64 modules placed' in r.stdout), (r.stdout[-500:], r.stderr[-500:]))
        took[passes] = best
    return (took[GS_PASSES] - took[0]) / GS_PASSES


def main(argv):
    record = '--record' in argv
    if not programs.tools_present():
        print(f'FAIL: the reference hosts are not built under {programs.BUILD}; run make wasm-hosts', flush=True)
        return 1
    prebuild()
    fuel, seconds, calls = mix()
    rate = fuel / seconds if seconds else 0
    print(f'shared/wasm mix: {fuel} instructions in {seconds:.3f} s over {calls} calls, '
          f'{rate:,.0f} instructions per second', flush=True)
    per_pass = int(rate * PASS_SECONDS * HEADROOM) // 1000 * 1000
    print(f'fuel per pass of {PASS_SECONDS * 1000:.0f} ms: {per_pass}', flush=True)
    with tempfile.TemporaryDirectory(prefix='amae-bench-wasm-') as d:
        work = Path(d)
        event_ns, event_fuel, events = shell(work)
        print(f'shell event: median {event_ns / 1e6:.2f} ms and {event_fuel:,.0f} instructions over {events} '
              f'events ({"within" if event_ns <= 16e6 else "beyond"} the 16 ms the leader needs; '
              f'{event_fuel / rate * 1000 if rate else 0:.1f} ms of it at the mix rate)', flush=True)
        gs_seconds = gs_match(work)
        print(f'gs_match for 64 modules, compiled natively: {gs_seconds * 1000:.1f} ms per pass', flush=True)
    measured = {
        'wasm_interp_hosted_instructions_per_second': int(rate),
        'wasm_interp_fuel_per_pass': per_pass,
        'wasm_interp_hosted_shell_event_ms': round(event_ns / 1e6, 2),
        'wasm_interp_shell_event_fuel': int(event_fuel),
        'kernel_hosted_gs_match_64_ms': round(gs_seconds * 1000, 1),
    }
    check(f'the shared/wasm mix ran {calls} calls', calls >= 40 and rate > 0, calls)
    limits = json.loads(LIMITS.read_text())
    if record:
        limits.update(measured)
        LIMITS.write_text(json.dumps(limits, indent=2) + '\n')
        print(f'recorded in {LIMITS.relative_to(HARNESS)}: {measured}', flush=True)
    else:
        missing = [k for k in KEYS if k not in limits]
        check('tests/limits.json records every bench-wasm number', not missing, missing)
        if not missing:
            took = limits['wasm_interp_fuel_per_pass'] / rate if rate else float('inf')
            check(f'the recorded fuel per pass, {limits["wasm_interp_fuel_per_pass"]}, takes '
                  f'{took * 1000:.0f} ms at the measured rate (at most {PASS_SECONDS * 1000:.0f})',
                  took <= PASS_SECONDS, took)
            for k in KEYS:
                print(f'    {k}: recorded {limits[k]}, measured {measured[k]}', flush=True)
    print(f'bench-wasm: {"FAIL" if failures else "PASS"}', flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
