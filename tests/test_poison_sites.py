"""ADR-5: errors poison the world; the four rules of design 6.3a, checked on the source.

1. Every t_fail (and not_json) call stands in its own block and is followed at
   once by a return.
2. Helpers that return a pointer return NULL on failure (checked through rule 3:
   their callers check the poison before using the result).
3. Every call into generated code and every call to a function that can fail is
   followed by a poison check, or is the value of a return.
4. Every function declared in runtime/amae.h and runtime/core.h begins with a
   poison check, except the pure functions listed below.

The injection test, which forces every site at run time under the sanitizers,
is tests/poison/inject.py (make test-poison).
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
SOURCES = ['runtime/core/runtime.c', 'runtime/core/elsewhere.c', 'runtime/hosted.c']
HEADERS = ['runtime/amae.h', 'runtime/core.h']
# Functions that take no world, cannot fail and need no poison check.
PURE = {'t_int', 't_str', 't_cstr', 't_dec', 't_truthy', 't_not', 't_and', 't_or', 't_pc'}
# These create the world (the hosted program entry and the platforms' start);
# there is nothing to poison yet.
ENTRY = {'amae_main', 'amae_world_start'}
# These own the poison: they clear it after handling the error (attempt) or
# save and restore it around a lookup whose error is discarded (lament, the
# quiet probe in the round), so their callers never see it.
OWNERS = {'attempt', 'lament', 'one_round', 'live'}
FAILING = {'t_fail', 'not_json'}
GENERATED = re.compile(r'->(?:a|target|step)\s*\(|->args\[[^\]]*\]\s*\(')
POISON_CHECK = re.compile(r'if\s*\(\s*!?\s*(?:POISONED\(\s*[\w>-]+\s*\)|[\w>-]*poisoned\b)')
SYNCHRONIZE = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'')


def blank(text):
    """Comments and literals become spaces, so braces and calls can be counted."""
    text = re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group()), text, flags=re.S)
    text = re.sub(r'//[^\n]*', lambda m: ' ' * len(m.group()), text)
    return SYNCHRONIZE.sub(lambda m: '"' + ' ' * (len(m.group()) - 2) + '"', text)


def functions(text):
    """name -> (body start, body end) for every top-level function definition."""
    clean = blank(text)
    found = {}
    for m in re.finditer(r'^[A-Za-z_][\w \*]*?\b(\w+)\s*\(([^;{}]*)\)\s*\{', clean, re.M):
        start = m.end()
        depth = 1
        i = start
        while depth:
            depth += {'{': 1, '}': -1}.get(clean[i], 0)
            i += 1
        found[m.group(1)] = (start, i - 1, m.group(2))
    return found


def statement_end(clean, at):
    """Index just after the statement containing position at."""
    depth = 0
    i = at
    while True:
        c = clean[i]
        if c in '([':
            depth += 1
        elif c in ')]':
            depth -= 1
        elif c == ';' and depth <= 0:
            return i + 1
        i += 1


def statement_start(clean, at):
    i = at
    depth = 0
    while i > 0:
        c = clean[i - 1]
        if c in ')]':
            depth += 1
        elif c in '([':
            if depth == 0:
                return None             # inside a condition or an argument list
            depth -= 1
        elif c in ';{}' and depth == 0:
            return i
        i -= 1
    return 0


def next_statement(clean, at):
    return clean[at:].lstrip()


def check(text, outside=frozenset()):
    """Violations of the four rules in one source file's text; outside names
    functions of other files that can fail."""
    clean = blank(text)
    defs = functions(text)
    problems = []

    def where(i):
        return 'line %d' % (clean.count('\n', 0, i) + 1)

    # Rule 1.
    for m in re.finditer(r'\b(t_fail|not_json)\s*\(', clean):
        before = clean[:m.start()].rstrip()
        if before.endswith('void'):
            continue
        if not (before.endswith(';') or before.endswith('{') or before.endswith('}')):
            problems.append('%s: %s is not a statement of its own block' % (where(m.start()), m.group(1)))
            continue
        end = statement_end(clean, m.end())
        if not next_statement(clean, end).startswith('return'):
            problems.append('%s: %s is not followed by a return' % (where(m.start()), m.group(1)))

    # Which functions can fail: they fail themselves, call generated code, or
    # call a function that can fail. Owners handle the poison themselves.
    can_fail = set(FAILING) | set(outside)
    changed = True
    while changed:
        changed = False
        for name, (start, end, _) in defs.items():
            if name in can_fail or name in OWNERS:
                continue
            body = clean[start:end]
            if GENERATED.search(body) or any(re.search(r'\b%s\s*\(' % f, body) for f in can_fail):
                can_fail.add(name)
                changed = True

    # Rule 3.
    callee = re.compile(r'\b(%s)\s*\(' % '|'.join(sorted(can_fail - FAILING)))
    for name, (start, end, _) in defs.items():
        body = clean[start:end]
        calls = [(m.start(), m.group(1)) for m in callee.finditer(body)]
        calls += [(m.start(), 'generated code') for m in GENERATED.finditer(body)]
        for at, what in calls:
            absolute = start + at
            begin = statement_start(clean, absolute)
            if begin is None:
                problems.append('%s: the call to %s in %s is inside a condition or an argument' % (
                    where(absolute), what, name))
                continue
            statement = clean[begin:absolute].lstrip()
            if statement.startswith('return') or re.search(r'\breturn\s*$', clean[:absolute]):
                continue
            after = next_statement(clean, statement_end(clean, absolute))
            if not POISON_CHECK.match(after):
                problems.append('%s: the call to %s in %s is not followed by a poison check' % (
                    where(absolute), what, name))
    return problems, defs, can_fail


def declared(header_text):
    names = set()
    for m in re.finditer(r'^[A-Za-z_][\w \*]*?\b(\w+)\s*\(([^)]*)\)\s*;', blank(header_text), re.M):
        if 'typedef' not in m.group(0):
            names.add(m.group(1))
    return names


def poison_first(text, defs, name):
    start, _, _ = defs[name]
    return bool(POISON_CHECK.match(blank(text)[start:].lstrip()))


class PoisonRules(unittest.TestCase):
    def sources(self):
        return {path: (ROOT / path).read_text() for path in SOURCES}

    def test_rules_hold(self):
        outside = set()
        for path, text in self.sources().items():
            problems, _, can_fail = check(text, outside)
            outside |= can_fail
            self.assertEqual(problems, [], path)

    def test_entry_points_begin_with_a_poison_check(self):
        texts = self.sources()
        names = set()
        for header in HEADERS:
            if (ROOT / header).exists():
                names |= declared((ROOT / header).read_text())
        self.assertTrue({'t_let', 't_say', 't_bin', 't_var'} <= names)
        seen = set()
        for path, text in texts.items():
            defs = check(text)[1]
            for name in names & set(defs):
                seen.add(name)
                if name in PURE:
                    self.assertNotIn('World', defs[name][2], name + ' takes a world but is listed as pure')
                    continue
                if name in ENTRY:
                    continue
                self.assertTrue(poison_first(text, defs, name), '%s in %s does not begin with a poison check' % (name, path))
        self.assertEqual(names - seen, set(), 'declared but defined in neither source')

    def test_noreturn_is_gone(self):
        for path in SOURCES + ['runtime/amae.h']:
            text = (ROOT / path).read_text()
            self.assertIsNone(re.search(r'_Noreturn[^;{]*\b(?:t_fail|not_json)\b', text), path)
        self.assertFalse((ROOT / 'runtime/lib/jmp.S').exists())

    def test_mutations_are_caught(self):
        text = (ROOT / 'runtime/core/runtime.c').read_text()
        site = text.index('a program can only end with a number from 0 to 255')
        ret = text.index('return 0;', site)
        no_return = text[:ret] + text[ret + len('return 0;'):]
        self.assertTrue(any('not followed by a return' in p for p in check(no_return)[0]))
        call = text.index('Value v = ins->a(w, s);')
        check_at = text.index('if (POISONED(w)) return 0;', call)
        no_check = text[:check_at] + text[check_at + len('if (POISONED(w)) return 0;'):]
        self.assertTrue(any('not followed by a poison check' in p for p in check(no_check)[0]))
        defs = check(text)[1]
        start, _, _ = defs['t_say']
        first = text.index('if (POISONED(w)) return 0;', start)
        no_entry = text[:first] + text[first + len('if (POISONED(w)) return 0;'):]
        self.assertFalse(poison_first(no_entry, check(no_entry)[1], 't_say'))


class NoSetjmp(unittest.TestCase):
    FAMILY = {'setjmp', '_setjmp', 'sigsetjmp', '__sigsetjmp', 'longjmp', '_longjmp', 'siglongjmp',
              '__longjmp_chk', 'amae_setjmp', 'amae_longjmp'}

    def test_hosted_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / 'amae.o'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-D_POSIX_C_SOURCE=200809L',
                            '-D_DEFAULT_SOURCE', '-O2', '-c', str(ROOT / 'runtime/amae.c'), '-o', str(obj)],
                           check=True)
            undefined = {line.split()[-1] for line in
                         subprocess.check_output(['nm', '-u', str(obj)], text=True).splitlines() if line.strip()}
            self.assertEqual(undefined & self.FAMILY, set())


class EndureWithoutUnwinding(unittest.TestCase):
    def test_the_error_reaches_the_handler_and_nothing_is_said(self):
        source = ('written by "tests"\nsoul s\n    endure\n        let x = 1 / 0\n        say x\n'
                  '    when it hurts as pain\n        cry pain\n    end\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'prog.amae'
            path.write_text(source)
            env = dict(os.environ, AMAE_MEMORY=tmp + '/memory', AMAE_HISTORY=tmp + '/history')
            subprocess.run([str(ROOT / 'bin/tc'), str(path), '-o', tmp + '/prog'], check=True, env=env)
            result = subprocess.run([tmp + '/prog'], capture_output=True, text=True, env=env,
                                    stdin=subprocess.DEVNULL)
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, 'a number cannot be divided by nothing\n')
        self.assertEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
