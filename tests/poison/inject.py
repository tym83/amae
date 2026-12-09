#!/usr/bin/env python3
"""The injection test of ADR-5: force every t_fail site of the core in turn.

Two runtimes are instrumented the same way: the poisoning runtime in
runtime/ and a reference copy of the setjmp runtime it replaced
(tests/poison/setjmp/, runtime/ at 4b7dd14). Every t_fail and not_json call
of core/runtime.c becomes a numbered site whose guard can be forced by
AMAE_FAIL_AT=n:k (the k-th visit of site n). The poisoning build runs under
AddressSanitizer and UndefinedBehaviorSanitizer; the reference build cannot,
because its own longjmp skips frames the sanitizer does not know about.

For each site the test runs programs that reach it, in both builds, and
requires the same standard output, error output, exit code and digest of the
whole world after the failing turn. Programs are the golden programs and the
fixtures in tests/poison/*.amae, which reach the sites the golden programs do
not. A mutation fixture deletes one return after a t_fail site and must make
the comparison fail.

    python3 tests/poison/inject.py [--jobs N] [--sites 3,7]
"""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[2]))
GOLDEN = Path(os.environ.get('AMAE_GOLDEN_ROOT', ROOT / 'tests/golden'))
HERE = ROOT / 'tests/poison'
CC = os.environ.get('CC', 'cc')
BASE = ['-std=c11', '-D_POSIX_C_SOURCE=200809L', '-D_DEFAULT_SOURCE', '-O1', '-g', '-w']
SANITIZE = ['-fsanitize=address,undefined', '-fno-sanitize-recover=undefined', '-fno-omit-frame-pointer']
SITE = re.compile(r'\b(t_fail|not_json)\s*\(')
TIMEOUT = 60
PATIENCE = 200000
# The mutation fixture: without this return the bad ending would be stored.
MUTANT = 'a program can only end with a number from 0 to 255'


def matching(text, open_at):
    """Index of the parenthesis closing the one at open_at."""
    depth = 0
    i = open_at
    while i < len(text):
        c = text[i]
        if c == '"':
            i += 1
            while text[i] != '"':
                i += 2 if text[i] == '\\' else 1
        elif c == "'":
            i += 1
            while text[i] != "'":
                i += 2 if text[i] == '\\' else 1
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError('unbalanced parentheses')


def opening(text, close_at):
    depth = 0
    for i in range(close_at, -1, -1):
        if text[i] == ')':
            depth += 1
        elif text[i] == '(':
            depth -= 1
            if depth == 0:
                return i
    raise ValueError('unbalanced parentheses')


def sites(text):
    """(start, kind, signature, guard) for every call site, in order."""
    found = []
    for m in SITE.finditer(text):
        before = text[:m.start()].rstrip()
        if before.endswith('void'):
            continue                            # the definitions
        if m.group(1) == 't_fail':
            literal = re.match(r'[^,"]*,\s*("(?:[^"\\]|\\.)*")', text[m.end():])
            signature = literal.group(1)
        else:
            signature = 'not_json'
        guard = None
        back = before
        if back.endswith('{'):
            back = back[:-1].rstrip()
        if back.endswith(')'):
            close = len(back) - 1
            open_ = opening(text, close)
            if re.search(r'\bif\s*$', text[:open_]):
                guard = (open_ + 1, close)
        found.append((m.start(), m.group(1), signature, guard))
    return found


def instrument(source_tree, out):
    """Copy a runtime tree and number its sites; returns the signatures."""
    shutil.copytree(source_tree, out)
    core = out / 'core/runtime.c'
    text = core.read_text()
    found = sites(text)
    edits = []
    for n, (start, _, _, guard) in enumerate(found):
        if guard:
            edits.append((guard[0], 'amae_force(%d) || (' % n))
            edits.append((guard[1], ')'))
        else:
            edits.append((start, 'amae_force(%d), ' % n))
    for at, insert in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:at] + insert + text[at:]
    text = text.replace('step_over();', 'amae_inject_turn(w), step_over();')
    text = text.replace('#include <stdarg.h>\n',
                        '#include <stdarg.h>\nint amae_force(int);\nvoid amae_inject_turn(World *);\n', 1)
    core.write_text(text)
    unity = out / 'amae.c'
    unity.write_text(unity.read_text() + '#include "%s"\n' % (HERE / 'inject.c'))
    return [signature for _, _, signature, _ in found]


