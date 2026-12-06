"""Compare real QEMU runs with the original hosted golden files."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from runner import boot
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[2]))
GOLDEN = Path(os.environ.get('AMAE_GOLDEN_ROOT', ROOT / 'tests/golden'))
sys.path.insert(0, str(ROOT / 'tests'))
from test_bare_reject import exclusions


def compile_image(source, directory):
    obj, elf, image = (directory / name for name in ('prog.o', 'prog.elf', 'prog.mb'))
    env = dict(os.environ, AMAE_MEMORY=str(directory / 'memory'), AMAE_HISTORY=str(directory / 'history'))
    # Only source reaches the compiler; recordings never accompany it.
    local_source = directory / 'source.amae'
    local_source.write_bytes(source.read_bytes())
    result = subprocess.run([str(ROOT / 'bin/tc'), str(local_source), '--platform=bare', '-o', str(obj)],
                            capture_output=True, env=env)
    if result.returncode:
        return None, result
    subprocess.run([os.environ.get('CC', 'cc'), '-nostdlib', '-static', '-no-pie',
                    str(ROOT / 'runtime/bare/kernel.o'), str(obj),
                    str(ROOT / 'build/bare/libamae.a'), '-T', str(ROOT / 'runtime/bare/kernel.ld'),
                    '-o', str(elf)], check=True, capture_output=True)
    subprocess.run(['objcopy', '-O', 'elf32-i386', str(elf), str(image)], check=True)
    return image, result


def main():
    limits = json.loads((ROOT / 'tests/limits.json').read_text())
    excluded = exclusions()
    eligible = [p for p in sorted(GOLDEN.iterdir()) if p.is_dir() and p.name not in excluded]
    if len(eligible) < limits['bare_eligible_min']:
        raise RuntimeError('eligible golden count fell below the gate')
    passed = failed = boots = compile_errors = 0
    for case in eligible:
        try:
            with tempfile.TemporaryDirectory(prefix='amae-bare-golden-') as tmp:
                image, compiled = compile_image(case / 'prog.amae', Path(tmp))
                if image is None:
                    for name, actual in [('out', compiled.stdout), ('err', compiled.stderr),
                                         ('code', str(compiled.returncode).encode())]:
                        expected = (case / f'{name}0').read_bytes()
                        if expected != actual:
                            raise RuntimeError(f'compile {name}0: expected {expected!r}, got {actual!r}')
                    passed += 1
                    compile_errors += 1
                    print(f'PASS {case.name} (compile error)', flush=True)
                    continue
                args = ['--feelings']
                if (case / 'environment').exists():
                    args.extend((case / 'environment').read_text().splitlines())
                if (case / 'patience').exists():
                    args.append('--patience=' + (case / 'patience').read_text().strip())
                for run in (0, 1):
                    out, err, code = boot(image, args + [f'amae.runs={run}'], limits['bare_timeout_seconds'])
                    boots += 1
                    for name, actual in [('out', out), ('err', err), ('code', str(code).encode())]:
                        expected = (case / f'{name}{run}').read_bytes()
                        if expected != actual:
                            raise RuntimeError(f'{name}{run}: expected {expected[:400]!r}, got {actual[:400]!r}')
                passed += 1
                print(f'PASS {case.name} (runs 0/1)', flush=True)
        except (RuntimeError, subprocess.CalledProcessError) as error:
            failed += 1
            print(f'FAIL {case.name}: {error}', flush=True)
    for code in (0, 1, 127, 128, 255):
        with tempfile.TemporaryDirectory(prefix='amae-bare-exit-') as tmp:
            image, result = compile_image(ROOT / f'tests/bare/exit-{code}.amae', Path(tmp))
            if image is None:
                raise RuntimeError(result.stderr.decode())
            out, err, actual = boot(image, timeout=limits['bare_timeout_seconds'])
            if actual != code or out or err:
                raise RuntimeError(f'exit {code} decoded as {actual}, stdout={out!r}, stderr={err!r}')
            direct = subprocess.run([str(ROOT / 'bin/run-bare'), str(ROOT / f'tests/bare/exit-{code}.amae')], capture_output=True)
            if direct.returncode != code or direct.stdout or direct.stderr:
                raise RuntimeError(f'direct runner did not preserve exit {code}: {direct!r}')
    with tempfile.TemporaryDirectory(prefix='amae-bare-environment-') as tmp:
        directory = Path(tmp)
        source = ROOT / 'tests/bare/environment.amae'
        image, result = compile_image(source, directory)
        if image is None:
            raise RuntimeError(result.stderr.decode())
        hosted = directory / 'hosted'
        subprocess.run([str(ROOT / 'bin/tc'), '--platform=hosted', str(source), '-o', str(hosted)],
                       env=dict(os.environ, AMAE_MEMORY=tmp + '/memory', AMAE_HISTORY=tmp + '/compiler-history'), check=True)
        env = dict(os.environ, NAME='value with spaces', AMAE_CLOCK='1234.125', AMAE_FATE='42',
                   AMAE_DETERMINISTIC='1', AMAE_HISTORY=tmp + '/program-history')
        args = ['NAME=value with spaces', 'AMAE_CLOCK=1234.125', 'AMAE_FATE=42', 'AMAE_DETERMINISTIC=1']
        for run in (0, 1):
            expected = subprocess.run([str(hosted), '--deterministic', '--patience=0'], env=env, capture_output=True)
            actual = boot(image, ['--deterministic', '--patience=0', *args, f'amae.runs={run}'])
            if actual != (expected.stdout, expected.stderr, expected.returncode):
                raise RuntimeError(f'boot environment differs from hosted: {actual!r}')
        image, result = compile_image(ROOT / 'tests/bare/timer.amae', directory)
        if image is None or boot(image) != (b'1\n', b'', 0):
            raise RuntimeError('APIC deadline / CMOS wall clock test failed')
    with tempfile.TemporaryDirectory(prefix='amae-bare-kernel-') as tmp:
        directory = Path(tmp)
        exe = directory / 'kernel.elf'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-ffreestanding',
                        '-fno-builtin', '-fno-stack-protector', '-mno-red-zone', '-fno-pic',
                        '-no-pie', '-nostdlib', '-static', '-I' + str(ROOT / 'runtime'),
                        str(ROOT / 'runtime/bare/kernel.o'), str(ROOT / 'tests/bare/kernel-check.c'),
                        str(ROOT / 'build/bare/libamae.a'), '-T', str(ROOT / 'runtime/bare/kernel.ld'),
                        '-o', str(exe)], check=True)
        image = directory / 'kernel.mb'
        subprocess.run(['objcopy', '-O', 'elf32-i386', str(exe), str(image)], check=True)
        if boot(image) != (b'kernel checks passed\n', b'', 0):
            raise RuntimeError('guard, identity map, or APIC event check failed')
    print('bare kernel: guard page, 4 GiB map, APIC event/deadline passed', flush=True)
    print('bare environment: hosted equality on runs 0/1; APIC deadline passed', flush=True)
    print(f'bare: {passed} passed, {failed} failed, {len(excluded)} excluded; {boots} golden boots; {compile_errors} compile errors matched; 5 exit codes passed', flush=True)
    return int(failed != 0)


if __name__ == '__main__':
    sys.exit(main())
