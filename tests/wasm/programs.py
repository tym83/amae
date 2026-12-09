"""Locations of the tools under test and compilation of golden programs to wasm.

ROOT is the tree under test (AMAE_TEST_ROOT in CI); HARNESS is the tree this
file comes from, which in CI is the base branch. The golden-program checks
are required as soon as the harness itself has a wasm platform
(runtime/wasm/), so a pull request cannot switch them off by deleting it.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HARNESS = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', HARNESS))
GOLDEN = Path(os.environ.get('AMAE_GOLDEN_ROOT', ROOT / 'tests/golden'))
BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build/wasm'))
WASM_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS / 'tests'))
from test_reject import exclusions  # noqa: E402 -- imported after sys.path is extended with the test helpers

# Flags of the module checks (design 6.3a): every post-MVP feature off except
# bulk memory and mutable globals, which WABT 1.0.36 enables by default.
PROFILE = ['--disable-sign-extension', '--disable-saturating-float-to-int',
           '--disable-multi-value', '--disable-reference-types', '--disable-simd']


def pins():
    values = {}
    for line in (WASM_DIR / 'pins').read_text().splitlines():
        if line and not line.startswith('#'):
            key, value = line.split('=', 1)
            values[key] = value
    return values


def limits():
    return json.loads((HARNESS / 'tests/limits.json').read_text())


def tool(name):
    return BUILD / 'wabt/bin' / name


def host(engine):
    return BUILD / f'host-{engine}'


def tools_present():
    return all(p.exists() for p in (tool('wasm-validate'), tool('wat2wasm'), host('wasm3'), host('wamr')))


def required():
    """True when a missing toolchain must fail rather than skip."""
    return os.environ.get('AMAE_REQUIRE_WASM') == '1'


def platform_required():
    return (HARNESS / 'runtime/wasm').is_dir()


def platform_present():
    return (ROOT / 'runtime/wasm').is_dir()


def assemble(wat, out, flags=None):
    subprocess.run([str(tool('wat2wasm')), *(PROFILE if flags is None else flags), str(wat), '-o', str(out)],
                   check=True, capture_output=True)
    return out


def eligible():
    excluded = exclusions()
    return [p for p in sorted(GOLDEN.iterdir()) if p.is_dir() and p.name not in excluded]


FIXTURES = ROOT / 'runtime/wasm/fixtures'
# The fixtures of runtime/wasm/fixtures/: which file of the runtime is
# compiled with which rename, and what is linked in its place.
VARIANTS = {
    'leak': ('*/wasm/wasm.c', '-Damae_wasm_step=amae_wasm_step_inner', ['leak.s', 'leak.c']),
    'fault': ('*/core/runtime.c', '-Damae_world_event=amae_world_event_inner', ['fault.c']),
}
WASM_FLAGS = ['--target=wasm32-unknown-unknown', '-mcpu=mvp', '-mbulk-memory', '-mmutable-globals',
              '-ffreestanding', '-nostdlib', '-fno-builtin', '-fno-stack-protector']


def variant_env(directory, opt, variant):
    """The environment under which bin/tc builds at optimisation `opt`, and,
    with a variant, with one fixture swapped in through wrappers of the
    compiler and the linker, so the build is otherwise bin/tc's own."""
    env = {'AMAE_WASM_OPT': opt}
    if not variant:
        return env
    pattern, rename, sources = VARIANTS[variant]
    cc = os.environ.get('AMAE_WASM_CC', 'clang')
    ld = os.environ.get('AMAE_WASM_LD', 'wasm-ld')
    objects = []
    for name in sources:
        obj = directory / f'fixture-{name}.o'
        flags = ['--target=wasm32-unknown-unknown', '-mcpu=mvp'] if name.endswith('.s') else \
            ['-std=c11', *WASM_FLAGS, opt, '-w', f'-I{ROOT / "runtime"}']
        subprocess.run([cc, *flags, '-c', str(FIXTURES / name), '-o', str(obj)], check=True, capture_output=True)
        objects.append(str(obj))
    wcc, wld = directory / 'fixture-cc', directory / 'fixture-ld'
    wcc.write_text('#!/bin/sh\nextra=\nfor a in "$@"; do case $a in %s) extra=%s ;; esac; done\n'
                   'exec %s "$@" $extra\n' % (pattern, rename, cc))
    wld.write_text('#!/bin/sh\nexec %s "$@" %s\n' % (ld, ' '.join(objects)))
    wcc.chmod(0o755)
    wld.chmod(0o755)
    env.update(AMAE_WASM_CC=str(wcc), AMAE_WASM_LD=str(wld))
    return env


def compile_program(source, directory, opt='-O2', variant=None):
    """(path to the module, None) or (None, the compiler's CompletedProcess).
    `opt` is the optimisation of AMAE_WASM_OPT; `variant`, a fixture of
    VARIANTS linked into the module."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    local = directory / 'source.amae'
    local.write_bytes(Path(source).read_bytes())    # recordings never travel with the source
    out = directory / 'prog.wasm'
    env = dict(os.environ, AMAE_MEMORY=str(directory / 'memory'), AMAE_HISTORY=str(directory / 'history'),
               **variant_env(directory, opt, variant))
    env.pop('AMAE_PLATFORM', None)
    result = subprocess.run([str(ROOT / 'bin/tc'), '--platform=wasm', str(local), '-o', str(out)],
                            capture_output=True, env=env)
    if result.returncode:
        return None, result
    return out, result


_toolchain = None


def toolchain_digest():
    """A digest of everything that shapes a compiled module."""
    global _toolchain
    if _toolchain is None:
        h = hashlib.sha256()
        files = [ROOT / 'bin/tc', ROOT / 'build/tc-core', *sorted((ROOT / 'runtime').rglob('*'))]
        for path in files:
            if path.is_file():
                h.update(str(path.relative_to(ROOT)).encode() + b'\0' + path.read_bytes())
        _toolchain = h.hexdigest()
    return _toolchain


def golden_module(case, opt='-O2'):
    """Compile a golden program into BUILD/golden/<name>/ (golden-O0/ and so
    on for other optimisations), reused while the source, the compiler and
    the runtime stay the same."""
    directory = BUILD / ('golden' if opt == '-O2' else 'golden' + opt) / case.name
    out = directory / 'prog.wasm'
    stamp = directory / 'stamp'
    key = hashlib.sha256((case / 'prog.amae').read_bytes()).hexdigest() + ' ' + toolchain_digest() + ' ' + opt
    if out.exists() and stamp.exists() and stamp.read_text() == key:
        return out, None
    stamp.unlink(missing_ok=True)
    out.unlink(missing_ok=True)
    module, result = compile_program(case / 'prog.amae', directory, opt)
    if module:
        stamp.write_text(key)
    return module, result


def program_args(case):
    """Arguments and environment as tests/golden.sh gives them on hosted.

    The start event carries the arguments after the program's name; the
    runtime supplies argv[0] itself."""
    args = ['--feelings']
    if (case / 'patience').exists():
        args.append('--patience=' + (case / 'patience').read_text().strip())
    env = []
    if (case / 'environment').exists():
        env = [line for line in (case / 'environment').read_text().splitlines() if line]
    return args, env
