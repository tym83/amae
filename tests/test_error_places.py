"""Where an error is: a program that learns a file names its own file too.

A program that learns a library is merged with it before it is compiled,
so a bare line number could be a line of either file. Every message of such
a program names the file and the line in it: the program's own lines with
the program's file, as tc gives it, and the library's lines with the
library's. A program that learns nothing keeps its short "line N". The run
time messages are the same on hosted, bare (QEMU) and wasm (both reference
hosts)."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
WASM_BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build/wasm'))
sys.path.insert(0, str(ROOT / 'tests/bare'))

LIBRARY = '''# a library whose ritual fails on its fourth line
ritual second_of items, index
    let picked = 0
    picked = items[index]
    give back picked
end
'''

# Line 10 fails in the program's own ritual, after the learn on line 2.
OWN = '''written by "places test"
learn "picks.amae"

ritual own_pick items, index
    let here = 0
    give back here + index
end

ritual broken_pick items, index
    give back items[index] + 1
end

soul ana
    perform own_pick with [1, 2], 1 into fine
    say fine
    perform broken_pick with [1, 2], 7 into never
    say never
end
'''

# The library's line 4 fails.
LEARNED = '''written by "places test"
learn "picks.amae"

soul ana
    perform second_of with [1, 2], 9 into never
    say never
end
'''

# No learn: the short form stays.
ALONE = '''written by "places test"

soul ana
    let items = [1, 2]
    say items[5]
end
'''

COMPILE = '''written by "places test"
learn "picks.amae"

soul ana
    say nobody_set_this
end
'''

EXPECTED = {
    'own': (b'1\n', b'amae: line 10 of own.amae, ana: there is no item 7 in a list of 2\n', 1),
    'learned': (b'', b'amae: line 4 of picks.amae, ana: there is no item 9 in a list of 2\n', 1),
    'alone': (b'', b'amae: line 5, ana: there is no item 5 in a list of 2\n', 1),
}


class ErrorPlaces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name)
        for name, text in (('own', OWN), ('learned', LEARNED), ('alone', ALONE), ('compile', COMPILE)):
            (cls.work / f'{name}.amae').write_text(text)
        (cls.work / 'picks.amae').write_text(LIBRARY)
        cls.env = dict(os.environ, AMAE_MEMORY=str(cls.work / 'memory'), AMAE_HISTORY=str(cls.work / 'history'))
        cls.env.pop('AMAE_PLATFORM', None)
        cls.env.pop('AMAE_SOURCE', None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tc(self, *args):
        return subprocess.run([str(ROOT / 'bin/tc'), *map(str, args)], cwd=self.work, env=self.env,
                              capture_output=True)

    def test_hosted(self):
        for name, expected in EXPECTED.items():
            with self.subTest(program=name):
                built = self.tc(self.work / f'{name}.amae', '-o', self.work / f'{name}-hosted')
                self.assertEqual(built.returncode, 0, built.stderr)
                run = subprocess.run([str(self.work / f'{name}-hosted')], cwd=self.work, env=self.env,
                                     capture_output=True, stdin=subprocess.DEVNULL)
                self.assertEqual((run.stdout, run.stderr, run.returncode), expected)

    def test_compile_error_names_the_program(self):
        # a stranger: the compiler checks that every name read is remembered
        env = dict(self.env, AMAE_MEMORY=str(self.work / 'stranger-memory'))
        result = subprocess.run([str(ROOT / 'bin/tc'), str(self.work / 'compile.amae'), '-c'], cwd=self.work,
                                env=env, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr.decode(), r'^amae: line 5 of compile\.amae: ')

    def test_tc_core_from_standard_input(self):
        # Without AMAE_SOURCE the compiler does not know the program's file:
        # its lines stay unnamed, the library's are named.
        source = (self.work / 'learned.amae').read_bytes()
        env = dict(self.env, AMAE_DIR=str(self.work))
        result = subprocess.run([str(ROOT / 'build/tc-core')], input=source, env=env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'.file="picks.amae"', result.stdout)
        self.assertNotIn(b'.file="learned.amae"', result.stdout)

    @unittest.skipUnless(os.environ.get('AMAE_REQUIRE_QEMU') == '1' or
                         subprocess.run(['sh', '-c', 'command -v qemu-system-x86_64'],
                                        capture_output=True).returncode == 0, 'no QEMU')
    def test_bare(self):
        from runner import boot
        subprocess.run(['nice', 'make', '-j4', 'build/bare/libamae.a', 'runtime/bare/kernel.o'], cwd=ROOT,
                       check=True, capture_output=True)
        for name, expected in EXPECTED.items():
            with self.subTest(program=name):
                obj, elf, image = (self.work / f'{name}.{x}' for x in ('o', 'elf', 'mb'))
                built = self.tc(self.work / f'{name}.amae', '--platform=bare', '-o', obj)
                self.assertEqual(built.returncode, 0, built.stderr)
                subprocess.run([os.environ.get('CC', 'cc'), '-nostdlib', '-static', '-no-pie',
                                str(ROOT / 'runtime/bare/kernel.o'), str(obj), str(ROOT / 'build/bare/libamae.a'),
                                '-T', str(ROOT / 'runtime/bare/kernel.ld'), '-o', str(elf)], check=True, capture_output=True)
                subprocess.run(['objcopy', '-O', 'elf32-i386', str(elf), str(image)], check=True)
                self.assertEqual(boot(image, timeout=60), expected)

    def test_wasm(self):
        hosts = [WASM_BUILD / f'host-{engine}' for engine in ('wasm3', 'wamr')]
        if not all(h.exists() for h in hosts):
            if os.environ.get('AMAE_REQUIRE_WASM') == '1':
                self.fail('the wasm reference hosts are not built (make wasm-hosts)')
            self.skipTest('the wasm reference hosts are not built (make wasm-hosts)')
        for name, expected in EXPECTED.items():
            module = self.work / f'{name}.wasm'
            built = self.tc(self.work / f'{name}.amae', '--platform=wasm', '-o', module)
            self.assertEqual(built.returncode, 0, built.stderr)
            for host in hosts:
                with self.subTest(program=name, host=host.name):
                    run = subprocess.run([str(host), str(module)], capture_output=True,
                                         stdin=subprocess.DEVNULL, timeout=120)
                    self.assertEqual((run.stdout, run.stderr, run.returncode), expected)


if __name__ == '__main__':
    unittest.main()
