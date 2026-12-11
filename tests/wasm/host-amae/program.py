"""Program mode of amae-wasm: the options of the C hosts' program mode
(tests/wasm/common/host.c), carried to host-program.amae as AMAE_WASM_*
variables and regions, and its line protocol turned back into output,
files and an exit code. The broker modes (--machine, --instance, --slot,
--no-drain) and the journal (--journal-in, --journal-out) are the C hosts'
alone."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

USAGE = ('usage: amae-wasm [--runs=N] [--budget=N] [--memory-pages=N] [--engine-memory-pages=N]\n'
         '       [--absence-ns=N] [--seed=N] [--wall-ns=N] [--interface-version=N] [--letter-full=N]\n'
         '       [--letter=PEER:HEX]... [--presence=PEER:0|1]... [--env NAME=VALUE]... [--jitter]\n'
         '       [--letters-out=FILE] [--steps-out=FILE] [--snapshot-in=FILE] [--snapshot-out=FILE]\n'
         '       MODULE.wasm [ARG...]\n')
SLOT = 2 * 1024 * 1024
# The runtime of the module reads these; the host program must not.
PRIVATE = ('AMAE_CLOCK', 'AMAE_FATE', 'AMAE_DETERMINISTIC')


def usage():
    sys.stderr.write(USAGE)
    sys.exit(64)


def u32(text):
    try:
        value = int(text, 0)
    except ValueError:
        usage()
    if not 0 <= value < 1 << 32:
        usage()
    return value


def u64(text):
    try:
        value = int(text, 0)
    except ValueError:
        usage()
    if not 0 <= value < 1 << 64:
        usage()
    return value


def signed(value):
    value %= 1 << 64
    if value == 1 << 63:
        return 'min'
    return str(value - (1 << 64) if value >> 63 else value)


def main(argv, program, grants, module_region):
    options = {}
    env_pairs, letters = [], []
    hears = told = 0
    i = 0
    while i < len(argv) and argv[i].startswith('--'):
        arg = argv[i]
        if arg == '--':
            i += 1
            break
        name, eq, value = arg.partition('=')
        if name == '--env':
            if not eq:
                i += 1
                if i >= len(argv):
                    usage()
                value = argv[i]
            if '=' not in value or len(env_pairs) == 255:
                usage()
            env_pairs.append(value.split('=', 1))
        elif name == '--jitter' and not eq:
            pass
        elif not eq:
            usage()
        elif name in ('--runs', '--budget', '--memory-pages', '--engine-memory-pages',
                      '--interface-version', '--letter-full'):
            options[name] = u32(value)
        elif name in ('--absence-ns', '--seed', '--wall-ns'):
            options[name] = u64(value)
        elif name == '--letter':
            peer, colon, data = value.partition(':')
            if not colon or len(data) % 2 or len(data) // 2 > 4096 or len(letters) == 16:
                usage()
            try:
                letters.append((u32(peer), bytes.fromhex(data)))
            except ValueError:
                usage()
        elif name == '--presence':
            peer, colon, state = value.partition(':')
            if not colon or state not in ('0', '1'):
                usage()
            peer = u32(peer)
            if peer >= 32:
                sys.stderr.write('amae-host: presence peers are 0 to 31\n')
                return 64
            if state == '1':
                hears |= 1 << peer
            else:
                hears &= ~(1 << peer)
                told |= 1 << peer
        elif name in ('--letters-out', '--steps-out', '--snapshot-in', '--snapshot-out'):
            options[name] = value
        else:
            usage()
        i += 1
    if i >= len(argv):
        usage()
    module, args = argv[i], argv[i + 1:]

    with tempfile.TemporaryDirectory(prefix='amae-wasm-') as d:
        regions = module_region(d, module)
        strings = struct.pack('<I', len(args))
        for a in args:
            b = os.fsencode(a)
            strings += struct.pack('<I', len(b)) + b
        strings += struct.pack('<I', len(env_pairs))
        for pair in env_pairs:
            for part in pair:
                b = part.encode()
                strings += struct.pack('<I', len(b)) + b
        Path(d, 'strings').write_bytes(strings)
        regions['strings'] = ('strings', len(strings), 'r')
        env = {k: v for k, v in os.environ.items() if k not in PRIVATE}
        if letters:
            blob = struct.pack('<I', len(letters))
            for peer, data in letters:
                blob += struct.pack('<II', peer, len(data)) + data
            Path(d, 'letters').write_bytes(blob)
            regions['letters'] = ('letters', len(blob), 'r')
            env['AMAE_WASM_LETTERS'] = '1'
        if '--snapshot-in' in options:
            data = Path(options['--snapshot-in']).read_bytes()
            Path(d, 'snapin').write_bytes(data or b'\0')
            regions['snapin'] = ('snapin', len(data) or 1, 'r')
            env['AMAE_WASM_SNAPIN'] = str(len(data))
        if '--snapshot-out' in options:
            Path(d, 'snapout').write_bytes(bytes(SLOT))
            regions['snapout'] = ('snapout', SLOT, 'rw')
            env['AMAE_WASM_SNAPOUT'] = '1'
        seed = options.get('--seed', int.from_bytes(os.urandom(8), 'little'))
        wall = options.get('--wall-ns', time.time_ns())
        env.update({
            'AMAE_REGIONS': str(grants(d, regions)), 'AMAE_WASM_MODE': 'program',
            'AMAE_WASM_RUNS': str(options.get('--runs', 0)),
            'AMAE_WASM_BUDGET': str(options.get('--budget', 10000)),
            'AMAE_WASM_PAGES': str(options.get('--memory-pages', 29)),
            'AMAE_WASM_ENGINE_PAGES': str(options.get('--engine-memory-pages', 0)),
            'AMAE_WASM_IFACE': str(options.get('--interface-version', 1)),
            'AMAE_WASM_LETTER_FULL': str(options.get('--letter-full', 0)),
            'AMAE_WASM_ABSENCE': signed(options.get('--absence-ns', 2000000000)),
            'AMAE_WASM_SEED': signed(seed), 'AMAE_WASM_WALL': signed(wall),
            'AMAE_WASM_HEARS': str(hears), 'AMAE_WASM_TOLD': str(told),
            'AMAE_WASM_LETTERS_OUT': '1' if '--letters-out' in options else '',
            'AMAE_WASM_STEPS_OUT': '1' if '--steps-out' in options else '',
            'AMAE_WASM_CLOCK0': str(time.monotonic_ns()), 'AMAE_WASM_WALL0': repr(time.time()),
        })
        letters_out = open(options['--letters-out'], 'a') if '--letters-out' in options else None
        steps_out = open(options['--steps-out'], 'a') if '--steps-out' in options else None
        p = subprocess.Popen([str(program()), '--patience=0'], stdout=subprocess.PIPE,
                             stdin=subprocess.DEVNULL, env=env)
        code = None
        snapshot = None
        for raw in p.stdout:
            line = raw.decode('utf-8', 'replace').rstrip('\n')
            kind, _, rest = line.partition(' ')
            if kind == 'o':
                sys.stdout.buffer.write(bytes.fromhex(rest))
                sys.stdout.flush()
            elif kind == 'e':
                sys.stderr.buffer.write(bytes.fromhex(rest))
                sys.stderr.flush()
            elif kind == 'l' and letters_out:
                peer, k, data = (rest.split(' ') + [''])[:3]
                letters_out.write(f'to={peer} kind={k} bytes={data}\n')
                letters_out.flush()
            elif kind == 't' and steps_out:
                steps_out.write(rest + '\n')
                steps_out.flush()
            elif kind == 'b':
                sys.stderr.write(f'amae-wasm: bench {rest}\n')
                sys.stderr.flush()
            elif kind == 'd':
                sys.stderr.write(f'amae-wasm: event {rest}\n')
                sys.stderr.flush()
            elif kind == 's':
                snapshot = int(rest)
            elif kind == 'f':
                number, _, message = rest.partition(' ')
                sys.stderr.write(message + '\n')
                code = int(number)
            elif kind == 'x':
                code = int(rest)
        p.wait()
        if snapshot is not None:
            with open(Path(d, 'snapout'), 'rb') as f:
                Path(options['--snapshot-out']).write_bytes(f.read(snapshot))
        if code is None:
            sys.stderr.write(f'amae-wasm: the host program ended with {p.returncode} and no verdict\n')
            return 70
        return code
