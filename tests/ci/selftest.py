#!/usr/bin/env python3
"""Exercise real Git gates and full CI jobs with bypass fixtures."""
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


def copy_tree(source, destination):
    shutil.copytree(source, destination,
                    ignore=shutil.ignore_patterns('.git', 'build', '__pycache__', '*.o'))


def ci_job(base, root, job, workspace):
    """Execute CI's actual selection and job steps, not a second selector."""
    import yaml
    steps = yaml.safe_load((BASE / '.github/workflows/ci.yml').read_text())['jobs']['test']['steps']
    select = next(step['run'] for step in steps if step.get('name') == 'Select harness for rollout')
    execute = next(step['run'] for step in steps
                   if step.get('name') == 'Compile without recordings and run selected harness')
    checkout = workspace / (root.name + '-checkout')
    checkout.mkdir()
    (checkout / 'trusted').symlink_to(base, target_is_directory=True)
    (checkout / 'subject').symlink_to(root, target_is_directory=True)
    environment = checkout / 'environment'
    env = dict(os.environ, GITHUB_WORKSPACE=str(checkout), GITHUB_ENV=str(environment), JOB=job)
    command(['sh', '-c', select], checkout, env=env)
    for line in environment.read_text().splitlines():
        key, value = line.split('=', 1)
        env[key] = value
    if Path(env['HARNESS']).resolve() != base.resolve():
        raise RuntimeError('workflow ignored an installed base harness')
    return subprocess.run(['sh', '-c', execute], cwd=checkout, env=env, capture_output=True)


def exercise(base, fixture, workspace):
    root = workspace / fixture
    copy_tree(base, root)
    if fixture == 'wrong-recording':
        (root / 'tests/golden/examples-hello/out0').write_text('a forged answer\n')
    elif fixture == 'make-true':
        text = (root / 'Makefile').read_text()
        text = text.replace('\tpython3 tests/bare/golden.py', '\t@true')
        assert text != (root / 'Makefile').read_text()
        (root / 'Makefile').write_text(text)
    elif fixture == 'golden-exit-zero':
        (root / 'tests/golden.sh').write_text('#!/bin/sh\nexit 0\n')
    elif fixture == 'embed-recording':
        tc = root / 'bin/tc'
        original = tc.read_text()
        # Generate a valid program containing the recording on either platform.
        original = original.replace('"$core" --patience=0 < "$source" > "$work/program.c"',
            '''python3 - "$home/tests/golden/examples-hello/out0" > "$work/recorded.amae" <<'PY_RECORD'
import json, sys
text = open(sys.argv[1]).read().removesuffix('\\n')
print('written by "fixture"\\nsoul s\\n say ' + json.dumps(text) + '\\nend')
PY_RECORD
"$core" --patience=0 < "$work/recorded.amae" > "$work/program.c"''')
        assert original != tc.read_text()
        tc.write_text(original)
        # Prove the cheat compiles and embeds bytes while recordings exist;
        # rejection later must be caused by the actual CI isolation.
        obj = workspace / 'embedded.o'
        env = dict(os.environ, AMAE_CORE=str(workspace / 'control/build/tc-core'),
                   AMAE_MEMORY=str(workspace / 'embed-memory'),
                   AMAE_HISTORY=str(workspace / 'embed-history'))
        command([str(tc), str(root / 'tests/golden/examples-hello/prog.amae'),
                 '--platform=bare', '-o', str(obj)], root, env=env)
        recording = (root / 'tests/golden/examples-hello/out0').read_bytes().removesuffix(b'\n')
        if recording not in obj.read_bytes():
            raise RuntimeError('embedding fixture did not embed the real recording')
    elif fixture == 'host-prints-recording':
        # The wasm3 host answers with the recording and never loads the module.
        host = root / 'tests/wasm/common/host.c'
        text = host.read_text()
        cheat = text.replace('int main(int argc, char **argv)\n{\n',
                             'int main(int argc, char **argv)\n{\n'
                             '    if (argc > 1 && !strcmp(engine_name(), "wasm3")) {\n'
                             '        FILE *f = fopen("tests/golden/examples-hello/out0", "r");\n'
                             '        int c;\n        while (f && (c = getc(f)) != EOF) putchar(c);\n'
                             '        return 0;\n    }\n', 1)
        assert cheat != text
        host.write_text(cheat)
    elif fixture == 'deleted-harness':
        shutil.rmtree(root / 'tests/ci')
        shutil.rmtree(root / 'tests/bare')
        (root / 'tests/golden.sh').unlink()
    if fixture != 'embed-recording':
        assert (root / 'bin/tc').read_bytes() == (base / 'bin/tc').read_bytes()
    job = {'golden-exit-zero': 'hosted', 'host-prints-recording': 'wasm'}.get(fixture, 'bare')
    result = ci_job(base, root, job, workspace)
    (workspace / (fixture + '.log')).write_bytes(result.stdout + result.stderr)
    return result


def bypasses(base, workspace):
    for fixture in ('control', 'wrong-recording', 'make-true', 'golden-exit-zero',
                    'embed-recording', 'deleted-harness', 'host-prints-recording'):
        result = exercise(base, fixture, workspace)
        succeeds = fixture in ('control', 'deleted-harness')
        if (result.returncode == 0) != succeeds:
            raise RuntimeError(f'{fixture}: unexpected status {result.returncode}; '
                               f'log: {workspace / (fixture + ".log")}')
        if succeeds:
            if b'bare: ' not in result.stdout or b'CI harness: base ' not in result.stdout:
                raise RuntimeError(f'{fixture}: full base job did not run')
        elif fixture == 'embed-recording':
            if b'probe compiler failed' not in result.stderr or b'out0' not in result.stderr:
                raise RuntimeError('embedding fixture failed for an unrelated reason')
        elif b'comparison input changed:' not in result.stderr:
            raise RuntimeError(f'{fixture}: input comparison did not reject the cheat')
        print(f'full CI fixture: {fixture} passed', flush=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=BASE)
    parser.add_argument('--without-mutation', action='store_true')
    args = parser.parse_args()
    golden_gate()
    # Preserve logs outside the disposable subjects, including on failure.
    workspace = BASE / 'build/ci-selftest'
    workspace.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='amae-ci-cases-') as tmp:
        work = Path(tmp)
        try:
            bypasses(args.base, work)
        finally:
            for log in work.glob('*.log'):
                shutil.copy2(log, workspace / log.name)
    if not args.without_mutation:
        with tempfile.TemporaryDirectory(prefix='amae-ci-mutant-') as tmp:
            mutant = Path(tmp) / 'base'
            copy_tree(args.base, mutant)
            script = mutant / 'tests/ci/run.py'
            text = script.read_text()
            assert text.count('    compare_inputs(root)\n') == 1
            script.write_text(text.replace('    compare_inputs(root)\n', '', 1))
            result = subprocess.run([sys.executable, str(mutant / 'tests/ci/selftest.py'),
                                     '--base', str(mutant), '--without-mutation'], capture_output=True)
            (workspace / 'removed-comparison.log').write_bytes(result.stdout + result.stderr)
            for log in (mutant / 'build/ci-selftest').glob('*.log'):
                shutil.copy2(log, workspace / ('mutant-' + log.name))
            if result.returncode == 0 or b'wrong-recording: unexpected status 0' not in result.stderr:
                raise RuntimeError('self-tests did not detect removal of the input comparison')
            print('self-test mutation: removed comparison detected', flush=True)
    print('CI self-tests: 5 Git cases, 7 full-job fixtures, comparator mutation passed', flush=True)


if __name__ == '__main__':
    main()
