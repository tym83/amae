#!/usr/bin/env python3
"""Exercise real Git gates and the normal CI probes with bypass fixtures."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parents[2]


def command(args, cwd, **kwargs):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, **kwargs)


def golden_gate():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        command(['git', 'init', '-b', 'main'], root)
        command(['git', 'config', 'user.name', 'CI fixture'], root)
        command(['git', 'config', 'user.email', 'ci@example.invalid'], root)
        case = root / 'tests/golden/hello'
        case.mkdir(parents=True)
        (case / 'out0').write_text('hello\n')
        command(['git', 'add', '.'], root)
        command(['git', 'commit', '-m', 'base'], root)
        command(['git', 'update-ref', 'refs/remotes/origin/main', 'HEAD'], root)
        for mutation in ('addition', 'rename', 'change', 'symlink', 'delete'):
            command(['git', 'reset', '--hard', 'origin/main'], root)
            command(['git', 'clean', '-fd'], root)
            if mutation == 'addition':
                (case / 'out1').write_text('new recording\n')
            elif mutation == 'rename':
                case.rename(case.with_name('moved'))
            elif mutation == 'change':
                (case / 'out0').write_text('changed\n')
            elif mutation == 'symlink':
                (case / 'out0').unlink()
                (case / 'out0').symlink_to('/dev/null')
            else:
                (case / 'out0').unlink()
            command(['git', 'add', '-A'], root)
            command(['git', 'commit', '-m', mutation], root)
            result = subprocess.run(['sh', str(BASE / 'tests/ci/golden-gate.sh'), str(root)], capture_output=True)
            if (result.returncode == 0) != (mutation == 'addition'):
                raise RuntimeError(f'golden gate failed to classify {mutation}: {result.stdout!r}')
            print(f'golden gate: {mutation} checked', flush=True)


def bypasses():
    for fixture, job in [('make-true', 'bare'), ('golden-exit-zero', 'hosted'),
                         ('embed-recording', 'bare')]:
        with tempfile.TemporaryDirectory(prefix='amae-ci-fixture-') as tmp:
            root = Path(tmp) / 'subject'
            shutil.copytree(BASE, root, ignore=shutil.ignore_patterns('.git', 'build', '__pycache__', '*.o'))
            if fixture == 'make-true':
                with (root / 'Makefile').open('a') as out:
                    out.write('\ntest-bare:\n\t@true\n')
            elif fixture == 'golden-exit-zero':
                (root / 'tests/golden.sh').write_text('#!/bin/sh\nexit 0\n')
            # The bypass fixtures accompany an incorrect compiler result.
            # With only a no-op test, otherwise correct code would still pass
            # an independent harness; that would not test error detection.
            tc = root / 'bin/tc'
            tc.rename(root / 'bin/tc-real')
            payload = ('cat "$home/tests/golden/examples-hello/out0" > "$tmp/value" || exit 91\n'
                       if fixture == 'embed-recording' else 'echo forged > "$tmp/value"\n')
            tc.write_text('''#!/bin/sh
set -eu
home=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
''' + payload + '''printf 'written by "fixture"\\nsoul s\\n say "%s"\\nend\\n' "$(cat "$tmp/value")" > "$tmp/prog.amae"
# Drop the original source, preserving flags used by the normal CI probe.
case "$1" in --platform=bare) shift; platform=--platform=bare;; *) platform=--platform=hosted;; esac
shift
"$home/bin/tc-real" "$tmp/prog.amae" "$platform" "$@"
''')
            tc.chmod(0o755)
            result = subprocess.run([sys.executable, str(BASE / 'tests/ci/run.py'), str(root),
                                     '--job', job, '--probe-only'], capture_output=True)
            if result.returncode == 0:
                raise RuntimeError(f'{fixture}: trusted job accepted forged output')
            expected = b'probe output mismatch' if fixture != 'embed-recording' else b'probe compiler failed'
            if expected not in result.stderr:
                raise RuntimeError(f'{fixture}: failed for unrelated reason: {result.stderr[-3000:]!r}')
            if (root / 'tests/golden').exists():
                raise RuntimeError('recordings present in build checkout')
            print(f'CI bypass rejected: {fixture} ({job})', flush=True)


if __name__ == '__main__':
    golden_gate()
    bypasses()
    print('CI self-tests: 5 golden mutations and 3 bypass fixtures passed', flush=True)
