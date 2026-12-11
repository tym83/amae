#!/usr/bin/env python3
"""lib/wasm.amae on hosted (docs/design/kernel.md, rollout step 3).

1. tools/wasm-interp builds exactly lib/wasm.amae.
2. The operating system's shared/wasm set (tests/wasm/os, pinned by
   os_commit) passes with AMAE_BIN, its snapshot case moving to and from
   wasm3 and WAMR.
3. Every module that set refuses, and every binary module the spec .wast
   files call invalid or malformed, is refused by the interpreter's loader.
4. The five spec .wast files answer as in the C hosts; a module that uses a
   later proposal is refused at load and counted as skipped.
5. Every eligible golden program, compiled for wasm, runs in lib/wasm.amae
   (runs 0 and 1) with the recorded output, error and code.
6. Snapshot moves: golden programs run with a snapshot after every call, the
   engines taking turns, Amae with wasm3 and Amae with WAMR, each starting
   both ways, and still give the recording.

Needs the reference hosts (make wasm-hosts). AMAE_WASM_JOBS runs programs in
parallel (default 2); AMAE_WASM_ONLY=a,b limits the golden programs (a
filtered run never passes as a whole).
"""
import concurrent.futures
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent.parent
sys.path.insert(0, str(HARNESS / 'tests' / 'wasm'))
import programs  # noqa: E402 -- the wasm test helpers
import wast  # noqa: E402 -- the .wast runner next to the wasm test helpers

ROOT = programs.ROOT
AMAE = HARNESS / 'tests' / 'wasm' / 'host-amae' / 'amae-wasm'
OS = HARNESS / 'tests' / 'wasm' / 'os'
LIMITS = programs.limits()
TIMEOUT = LIMITS['wasm_timeout_seconds'] * 3
JOBS = int(os.environ.get('AMAE_WASM_JOBS', 2))
# Programs whose alternating runs cross engines many times: letters, timers,
# continue events, memory growth and plain output.
MOVES = ('classics-producer-consumer', 'classics-sleep-sort', 'classics-ping-pong', 'classics-factorial', 'bytes',
         'classics-philosophers')
SNAPSHOT = struct.Struct('<QQQIIIIIIIIQQ')

failures = []
counts = {}


def check(name, condition, detail=''):
    if condition:
        counts['passed'] = counts.get('passed', 0) + 1
        print(f'PASS {name}', flush=True)
    else:
        failures.append(name)
        print(f'FAIL {name}: {detail}', flush=True)
    return condition


def engine(name):
    return AMAE if name == 'amae' else programs.host(name)


def host(name, args, timeout=TIMEOUT):
    try:
        r = subprocess.run([str(engine(name)), *map(str, args)], capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        return e.stdout or b'', (e.stderr or b'') + b'\n[timeout]', -1


def fnv(data, h=0xcbf29ce484222325):
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def snapshot(path):
    data = Path(path).read_bytes()
    names = ('magic', 'sequence', 'run', 'source', 'target', 'steps', 'limit', 'memory_bytes',
             'debt_bytes', 'phase', 'launch_mode', 'checksum', 'module_id')
    s = dict(zip(names, SNAPSHOT.unpack_from(data)))
    s['valid'] = (s['magic'] == 0x3150414E53414D41 and s['debt_bytes'] == 131816 and
                  len(data) == SNAPSHOT.size + s['debt_bytes'] + s['memory_bytes'] and
                  s['memory_bytes'] % 65536 == 0 and fnv(data[SNAPSHOT.size:]) == s['checksum'])
    return s


# ------------------------------------------------------------ 1. the build

def build():
    r = subprocess.run([sys.executable, str(ROOT / 'tools/wasm-interp/build.py'), '--check'],
                       capture_output=True, text=True)
    check('tools/wasm-interp builds exactly lib/wasm.amae', r.returncode == 0, r.stdout + r.stderr)


# -------------------------------------------------------- 2. the OS set

def host_program():
    """Build the host program before anything times a call: amae-wasm compiles
    lib/wasm.amae on first use, which takes longer on a fresh checkout than
    the operating system's runner gives one call."""
    loader = importlib.machinery.SourceFileLoader('amae_wasm', str(AMAE))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('amae_wasm', loader))
    loader.exec_module(module)
    started = time.monotonic()
    module.program()
    check(f'the host program over lib/wasm.amae is built ({time.monotonic() - started:.0f} s)', True)


