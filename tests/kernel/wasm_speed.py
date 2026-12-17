#!/usr/bin/env python3
"""Standalone protocol benchmark; run only in the build pod.

Hosted: wasm_speed.py hosted MODULE --steps 5 [--profile]
Kernel: wasm_speed.py kernel [MODULE] --os OS_COPY --steps 5

Kernel uses the OS's actual m1b machine and STEP counters. Hosted sends a
start followed by deterministic timer events; machine requests receive the
reference host's -38 replies. These are distinct workloads, not interchangeable
latency measurements. Fuel includes bulk-byte/page charges, as in the OS.
Existing tests and Makefile targets are deliberately unchanged.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import shutil
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]


def run(argv, timeout=600, **kwargs):
    """Bound the complete process group, including compilers and QEMU children."""
    p = subprocess.Popen(list(map(str, argv)), start_new_session=True, **kwargs)
    try:
        out, err = p.communicate(timeout=timeout)
    except BaseException:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        raise
    if p.returncode:
        raise RuntimeError(f'{argv[0]} exited {p.returncode}: {err}')
    return out


DRIVER = '''
soul benchmark
    durable module = region "module"
    durable began = now
    durable m = {}
    perform host_load with module, 0 into m
    say "load " + whole of ((now - began) * 1000000000.0)
    if m["error"] != ""
        say m["error"]
        goodbye with 1
    end
    durable inst = []
    perform wasm_instance with m, 32 into inst
    durable st = {"m": m, "inst": inst, "debt": bytes 131816, "refused": {}, "full": 0, "steps": 0, "stepsout": 1, "letters": 0}
    durable f = 0
    durable r = []
    perform host_export with m, "616d61655f696e6974" into f
    perform host_invoke with st, f, [] into r
    st = r[1]
    say "reset-fuel"
    durable e = bytes 0
    perform wasm_event_start with 1000000000, region "strings", [1, 0, 10000, 32, 2000000000, 6168325, 0] into e
    perform host_deliver with st, e into r
    st = r[1]
    durable k = 1
    while k < STEPS
        e = bytes 24
        put u32 4 at 0 in e
        put u64 ((k + 1) * 1000000000) at 8 in e
        put u64 ((k + 1) * 1000000000) at 16 in e
        perform host_deliver with st, e into r
        st = r[1]
        k = k + 1
    end
end
'''


def hosted(args):
    work = ROOT / 'build' / 'wasm-speed'
    work.mkdir(parents=True, exist_ok=True)
    host = ROOT / 'tests/wasm/host-amae'
    source = (host / 'host.amae').read_text().split('soul host\n')[0]
    source = source.replace('learn "host-program.amae"', (host / 'host-program.amae').read_text())
    driver = DRIVER.replace('STEPS', str(args.steps))
    if args.input_mode == 'bytes':
        driver = driver.replace('    durable module = region "module"',
                                '    durable input = region "module"\n'
                                '    durable module = bytes (length of input)\n'
                                '    copy length of input from input at 0 to module at 0')
    if args.load_only:
        driver = driver.split('    durable inst = []')[0] + 'end\n'
    (work / 'bench.amae').write_text(source + driver)
    with (work / 'bench.c').open('w') as f:
        run([ROOT / 'bin/tc', work / 'bench.amae', '-c'], stdout=f)
    flags = (['-pg'] if args.profile else []) + (['-flto'] if args.lto else [])
    run(['cc', '-std=c11', '-D_POSIX_C_SOURCE=200809L', '-D_DEFAULT_SOURCE', '-O2',
         *flags, '-I' + str(ROOT / 'runtime'), work / 'bench.c', ROOT / 'runtime/amae.c',
         ROOT / 'runtime/kernel/fp.c', '-lm', '-o', work / 'bench'])
    module = args.module.resolve()
    (work / 'strings').write_bytes(struct.pack('<I', 2) + struct.pack('<I', 8) + b'protocol'
                                  + struct.pack('<I', 1) + b'2' + struct.pack('<I', 0))
    (work / 'grants').write_text(f'module, {module.stat().st_size}, r, {module}\n'
                               f'strings, 25, r, {work / "strings"}\n')
    cpu_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    wall_before = time.monotonic()
    with (work / 'stdout').open('w') as out, (work / 'stderr').open('w') as err:
        run([work / 'bench', '--patience=0'], timeout=args.timeout, cwd=work, stdout=out, stderr=err,
            env=dict(os.environ, AMAE_REGIONS=str(work / 'grants'), AMAE_WASM_BENCH='1',
                     AMAE_HISTORY=str(work / 'history'), AMAE_MEMORY=str(work / 'memory')))
    runtime_wall = time.monotonic() - wall_before
    cpu_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    runtime_cpu = cpu_after.ru_utime + cpu_after.ru_stime - cpu_before.ru_utime - cpu_before.ru_stime
    output = (work / 'stdout').read_text()
    print(output, end='')
    steps, fuel = [], 0
    for line in output.splitlines():
        if line == 'reset-fuel':
            fuel = 0
        elif m := re.fullmatch(r'b (\d+) (\d+)', line):
            fuel += int(m[1])
        elif m := re.fullmatch(r'd (\d+) (\d+)', line):
            steps.append({'event': int(m[1]), 'fuel': fuel, 'seconds': int(m[2]) / 1e9})
            fuel = 0
    expected = 0 if args.load_only else args.steps
    if len(steps) != expected:
        raise RuntimeError(f'expected {expected} steps, got {len(steps)}')
    if args.profile:
        with (work / 'gprof.txt').open('w') as out:
            run(['gprof', work / 'bench', work / 'gmon.out'], stdout=out)
    return {'mode': 'hosted', 'module_sha256': hashlib.sha256(module.read_bytes()).hexdigest(),
            'load_seconds': int(re.search(r'^load (\d+)$', output, re.M)[1]) / 1e9,
            'steps': steps, 'profiled': args.profile, 'lto': args.lto,
            'runtime_cpu_seconds': runtime_cpu, 'runtime_wall_seconds': runtime_wall,
            'input_mode': args.input_mode}


def kernel(args):
    sys.path[:0] = [str(args.os / 'tests'), str(args.os / 'tools')]
    import m1b  # noqa: E402 -- import the explicitly selected OS copy
    if args.module:
        m1b.PROTOCOL = str(args.module.resolve())
    if args.image:
        import m0  # noqa: E402 -- m1b and m0 share the selected OS
        m0.THIRD_IMAGE = 'k5-' + args.label
        shutil.copy2(args.image, args.os / 'build' / (m0.THIRD_IMAGE + '-g1.elf'))
    # OS helpers start QEMU and the build service. Give every child its own
    # process group so a deadline or exception cannot leave descendants alive.
    original_popen = subprocess.Popen
    children = []

    def launch(*argv, **kwargs):
        kwargs['start_new_session'] = True
        child = original_popen(*argv, **kwargs)
        children.append(child)
        return child

    subprocess.Popen = launch
    m = None
    try:
        m = m1b.Machine('k5-' + args.label, [])
        m.start()
        end = time.monotonic() + args.timeout
        steps = []
        while time.monotonic() < end:
            lines = m.com[3].lines()
            if any('PROTOCOL kernel=relations says FAULT' in line or
                   'PROTOCOL kernel=relations error ' in line or 'load failed:' in line for line in lines):
                raise RuntimeError('protocol failed; inspect ' + m.dir)
            steps = [x for line in lines if (x := re.match(
                r'^STEP kernel=relations n=(\d+) event=(\d+) fuel=(\d+) ms=(\d+)', line))]
            if len(steps) >= args.steps:
                break
            if m.vm.poll() is not None:
                raise RuntimeError('QEMU exited before the requested steps')
            time.sleep(1)
        text = '\n'.join(m.com[3].lines())
        print(text, flush=True)
        load = re.search(r'loaded bytes=(\d+) in (\d+) s', text)
        if not load or len(steps) < args.steps:
            raise RuntimeError(f'kernel timeout: {len(steps)} of {args.steps} steps')
        return {'mode': 'kernel-tcg', 'load_seconds': int(load[2]),
                'module_sha256': hashlib.sha256(Path(m1b.PROTOCOL).read_bytes()).hexdigest(),
                'steps': [{'event': int(x[2]), 'fuel': int(x[3]), 'seconds': int(x[4]) / 1000}
                          for x in steps[:args.steps]]}
    finally:
        subprocess.Popen = original_popen
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
        if m is not None and hasattr(m, 'com'):
            m.stop()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['hosted', 'kernel'])
    p.add_argument('module', nargs='?', type=Path)
    p.add_argument('--os', type=Path)
    p.add_argument('--image', type=Path, help='use this relations image with the same protocol and peers')
    p.add_argument('--label', default=time.strftime('%Y%m%d-%H%M%S'))
    p.add_argument('--steps', type=int, default=5)
    p.add_argument('--timeout', type=int, default=1800)
    p.add_argument('--profile', action='store_true')
    p.add_argument('--input-mode', choices=['bytes', 'region'], default='bytes',
                   help='bytes matches the kernel; region diagnoses parameter-copy overhead')
    p.add_argument('--load-only', action='store_true', help='profile hosted validation/predecode separately')
    p.add_argument('--lto', action='store_true', help='experimental hosted whole-program optimization')
    p.add_argument('--output', type=Path)
    a = p.parse_args()

    def terminated(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminated)
    if a.steps < 1 or (a.mode == 'hosted' and not a.module) or (a.mode == 'kernel' and not a.os):
        p.error('positive steps and a module (hosted) or --os (kernel) are required')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', a.label):
        p.error('label must contain only letters, digits, underscores and hyphens')
    if a.mode == 'kernel' and (a.load_only or a.profile or a.lto):
        p.error('--load-only, --profile and --lto apply only to hosted mode')
    if a.os:
        a.os = a.os.resolve()
    result = hosted(a) if a.mode == 'hosted' else kernel(a)
    for label, steps in [('all', result['steps']), ('later', result['steps'][1:])]:
        seconds = sum(s['seconds'] for s in steps)
        result[label + '_fuel_per_second'] = sum(s['fuel'] for s in steps) / seconds if seconds else None
    encoded = json.dumps(result, indent=2) + '\n'
    if a.output:
        a.output.write_text(encoded)
    print(encoded)


if __name__ == '__main__':
    main()
