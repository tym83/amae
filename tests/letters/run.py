#!/usr/bin/env python3
"""Scenarios of letters between instances (design 6.4 and section 12).

    run.py [--platform=hosted|bare|wasm|all] [--host=wasm3|wamr|both] [scenario...]

Each scenario runs the programs in tests/letters/programs, one instance each:
hosted instances over one machine file, bare instances on the CPUs of one
QEMU, wasm instances in reference hosts joined by tests/wasm/broker.py. A
scenario prints one line, `ok` or `FAIL` with what differed, and the run
exits 1 if any failed.
"""
import argparse
import json
import mmap
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROGRAMS = ROOT / 'tests/letters/programs'
LIMITS = json.loads((ROOT / 'tests/limits.json').read_text())
P99_MS = LIMITS.get('letter_p99_ms', 200)
SLACK_MS = LIMITS.get('absence_slack_ms', 500)
WASM_BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build/wasm'))
ABSENCE_MS = {'hosted': 300, 'wasm': 600, 'bare': 1000}
WORK = Path(tempfile.mkdtemp(prefix='amae-letters-'))


LIVE = []     # every process a scenario started, killed at the end if it still runs


def spawn(*args, **kw):
    p = subprocess.Popen(*args, **kw)
    LIVE.append(p)
    return p