def os_set():
    tools = {'WAT2WASM': str(programs.tool('wat2wasm')), 'WASM_VALIDATE': str(programs.tool('wasm-validate')),
             'WASM3_BIN': str(programs.BUILD / 'wasm3'), 'IWASM_BIN': str(programs.BUILD / 'iwasm'),
             'AMAE_BIN': str(AMAE)}
    for peer in ('wasm3', 'iwasm'):
        r = subprocess.run(['sh', str(OS / 'run.sh'), 'amae'], capture_output=True, text=True,
                           env=dict(os.environ, SNAPSHOT_PEER=peer, **tools), timeout=3600)
        summary = re.search(r'(\d+) modules passed; (\d+) failed', r.stdout)
        moved = r.stdout.count('PASS snapshot')
        check(f'shared/wasm with lib/wasm.amae, snapshots with {peer}: {summary and summary.group(0)}, '
              f'{moved} snapshot moves',
              r.returncode == 0 and summary and summary.group(2) == '0' and moved == 2,
              (r.stdout + r.stderr)[-3000:])
        counts[f'os-{peer}'] = summary.group(1) if summary else None


# ------------------------------------------------------- 3. rejections

def refused(wasm):
    out, err, code = host('amae', ['--func', 'x', wasm])
    return code == 2 and b'load module failed' in out, (out + err)[-300:]


def rejections(work):
    sys.path.insert(0, str(OS))
    import runner
    expected = json.loads((OS / 'expected.json').read_text())
    n = 0
    for item in expected['modules']:
        if item.get('outcome') != 'reject':
            continue
        flags = list(runner.PROFILE)
        feature = item.get('feature')
        if feature:
            if '--disable-' + feature in flags:
                flags.remove('--disable-' + feature)
            else:
                flags.append('--enable-' + feature)
        wasm = work / (Path(item['file']).stem + '.wasm')
        programs.assemble(OS / item['file'], wasm, flags)
        if 'mutation' in item:
            wasm.write_bytes(runner.mutate_datacount(wasm.read_bytes(), item['mutation']))
        ok, detail = refused(wasm)
        check(f'{item["file"]}: refused by the loader', ok, detail)
        n += 1
    for name in ('bulk', 'memory_copy', 'memory_fill', 'memory_grow', 'call'):
        directory = work / f'invalid-{name}'
        directory.mkdir()
        out = directory / f'{name}.json'
        subprocess.run([str(programs.tool('wast2json')), str(programs.WASM_DIR / f'spec/{name}.wast'), '-o', str(out)],
                       check=True, capture_output=True)
        bad = []
        total = 0
        for command in json.loads(out.read_text())['commands']:
            if command['type'] in ('assert_invalid', 'assert_malformed') and command.get('module_type') == 'binary':
                total += 1
                ok, detail = refused(directory / command['filename'])
                if not ok:
                    bad.append((command['line'], detail))
        check(f'{name}.wast: {total} invalid or malformed binary modules refused by the loader', not bad, bad[:5])
        n += total
    counts['refused'] = n


# --------------------------------------------------------- 4. spec .wast

def spec_suites(work):
    total_passed = total_skipped = 0
    for name in ('bulk', 'memory_copy', 'memory_fill', 'memory_grow', 'call'):
        directory = work / f'wast-{name}'
        directory.mkdir()
        passed, skipped, failed = wast.run(AMAE, programs.WASM_DIR / f'spec/{name}.wast', directory,
                                           programs.tool('wast2json'), programs.tool('wasm-validate'))
        # a module refused for a later proposal is skipped with its commands
        later = [f for f in failed if 'module not loaded' in f and ('which is not accepted' in f or 'which are not accepted' in f)]
        failed = [f for f in failed if f not in later]
        skipped += len(later)
        total_passed += passed
        total_skipped += skipped
        check(f'lib/wasm.amae: {name}.wast, {passed} passed, {skipped} skipped ({len(later)} modules of later '
              f'proposals)', not failed and passed > 0, '\n  '.join(failed[:10]))
    counts['wast'] = (total_passed, total_skipped)


# --------------------------------------------------- 5. golden programs

def options(case):
    args, env = programs.program_args(case)
    opts = [f'--memory-pages={LIMITS["wasm_memory_limit_pages"]}']
    for pair in env:
        opts += ['--env', pair]
    return opts, args


def recorded(case, k):
    return tuple((case / f'{part}{k}').read_bytes() for part in ('out', 'err', 'code'))


def golden_one(case):
    module, compiled = programs.golden_module(case)
    if module is None:
        return case.name, None, []
    opts, args = options(case)
    results = []
    for k in (0, 1):
        started = time.monotonic()
        got = host('amae', [*opts, f'--runs={k}', module, *args])
        results.append((k, (got[0], got[1], str(got[2]).encode()) == recorded(case, k), got,
                        time.monotonic() - started))
    return case.name, module, results


