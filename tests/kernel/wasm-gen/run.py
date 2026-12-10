#!/usr/bin/env python3
"""wasm-differential (docs/design/kernel.md 6.8): lib/wasm.amae against wasm3
and WAMR on modules generated from a seed.

    run.py [--seed N] [--count N] [--jobs N]

The seed comes from --seed, else WASM_GEN_SEED, else the system's entropy,
and is printed first, so a failing batch can be generated again. For every
module the three engines must agree: the same i64 from "run", or a trap of
the same kind. Over the batch every MVP opcode must run at least ten times
in lib/wasm.amae (its own counts, from a load with counting), and at most a
fifth of the modules may trap. Then a copy of every module of the operating
system's shared/wasm set with one constant changed must give a different
answer, the one wasm3 gives, so a table of known answers cannot pass.
"""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(HERE))
import gen  # noqa: E402 -- the generator next to this file

BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build' / 'wasm'))
AMAE = ROOT / 'tests' / 'wasm' / 'host-amae' / 'amae-wasm'
OS = ROOT / 'tests' / 'wasm' / 'os'
PROFILE = ['--disable-sign-extension', '--disable-saturating-float-to-int',
           '--disable-multi-value', '--disable-reference-types', '--disable-simd']
STACK = 262144
TIMEOUT = 120


def tool(name):
    for candidate in (BUILD / 'wabt' / 'bin' / name, BUILD / 'deps' / 'wabt-1.0.36' / 'bin' / name):
        if candidate.exists():
            return candidate
    return name


def engine(name):
    return {'wasm3': BUILD / 'wasm3', 'wamr': BUILD / 'iwasm', 'amae': AMAE}[name]


# Every opcode of WebAssembly 1.0, and the seven of bulk memory as 256 + the
# second byte of 0xfc.
MVP = ([0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f, 0x10, 0x11, 0x1a, 0x1b]
       + list(range(0x20, 0x25)) + list(range(0x28, 0xc0)))
BULK = [256 + k for k in range(8, 15)]


def outcome(name, output, code):
    """('ok', value mod 2^64), ('trap', kind) or ('error', text)."""
    if name == 'wamr':
        found = re.findall(r'(?m)^\s*(0x[0-9a-fA-F]+|[-+]?\d+):i(?:32|64)\s*$', output)
        if code == 0 and found:
            return ('ok', int(found[-1], 0) % (1 << 64))
    else:
        found = re.findall(r'(?m)^Result: ([-+]?\d+)\s*$', output)
        if code == 0 and found:
            return ('ok', int(found[-1]) % (1 << 64))
    if code == 0 and not re.search(r'error|exception|trap', output, re.I):
        return ('ok', None)
    for kind in ('unreachable', 'divide', 'overflow', 'load', 'convert', 'table', 'signature', 'stack'):
        if re.search(gen.TRAP_PATTERNS[kind], output, re.I):
            return ('trap', kind)
    return ('error', output[-400:])


