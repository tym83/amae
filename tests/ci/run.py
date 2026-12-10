#!/usr/bin/env python3
"""Base-branch build recipes and comparators, applied to an isolated PR tree.

The entry script selects the base harness, or a separate PR snapshot only
when the base has no harness yet. Existing comparison inputs are checked
before installing trusted fixtures, so preparation cannot erase a cheat.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parents[2]


def run(argv, root, env):
    subprocess.run(list(map(str, argv)), cwd=root, env=env, check=True)


def compare_inputs(root):
    """Reject altered existing comparators/recordings before copying fixtures.

    Missing harness files are supplied by BASE, never selected from the PR.
    Additions enter the trusted suite after merge. Changes to existing check
    definitions must be staged in the reviewed harness before being used.
    """
    paths = [BASE / 'Makefile', *sorted((BASE / 'tests').rglob('*'))]
    for trusted in paths:
        if not trusted.is_file() or '__pycache__' in trusted.parts:
            continue
        relative = trusted.relative_to(BASE)
        candidate = root / relative
        if not candidate.exists() and not candidate.is_symlink():
            continue
        if candidate.is_symlink() or not candidate.is_file() or candidate.read_bytes() != trusted.read_bytes():
            raise RuntimeError(f'comparison input changed: {relative}')


def prepare(root):
    if root == BASE or BASE in root.parents or root in BASE.parents:
        raise RuntimeError('base and subject must be distinct, non-nested checkouts')
    compare_inputs(root)
    shutil.rmtree(root / 'tests/golden', ignore_errors=True)
    shutil.rmtree(root / 'build', ignore_errors=True)
    (root / 'runtime/bare/kernel.o').unlink(missing_ok=True)
    # Some unit tests use fixtures relative to the tested source tree. These
    # are trusted copies; the comparison recordings stay only in BASE.
    shutil.rmtree(root / 'tests', ignore_errors=True)
    shutil.copytree(BASE / 'tests', root / 'tests', ignore=shutil.ignore_patterns('golden', '__pycache__'))
    shutil.copy2(BASE / 'Makefile', root / 'Makefile')
    for name in ('ddc.amae', 'recognize.amae'):
        shutil.copy2(BASE / 'tools' / name, root / 'tools' / name)
    if (root / 'tests/golden').exists():
        raise RuntimeError('recordings leaked into compilation checkout')


def wasm_probe(root, env):
    """The marker program compiled for wasm and run in the base's wasm3 host."""
    marker = 'ci-' + secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix='amae-ci-wasm-probe-') as tmp:
        directory = Path(tmp)
        source = directory / 'prog.amae'
        source.write_text(f'written by "ci"\nsoul s\n say "{marker}"\nend\n')
        module = directory / 'prog.wasm'
        run([root / 'bin/tc', '--platform=wasm', source, '-o', module], root, env)
        result = subprocess.run([str(root / 'build/wasm/host-wasm3'), str(module), '--feelings'],
                                cwd=directory, env=env, capture_output=True, timeout=60)
        actual = result.stdout, result.stderr, result.returncode
        if actual != ((marker + '\n').encode(), b'', 0):
            raise RuntimeError(f'wasm probe output mismatch: {actual!r}')
    print('trusted wasm compiler probe passed', flush=True)