def golden(cases):
    ran = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=JOBS) as pool:
        for name, module, results in pool.map(golden_one, cases):
            if module is None:
                continue
            for k, same, got, seconds in results:
                ran += 1
                check(f'{name}: lib/wasm.amae run {k} equals the recording ({seconds:.1f} s)', same,
                      (got[0][-300:], got[1][-300:], got[2]))
    counts['golden'] = ran


# ---------------------------------------------------- 6. snapshot moves

def alternate(first, second, module, opts, args, work, limit_steps=5000):
    """Run with a snapshot after every call, the two engines taking turns:
    (stdout, stderr, code, snapshots)."""
    out, err = b'', b''
    snaps = []
    current = None
    name = first
    deadline = time.monotonic() + TIMEOUT * 10
    for step in range(limit_steps):
        if time.monotonic() > deadline:
            return out, err, -2, snaps
        target = work / f'snap-{step % 2}'
        target.unlink(missing_ok=True)
        command = [*opts, f'--snapshot-out={target}']
        if current:
            command.append(f'--snapshot-in={current}')
        o, e, code = host(name, [*command, module, *args])
        out += o
        err += e
        if not target.exists():
            return out, err, code, snaps
        s = snapshot(target)
        s['engine'] = name
        snaps.append(s)
        if s['phase'] == 3 or code != 0:
            return out, err, code, snaps
        if current:
            current.unlink(missing_ok=True)
        current = work / f'in-{step % 2}'
        target.rename(current)
        name = second if name == first else first
    return out, err, -2, snaps


def moves(cases, work):
    budget = LIMITS['wasm_snapshot_round_budget']
    chosen = [c for c in cases if c.name in MOVES]
    check(f'{len(chosen)} golden programs for snapshot moves', len(chosen) >= 4, [c.name for c in chosen])
    total = crossings = 0
    jobs = []
    for case in chosen:
        module, _ = programs.golden_module(case)
        if module is None:
            continue
        opts, args = options(case)
        for first, second in (('amae', 'wasm3'), ('wasm3', 'amae'), ('amae', 'wamr'), ('wamr', 'amae')):
            d = work / f'{case.name}-{first}-{second}'
            d.mkdir()
            jobs.append((case, module, opts, args, first, second, d))

    def one(job):
        case, module, opts, args, first, second, d = job
        return job, alternate(first, second, module, [*opts, '--runs=0', f'--budget={budget}'], args, d)
    with concurrent.futures.ThreadPoolExecutor(max_workers=JOBS) as pool:
        for (case, module, opts, args, first, second, d), (out, err, code, snaps) in pool.map(one, jobs):
            from_amae = sum(1 for a, b in zip(snaps, snaps[1:]) if a['engine'] == 'amae')
            to_amae = sum(1 for a, b in zip(snaps, snaps[1:]) if b['engine'] == 'amae')
            sources = all(s['source'] == {'amae': 2, 'wasm3': 0, 'wamr': 1}[s['engine']] for s in snaps)
            total += 1
            crossings += len(snaps) - 1
            check(f'{case.name}: {first} and {second} taking turns after each of {len(snaps)} calls '
                  f'({from_amae} moves out of Amae, {to_amae} into it) equals the recording',
                  (out, err, str(code).encode()) == recorded(case, 0) and all(s['valid'] for s in snaps)
                  and sources and from_amae >= 1 and to_amae >= 1,
                  (out[-300:], err[-300:], code, len(snaps)))
    counts['moves'] = (total, crossings)


def main():
    if not programs.tools_present():
        print(f'FAIL: the reference hosts are not built under {programs.BUILD}; run make wasm-hosts', flush=True)
        return 1
    cases = programs.eligible()
    only = os.environ.get('AMAE_WASM_ONLY')
    if only:
        cases = [c for c in cases if c.name in only.split(',')]
        check(f'AMAE_WASM_ONLY selects {len(cases)} programs; a full run needs it unset', False)
    with tempfile.TemporaryDirectory(prefix='amae-test-wasm-interp-') as tmp:
        tmp = Path(tmp)
        build()
        host_program()
        os_set()
        (tmp / 'reject').mkdir()
        rejections(tmp / 'reject')
        (tmp / 'wast').mkdir()
        spec_suites(tmp / 'wast')
        golden(cases)
        (tmp / 'moves').mkdir()
        moves(cases, tmp / 'moves')
    print(f'wasm-interp: {counts.get("passed", 0)} checks passed, {len(failures)} failed; '
          f'OS set {counts.get("os-wasm3")} modules; {counts.get("refused")} modules refused at load; '
          f'wast {counts.get("wast")} (passed, skipped); golden runs {counts.get("golden")}; '
          f'snapshot chains {counts.get("moves")} (chains, crossings)', flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
