"""Bytes, machine words and durable variables (docs/design/kernel.md, step 1).

The golden programs bytes, machine-words, crc32c, fnv1a, durable-vs-let and
bytes-errors record what the constructs print on every platform; these tests
check what the recordings cannot: that the gate covers the kernel paths, that
the reserved words of the reference are the compiler's, that no program in
the tree uses a new reserved word as a name, that the contextual words stay
names everywhere else, and that the invariant-2 attribution of the bare image
blames the right objects.
"""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CORE = ROOT / 'build' / 'tc-core'
CC = os.environ.get('CC', 'cc')
FLAGS = ['-std=c11', '-D_POSIX_C_SOURCE=200809L', '-D_DEFAULT_SOURCE', '-O1', '-w', '-I' + str(ROOT / 'runtime')]
KERNEL_PATHS = ['runtime/kernel/', 'lib/kernel/', 'lib/wasm.amae', 'tests/kernel/', 'tests/regions/']
NEW_RESERVED = ['bytes', 'durable', 'interrupt']


def setUpModule():
    subprocess.run(['make', '-s', '-C', str(ROOT), 'build/tc-core'], check=True)


def run(source):
    """Compile and run a program on hosted; (code, stdout, stderr)."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=tmp + '/memory.json',
                   AMAE_HISTORY=tmp + '/history.json')
        compiled = subprocess.run([str(CORE)], input=source, capture_output=True, text=True, env=env)
        if compiled.returncode:
            return compiled.returncode, '', compiled.stderr
        Path(tmp, 'prog.c').write_text(compiled.stdout)
        subprocess.run([CC, *FLAGS, tmp + '/prog.c', str(ROOT / 'runtime' / 'amae.c'), '-o', tmp + '/prog', '-lm'],
                       check=True)
        result = subprocess.run([tmp + '/prog'], capture_output=True, text=True, env=env, cwd=tmp, timeout=60)
        return result.returncode, result.stdout, result.stderr


def compiler_keywords():
    text = (ROOT / 'compiler.amae').read_text()
    return re.search(r'note "keywords" = "([^"]*)"', text).group(1).split()


def reference_block(path, heading):
    text = path.read_text()
    start = text.index('```', text.index(heading))
    end = text.index('```', start + 3)
    return text[start + 3:end].split()


def tokens(line):
    """The tokens of a line of Amae outside strings and comments, as (kind, text)."""
    out = []
    i = 0
    while i < len(line):
        c = line[i]
        if c == '#':
            break
        if c == '"':
            j = i + 1
            while j < len(line) and line[j] != '"':
                j += 2 if line[j] == '\\' else 1
            out.append(('str', line[i:j + 1]))
            i = j + 1
            continue
        m = re.match(r'[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|\S', line[i:])
        if not m:
            i += 1
            continue
        word = m.group(0)
        out.append(('id' if word[0].isalpha() or word[0] == '_' else 'other', word))
        i += len(word)
    return out


class Gate(unittest.TestCase):
    def test_kernel_paths_are_gated_and_owned(self):
        patterns = [line.strip() for line in (ROOT / 'tests/gate-files').read_text().splitlines()
                    if line.strip() and not line.startswith('#')]
        owners = (ROOT / '.github/CODEOWNERS').read_text().split()
        for path in KERNEL_PATHS:
            self.assertIn(path, patterns)
            self.assertIn('/' + path, owners)
        # the gate workflow's matcher: a pattern with a trailing slash covers the tree
        for changed in ['runtime/kernel/pf.c', 'lib/kernel/layout.amae', 'lib/wasm.amae',
                        'tests/kernel/symbols.txt', 'tests/regions/heap']:
            self.assertTrue(any(changed.startswith(p) if p.endswith('/') else changed == p for p in patterns),
                            changed)

    def test_checker_is_pinned_to_a_full_commit(self):
        import json
        pin = json.loads((ROOT / 'tests/limits.json').read_text())['os_commit']
        self.assertRegex(pin, r'^[0-9a-f]{40}$')


class ReservedWords(unittest.TestCase):
    def test_reference_lists_are_the_compilers(self):
        words = sorted(compiler_keywords())
        self.assertEqual(sorted(set(reference_block(ROOT / 'docs/reference.md', '### Reserved words'))), sorted(set(words)))
        self.assertEqual(sorted(set(reference_block(ROOT / 'docs/reference.ru.md', '### Зарезервированные слова'))),
                         sorted(set(words)))
        for word in NEW_RESERVED:
            self.assertIn(word, words)

    def test_no_program_uses_a_new_reserved_word_as_a_name(self):
        sources = [p for p in ROOT.rglob('*.amae') if 'build' not in p.parts]
        sources = [p for p in sources if p.parent.name != 'rule-bytes-reserved']
        # CI compiles in a checkout without tests/golden, which leaves about
        # 90 programs; the bound only guards against scanning an empty tree.
        self.assertGreater(len(sources), 50)
        misuse = []
        for path in sources:
            for number, line in enumerate(path.read_text().splitlines(), 1):
                toks = tokens(line)
                for k, (kind, text) in enumerate(toks):
                    if kind != 'id' or text not in NEW_RESERVED:
                        continue
                    after = toks[k + 1] if k + 1 < len(toks) else ('', '')
                    if text == 'bytes' and after[0] in ('id', 'other', 'str') and after[1] not in ('=', ')', ',', ']'):
                        continue                    # bytes n
                    if text == 'durable' and k == 0 and after[0] == 'id':
                        continue                    # durable x = e
                    if text == 'interrupt' and k == 1 and toks[0][1] == 'when' and after[0] == 'str':
                        continue                    # when interrupt "NAME"
                    misuse.append(f'{path.relative_to(ROOT)}:{number}: {line.strip()}')
        self.assertEqual(misuse, [])

    def test_reserved_word_is_refused_as_a_name(self):
        for word in NEW_RESERVED:
            code, _, err = run(f'written by "tests"\nsoul s\n let {word} = 1\nend\n')
            self.assertEqual(code, 1)
            self.assertIn(f"expected a name, got '{word}'", err)


class ContextualWords(unittest.TestCase):
    def test_words_of_machine_operations_stay_names(self):
        source = '''written by "tests"
ritual twice band
    give back band * 2
end
soul s
    let byte = 1
    let u64 = 2
    let low = 3
    let signed = 4
    let clz = 5
    let bits = 6
    let decimal = 7
    let acquire = 8
    let bnot = 9
    let shl = 10
    let copy = 11
    let fill = [12]
    fill[1] = 13
    let release = 14
    copy = copy + 1
    perform twice with shl into ult
    say byte + u64 + low + signed + clz + bits + decimal + acquire + bnot + copy + fill[1] + release + ult
    let list = []
    put u64 into list
    put byte into list
    say list
    say part low signed of "abcdef"
end
'''
        code, out, err = run(source)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out.splitlines(), ['104', '[2, 1]', 'cd'])

    def test_machine_words_and_checked_arithmetic(self):
        code, out, err = run('written by "tests"\nsoul s\n say 9223372036854775807 +% 1\n'
                             ' say 9223372036854775807 + 1\nend\n')
        self.assertEqual(code, 1)
        self.assertEqual(out, '-9223372036854775808\n')
        self.assertIn('line 4, s: the number grew too large to hold', err)


class Durable(unittest.TestCase):
    def test_durable_in_a_ritual_and_after_reassignment(self):
        source = '''written by "tests"
ritual idle n
    durable kept = 987654321
    let plain = 987654321
    let i = 0
    while i < n
        i = i + 1
    end
    give back [kept, plain]
end
soul s
    durable counted = 13579
    counted = 24681357
    let k = 0
    while k < 200
        k = k + 1
    end
    say counted
    perform idle with 200 into pair
    say pair
end
'''
        code, out, err = run(source)
        self.assertEqual((code, err), (0, ''))
        lines = out.splitlines()
        self.assertEqual(lines[0], '24681357')
        kept, plain = eval(lines[1])
        self.assertEqual(kept, 987654321)
        self.assertNotEqual(plain, 987654321)

    def test_bytes_do_not_fade_in_a_let(self):
        source = '''written by "tests"
soul s
    let b = bytes 3
    put byte 7 at 2 in b
    let k = 0
    while k < 500
        k = k + 1
    end
    say b
end
'''
        self.assertEqual(run(source), (0, '000007\n', ''))


class Inv2Attribution(unittest.TestCase):
    MAP = '''Linker script and memory map

 .text.boot     0x0000000000101000      0x100 runtime/bare/kernel.o
 .text          0x0000000000101100      0x100 build/bare/prog.o
 .text.unlikely
                0x0000000000101200       0x10 build/bare/prog.o
 .text          0x0000000000101300      0x100 build/bare/libamae.a(runtime.o)
 .text          0x0000000000101400      0x100 build/bare/libamae.a(time.o)
'''

    def check(self, problems):
        sys.path.insert(0, str(ROOT / 'tests/kernel'))
        import inv2_bare
        with tempfile.TemporaryDirectory() as tmp:
            checker = Path(tmp, 'check.sh')
            checker.write_text('printf "%s\\n" ' + ' '.join(shlex.quote(p) for p in ['inv2 FAIL image'] + problems) + '\n')
            mapfile = Path(tmp, 'image.map')
            mapfile.write_text(self.MAP)
            bare = Path(tmp, 'bare')
            bare.mkdir()
            (bare / 'time.c').write_text('')
            argv = sys.argv
            sys.argv = ['inv2_bare.py', '--checker', str(checker), '--map', str(mapfile), '--bare-sources', str(bare), 'image']
            try:
                return inv2_bare.main()
            finally:
                sys.argv = argv

    def test_problems_of_the_test_kernel_pass(self):
        self.assertEqual(self.check(['no single .handoff section',
                                     ".text+0x101010: names the LAPIC page: 'mov $0xfee00300,%eax'",
                                     '.text+0x101410: wrmsr to MSR 0x6e0']), 0)

    def test_problems_in_the_core_or_the_program_fail(self):
        for address in ['0x101320', '0x101180', '0x101204', '0x109000']:
            with self.subTest(address=address):
                self.assertEqual(self.check(['no single .handoff section',
                                             '.text+0x101010: wrmsr to MSR 0x6e0',
                                             f".text+{address}: store at the ICR offset 0x300 of a register"]), 1)

    def test_a_checker_that_sees_nothing_fails(self):
        self.assertEqual(self.check(['no single .handoff section']), 1)
        self.assertEqual(self.check(['.text+0x101010: wrmsr to MSR 0x6e0']), 1)


if __name__ == '__main__':
    unittest.main()
