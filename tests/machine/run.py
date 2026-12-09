#!/usr/bin/env python3
"""Scenarios of `ask machine` (design 6.5 and section 12).

    run.py [--platform=hosted|bare|wasm|all] [--host=wasm3|wamr|both] [scenario...]

circle                three slots rebuilt in turn by recorded generations, one
                      bad generation stopped and the previous one started again:
                      hosted (bin/amae-machine), bare (the boot CPU of one QEMU
                      plays the kernel) and wasm (tests/wasm/broker.py plays it,
                      both reference hosts); every slot's output, the lineage
                      and the machine's log equal tests/machine/expected
split                 hosted: the harness stops vera before the end of a
                      together block past the absence period; ana sees apart,
                      vera together, and both read the one decision the
                      lineage kept
machine-slow-answer   hosted and wasm: the kernel answers after the deadline;
                      the asking statement fails with an error the soul
                      endures, and the late answer is dropped

A scenario prints one line, `ok` or `FAIL` with what differed, and the run
exits 1 if any failed.
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / 'tests/machine'
EXPECTED = HERE / 'expected'
WASM_BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build/wasm'))
WORK = Path(tempfile.mkdtemp(prefix='amae-machine-'))
ABSENCE_MS = {'hosted': 300, 'wasm': 600, 'bare': 1000}
CIRCLE = ['slot-0', 'slot-1', 'slot-2', 'bad-1']
GENESIS = 'slot-0,slot-1,slot-2'
LIVE = []


class Failure(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Failure(message)


def spawn(*args, **kw):
    p = subprocess.Popen(*args, **kw)
    LIVE.append(p)
    return p


def wait_for(predicate, timeout, step=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


def read(path):
    return Path(path).read_text(errors='replace') if Path(path).exists() else ''


def scratch():
    return Path(tempfile.mkdtemp(dir=WORK))


def compare(got, name):
    want = (EXPECTED / name).read_text()
    check(got == want, f'{name} differs:\n--- expected\n{want}--- got\n{got}')


def compare_circle(d):
    for name in ['0.out', '1.out', '2.out', 'lineage.jsonl', 'machine.log']:
        compare(read(d / name), name)


def wasm_module(name):
    out = WORK / f'{name}.wasm'
    if not out.exists():
        subprocess.run([str(ROOT / 'bin/tc'), '--platform=wasm', str(HERE / f'{name}.amae'), '-o', str(out)],
                       check=True)
    return out


def broker(d, images, genesis, delay_ms=0):
    sock = d / 'machine.sock'
    command = [sys.executable, str(ROOT / 'tests/wasm/broker.py'), str(sock)]
    for name in images:
        command += ['--image', f'{name}={wasm_module(name)}']
    command += ['--genesis', genesis, '--log', str(d / 'machine.log'), '--lineage', str(d / 'lineage.jsonl')]
    if delay_ms:
        command.append(f'--answer-delay={delay_ms}')
    b = spawn(command, stdout=open(d / 'broker.out', 'wb'), stderr=subprocess.STDOUT)
    check(wait_for(sock.exists, 10), 'the broker did not start')
    return b, sock


def wasm_slots(d, host, sock, count, env=(), timeout=120):
    procs = []
    for k in range(count):
        command = [str(WASM_BUILD / f'host-{host}'), f'--machine={sock}', f'--instance={k}',
                   f'--absence-ns={ABSENCE_MS["wasm"] * 1000000}']
        for e in env:
            command += ['--env', e]
        command.append('--slot')
        procs.append(spawn(command, stdout=open(d / f'{k}.out', 'wb'), stderr=open(d / f'{k}.err', 'wb'),
                           stdin=subprocess.DEVNULL))
    deadline = time.monotonic() + timeout
    codes = []
    for p in procs:
        try:
            codes.append(p.wait(max(0.1, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            p.kill()
            codes.append(p.wait())
    return codes


def finish_broker(b):
    try:
        b.wait(10)
    except subprocess.TimeoutExpired:
        b.kill()
        b.wait()


def amae_machine(d, args, env=None, timeout=120):
    e = dict(os.environ, AMAE_ABSENCE=str(ABSENCE_MS['hosted']), **(env or {}))
    # a session of its own, so that a failed run takes its slots with it
    return spawn([sys.executable, str(ROOT / 'bin/amae-machine'), '-o', str(d), *args], env=e,
                 stdout=open(d / 'machine.out', 'wb'), stderr=subprocess.STDOUT, start_new_session=True)


def ended(p, timeout, what):
    try:
        return p.wait(timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        raise Failure(f'{what} did not end in {timeout} s')


def images(names):
    args = []
    for name in names:
        args += ['--image', f'{name}={HERE / (name + ".amae")}']
    return args


# --------------------------------------------------------------- scenarios

def s_circle(platform, host):
    d = scratch()
    if platform == 'hosted':
        m = amae_machine(d, [*images(CIRCLE), '--genesis', GENESIS])
        code = ended(m, 120, 'the machine')
        check(code == 0, f'the machine exited {code}: {read(d / "machine.out")[-400:]}')
        for k in range(3):
            check(read(d / f'{k}.code').strip() == '0', f'slot {k} exited {read(d / f"{k}.code").strip()}')
        compare_circle(d)
    elif platform == 'wasm':
        b, sock = broker(d, CIRCLE, GENESIS)
        codes = wasm_slots(d, host, sock, 3)
        finish_broker(b)
        check(codes == [0, 0, 0], f'the slots exited {codes}; stderr {[read(d / f"{k}.err")[-200:] for k in range(3)]}')
        compare_circle(d)
    else:
        image = d / 'circle.mb'
        subprocess.run(['sh', str(ROOT / 'tests/letters/bare_image.sh'), str(image),
                        *[str(HERE / f'{n}.amae') for n in CIRCLE]], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        com = [d / f'com{i}' for i in range(1, 5)]
        append = (f'amae.slots=3 amae.images={",".join(CIRCLE)} amae.genesis={GENESIS} '
                  f'amae.absence={ABSENCE_MS["bare"]}')
        command = ['qemu-system-x86_64', '-accel', 'tcg', '-m', '256M', '-smp', '4', '-kernel', str(image),
                   '-append', append, '-display', 'none', '-monitor', 'none', '-no-reboot',
                   '-device', 'isa-debug-exit,iobase=0xf4,iosize=0x04']
        for path in com:
            command += ['-serial', f'file:{path}']
        q = spawn(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        code = ended(q, 300, 'QEMU')
        check(code == 1, f'QEMU exited {code}, not through the machine\'s own exit; COM2 {read(com[1])[-300:]!r}')
        lines = read(com[0]).splitlines()
        for k in range(3):
            prefix = f'{k}: '
            (d / f'{k}.out').write_text(''.join(l[len(prefix):] + '\n' for l in lines if l.startswith(prefix)))
        log = read(com[2]).splitlines()
        (d / 'machine.log').write_text(''.join(l[9:] + '\n' for l in log if l.startswith('machine: ')))
        (d / 'lineage.jsonl').write_text(''.join(l[9:] + '\n' for l in log if l.startswith('lineage: ')))
        exits = sorted(read(com[3]).splitlines())
        check(exits == [f'instance {k} exit 0' for k in range(3)], f'COM4 says {exits!r}')
        compare_circle(d)


def s_split(platform, host):
    d = scratch()
    m = amae_machine(d, [*images(['split-ana', 'split-vera']), '--genesis', 'split-ana,split-vera'])
    check(wait_for(lambda: 'vera: ready to end' in read(d / '1.out'), 60), 'vera never came to the end')
    vera = int(read(d / '1.pid'))
    os.kill(vera, signal.SIGSTOP)
    time.sleep(ABSENCE_MS['hosted'] * 3 / 1000)
    os.kill(vera, signal.SIGCONT)
    code = ended(m, 60, 'the machine')
    check(code == 0, f'the machine exited {code}: {read(d / "machine.out")[-400:]}')
    ana, vera_said = read(d / '0.out').splitlines(), read(d / '1.out').splitlines()
    check(ana == ['ana: apart', 'ana: the lineage says apart'], f'ana said {ana!r}')
    check(vera_said == ['vera: ready to end', 'vera: together', 'vera: the lineage says apart'],
          f'vera said {vera_said!r}')
    records = read(d / 'lineage.jsonl').splitlines()
    check(len(records) == 3 and records[2] == '{"index":2,"kind":"decision","generation":1,"author":0,"verdict":"apart"}',
          f'the lineage is {records!r}')


SLOW_OUT = ['asker: the machine did not answer in time when asked to read the lineage record of generation 1',
            'asker: done']
SLOW_ERR = "amae: dropped the machine's answer to request 1: nobody waits for it"


def s_slow(platform, host):
    d = scratch()
    if platform == 'hosted':
        m = amae_machine(d, ['--answer-delay=2000', str(HERE / 'slow.amae')], env={'AMAE_MACHINE_DEADLINE': '1'})
        code = ended(m, 60, 'the machine')
        check(code == 0, f'the machine exited {code}: {read(d / "machine.out")[-400:]}')
    else:
        b, sock = broker(d, ['slow'], 'slow', delay_ms=2000)
        codes = wasm_slots(d, host, sock, 1, env=['AMAE_MACHINE_DEADLINE=1'])
        finish_broker(b)
        check(codes == [0], f'the slot exited {codes}: {read(d / "0.err")[-300:]}')
    out = read(d / '0.out').splitlines()
    check(out == SLOW_OUT, f'the asker said {out!r}')
    check(SLOW_ERR in read(d / '0.err'), f'the late answer was not dropped: stderr {read(d / "0.err")!r}')


SCENARIOS = {
    'circle': (s_circle, ['hosted', 'bare', 'wasm']),
    'split': (s_split, ['hosted']),
    'machine-slow-answer': (s_slow, ['hosted', 'wasm']),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--platform', default='all', choices=['hosted', 'bare', 'wasm', 'all'])
    ap.add_argument('--host', default='both', choices=['wasm3', 'wamr', 'both'])
    ap.add_argument('scenario', nargs='*')
    a = ap.parse_args()
    names = a.scenario or list(SCENARIOS)
    for n in names:
        if n not in SCENARIOS:
            sys.exit(f'unknown scenario {n}; known: {", ".join(SCENARIOS)}')
    hosts = ['wasm3', 'wamr'] if a.host == 'both' else [a.host]
    failed = 0
    try:
        for n in names:
            fn, platforms = SCENARIOS[n]
            for platform in platforms:
                if a.platform not in ('all', platform):
                    continue
                for host in (hosts if platform == 'wasm' else [None]):
                    label = f'{n} [{platform}{"/" + host if host else ""}]'
                    started = time.monotonic()
                    try:
                        fn(platform, host)
                        print(f'ok    {label} ({time.monotonic() - started:.1f} s)', flush=True)
                    except (Failure, subprocess.CalledProcessError) as error:
                        failed += 1
                        print(f'FAIL  {label}: {error}', flush=True)
                    finally:
                        for p in LIVE:
                            for sig in (signal.SIGCONT, signal.SIGKILL):
                                try:
                                    os.killpg(p.pid, sig)
                                except OSError:
                                    pass
                            if p.poll() is None:
                                p.kill()
                            p.wait()
                        LIVE.clear()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    print(f'FAIL: {failed} scenario run(s) failed' if failed else 'ok: every scenario passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