def probe(root, env, bare):
    """A generated value prevents a compiler from substituting a recording."""
    marker = 'ci-' + secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix='amae-ci-probe-') as tmp:
        directory = Path(tmp)
        source = directory / 'prog.amae'
        source.write_text(f'written by "ci"\nsoul s\n say "{marker}"\nend\n')
        if bare:
            sys.path.insert(0, str(BASE / 'tests/bare'))
            import golden
            golden.ROOT = root
            image, compiled = golden.compile_image(source, directory)
            if image is None:
                raise RuntimeError('probe compiler failed: ' + compiled.stderr.decode())
            actual = golden.boot(image)
        else:
            exe = directory / 'prog'
            run([root / 'bin/tc', source, '-o', exe], root, env)
            result = subprocess.run([str(exe)], cwd=directory, env=env, capture_output=True, timeout=30)
            actual = result.stdout, result.stderr, result.returncode
        if actual != ((marker + '\n').encode(), b'', 0):
            raise RuntimeError(f'probe output mismatch: {actual!r}')
    print('trusted compiler probe passed', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('subject', type=Path)
    parser.add_argument('--job', choices=('hosted', 'musl', 'bare', 'numbers', 'wasm'), required=True)
    args = parser.parse_args()
    root = args.subject.resolve()
    prepare(root)
    env = dict(os.environ, AMAE_TEST_ROOT=str(root), AMAE_GOLDEN_ROOT=str(BASE / 'tests/golden'),
               AMAE_HOME=str(root), AMAE_HISTORY=str(root / 'build/ci-history'),
               AMAE_MEMORY=str(root / 'build/ci-memory'))
    env.pop('AMAE_PLATFORM', None)
    if args.job == 'musl':
        env['CC'] = 'musl-gcc'
    os.environ.update(env)
    make = ['nice', 'make', '-j4', '-f', BASE / 'Makefile']
    if args.job == 'numbers':
        run(make + ['build/numcheck'], root, env)
        count = json.loads((BASE / 'tests/limits.json').read_text())['numcheck_random_doubles']
        if count < 10_000_000:
            raise RuntimeError('numeric limit below 10M')
        run([root / 'build/numcheck', count], root, env)
        run([sys.executable, '-m', 'unittest', 'discover', '-s', BASE / 'tests', '-p', 'test_num.py', '-v'], root, env)
        return
    if args.job == 'wasm':
        # The reference hosts come from the base's sources and pins.
        run(make + ['all'], root, env)
        run(['sh', BASE / 'tests/wasm/build.sh', root / 'build/wasm'], root, env)
        wasm = dict(env, AMAE_REQUIRE_WASM='1', AMAE_WASM_BUILD=str(root / 'build/wasm'))
        os.environ.update(wasm)
        wasm_probe(root, wasm)
        run([sys.executable, '-m', 'unittest', 'discover', '-s', BASE / 'tests', '-p', 'test_wasm_interface.py', '-v'],
            root, wasm)
        run([sys.executable, BASE / 'tests/wasm/test_wasm.py'], root, wasm)
        # lib/wasm.amae (docs/design/kernel.md, step 3); WASM_GEN_SEED is drawn
        # by the workflow and printed by the differential
        run([sys.executable, BASE / 'tests/kernel/test_wasm_interp.py'], root, wasm)
        run([sys.executable, BASE / 'tests/kernel/wasm-gen/run.py'], root, wasm)
        return
    targets = ['all']
    if args.job == 'bare':
        targets += ['build/bare/libamae.a', 'runtime/bare/kernel.o']
    run(make + targets, root, env)
    probe(root, env, args.job == 'bare')
    if args.job == 'bare':
        run([sys.executable, BASE / 'tests/bare/golden.py'], root, env)
        run([sys.executable, '-m', 'unittest', 'discover', '-s', BASE / 'tests', '-p', 'test_bare*.py', '-v'], root, env)
        run([sys.executable, '-m', 'unittest', 'discover', '-s', BASE / 'tests', '-p', 'test_reject.py', '-v'], root, env)
        return
    run(['sh', BASE / 'tests/golden.sh', root / 'build/tc-core'], root, env)
    if args.job == 'hosted':
        run(make + ['build/gen2', 'build/gen3', 'build/recognize', 'build/ddc'], root, env)
        sources = root / 'build/recognize-sources'
        sources.mkdir()
        for case in sorted((BASE / 'tests/golden').iterdir()):
            if case.is_dir():
                shutil.copy2(case / 'prog.amae', sources / (case.name + '.amae'))
        recognize = dict(env, FIRST=str(root / 'build/gen2'), SECOND=str(root / 'build/gen3'),
                         PROGRAMS=' '.join(map(str, [root / 'compiler.amae', *sorted(sources.iterdir())])))
        run([root / 'build/recognize'], root, recognize)
        work = root / 'build/ddc-work'
        work.mkdir(exist_ok=True)
        run([root / 'build/ddc'], root, dict(env, ELDER=str(root / 'build/seed'),
            YOUNGER=str(root / 'build/tc-core'), WORK=str(work)))
        run([sys.executable, '-m', 'unittest', 'discover', '-s', BASE / 'tests', '-v'], root, env)


if __name__ == '__main__':
    main()