class Failure(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Failure(message)


# ---------------------------------------------------------------- building

_built = {}


def build(platform, sources):
    key = (platform, tuple(sources))
    if key in _built:
        return _built[key]
    stem = '-'.join(Path(s).stem for s in sources)
    if platform == 'bare':
        out = WORK / f'{stem}.mb'
        subprocess.run(['sh', str(ROOT / 'tests/letters/bare_image.sh'), str(out),
                        *[str(PROGRAMS / s) for s in sources]], check=True)
        result = out
    else:
        result = []
        for s in sources:
            out = WORK / (Path(s).stem + ('.wasm' if platform == 'wasm' else ''))
            flags = ['--platform=wasm'] if platform == 'wasm' else []
            if not out.exists():
                subprocess.run([str(ROOT / 'bin/tc'), *flags, str(PROGRAMS / s), '-o', str(out)], check=True)
            result.append(out)
    _built[key] = result
    return result


# ------------------------------------------------------------- the runners

class Run:
    """The instances of one scenario: their output, error stream and exit code."""

    def __init__(self, n):
        self.out = [''] * n
        self.err = [''] * n
        self.code = [None] * n

    def lines(self, i):
        return self.out[i].splitlines()


def read(path):
    return path.read_text(errors='replace') if path.exists() else ''


def wait_for(predicate, timeout, step=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


class Hosted:
    name = 'hosted'

    def __init__(self, programs, absence_ms):
        self.binaries = build('hosted', programs)
        self.dir = Path(tempfile.mkdtemp(dir=WORK))
        self.machine = self.dir / 'machine'
        self.absence = absence_ms
        self.procs = [None] * len(programs)
        self.files = []

    def env(self, i):
        env = dict(os.environ, AMAE_MACHINE=str(self.machine), AMAE_INSTANCE=str(i),
                   AMAE_ABSENCE=str(self.absence), ABSENCE_S=str(self.absence / 1000))
        return env

    def start(self, i):
        out = open(self.dir / f'{i}.out', 'ab')
        err = open(self.dir / f'{i}.err', 'ab')
        self.files += [out, err]
        self.procs[i] = spawn([str(self.binaries[i])], env=self.env(i), stdout=out, stderr=err,
                                         stdin=subprocess.DEVNULL)

    def start_all(self):
        for i in range(len(self.binaries)):
            self.start(i)

    def output(self, i):
        p = self.dir / f'{i}.out'
        return p.read_text(errors='replace') if p.exists() else ''

    def finish(self, timeout):
        run = Run(len(self.binaries))
        deadline = time.monotonic() + timeout
        for i, p in enumerate(self.procs):
            if p is None:
                continue
            try:
                p.wait(max(0.1, deadline - time.monotonic()))
                run.code[i] = p.returncode
            except subprocess.TimeoutExpired:
                os.kill(p.pid, signal.SIGCONT)
                p.kill()
                p.wait()
        for f in self.files:
            f.close()
        for i in range(len(self.binaries)):
            run.out[i] = self.output(i)
            run.err[i] = read(self.dir / f'{i}.err')
        return run


def run_hosted(programs, timeout=60, absence_ms=None):
    h = Hosted(programs, absence_ms or ABSENCE_MS['hosted'])
    h.start_all()
    return h.finish(timeout)


class Wasm:
    name = 'wasm'

    def __init__(self, programs, host, absence_ms, extra=None):
        self.modules = build('wasm', programs)
        self.host = WASM_BUILD / f'host-{host}'
        self.dir = Path(tempfile.mkdtemp(dir=WORK))
        self.socket = self.dir / 'machine.sock'
        self.absence = absence_ms
        self.extra = extra or {}
        self.broker = spawn([sys.executable, str(ROOT / 'tests/wasm/broker.py'), str(self.socket)])
        check(wait_for(self.socket.exists, 10), 'the broker did not start')
        self.procs = [None] * len(programs)
        self.files = []

    def start(self, i):
        out = open(self.dir / f'{i}.out', 'ab')
        err = open(self.dir / f'{i}.err', 'ab')
        self.files += [out, err]
        command = [str(self.host), f'--machine={self.socket}', f'--instance={i}',
                   f'--absence-ns={self.absence * 1000000}', '--env', f'ABSENCE_S={self.absence / 1000}',
                   *self.extra.get(i, []), str(self.modules[i])]
        self.procs[i] = spawn(command, stdout=out, stderr=err, stdin=subprocess.DEVNULL)

    def start_all(self):
        for i in range(len(self.modules)):
            self.start(i)

    def output(self, i):
        p = self.dir / f'{i}.out'
        return p.read_text(errors='replace') if p.exists() else ''

    def finish(self, timeout):
        run = Run(len(self.modules))
        deadline = time.monotonic() + timeout
        for i, p in enumerate(self.procs):
            if p is None:
                continue
            try:
                p.wait(max(0.1, deadline - time.monotonic()))
                run.code[i] = p.returncode
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        self.broker.kill()
        self.broker.wait()
        for f in self.files:
            f.close()
        for i in range(len(self.modules)):
            run.out[i] = self.output(i)
            run.err[i] = read(self.dir / f'{i}.err')
        return run


def run_wasm(programs, host, timeout=120, absence_ms=None, extra=None):
    w = Wasm(programs, host, absence_ms or ABSENCE_MS['wasm'], extra)
    w.start_all()
    return w.finish(timeout)


class Bare:
    """One QEMU whose CPUs run one program each; COM1 and COM2 lines carry
    the instance's number, COM4 one exit record per instance."""
    name = 'bare'

    def __init__(self, programs, absence_ms, args=(), gdb=False):
        self.n = len(programs)
        self.image = build('bare', programs)
        self.dir = Path(tempfile.mkdtemp(dir=WORK))
        self.com = [self.dir / f'com{i}' for i in range(1, 5)]
        append = ' '.join([f'amae.absence={absence_ms}', f'ABSENCE_S={absence_ms / 1000}', *args])
        command = ['qemu-system-x86_64', '-accel', 'tcg', '-m', '256M', '-smp', str(self.n),
                   '-kernel', str(self.image), '-append', append,
                   '-display', 'none', '-monitor', 'none', '-no-reboot',
                   '-device', 'isa-debug-exit,iobase=0xf4,iosize=0x04']
        for path in self.com:
            command += ['-serial', f'file:{path}']
        self.port = None
        if gdb:
            s = socket.socket()
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
            s.close()
            command += ['-gdb', f'tcp:127.0.0.1:{self.port}']
        self.qemu = spawn(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def text(self, k):
        return self.com[k].read_text(errors='replace') if self.com[k].exists() else ''

    def output(self, i):
        prefix = f'{i}: '
        return ''.join(line[len(prefix):] + '\n' for line in self.text(0).splitlines() if line.startswith(prefix))

    def finish(self, timeout):
        try:
            self.qemu.wait(timeout)
        except subprocess.TimeoutExpired:
            self.qemu.kill()
            self.qemu.wait()
        run = Run(self.n)
        for i in range(self.n):
            run.out[i] = self.output(i)
            prefix = f'{i}: '
            run.err[i] = ''.join(line[len(prefix):] + '\n' for line in self.text(1).splitlines()
                                 if line.startswith(prefix))
            exits = re.findall(rf'^instance {i} exit (\d+)$', self.text(3), re.M)
            run.code[i] = int(exits[-1]) if exits else None
        run.records = self.text(3)
        run.log = self.text(2)
        return run

    def symbol(self, name):
        listing = subprocess.run(['nm', str(self.image.with_suffix('.elf'))], capture_output=True, text=True,
                                 check=True).stdout
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[2] == name:
                return int(parts[0], 16)
        raise Failure(f'no symbol {name} in the image')

    def redirect(self, cpu, address):
        """Stop the machine through the gdbstub, point CPU `cpu` at `address`
        and let it go on."""
        stub = Gdb(self.port)
        stub.interrupt()
        stub.command(f'Hg{cpu + 1:x}')
        stub.command(f'P10={struct.pack("<Q", address).hex()}')
        stub.resume()
        return stub


class Gdb:
    """Just enough of the GDB remote protocol to move one CPU's RIP."""

    def __init__(self, port):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=20)
        self.buffer = b''

    def packet(self, body):
        data = body.encode()
        self.s.sendall(b'$' + data + b'#' + f'{sum(data) & 255:02x}'.encode())

    def reply(self):
        while True:
            start = self.buffer.find(b'$')
            end = self.buffer.find(b'#', start)
            if start >= 0 and end >= 0 and len(self.buffer) >= end + 3:
                body = self.buffer[start + 1:end]
                self.buffer = self.buffer[end + 3:]
                self.s.sendall(b'+')
                return body.decode(errors='replace')
            chunk = self.s.recv(4096)
            if not chunk:
                raise Failure('the gdbstub closed')
            self.buffer += chunk

    def command(self, body):
        self.packet(body)
        r = self.reply()
        check(r == 'OK', f'gdbstub answered {r!r} to {body}')

    def interrupt(self):
        # QEMU stops the machine when a debugger attaches; the first query
        # returns the stop
        self.packet('?')
        self.reply()

    def resume(self):
        self.packet('c')

    def close(self):
        self.s.close()


def run_bare(programs, timeout=240, absence_ms=None, args=()):
    b = Bare(programs, absence_ms or ABSENCE_MS['bare'], args)
    return b.finish(timeout)


def runner(platform, host):
    if platform == 'hosted':
        return lambda programs, **k: run_hosted(programs, **k)
    if platform == 'wasm':
        return lambda programs, **k: run_wasm(programs, host, **k)
    return lambda programs, **k: run_bare(programs, **k)


# --------------------------------------------------------------- scenarios

def expect(run, i, lines, code=0):
    check(run.code[i] == code, f'instance {i} exited {run.code[i]}, not {code}; stderr {run.err[i][-300:]!r}')
    check(run.lines(i) == lines, f'instance {i} said {run.lines(i)!r}, not {lines!r}')


def s_accept(platform, host):
    run = runner(platform, host)(['accept-ana.amae', 'accept-vera.amae'])
    expect(run, 0, ['ana hears: vera is here', 'ana: together, and done'])
    expect(run, 1, ['vera hears: ana is here', 'vera: together, and done'])


def s_refuse(platform, host):
    run = runner(platform, host)(['refuse-ana.amae', 'refuse-vera.amae'])
    expect(run, 0, ['ana: apart'])
    expect(run, 1, ['vera: apart'])


def s_wound(platform, host):
    one = subprocess.run([str(build('hosted', ['wound-one.amae'])[0])], capture_output=True, text=True)
    check(one.returncode == 0, f'the one-process run exited {one.returncode}')
    lines = one.stdout.splitlines()
    run = runner(platform, host)(['wound-ana.amae', 'wound-vera.amae'])
    expect(run, 0, [l for l in lines if l.startswith('ana:')])
    expect(run, 1, [l for l in lines if l.startswith('vera:')])


def s_letters(platform, host):
    run = runner(platform, host)(['letters-ana.amae', 'letters-vera.amae'], timeout=900)
    expect(run, 0, ['ana: sent 10000 letters'])
    expect(run, 1, ['vera: received 10000 letters, 0 out of order'])
    sent = [float(x) for x in run.err[0].split()]
    received = [float(x) for x in run.err[1].split()]
    check(len(sent) == len(received) == 10000, f'{len(sent)} sent and {len(received)} received times')
    delays = sorted(r - s for s, r in zip(sent, received))
    p99 = delays[int(len(delays) * 0.99) - 1] * 1000
    print(f'    {platform}: p99 {p99:.1f} ms, max {delays[-1] * 1000:.1f} ms over {len(delays)} letters')
    if platform == 'bare':
        check(p99 < P99_MS, f'p99 {p99:.1f} ms over {P99_MS} ms')


def s_busy_peer(platform, host):
    run = runner(platform, host)(['busy-ana.amae', 'busy-vera.amae'], timeout=300)
    expect(run, 0, ['ana: vera was busy, not absent'])
    check(run.code[1] == 0, f'vera exited {run.code[1]}')


def s_idle_peer(platform, host):
    run = runner(platform, host)(['idle-ana.amae', 'idle-vera.amae', 'idle-zoe.amae'], timeout=300)
    expect(run, 0, ['ana: vera was idle, not absent'])
    check(run.code[1] == 0 and run.code[2] == 0, f'vera and zoe exited {run.code[1:]}')


def s_silence_with_elsewhere(platform, host):
    run = runner(platform, host)(['outward-ana.amae', 'outward-vera.amae'])
    expect(run, 0, ['olga: a letter from far away', 'ana: silence'])


def s_deadlock_with_elsewhere(platform, host):
    run = runner(platform, host)(['deadlock-ana.amae', 'deadlock-vera.amae'])
    check(run.code[0] == 2, f'ana\'s instance exited {run.code[0]}, not 2')
    check('ana is still waiting for olga' in run.err[0], f'no lament: {run.err[0]!r}')
    expect(run, 1, ['vera: done'])


def s_flood(platform, host):
    extra = {0: [f'--letter-full={LIMITS["wasm_letter_full_calls"]}']} if platform == 'wasm' else None
    kw = {'extra': extra} if platform == 'wasm' else {}
    run = runner(platform, host)(['flood-ana.amae', 'flood-vera.amae'], timeout=300, **kw)
    expect(run, 0, ['ana: sent 2000'])
    expect(run, 1, ['vera: received 2000'])
    if platform == 'wasm':
        w = Wasm(['flood-ana.amae', 'flood-vera.amae'], host, ABSENCE_MS['wasm'], {1: ['--no-drain=1']})
        w.start_all()
        check(wait_for(lambda: w.procs[0].poll() is not None, 60), 'the writer did not stop')
        w.procs[1].kill()
        run = w.finish(5)
        check(len(run.lines(0)) == 1 and 'vera does not read' in run.out[0], f'ana said {run.out[0]!r}')


def s_wedge(platform, host, loss=False):
    programs = ['wedge-ana.amae', 'wedge-vera.amae']
    absence = ABSENCE_MS[platform]
    if platform == 'hosted':
        h = Hosted(programs, absence)
        h.start_all()
        check(wait_for(lambda: 'vera: together' in h.output(1), 30), 'vera never came together')
        os.kill(h.procs[1].pid, signal.SIGSTOP)
        stopped = time.time()
        check(wait_for(lambda: h.procs[0].poll() is not None, 30), 'ana never went apart')
        os.kill(h.procs[1].pid, signal.SIGKILL)
        run = h.finish(5)
    elif platform == 'wasm':
        w = Wasm(programs, host, absence, {1: ['--budget=0']})
        w.start_all()
        check(wait_for(lambda: 'vera: together' in w.output(1), 60), 'vera never came together')
        stopped = time.time()
        check(wait_for(lambda: w.procs[0].poll() is not None, 60), 'ana never went apart')
        w.procs[1].kill()
        run = w.finish(5)
    else:
        b = Bare(programs, absence, gdb=True)
        check(wait_for(lambda: '1: vera: together' in b.text(0), 120), 'vera never came together')
        stub = b.redirect(1, b.symbol('bare_loss' if loss else 'bare_wedge'))
        stopped = time.monotonic()
        check(wait_for(lambda: '0: ana: apart' in b.text(0), 60, 0.01), 'ana never went apart')
        took = (time.monotonic() - stopped) * 1000
        stub.close()
        b.qemu.kill()
        run = b.finish(5)
        lines = run.lines(0)
        check(lines[0] == 'ana: together' and lines[1].startswith('ana: apart at'), f'ana said {lines!r}')
        print(f'    bare: apart {took:.0f} ms after the {"stop" if loss else "hang"}, absence {absence} ms')
        check(took <= absence + SLACK_MS, f'apart after {took:.0f} ms')
        return
    lines = run.lines(0)
    check(len(lines) == 2 and lines[0] == 'ana: together' and lines[1].startswith('ana: apart at'),
          f'ana said {lines!r}')
    took = (float(lines[1].split()[-1]) - stopped) * 1000
    print(f'    {platform}: apart {took:.0f} ms after the hang, absence {absence} ms')
    if platform == 'hosted':
        check(took <= absence + SLACK_MS, f'apart after {took:.0f} ms')


def s_loss(platform, host):
    s_wedge(platform, host, loss=True)


def s_restart_same_slot(platform, host):
    programs = ['restart-ana.amae', 'restart-vera.amae']
    want = ['ana: vera says hello from a new start'] * 3
    if platform == 'bare':
        run = run_bare(programs, args=['amae.restart.1=2'])
        expect(run, 0, want)
        check(run.records.count('instance 1 restarts after 0') == 2, f'records {run.records!r}')
        return
    r = Hosted(programs, ABSENCE_MS['hosted']) if platform == 'hosted' else Wasm(programs, host, ABSENCE_MS['wasm'])
    r.start_all()
    for _ in range(2):
        check(wait_for(lambda: r.procs[1].poll() is not None, 30), 'vera did not end')
        r.start(1)
    run = r.finish(60)
    expect(run, 0, want)


# The raw messages of garbage, spoof, versions and deep-json, as instance 2
# (its soul zoe) and instance 3 would send them.

EPOCH = 1000


def message(kind, sender, receiver, body=b'', arg=0, seq=1, epoch=EPOCH, version=1):
    return (struct.pack('<BBBBIQQ', version, kind, len(sender), len(receiver), arg, epoch, seq)
            + sender + receiver + body)


def hello(names, seq=1, epoch=EPOCH):
    return message(1, b'', b'', b''.join(bytes([len(n)]) + n for n in names), seq=seq, epoch=epoch)


def bad_messages():
    """(instance, bytes) in order: what must be dropped, then one good letter."""
    deep = b'[' * 100 + b']' * 100
    return [
        (2, hello([b'zoe'])),
        (2, message(2, b'zoe', b'vera', b'"hel', seq=2)),            # truncated JSON
        (2, message(2, b'zoe', b'vera', b'"x"', seq=3, version=9)),  # an unknown version
        (2, message(2, b'zoe', b'vera', deep, seq=3)),               # deeper than 64
        (2, b'\x01\x02'),                                            # shorter than its header
        (2, message(42, b'zoe', b'vera', b'"x"', seq=4)),            # an unknown kind
        (2, message(2, b'zoe', b'vera', b'"stale"', seq=5, epoch=EPOCH - 1)),
        (3, hello([b'ivan'], epoch=7)),
        (3, message(2, b'zoe', b'vera', b'"spoofed"', seq=2, epoch=7)),  # zoe lives in instance 2
        (2, message(2, b'zoe', b'vera', b'"hello"', seq=4)),
    ]


def clean_messages():
    m = bad_messages()
    return [m[0], (2, message(2, b'zoe', b'vera', b'"hello"', seq=2))]


class Injector:
    """A hosted instance made of bytes: it writes records into the machine
    file as instances 2 and 3 and keeps their progress counters moving."""
    HEADER, INSTANCE, RING_HEAD, RING = 64, 64, 128, 65536

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)
        self.map = mmap.mmap(self.fd, 0)
        self.heads = {}

    def inst(self, i):
        return self.HEADER + i * self.INSTANCE

    def ring(self, sender, receiver):
        return self.HEADER + 8 * self.INSTANCE + (sender * 8 + receiver) * (self.RING_HEAD + self.RING)

    def u64(self, at, value=None):
        if value is None:
            return struct.unpack_from('<Q', self.map, at)[0]
        struct.pack_into('<Q', self.map, at, value)

    def join(self, i, epoch):
        self.u64(self.inst(i), epoch)

    def beat(self, i):
        self.u64(self.inst(i) + 8, self.u64(self.inst(i) + 8) + 1)

    def send(self, sender, receiver, data):
        r = self.ring(sender, receiver)
        head = self.u64(r)
        record = struct.pack('<I', len(data)) + data
        record += b'\0' * (-len(record) % 8)
        for k, byte in enumerate(record):
            self.map[r + self.RING_HEAD + (head + k) % self.RING] = byte
        self.u64(r, head + len(record))


def inject_hosted(messages, flood=0):
    h = Hosted(['garbage-vera.amae'], 2000)
    h.binaries = h.binaries + h.binaries     # instance 1 is vera; instance 0 never starts
    h.procs = [None, None]
    h.start(1)
    check(wait_for(lambda: h.machine.exists() and h.machine.stat().st_size > 1 << 20, 10), 'no machine file')
    time.sleep(0.2)
    m = Injector(h.machine)
    m.join(2, EPOCH)
    m.join(3, 7)
    for sender, data in messages[:1]:
        m.send(sender, 1, data)
    for k in range(flood):
        m.send(2, 1, message(2, b'zoe', b'vera', b'"x"', seq=2 + k))
    for sender, data in messages[1:]:
        m.send(sender, 1, data)
    while h.procs[1].poll() is None:
        m.beat(2)
        m.beat(3)
        time.sleep(0.05)
    return h.finish(5)


def inject_wasm(messages, host):
    module = build('wasm', ['garbage-vera.amae'])[0]
    command = [str(WASM_BUILD / f'host-{host}'), '--presence=2:1', '--presence=3:1',
               *[f'--letter={i}:{data.hex()}' for i, data in messages], str(module)]
    r = subprocess.run(command, capture_output=True, text=True, timeout=60)
    run = Run(1)
    run.out[0], run.err[0], run.code[0] = r.stdout, r.stderr, r.returncode
    return run


def s_garbage(platform, host):
    """garbage, spoof, versions and deep-json at once: vera's output with the
    bad messages equals its output with only the good ones."""
    inject = inject_hosted if platform == 'hosted' else lambda m: inject_wasm(m, host)
    clean = inject(clean_messages())
    dirty = inject(bad_messages())
    check(clean.code[-1] == 0 and 'vera: hello' in clean.out[-1], f'clean run: {clean.out[-1]!r} {clean.err[-1]!r}')
    check(dirty.code[-1] == 0, f'exit {dirty.code[-1]}: {dirty.err[-1]!r}')
    check(dirty.out[-1] == clean.out[-1], f'output changed: {dirty.out[-1]!r} against {clean.out[-1]!r}')
    check('amae: dropped' in dirty.err[-1], f'nothing reported: {dirty.err[-1]!r}')
    told = sum(int(n) for n in re.findall(r'dropped (\d+)', dirty.err[-1]))
    check(told == len(bad_messages()) - 3, f'{told} dropped messages told, not {len(bad_messages()) - 3}')
    print(f'    {platform}: ' + ' | '.join(l for l in dirty.err[-1].splitlines() if 'dropped' in l))


def s_quota(platform, host):
    """1,100 unread letters from zoe: past 1,024 vera's instance stops taking
    them from the ring, so its memory stays bounded and the writer meets a
    full ring; vera still reads the first and ends as usual."""
    run = inject_hosted(clean_messages()[:1], flood=1100)
    check(run.code[-1] == 0, f'exit {run.code[-1]}: {run.err[-1]!r}')
    check('vera: x' in run.out[-1], f'vera said {run.out[-1]!r}')


SCENARIOS = {
    'accept': (s_accept, {'hosted', 'bare', 'wasm'}),
    'refuse': (s_refuse, {'hosted', 'bare', 'wasm'}),
    'wound': (s_wound, {'hosted', 'bare', 'wasm'}),
    'letters': (s_letters, {'hosted', 'bare', 'wasm'}),
    'busy-peer': (s_busy_peer, {'hosted', 'bare', 'wasm'}),
    'idle-peer': (s_idle_peer, {'hosted', 'bare', 'wasm'}),
    'silence-with-elsewhere': (s_silence_with_elsewhere, {'hosted', 'bare', 'wasm'}),
    'deadlock-with-elsewhere': (s_deadlock_with_elsewhere, {'hosted', 'bare', 'wasm'}),
    'flood': (s_flood, {'hosted', 'wasm'}),
    'wedge': (s_wedge, {'hosted', 'bare', 'wasm'}),
    'loss': (s_loss, {'bare'}),
    'restart-same-slot': (s_restart_same_slot, {'hosted', 'bare', 'wasm'}),
    'garbage': (s_garbage, {'hosted', 'wasm'}),
    'quota': (s_quota, {'hosted'}),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--platform', default='all', choices=['hosted', 'bare', 'wasm', 'all'])
    parser.add_argument('--host', default='both', choices=['wasm3', 'wamr', 'both'])
    parser.add_argument('scenarios', nargs='*')
    options = parser.parse_args()
    platforms = ['hosted', 'bare', 'wasm'] if options.platform == 'all' else [options.platform]
    hosts = ['wasm3', 'wamr'] if options.host == 'both' else [options.host]
    names = options.scenarios or list(SCENARIOS)
    failed = passed = 0
    try:
        for name in names:
            function, where = SCENARIOS[name]
            for platform in platforms:
                if platform not in where:
                    continue
                for host in hosts if platform == 'wasm' else [None]:
                    label = f'{name} on {platform}' + (f' ({host})' if host else '')
                    began = time.monotonic()
                    try:
                        function(platform, host)
                        passed += 1
                        print(f'ok   {label} ({time.monotonic() - began:.1f} s)', flush=True)
                    except (Failure, subprocess.SubprocessError, OSError) as error:
                        failed += 1
                        print(f'FAIL {label}: {error}', flush=True)
    finally:
        for p in LIVE:
            if p.poll() is None:
                try:
                    os.kill(p.pid, signal.SIGCONT)
                except OSError:
                    pass
                p.kill()
                p.wait()
        if not os.environ.get('AMAE_KEEP'):
            shutil.rmtree(WORK, ignore_errors=True)
    print(f'{passed} passed, {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