def build_runtime(tree, sanitize):
    obj = tree / 'amae.o'
    flags = BASE + (SANITIZE if sanitize else [])
    subprocess.run([CC, *flags, '-I' + str(tree), '-c', str(tree / 'amae.c'), '-o', str(obj)], check=True)
    return obj


class Program:
    def __init__(self, name, source, work, inputs=None, environment=(), patience=None):
        self.name, self.source, self.work = name, source, work
        self.input, self.environment, self.patience = inputs, list(environment), patience

    @classmethod
    def golden(cls, case, work):
        environment = []
        if (case / 'environment').exists():
            environment = [line for line in (case / 'environment').read_text().splitlines() if line]
        patience = (case / 'patience').read_text().strip() if (case / 'patience').exists() else None
        inputs = case / 'input' if (case / 'input').exists() else None
        return cls(case.name, case / 'prog.amae', work / case.name, inputs, environment, patience)

    def compile(self, core, runtimes):
        """C from the compiler, then one executable per runtime; False if it does not compile."""
        self.work.mkdir(parents=True, exist_ok=True)
        local = self.work / 'prog.amae'
        local.write_bytes(self.source.read_bytes())
        env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=str(self.work / 'memory.json'),
                   AMAE_HISTORY=str(self.work / 'compiler.json'), AMAE_DIR=str(self.source.parent.resolve()))
        with open(local, 'rb') as stdin, open(self.work / 'prog.c', 'wb') as out:
            if subprocess.run([str(core)], stdin=stdin, stdout=out, stderr=subprocess.DEVNULL, env=env).returncode:
                return False
        for label, (tree, obj, sanitize) in runtimes.items():
            flags = BASE + (SANITIZE if sanitize else [])
            subprocess.run([CC, *flags, '-I' + str(tree), str(self.work / 'prog.c'), str(obj),
                            '-o', str(self.work / label), '-lm'], check=True)
        return True

    def run(self, label, extra, tag):
        out = self.work / ('run-%s-%s' % (label, tag))
        if out.exists():
            shutil.rmtree(out)
        out.mkdir()
        env = dict(os.environ)
        for assignment in self.environment:
            key, _, value = assignment.partition('=')
            env[key] = value
        env.update(extra)
        env.update(AMAE_HISTORY=str(out / 'history.json'), AMAE_DIGEST_FILE=str(out / 'digest'),
                   ASAN_OPTIONS='detect_leaks=0:exitcode=99', UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1:exitcode=98')
        patience = min(int(self.patience), PATIENCE) if self.patience else PATIENCE
        stdin = open(self.input, 'rb') if self.input else subprocess.DEVNULL
        try:
            result = subprocess.run([str(self.work / label), '--feelings', '--patience=%d' % patience],
                                    stdin=stdin, capture_output=True, env=env, cwd=out, timeout=TIMEOUT)
            code = result.returncode
            stdout, stderr = result.stdout, result.stderr
        except subprocess.TimeoutExpired as expired:
            code, stdout, stderr = 'timeout', expired.stdout or b'', expired.stderr or b''
        finally:
            if self.input:
                stdin.close()
        digest = (out / 'digest').read_text() if (out / 'digest').exists() else ''
        return {'code': code, 'stdout': stdout, 'stderr': stderr, 'digest': digest}


def trace(program, label):
    out = program.work / ('trace-' + label)
    program.run(label, {'AMAE_FAIL_TRACE': str(out)}, 'trace')
    counts = {}
    if out.exists():
        for line in out.read_text().splitlines():
            site, hits = line.split()
            counts[int(site)] = int(hits)
    return counts


def compare(program, site, visit, poisoned='poison', reference='setjmp'):
    extra = {'AMAE_FAIL_AT': '%d:%d' % (site, visit)}
    tag = '%d-%d' % (site, visit)
    a = program.run(poisoned, extra, tag)
    b = program.run(reference, extra, tag)
    problems = [k for k in ('code', 'stdout', 'stderr', 'digest') if a[k] != b[k]]
    if not a['digest']:
        problems.append('no digest')
    return problems, a, b


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--sites', default='')
    parser.add_argument('--keep', action='store_true')
    args = parser.parse_args()
    core = ROOT / 'build/tc-core'
    if not core.exists():
        subprocess.run(['make', str(core.relative_to(ROOT))], cwd=ROOT, check=True)
    work = Path(tempfile.mkdtemp(prefix='amae-poison-'))
    try:
        signatures = {}
        runtimes = {}
        for label, tree, sanitize in [('poison', ROOT / 'runtime', True),
                                      ('setjmp', HERE / 'setjmp', False)]:
            out = work / ('runtime-' + label)
            signatures[label] = instrument(tree, out)
            runtimes[label] = (out, build_runtime(out, sanitize), sanitize)
        if signatures['poison'] != signatures['setjmp']:
            for n, (a, b) in enumerate(zip(signatures['poison'], signatures['setjmp'])):
                if a != b:
                    raise SystemExit('site %d differs: %s against the reference %s' % (n, a, b))
            raise SystemExit('the runtimes have %d and %d sites' % (len(signatures['poison']), len(signatures['setjmp'])))
        nsites = len(signatures['poison'])
        mutant_site = next(n for n, s in enumerate(signatures['poison']) if MUTANT in s)
        mutant = work / 'runtime-mutant'
        instrument(ROOT / 'runtime', mutant)
        text = (mutant / 'core/runtime.c').read_text()
        at = text.index(MUTANT)
        ret = text.index('return 0;', at)
        (mutant / 'core/runtime.c').write_text(text[:ret] + text[ret + len('return 0;'):])
        runtimes['mutant'] = (mutant, build_runtime(mutant, True), True)

        programs = [Program.golden(case, work / 'golden') for case in sorted(GOLDEN.iterdir()) if case.is_dir()]
        for fixture in sorted(HERE.glob('*.amae')):
            programs.append(Program('fixture-' + fixture.stem, fixture, work / 'fixtures' / fixture.stem))
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            compiled = list(pool.map(lambda p: p.compile(core, runtimes), programs))
            programs = [p for p, ok in zip(programs, compiled) if ok]
            traces = list(pool.map(lambda p: trace(p, 'poison'), programs))
        reach = {n: [] for n in range(nsites)}
        for program, counts in zip(programs, traces):
            for site, hits in counts.items():
                reach[site].append((hits, program))
        wanted = [int(s) for s in args.sites.split(',') if s] or list(range(nsites))
        unreached = [n for n in wanted if not reach[n]]
        jobs = []
        for n in wanted:
            chosen = sorted(reach[n], key=lambda e: (e[0], e[1].name))[:2]
            for hits, program in chosen:
                for visit in sorted({1, min(2, hits), hits}):
                    jobs.append((n, visit, program))
            # Fixtures are small: force every visit, which covers the anxious
            # soul's quiet probe as well as its ordinary steps.
            for hits, program in reach[n]:
                if program.name.startswith('fixture-') and (hits, program) not in chosen:
                    chosen.append((hits, program))
            for hits, program in chosen:
                if program.name.startswith('fixture-'):
                    for visit in range(1, min(hits, 12) + 1):
                        if visit not in {1, min(2, hits), hits}:
                            jobs.append((n, visit, program))
        failures = []
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            results = list(pool.map(lambda j: (j, compare(j[2], j[0], j[1])), jobs))
        digests = 0
        for (n, visit, program), (problems, a, b) in results:
            if a['digest']:
                digests += 1
            if problems:
                failures.append('site %d (%s) visit %d in %s: %s differ\n  poison: %r\n  setjmp: %r' % (
                    n, signatures['poison'][n], visit, program.name, ', '.join(problems),
                    {k: a[k][-300:] if isinstance(a[k], bytes) else a[k] for k in problems if k in a},
                    {k: b[k][-300:] if isinstance(b[k], bytes) else b[k] for k in problems if k in b}))
        # The mutation fixture must be caught.
        mutant_caught = False
        for hits, program in reach[mutant_site]:
            problems, _, _ = compare(program, mutant_site, 1, poisoned='mutant')
            if set(problems) & {'code', 'stdout', 'stderr', 'digest'}:
                mutant_caught = True
                break
        for failure in failures:
            print('FAIL', failure)
        print(json.dumps({'sites': nsites, 'reached': nsites - len([n for n in range(nsites) if not reach[n]]),
                          'unreached': unreached, 'programs': len(programs), 'compared_runs': len(jobs),
                          'runs_with_digest': digests, 'failures': len(failures),
                          'mutation_fixture_caught': mutant_caught}))
        if failures or unreached or not mutant_caught:
            if unreached:
                for n in unreached:
                    print('UNREACHED site %d: %s' % (n, signatures['poison'][n]))
            return 1
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)
        else:
            print('kept', work)


if __name__ == '__main__':
    sys.exit(main())
