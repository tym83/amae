"""`use c function` on hosted and bare (docs/design/kernel.md 6.3, 12; ADR-K1).

A program declares a function of a linked C object and calls it: `perform
NAME with ...` when it gives nothing back, `NAME of a, b` when it does. The
compiler maps NAME to amae_c_NAME and wraps the call in a check of the
values' kinds, so these tests link tests/regions/cfunctions.c, which has a
function of every allowed signature, and check that calls work on hosted
and in the bare image, that a kind mismatch fails with the line, that a
wrong count, a bytes result or a bad name is a compile error, that a
function no object defines is a link error, and that wasm rejects the
declaration.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CORE = ROOT / 'build' / 'tc-core'
HERE = ROOT / 'tests' / 'regions'
CC = os.environ.get('CC', 'cc')
EXPECTED = ['42', '5', '50', '6', '2.5', '4', '0708090a', '34', '12.5', '4', '["10111213"]', '0708090a', '[2, 42]']
BARE_FLAGS = ['-std=c11', '-O2', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-mno-red-zone',
              '-fno-pic', '-fno-pie']


def setUpModule():
    subprocess.run(['make', '-s', '-C', str(ROOT), 'build/tc-core'], check=True)


def environment(tmp, **extra):
    env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=str(Path(tmp) / 'memory.json'),
               AMAE_HISTORY=str(Path(tmp) / 'history.json'))
    env.pop('AMAE_PLATFORM', None)
    env.update(extra)
    return env


def fixture(tmp, flags=()):
    obj = Path(tmp) / 'cfunctions.o'
    subprocess.run([CC, '-std=c11', '-O2', *flags, '-c', str(HERE / 'cfunctions.c'), '-o', str(obj)], check=True)
    return obj


def tc(tmp, *args):
    return subprocess.run([str(ROOT / 'bin/tc'), *map(str, args)], capture_output=True, text=True,
                          env=environment(tmp))


def compile_only(source, tmp, platform='hosted'):
    return subprocess.run([str(CORE)], input=source, capture_output=True, text=True,
                          env=environment(tmp, AMAE_PLATFORM=platform))


class Hosted(unittest.TestCase):
    def test_every_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = fixture(tmp)
            built = tc(tmp, HERE / 'c-functions.amae', '--link', obj, '-o', Path(tmp) / 'prog')
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(Path(tmp) / 'prog')], capture_output=True, text=True, cwd=tmp,
                                    env=environment(tmp))
            self.assertEqual((result.returncode, result.stdout.splitlines(), result.stderr), (0, EXPECTED, ''))

    def test_bytes_given_to_a_function_that_gives_nothing(self):
        # Written here rather than under tests/regions: the base harness's
        # scan of .amae files reads a trailing `bytes` as a name (QUESTIONS Q15).
        source = ('written by "tests"\nuse c function wipe bytes\n\nsoul ana\n    let b = bytes 2\n'
                  '    fill b at 0 with 9 for 2\n    perform wipe with b\n    say b\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            obj = fixture(tmp)
            program = Path(tmp) / 'wipe.amae'
            program.write_text(source)
            built = tc(tmp, program, '--link', obj, '-o', Path(tmp) / 'wipe')
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertIn('void amae_c_wipe(uint8_t *, size_t);\n', tc(tmp, program, '-c').stdout)
            result = subprocess.run([str(Path(tmp) / 'wipe')], capture_output=True, text=True, cwd=tmp,
                                    env=environment(tmp))
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '0000\n', ''))

    def test_prototypes(self):
        """The compiler declares amae_c_NAME with the C types of 6.3."""
        with tempfile.TemporaryDirectory() as tmp:
            result = tc(tmp, HERE / 'c-functions.amae', '-c')
            self.assertEqual(result.returncode, 0, result.stderr)
            for line in ['void amae_c_tally(int64_t);', 'int64_t amae_c_tallied(void);',
                         'int64_t amae_c_add(int64_t, int64_t);', 'double amae_c_half(double);',
                         'int64_t amae_c_sum(uint8_t *, size_t);', 'int64_t amae_c_stamp(int64_t, uint8_t *, size_t);',
                         'double amae_c_mix(int64_t, double, uint8_t *, size_t);']:
                self.assertIn(line + '\n', result.stdout)

    def test_kinds_are_checked_with_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = fixture(tmp)
            built = tc(tmp, HERE / 'c-kinds.amae', '--link', obj, '-o', Path(tmp) / 'prog')
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(Path(tmp) / 'prog')], capture_output=True, text=True, cwd=tmp,
                                    env=environment(tmp))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, 'the C function add takes a whole number as value 2, not 2.5\n'
                                            'the C function sum takes bytes as value 1, not text\n')
            self.assertEqual(result.stderr,
                             'amae: line 17, ana: the C function add takes a whole number as value 2, not one\n')

    def test_compile_errors(self):
        head = 'written by "tests"\n'
        body = '\nsoul ana\n    %s\nend\n'
        cases = [
            ('use c function add whole, whole gives whole', 'perform add with 1, 2',
             'amae: line 5: the C function add gives a whole number back; use it in an expression: add of ...'),
            ('use c function poke whole', 'perform poke with 1, 2', 'amae: line 5: the C function poke takes 1 values, not 2'),
            ('use c function poke whole', 'perform poke', 'amae: line 5: the C function poke takes 1 values, not 0'),
            ('use c function poke whole', 'say poke of 1', 'amae: line 5: the C function poke gives nothing back; call it with perform poke'),
            ('use c function add whole, whole gives whole', 'say add of 1',
             'amae: line 5: the C function add takes 2 values'),
            ('use c function fill_in bytes gives bytes', 'say 1',
             'amae: line 2: a C function cannot give bytes back; give it bytes to fill instead'),
            ('use c function half decimal gives text', 'say 1', 'amae: line 2: a C function gives whole or decimal, not text'),
            ('use c function half text', 'say 1', 'amae: line 2: a C function takes whole, decimal or bytes, not text'),
            ('use c function Half decimal', 'say 1',
             'amae: line 2: a C function is named with lowercase letters, digits and _ ([a-z_][a-z0-9_]*), not Half'),
            ('use c function soul whole', 'say 1', "amae: line 2: expected a name, got 'soul'"),
            ('use c function poke whole\nuse c function poke decimal', 'say 1',
             'amae: line 3: there is already a C function called poke'),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for declaration, statement, message in cases:
                with self.subTest(declaration=declaration, statement=statement):
                    result = compile_only(head + declaration + '\n' + body % statement, tmp)
                    self.assertEqual((result.returncode, result.stderr), (1, message + '\n'))
            ritual = head + 'use c function poke whole\n\nritual poke x\n    say x\nend\n' + body % 'perform poke with 1'
            result = compile_only(ritual, tmp)
            self.assertEqual((result.returncode, result.stderr), (1, 'amae: line 4: there is already a C function called poke\n'))
            # the names of the construct stay names elsewhere
            result = compile_only(head + body % 'let use = 1', tmp)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_undefined_symbol_is_a_link_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = tc(tmp, HERE / 'c-kinds.amae', '-o', Path(tmp) / 'prog')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('undefined reference to `amae_c_add\'', result.stderr)
            self.assertFalse((Path(tmp) / 'prog').exists())

    def test_wasm_rejects_the_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = compile_only('written by "tests"\nuse c function poke whole\n\nsoul ana\n    perform poke with 1\nend\n',
                                  tmp, 'wasm')
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr,
                             'amae: line 2: use c function needs C code linked into the program, and the wasm platform has none;\n'
                             'build it for hosted or bare: a WebAssembly module reaches the machine only through the seven amae imports\n')
            obj = Path(tmp) / 'x.o'
            obj.write_bytes(b'')
            result = tc(tmp, '--platform=wasm', HERE / 'c-functions.amae', '--link', obj)
            self.assertEqual(result.returncode, 64)
            self.assertEqual(result.stderr, 'amae: --link works on hosted and bare; '
                                            'a WebAssembly module imports only the seven amae functions\n')


class Bare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['nice', 'make', '-s', '-C', str(ROOT), 'build/bare/libamae.a', 'runtime/bare/kernel.o'],
                       check=True)

    def test_every_signature_in_the_bare_image(self):
        sys.path.insert(0, str(ROOT / 'tests/bare'))
        from runner import boot
        with tempfile.TemporaryDirectory() as tmp:
            obj = fixture(tmp, BARE_FLAGS)
            prog, elf, image = (Path(tmp) / name for name in ('prog.o', 'prog.elf', 'prog.mb'))
            built = tc(tmp, '--platform=bare', HERE / 'c-functions.amae', '--link', obj, '-o', prog)
            self.assertEqual(built.returncode, 0, built.stderr)
            subprocess.run([CC, '-nostdlib', '-static', '-no-pie', str(ROOT / 'runtime/bare/kernel.o'), str(prog),
                            str(ROOT / 'build/bare/libamae.a'), '-T', str(ROOT / 'runtime/bare/kernel.ld'),
                            '-o', str(elf)], check=True)
            subprocess.run(['objcopy', '-O', 'elf32-i386', str(elf), str(image)], check=True)
            out, err, code = boot(image, ['--feelings'])
            self.assertEqual((out.decode().splitlines(), err, code), (EXPECTED, b'', 0))
            direct = subprocess.run([str(ROOT / 'bin/run-bare'), '--link', str(obj), str(HERE / 'c-functions.amae')],
                                    capture_output=True, text=True, env=environment(tmp))
            self.assertEqual((direct.returncode, direct.stdout.splitlines()), (0, EXPECTED))

    def test_undefined_symbol_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = tc(tmp, '--platform=bare', HERE / 'c-kinds.amae', '-o', Path(tmp) / 'prog.o')
            self.assertEqual(result.returncode, 1)
            self.assertEqual(sorted(result.stderr.splitlines()), [
                'amae: amae_c_add is declared with use c function, and no object given with --link defines it',
                'amae: amae_c_sum is declared with use c function, and no object given with --link defines it'])
            self.assertFalse((Path(tmp) / 'prog.o').exists())


if __name__ == '__main__':
    unittest.main()
