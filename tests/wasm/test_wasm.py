#!/usr/bin/env python3
"""make test-wasm: the reference hosts, the engines and the golden programs.

1. Pins and limits: both hosts report the pinned engine revisions and the
   limits of tests/limits.json.
2. The hosts against the contract, with tests/wasm/modules/probe.wat: the
   event encoder byte for byte (spec.md section 6), the normative event
   order, every exit path, the out-of-memory convention, the refused start,
   stack drift, the letter_send-returns-0 mode, snapshots (spec.md section
   7) alternating between the engines after every call, and journal replay.
3. The official WebAssembly tests bulk, memory_copy, memory_fill,
   memory_grow and call, and the operating system's engine set, in both hosts.
4. Every eligible golden program in both hosts with run counts 0 and 1, once
   more with a snapshot after every call in alternating engines, and once
   recorded with jittered time and replayed in both hosts with different
   engine memory limits; a changed seed must change the output of a program
   that draws by chance. Every eligible golden program once more built at
   -O0, where a normal run must not report stack drift either.
5. Compiled modules against the contract: every return code of amae_step
   (0 wait, 1 more, 2 bad event, 3 stack drift, 4 unsupported interface
   version, 5 out of order, 6 fault, 256 + exit code) in both hosts, the
   stack-drift fixture at -O0 and -O2, the start without argv[0], and the
   programs of tests/wasm/golden/ (out of memory at the start limit).

Parts 4 and 5 run when the tree under test has a wasm platform and is required
once the harness has one (see programs.py).
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import programs  # noqa: E402 -- imported after sys.path is extended with the test helpers
import wast  # noqa: E402 -- imported after sys.path is extended with the test helpers
import wasmbin  # noqa: E402 -- imported after sys.path is extended with the test helpers

ENGINES = ('wasm3', 'wamr')
OTHER = {'wasm3': 'wamr', 'wamr': 'wasm3'}
SNAPSHOT = struct.Struct('<QQQIIIIIIIIQQ')
SNAPSHOT_MAGIC = 0x3150414E53414D41
DEBT_BYTES = 131816
FAULT = 70
LIMITS = programs.limits()
TIMEOUT = LIMITS['wasm_timeout_seconds']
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


def host(engine, args, timeout=TIMEOUT):
    try:
        r = subprocess.run([str(programs.host(engine)), *map(str, args)], capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        return e.stdout or b'', (e.stderr or b'') + b'\n[timeout]', -1


# ---------------------------------------------------------------- encoding

def string(data):
    data = data.encode() if isinstance(data, str) else data
    return struct.pack('<I', len(data)) + data + b'\0' * (-len(data) % 4)


def start_event(time_ns, args, runs, budget, limit, absence, seed, wall, env, version=1):
    """An independent encoder of spec.md section 6, start event. `args` are
    the program's arguments without argv[0]: the module supplies "amae"
    itself (runtime/wasm/events.c)."""
    body = struct.pack('<II', version, len(args)) + b''.join(string(a) for a in args)
    body += struct.pack('<IIIQQQI', runs, budget, limit, absence, seed, wall, len(env))
    for pair in env:
        name, value = pair.split('=', 1)
        body += string(name) + string(value)
    return struct.pack('<IIQ', 1, 0, time_ns) + body


# spec.md section 6: the start first and alone; then answers, letters,
# space, presence, due timers, and continue last.
RANK = {5: 0, 2: 1, 3: 2, 6: 3, 4: 4, 7: 5}


def normative_order(pending):
    """An independent model of the order of spec.md section 6. `pending` is
    a list of (kind, body, key) in the order the events arose; the result is
    the (kind, body) list in which a host must deliver them. Within one kind
    the oldest goes first: answers and letters in arrival order, presence
    by instance ID (key), due timers by the earliest deadline (key)."""
    def position(item):
        arrival, (kind, _, key) = item
        return RANK[kind], key if kind in (4, 6) else arrival
    return [(kind, body) for _, (kind, body, _) in sorted(enumerate(pending), key=position)]


def letter_body(peer, payload):
    return struct.pack('<III', peer, 1, len(payload)) + payload + b'\0' * (-len(payload) % 4)


def start_args(event):
    """The argument strings of a start event."""
    argc, = struct.unpack_from('<I', event, 20)
    at, args = 24, []
    for _ in range(argc):
        n, = struct.unpack_from('<I', event, at)
        args.append(event[at + 4:at + 4 + n].decode())
        at += 4 + n + (-n % 4)
    return args


def steps(path):
    """The (event kind, amae_step result) pairs a host wrote with --steps-out."""
    if not Path(path).exists():
        return []
    return [tuple(map(int, line.split())) for line in Path(path).read_text().splitlines()]


def journal(path):
    data = Path(path).read_bytes()
    assert data[:8] == b'AMAEJRN1', 'journal magic'
    full, = struct.unpack_from('<I', data, 8)
    events, at = [], 12
    while at < len(data):
        n, = struct.unpack_from('<I', data, at)
        events.append(data[at + 4:at + 4 + n])
        at += 4 + n
    return full, events


def write_journal(path, full, events):
    Path(path).write_bytes(b'AMAEJRN1' + struct.pack('<I', full) +
                           b''.join(struct.pack('<I', len(e)) + e for e in events))


def seed_offset(event):
    """Offset of the seed inside a start event."""
    argc, = struct.unpack_from('<I', event, 20)
    at = 24
    for _ in range(argc):
        n, = struct.unpack_from('<I', event, at)
        at += 4 + n + (-n % 4)
    return at + 20


def fnv(data, h=0xcbf29ce484222325):
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def read_snapshot(path):
    data = Path(path).read_bytes()
    fields = SNAPSHOT.unpack_from(data)
    names = ('magic', 'sequence', 'run', 'source', 'target', 'steps', 'limit', 'memory_bytes',
             'debt_bytes', 'phase', 'launch_mode', 'checksum', 'module_id')
    s = dict(zip(names, fields))
    s['valid'] = (s['magic'] == SNAPSHOT_MAGIC and s['debt_bytes'] == DEBT_BYTES and
                  len(data) == SNAPSHOT.size + s['debt_bytes'] + s['memory_bytes'] and
                  s['memory_bytes'] % 65536 == 0 and fnv(data[SNAPSHOT.size:]) == s['checksum'])
    s['data'] = data
    return s


def alternate(first, module, options, args, work, limit_steps=5000):
    """Run with a snapshot after every call, the engines taking turns.
    Returns (stdout, stderr, code, snapshots); code -2 when the chain ran
    longer than the run timeout or the step limit."""
    work = Path(work)
    deadline = time.monotonic() + TIMEOUT
    out, err = b'', b''
    snapshots = []
    engine = first
    current = None
    for step in range(limit_steps):
        if time.monotonic() > deadline:
            break
        target = work / f'snap-{step % 2}'
        target.unlink(missing_ok=True)
        command = [*options, f'--snapshot-out={target}']
        if current:
            command.append(f'--snapshot-in={current}')
        o, e, code = host(engine, [*command, module, *args])
        out += o
        err += e
        if not target.exists():
            return out, err, code, snapshots
        s = read_snapshot(target)
        s['engine'] = engine
        snapshots.append(s)
        if s['phase'] == 3 or code != 0:
            return out, err, code, snapshots
        kept = work / f'keep-{step}'
        if step < 64:
            shutil.copy(target, kept)
            s['file'] = kept
        if current:
            current.unlink(missing_ok=True)
        current = work / f'in-{step % 2}'
        target.rename(current)
        engine = OTHER[engine]
    return out, err, -2, snapshots


# ---------------------------------------------------------------- 1. pins

def pins_and_limits():
    pins = programs.pins()
    for engine, key in (('wasm3', 'WASM3_COMMIT'), ('wamr', 'WAMR_COMMIT')):
        out, _, code = host(engine, ['--version'])
        lines = out.decode().splitlines()
        check(f'{engine} host is built from the pinned {pins[key][:12]}', code == 0 and pins[key] in lines[0], out)
        check(f'{engine} host limits equal tests/limits.json',
              f'engine stack {LIMITS["wasm_engine_stack_bytes"]} bytes, default memory limit '
              f'{LIMITS["wasm_memory_limit_pages"]} pages' in lines[1], out)
    validate = subprocess.run([str(programs.tool('wasm-validate')), '--version'], capture_output=True, text=True)
    check('WABT is the pinned version', validate.stdout.strip() == pins['WABT_VERSION'], validate.stdout)
    expected = json.loads((programs.WASM_DIR / 'os/expected.json').read_text())
    check('the OS set uses the engine stack of tests/limits.json',
          expected['stack_bytes'] == LIMITS['wasm_engine_stack_bytes'])
    cases = {m['file']: m['cases'][0] for m in expected['modules'] if m.get('cases')}
    depth = cases['modules/call-depth.wat']
    check('the OS call-depth case needs the call depth of tests/limits.json',
          depth['args'] == [LIMITS['wasm_call_depth'] - 1] and depth['returns'][0]['value'] == LIMITS['wasm_call_depth'])
    values = cases['modules/value-stack.wat']
    check('the OS value-stack case holds the value stack of tests/limits.json',
          values['args'][0] * 128 * 8 == LIMITS['wasm_value_stack_bytes'])
    for name in ('bulk', 'call', 'memory_copy', 'memory_fill', 'memory_grow'):
        digest = hashlib.sha256((programs.WASM_DIR / f'spec/{name}.wast').read_bytes()).hexdigest()
        check(f'spec/{name}.wast is the pinned file', digest == pins[f'SPEC_SHA256_{name}'])


# ---------------------------------------------------------------- 2. hosts

def probe_tests(work):
    work = Path(work)
    probe = programs.assemble(programs.WASM_DIR / 'modules/probe.wat', work / 'probe.wasm')
    initial = wasmbin.Module(probe.read_bytes()).memories[0][0]
    fixed = ['--seed=0x0123456789abcdef', '--wall-ns=5', '--env', 'A=b', '--env', 'AMAE_CLOCK=12.5',
             '--runs=1', '--budget=7', '--absence-ns=3', '--letter=3:6869']
    echo_args = ['echo', '1', 'x y']
    expected_echo = (b'arg echo\narg 1\narg x y\n'
                     b'argc=3 runs=1 budget=7 limit=1d absence=3 seed=123456789abcdef wall=5 envc=2 \n'
                     b'env A=b\nenv AMAE_CLOCK=12.5\nread=0 timer=0 \n'
                     b'answer=7 status=ffffffda \nletter=3 kind=1 hi\ntimer\ndone\n')
    results = {}
    for engine in ENGINES:
        record = work / f'echo-{engine}.journal'
        results[engine] = host(engine, [*fixed, f'--journal-out={record}', probe, *echo_args])
        check(f'{engine}: every start field, an answer, a letter and a timer reach the module',
              results[engine] == (expected_echo, b'', 0), results[engine])
        full, events = journal(record)
        time0, = struct.unpack_from('<Q', events[0], 8)
        check(f'{engine}: the start event is byte-identical to an independent encoder of spec.md 6',
              events[0] == start_event(time0, echo_args, 1, 7, LIMITS['wasm_memory_limit_pages'], 3,
                                       0x0123456789abcdef, 5, ['A=b', 'AMAE_CLOCK=12.5']))
        kinds = [struct.unpack_from('<II', e) for e in events]
        times = [struct.unpack_from('<Q', e, 8)[0] for e in events]
        answer = struct.pack('<IIQ', 5, 0, times[1]) + struct.pack('<IIi', 7, 4, -38)
        letter = struct.pack('<IIQ', 2, 0, times[2]) + struct.pack('<III', 3, 1, 2) + b'hi\0\0'
        timer = struct.pack('<IIQQ', 4, 0, times[-1], time0 + 1_000_000)
        check(f'{engine}: answer, letter and timer events have the layouts of spec.md 6',
              [k for k, _ in kinds] == [1, 5, 2, 4] and all(f == 0 for _, f in kinds) and
              events[1] == answer and events[2] == letter and events[3] == timer and
              times == sorted(times) and full == 0, (kinds, events[1:]))
    for engine in ENGINES:
        check(f'{engine}: return 1 brings continue events until the program ends',
              host(engine, [probe, 'more', '3']) == (b'continue\n' * 3, b'', 3))
        for code in (0, 1, 127, 128, 255):
            got = host(engine, [probe, 'quit', str(code)])
            check(f'{engine}: exit code {code} passes through', got == (b'', b'', code), got)
        got = host(engine, [f'--memory-pages={initial + 2}', probe, 'grow'])
        check(f'{engine}: growth past the start limit ends with "amae: out of memory" and code 1',
              got == (b'pages=3 \npages=4 \n', b'amae: out of memory\n', 1), got)
        got = host(engine, [f'--memory-pages={initial - 1}', probe, 'echo'])
        check(f'{engine}: a limit below the initial pages is refused before the module runs (-12)',
              got == (b'', f"amae: memory limit {initial - 1} pages is below the module's initial "
                           f"{initial} pages (-12)\n".encode(), 1), got)
        got = host(engine, [probe, 'leak'])
        check(f'{engine}: a call that leaks stack is reported as drift (3)',
              got[2] == FAULT and b'error 3 (stack drift)' in got[1], got)
        got = host(engine, [probe, 'trap'])
        check(f'{engine}: any other trap is a fault of the module', got[2] == FAULT and b'trapped' in got[1], got)
        got = host(engine, [probe, 'fakeoom'])
        check(f'{engine}: a trap after more output than the out-of-memory line is a fault',
              got[2] == FAULT and got[1].startswith(b'amae: out of memory\n'), got)
        got = host(engine, ['--interface-version=2', probe, 'echo'])
        check(f'{engine}: a start the module answers with 4 (unknown interface version) is a failed start',
              got == (b'', b'amae: the module does not speak interface version 2; the start failed\n', 1), got)
        got = host(engine, [f'--engine-memory-pages={initial}', f'--memory-pages={initial + 1}', probe, 'quit'])
        check(f'{engine}: an engine limit below the start limit is a usage error', got[2] == 64, got)
        letters = work / f'letters-{engine}'
        n = LIMITS['wasm_letter_full_calls']
        got = host(engine, [f'--letter-full={n}', f'--letters-out={letters}', probe, 'send', '3'])
        check(f'{engine}: letter_send returns 0 for the first {n} calls, a space event follows each',
              got == (b'sent=0 \nspace=2 \n' * n + b'sent=1 \n' * 3, b'', 0), got)
        check(f'{engine}: every letter refused once arrives exactly once',
              letters.read_text() == 'to=2 kind=1 bytes=68656c6c6f\n' * 3)

    # Snapshots after every call, alternating engines.
    uninterrupted = host('wasm3', [*fixed, probe, *echo_args])
    for first in ENGINES:
        d = work / f'chain-{first}'
        d.mkdir()
        out, err, code, snaps = alternate(first, probe, fixed, echo_args, d)
        check(f'alternating snapshots from {first}: output equals an uninterrupted run',
              (out, err, code) == uninterrupted, (out, err, code))
        check(f'alternating snapshots from {first}: every snapshot is valid and the engines alternate',
              len(snaps) >= 4 and all(s['valid'] for s in snaps) and
              all(s['engine'] != t['engine'] for s, t in zip(snaps, snaps[1:])) and
              [s['phase'] for s in snaps] == [2] * (len(snaps) - 1) + [3] and
              all(s['source'] == (0 if s['engine'] == 'wasm3' else 1) for s in snaps), len(snaps))
    d = work / 'chain-grow'
    d.mkdir()
    out, err, code, snaps = alternate('wasm3', probe, [f'--memory-pages={initial + 2}'], ['grow'], d)
    sizes = [s['memory_bytes'] // 65536 for s in snaps]
    check('a growing module: the snapshot grows with its memory and the end is the same',
          sizes == [initial + 1, initial + 2] and (out, err, code) == (b'pages=3 \npages=4 \n', b'amae: out of memory\n', 1),
          (sizes, out, err, code))
    damaged = bytearray(snaps[0]['data'])
    damaged[-1] ^= 1
    (d / 'damaged').write_bytes(bytes(damaged))
    got = host('wamr', [f'--snapshot-in={d / "damaged"}', f'--snapshot-out={d / "x"}', probe])
    check('a snapshot with one flipped byte is refused by its checksum', got[2] == FAULT and b'checksum' in got[1], got)
    changed = bytearray(snaps[0]['data'])
    limit_at = SNAPSHOT.size + DEBT_BYTES + 0x10010
    struct.pack_into('<I', changed, limit_at, initial + 1)
    struct.pack_into('<Q', changed, 56, fnv(bytes(changed[SNAPSHOT.size:])))   # so_snapshot.checksum
    (d / 'changed').write_bytes(bytes(changed))
    got = host('wamr', [f'--snapshot-in={d / "changed"}', probe])
    check('one changed byte of state in a snapshot, checksum renewed, changes the output',
          got == (b'', b'amae: out of memory\n', 1), got)

    # Journal: recorded with jittered real time, replayed with time only from the journal.
    for recorder in ENGINES:
        record = work / f'replay-{recorder}.journal'
        jitter = ['--jitter', '--env', 'A=b', '--letter=5:6c6f7665', f'--journal-out={record}']
        recorded = host(recorder, [*jitter, probe, 'echo', '1'])
        for engine in ENGINES:
            extra = LIMITS['wasm_replay_engine_extra_pages'] if engine != recorder else 0
            engine_pages = LIMITS['wasm_memory_limit_pages'] + extra
            replayed = host(engine, [f'--journal-in={record}', f'--engine-memory-pages={engine_pages}', probe])
            check(f'journal from {recorder} replayed in {engine} (engine memory {engine_pages} pages) is identical',
                  replayed == recorded and recorded[2] == 0, (recorded, replayed))
        full, events = journal(record)
        seeded = list(events)
        at = seed_offset(events[0])
        seeded[0] = events[0][:at] + bytes([events[0][at] ^ 1]) + events[0][at + 1:]
        write_journal(work / 'seed.journal', full, seeded)
        got = host(OTHER[recorder], [f'--journal-in={work / "seed.journal"}', probe])
        check(f'a journal from {recorder} with one changed seed byte gives a different output',
              got[2] == 0 and got[0] != recorded[0], got)
        lettered = list(events)
        index = next(i for i, e in enumerate(events) if struct.unpack_from('<I', e)[0] == 2)
        e = bytearray(events[index])
        e[28] ^= 0x20
        lettered[index] = bytes(e)
        write_journal(work / 'letter.journal', full, lettered)
        got = host(OTHER[recorder], [f'--journal-in={work / "letter.journal"}', probe])
        check(f'a journal from {recorder} with one changed letter byte gives a different output',
              got[2] == 0 and got[0] != recorded[0], got)


def order_tests(work):
    """The normative order of spec.md section 6, pinned with the probe: two
    machine requests (9, then 7), two letters queued before the start (from
    4, then 3), a refused letter (a space event for 2), three presence
    changes (5 and 2 heard, 6 gone), two due timers armed in the wrong order
    and a pending continue all wait at once."""
    work = Path(work)
    probe = programs.assemble(programs.WASM_DIR / 'modules/probe.wat', work / 'probe-order.wasm')
    options = ['--letter-full=1', '--letter=4:6f6e65', '--letter=3:74776f',
               '--presence=5:1', '--presence=2:1', '--presence=6:0']
    expected = (b'sent=0 \n'
                b'ev=5 id=9 \nev=5 id=7 \n'
                b'ev=2 id=4 \nev=2 id=3 \n'
                b'ev=3 id=2 \n'
                b'ev=6 id=2 state=1 \nev=6 id=5 state=1 \nev=6 id=6 state=0 \n'
                b'ev=4 dt=2 \nev=4 dt=1 \n'
                b'ev=7 \n', b'', 0)
    for engine in ENGINES:
        record = work / f'order-{engine}.journal'
        got = host(engine, [*options, f'--journal-out={record}', probe, 'order'])
        check(f'{engine}: the module receives answer, letter, space, presence, timer, continue in that order',
              got == expected, got)
        _, events = journal(record)
        time0, = struct.unpack_from('<Q', events[0], 8)
        pending = [
            (2, letter_body(4, b'one'), 0), (2, letter_body(3, b'two'), 0),
            (6, struct.pack('<II', 5, 1), 5), (6, struct.pack('<II', 2, 1), 2), (6, struct.pack('<II', 6, 0), 6),
            (5, struct.pack('<IIi', 9, 4, -38), 0), (5, struct.pack('<IIi', 7, 4, -38), 0),
            (4, struct.pack('<Q', time0 - 1), time0 - 1), (4, struct.pack('<Q', time0 - 2), time0 - 2),
            (3, struct.pack('<I', 2), 0), (7, b'', 0)]
        delivered = [(struct.unpack_from('<I', e)[0], e[16:]) for e in events[1:]]
        times = [struct.unpack_from('<Q', e, 8)[0] for e in events]
        check(f'{engine}: the start comes first and alone, the rest as the model of spec.md 6 orders it',
              struct.unpack_from('<I', events[0])[0] == 1 and delivered == normative_order(pending) and
              all(struct.unpack_from('<I', e, 4)[0] == 0 for e in events) and times == sorted(times),
              (delivered, normative_order(pending)))
    for first in ENGINES:
        d = work / f'order-chain-{first}'
        d.mkdir()
        out, err, code, snaps = alternate(first, probe, options, ['order'], d)
        check(f'the normative order survives a snapshot after every call, from {first}',
              (out, err, code) == expected and len(snaps) == 12, (out, err, code, len(snaps)))


# ---------------------------------------------------------------- 3. engines

def engine_suites(work):
    work = Path(work)
    for engine in ENGINES:
        total_passed = total_skipped = 0
        for name in ('bulk', 'memory_copy', 'memory_fill', 'memory_grow', 'call'):
            directory = work / f'{engine}-{name}'
            directory.mkdir()
            passed, skipped, failed = wast.run(programs.host(engine), programs.WASM_DIR / f'spec/{name}.wast',
                                               directory, programs.tool('wast2json'), programs.tool('wasm-validate'))
            total_passed += passed
            total_skipped += skipped
            check(f'{engine}: {name}.wast, {passed} passed, {skipped} skipped', not failed and passed > 0,
                  '\n  '.join(failed[:10]))
        counts[f'wast-{engine}'] = (total_passed, total_skipped)
    env = dict(os.environ, WAT2WASM=str(programs.tool('wat2wasm')), WASM_VALIDATE=str(programs.tool('wasm-validate')),
               WASM3_BIN=str(programs.BUILD / 'wasm3'), IWASM_BIN=str(programs.BUILD / 'iwasm'))
    for engine, peer in (('wasm3', 'iwasm'), ('wamr', 'wasm3')):
        r = subprocess.run([sys.executable, str(programs.WASM_DIR / 'os/runner.py'), 'amae'], capture_output=True,
                           text=True, env=dict(env, AMAE_BIN=str(programs.host(engine)), SNAPSHOT_PEER=peer))
        summary = [line for line in r.stdout.splitlines() if 'modules passed' in line]
        passes = sum(line.startswith('PASS') for line in r.stdout.splitlines())
        counts[f'os-{engine}'] = passes
        check(f'{engine}: the operating system\'s engine set ({summary[0] if summary else "no summary"}, '
              f'{passes} checks, snapshots to and from {peer})', r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:])


# ---------------------------------------------------------------- 5. compiled modules

def compiled_contract(work):
    work = Path(work)
    source = programs.WASM_DIR / 'programs/wait.amae'
    ok_out = (b'before\nafter\n', b'', 7)
    modules = {}
    for opt in ('-O0', '-O2'):
        for variant in (None, 'leak'):
            module, compiled = programs.compile_program(source, work / f'wait{opt}-{variant}', opt, variant)
            check(f'wait.amae compiles for wasm at {opt}' + (f' with the {variant} fixture' if variant else ''),
                  module is not None, compiled and compiled.stderr[-500:])
            modules[opt, variant] = module
    module, compiled = programs.compile_program(source, work / 'wait-fault', '-O2', 'fault')
    check('wait.amae compiles for wasm with the fault fixture', module is not None, compiled and compiled.stderr[-500:])
    modules['-O2', 'fault'] = module
    if not all(modules.values()):
        return
    wait = modules['-O2', None]

    def run(engine, name, args, module=wait):
        trace = work / f'{name}-{engine}.steps'
        trace.unlink(missing_ok=True)
        got = host(engine, [f'--steps-out={trace}', *args, module])
        return got, steps(trace)

    for engine in ENGINES:
        # 0, then 256 + 7: the soul waits for its timer, then ends with 7.
        got, trace = run(engine, 'wait', [])
        check(f'{engine}: amae_step returns 0 while the soul waits and 256 + 7 when it ends with 7',
              got == ok_out and trace[0] == (1, 0) and trace[-1] == (4, 256 + 7) and
              all(r in (0, 256 + 7) for _, r in trace), (got, trace))
        # 1: a round budget of one leaves work for continue events.
        got, trace = run(engine, 'more', ['--budget=1'])
        check(f'{engine}: amae_step returns 1 when the round budget is spent, and continue events follow',
              got == ok_out and trace[0] == (1, 1) and any(k == 7 for k, _ in trace) and
              trace[-1][1] == 256 + 7 and all(r in (0, 1, 256 + 7) for _, r in trace), (got, trace))
        # 4: a start of an interface version the module does not know.
        got, trace = run(engine, 'version', ['--interface-version=2'])
        check(f'{engine}: amae_step returns 4 to a start of interface version 2, and the start fails',
              got == (b'', b'amae: the module does not speak interface version 2; the start failed\n', 1) and
              trace == [(1, 4)], (got, trace))

    # 2 and 5 from journals: a recorded start, then an event the module must refuse.
    record = work / 'wait.journal'
    host('wasm3', ['--seed=1', '--wall-ns=1', f'--journal-out={record}', wait])
    full, events = journal(record)
    start, t = events[0], struct.unpack_from('<Q', events[0], 8)[0]
    bad = {
        'flags': (struct.pack('<IIQ', 7, 1, t), 7, 2),
        'unknown kind': (struct.pack('<IIQ', 9, 0, t), 9, 2),
        'trailing bytes': (struct.pack('<IIQ', 7, 0, t) + b'\0' * 4, 7, 2),
        'second start': (start, 1, 5),
    }
    for engine in ENGINES:
        for what, (event, kind, code) in bad.items():
            path = work / f'bad-{what.replace(" ", "-")}.journal'
            write_journal(path, full, [start, event])
            got, trace = run(engine, f'bad-{what.replace(" ", "-")}', [f'--journal-in={path}'])
            check(f'{engine}: amae_step returns {code} to {what} after the start, a fault of the module',
                  got[2] == FAULT and f'error {code}'.encode() in got[1] and trace == [(1, 0), (kind, code)],
                  (got, trace))
        # 6: the world poisoned outside any soul's attempt.
        got, trace = run(engine, 'fault', [], modules['-O2', 'fault'])
        check(f'{engine}: amae_step returns 6 when the world is poisoned outside an attempt',
              got[2] == FAULT and b'error 6' in got[1] and trace == [(1, 0), (4, 6)], (got, trace))
        # 3: design 6.3a, the stack-drift fixtures at -O0 and -O2.
        for opt in ('-O0', '-O2'):
            got, trace = run(engine, f'normal{opt}', [], modules[opt, None])
            check(f'{engine}: built at {opt}, a normal run never reports drift',
                  got == ok_out and all(r != 3 for _, r in trace), (got, trace))
            got, trace = run(engine, f'leak{opt}', [], modules[opt, 'leak'])
            check(f'{engine}: built at {opt}, a call that leaks stack returns 3 (stack drift)',
                  got[2] == FAULT and b'error 3 (stack drift)' in got[1] and trace == [(1, 0), (4, 3)],
                  (got, trace))
        # The start event carries the arguments without argv[0].
        record = work / f'args-{engine}.journal'
        host(engine, [f'--journal-out={record}', wait, 'one', 'two words'])
        check(f'{engine}: the start event carries the arguments without argv[0]',
              start_args(journal(record)[1][0]) == ['one', 'two words'])

    # Golden-style programs of tests/wasm/golden/: out0, err0, code0, and
    # extra-pages, the memory limit above the module's initial pages.
    for case in sorted((programs.WASM_DIR / 'golden').iterdir()):
        module, compiled = programs.compile_program(case / 'prog.amae', work / f'golden-{case.name}')
        if not check(f'{case.name} compiles for wasm', module is not None, compiled and compiled.stderr[-500:]):
            continue
        initial = wasmbin.Module(module.read_bytes()).memories[0][0]
        limit = initial + int((case / 'extra-pages').read_text())
        recorded = tuple((case / f'{part}0').read_bytes() for part in ('out', 'err', 'code'))
        for engine in ENGINES:
            got = host(engine, [f'--memory-pages={limit}', module])
            check(f'{case.name}: {engine} with a limit of {limit} pages ({initial} initial) equals the recording',
                  (got[0], got[1], str(got[2]).encode()) == recorded, (got[0][-300:], got[1][-300:], got[2]))


# ---------------------------------------------------------------- 4. golden

def golden(work):
    work = Path(work)
    cases = programs.eligible()
    check(f'{len(cases)} eligible golden programs, at least {LIMITS["bare_eligible_min"]}',
          len(cases) >= LIMITS['bare_eligible_min'])
    only = os.environ.get('AMAE_WASM_ONLY')
    if only:
        # For debugging; a filtered run never passes as a whole.
        cases = [c for c in cases if c.name in only.split(',')]
        check(f'AMAE_WASM_ONLY selects {len(cases)} programs; a full run needs it unset', False)
    tally = {'runs': 0, 'alternating': 0, 'replays': 0, 'compile_errors': 0, 'snapshots': 0, 'o0_runs': 0}
    wrong_args = []
    limit = LIMITS['wasm_memory_limit_pages']
    for case in cases:
        name = case.name
        module, compiled = programs.golden_module(case)
        recorded = {k: tuple((case / f'{part}{k}').read_bytes() for part in ('out', 'err', 'code')) for k in (0, 1)}
        if module is None:
            actual = (compiled.stdout, compiled.stderr, str(compiled.returncode).encode())
            check(f'{name}: the compile error equals the recording', actual == recorded[0], actual)
            tally['compile_errors'] += 1
            continue
        args, env = programs.program_args(case)
        options = [f'--memory-pages={limit}']
        for pair in env:
            options += ['--env', pair]

        def same(got, k):
            return (got[0], got[1], str(got[2]).encode()) == recorded[k]
        ok = True
        for engine in ENGINES:
            for k in (0, 1):
                got = host(engine, [*options, f'--runs={k}', module, *args])
                tally['runs'] += 1
                ok &= check(f'{name}: {engine} run {k} equals the recording', same(got, k),
                            (got[0][-300:], got[1][-300:], got[2]))
        d = work / name
        d.mkdir()
        # A small round budget makes most programs span many calls, so the
        # engines really take turns in the middle of a run.
        budget = LIMITS['wasm_snapshot_round_budget']
        out, err, code, snaps = alternate('wasm3', module, [*options, '--runs=0', f'--budget={budget}'], args, d)
        tally['alternating'] += 1
        tally['snapshots'] += len(snaps)
        check(f'{name}: alternating engines after each of {len(snaps)} calls equals the recording',
              same((out, err, code), 0) and all(s['valid'] for s in snaps), (out[-300:], err[-300:], code))
        record = d / 'journal'
        got = host('wasm3', [*options, '--runs=0', '--jitter', f'--journal-out={record}', module, *args])
        check(f'{name}: the journal recording run equals the recording', same(got, 0), got[1][-300:])
        if start_args(journal(record)[1][0]) != args:
            wrong_args.append(name)
        for engine, extra in (('wasm3', 0), ('wamr', LIMITS['wasm_replay_engine_extra_pages'])):
            replayed = host(engine, [f'--journal-in={record}', f'--engine-memory-pages={limit + extra}', module])
            tally['replays'] += 1
            check(f'{name}: replay in {engine} with engine memory {limit + extra} pages is identical',
                  replayed == got, replayed[1][-300:])
    check(f'alternating runs crossed engines mid-run: {tally["snapshots"]} snapshots for {tally["alternating"]} programs',
          tally['snapshots'] >= 2 * tally['alternating'])
    check('every start event carries the program\'s arguments without argv[0]', not wrong_args, wrong_args)
    # Design 6.3a: built at -O0 as well, a normal run never reports stack
    # drift (the host would end with error 3) and gives the recorded output.
    for case in cases:
        module, compiled = programs.golden_module(case, '-O0')
        if module is None:
            continue
        args, env = programs.program_args(case)
        options = [f'--memory-pages={limit}', '--runs=0']
        for pair in env:
            options += ['--env', pair]
        recorded = tuple((case / f'{part}0').read_bytes() for part in ('out', 'err', 'code'))
        for engine in ENGINES:
            trace = work / f'{case.name}-O0-{engine}.steps'
            got = host(engine, [*options, f'--steps-out={trace}', module, *args])
            tally['o0_runs'] += 1
            check(f'{case.name}: built at -O0, {engine} reports no drift and equals the recording',
                  (got[0], got[1], str(got[2]).encode()) == recorded and
                  all(r != 3 for _, r in steps(trace)), (got[1][-300:], got[2]))
    # A program that draws by chance: the seed in the journal decides its output.
    source = programs.WASM_DIR / 'programs/chance.amae'
    module, compiled = programs.compile_program(source, work / 'chance')
    if check('chance.amae compiles for wasm', module is not None, compiled and compiled.stderr):
        record = work / 'chance.journal'
        got = host('wasm3', ['--jitter', f'--journal-out={record}', module])
        full, events = journal(record)
        at = seed_offset(events[0])
        events[0] = events[0][:at] + bytes([events[0][at] ^ 1]) + events[0][at + 1:]
        write_journal(work / 'chance-seed.journal', full, events)
        for engine in ENGINES:
            same_seed = host(engine, [f'--journal-in={record}', module])
            other_seed = host(engine, [f'--journal-in={work / "chance-seed.journal"}', module])
            check(f'chance.amae in {engine}: the same journal gives the same draws, one changed seed byte others',
                  got[2] == 0 and same_seed == got and other_seed[2] == 0 and other_seed[0] != got[0],
                  (got, same_seed, other_seed))
    counts.update(tally)


def main():
    if not programs.tools_present():
        print(f'FAIL: the reference hosts are not built under {programs.BUILD}; run tests/wasm/build.sh', flush=True)
        return 1
    with tempfile.TemporaryDirectory(prefix='amae-test-wasm-') as tmp:
        tmp = Path(tmp)
        pins_and_limits()
        (tmp / 'probe').mkdir()
        probe_tests(tmp / 'probe')
        order_tests(tmp / 'probe')
        (tmp / 'engines').mkdir()
        engine_suites(tmp / 'engines')
        if programs.platform_present() or programs.platform_required():
            (tmp / 'golden').mkdir()
            golden(tmp / 'golden')
            (tmp / 'compiled').mkdir()
            compiled_contract(tmp / 'compiled')
        else:
            print('SKIP golden programs: neither the tree under test nor the harness has runtime/wasm/', flush=True)
    print(f'wasm: {counts.get("passed", 0)} checks passed, {len(failures)} failed; '
          f'wast wasm3 {counts.get("wast-wasm3")}, wamr {counts.get("wast-wamr")} (passed, skipped); '
          f'OS set checks wasm3 {counts.get("os-wasm3")}, wamr {counts.get("os-wamr")}; '
          f'golden runs {counts.get("runs", 0)}, alternating {counts.get("alternating", 0)} '
          f'({counts.get("snapshots", 0)} snapshots), replays {counts.get("replays", 0)}, '
          f'compile errors {counts.get("compile_errors", 0)}, -O0 runs {counts.get("o0_runs", 0)}', flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