def invoke(name, wasm, export='run', args=(), counts=False):
    if name == 'wamr':
        command = [engine(name), '--interp', f'--stack-size={STACK}', '--heap-size=0', '-f', export, wasm]
    else:
        command = [engine(name), '--stack-size', str(STACK), '--func', export, wasm]
    env = dict(os.environ, LC_ALL='C')
    if counts:
        env['AMAE_WASM_COUNTS'] = '1'
    try:
        p = subprocess.run([str(c) for c in command] + [str(a) for a in args], capture_output=True,
                           text=True, errors='replace', timeout=TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return ('error', 'timeout'), {}
    output = p.stdout + p.stderr
    tally = {}
    for line in p.stdout.splitlines():
        if line.startswith('Counts:'):
            for item in line.split()[1:]:
                op, n = item.split('=')
                tally[int(op)] = int(n)
    return outcome(name, output, p.returncode), tally


def assemble(text, path):
    wat = path.with_suffix('.wat')
    wat.write_text(text)
    subprocess.run([str(tool('wat2wasm')), *PROFILE, str(wat), '-o', str(path)], check=True, capture_output=True)
    subprocess.run([str(tool('wasm-validate')), *PROFILE, str(path)], check=True, capture_output=True)
    return path


def one(seed, index, work):
    text, trap = gen.generate(seed, index)
    wasm = assemble(text, work / f'm{index}.wasm')
    results = {}
    tally = {}
    for name in ('wasm3', 'wamr', 'amae'):
        results[name], counted = invoke(name, wasm, counts=name == 'amae')
        if counted:
            tally = counted
    return index, trap, results, tally


def differential(seed, count, jobs, work):
    failures = []
    executed = {}
    trapping = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for index, trap, results, tally in pool.map(lambda i: one(seed, i, work), range(count)):
            values = set(results.values())
            first = results['wasm3']
            if len(values) != 1 or first[0] == 'error':
                failures.append(f'module {index} (seed {seed}): {results}')
            elif (first[0] == 'trap') != (trap is not None):
                failures.append(f'module {index} (seed {seed}): built to end with {trap}, got {first}')
            if first[0] == 'trap':
                trapping += 1
            for op, n in tally.items():
                executed[op] = executed.get(op, 0) + n
            print(f'module {index}: {results["amae"]}', flush=True)
    short = {f'0x{op:02x}' if op < 256 else f'0xfc {op - 256}': executed.get(op, 0)
             for op in MVP + BULK if executed.get(op, 0) < 10}
    if short:
        failures.append(f'opcodes run fewer than ten times in lib/wasm.amae: {short}')
    if trapping * 5 > count:
        failures.append(f'{trapping} of {count} modules trap, more than a fifth')
    print(f'{count} modules, {trapping} trapping; {sum(1 for op in MVP if executed.get(op, 0) >= 10)} of '
          f'{len(MVP)} MVP opcodes and {sum(1 for op in BULK if executed.get(op, 0) >= 10)} of {len(BULK)} '
          f'bulk-memory opcodes ran ten times or more', flush=True)
    return failures


def cases():
    expected = json.loads((OS / 'expected.json').read_text())
    for item in expected['modules']:
        if item.get('outcome') == 'reject' or 'abi' in item:
            continue
        yield item


def variants(source, case):
    """(description, source, args) for every copy of the module with one
    constant changed: each integer and float constant of the code, each
    memory offset, and, for a module whose code holds none, each argument."""
    args = [int(a, 0) if isinstance(a, str) else a for a in case.get('args', [])]
    found = False
    for match in re.finditer(r'\((i32|i64|f32|f64)\.const (-?[0-9a-fA-Fx.p+]+|nan|inf|-inf)\)|offset=(\d+)', source):
        found = True
        group = 2 if match.group(2) else 3
        text = match.group(group)
        is_int = match.group(1) in ('i32', 'i64') or group == 3
        candidates = []
        if is_int:
            value = int(text, 0)
            candidates = [str(value + 1), str(value - 1), '0', '1']
        else:
            candidates = ['0', '1', '-1.5', '2.5']
        for c in candidates:
            if c == text:
                continue
            yield (f'{match.group(0)} changed to {c}', source[:match.start(group)] + c + source[match.end(group):], args)
    if not found:
        for i, a in enumerate(args):
            for c in (a + 1, a - 1, a ^ (1 << 62)):
                changed = list(args)
                changed[i] = c
                yield (f'argument {i + 1} changed from {a} to {c}', source, changed)


def mutated(work):
    """For each module of shared/wasm: one constant changed changes the
    outcome in wasm3, and lib/wasm.amae gives the same changed outcome. A
    module where no single change alters wasm3's outcome (no constant and no
    argument, or a trap whatever they are) is reported and passed over."""
    sys.path.insert(0, str(OS))
    import runner
    failures = []
    checked = skipped = 0
    for item in cases():
        source = (OS / item['file']).read_text()
        found = None
        candidates = 0
        for case in item['cases']:
            original = work / 'original.wasm'
            assemble(source, original)
            original.write_bytes(runner.cap_memory(original.read_bytes(), case.get('memory_limit_pages', 16)))
            args = [int(a, 0) if isinstance(a, str) else a for a in case.get('args', [])]
            before, _ = invoke('wasm3', original, case['export'], args)
            for description, text, changed_args in variants(source, case):
                candidates += 1
                changed = work / 'changed.wasm'
                try:
                    assemble(text, changed)
                except subprocess.CalledProcessError:
                    continue
                changed.write_bytes(runner.cap_memory(changed.read_bytes(), case.get('memory_limit_pages', 16)))
                reference, _ = invoke('wasm3', changed, case['export'], changed_args)
                if reference == before or reference[0] == 'error':
                    continue
                ours, _ = invoke('amae', changed, case['export'], changed_args)
                if ours != reference:
                    failures.append(f'{item["file"]}:{case["export"]} with {description}: amae {ours}, '
                                    f'wasm3 {reference}, before {before}')
                found = f'{case["export"]} with {description}: {before} became {reference}'
                break
            if found:
                break
        if found:
            checked += 1
            print(f'mutated {item["file"]}: {found}', flush=True)
        elif candidates == 0:
            skipped += 1
            print(f'mutated {item["file"]}: no constant and no argument to change', flush=True)
        else:
            # e.g. call-runaway: exhaustion whatever its one constant is
            skipped += 1
            print(f'mutated {item["file"]}: none of {candidates} single changes alters its outcome in wasm3',
                  flush=True)
    print(f'{checked} modules of shared/wasm give another answer with one constant changed, as wasm3 does; '
          f'{skipped} have no change that alters the answer', flush=True)
    if checked < 15:
        failures.append(f'only {checked} modules of shared/wasm could be checked with a constant changed')
    return failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--count', type=int, default=int(os.environ.get('WASM_GEN_COUNT', 120)))
    parser.add_argument('--jobs', type=int, default=int(os.environ.get('WASM_GEN_JOBS', 2)))
    parser.add_argument('--no-mutation', action='store_true')
    args = parser.parse_args()
    seed = args.seed
    if seed is None:
        seed = int(os.environ['WASM_GEN_SEED']) if os.environ.get('WASM_GEN_SEED') else \
            int.from_bytes(os.urandom(4), 'little')
    print(f'wasm-differential seed {seed}', flush=True)
    with tempfile.TemporaryDirectory(prefix='wasm-gen-') as d:
        failures = differential(seed, args.count, args.jobs, Path(d))
        if not args.no_mutation:
            failures += mutated(Path(d))
    for f in failures:
        print(f'FAIL {f}', flush=True)
    print(f'wasm-differential: {"FAIL" if failures else "PASS"} (seed {seed})', flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
