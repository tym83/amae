"""Compiler command-line and freestanding object contract."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class CompilerCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.env = dict(os.environ, AMAE_MEMORY=str(self.directory / 'memory'),
                        AMAE_HISTORY=str(self.directory / 'history'))
        self.env.pop('AMAE_PLATFORM', None)

    def call(self, *args, **env):
        return subprocess.run([str(ROOT / 'bin/tc'), *map(str, args)],
                              cwd=ROOT, env=dict(self.env, **env),
                              capture_output=True, text=True)

    def test_help_and_usage(self):
        result = self.call('--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('--platform=', result.stdout)
        for args in [(), ('--unknown',), ('-o',),
                     ('--platform=unknown', 'examples/hello.amae'),
                     ('examples/hello.amae', '--unknown')]:
            with self.subTest(args=args):
                result = self.call(*args)
                self.assertEqual(result.returncode, 64)
                self.assertIn('amae: usage:', result.stderr)

    def test_bare_options_anywhere(self):
        for args in [('--platform=bare', 'examples/hello.amae'),
                     ('examples/hello.amae', '--platform=bare')]:
            with self.subTest(args=args):
                obj = self.directory / 'hello.o'
                result = self.call('-o', obj, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                symbols = subprocess.check_output(['nm', str(obj)], text=True)
                self.assertRegex(symbols, r'\bT amae_program\b')
                self.assertNotRegex(symbols, r'\bT main\b')

    def test_environment_and_c_output(self):
        result = self.call('-c', 'examples/hello.amae', AMAE_PLATFORM='bare')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('const Program *amae_program(void)', result.stdout)
        self.assertNotIn('int main(', result.stdout)

    def test_every_unavailable_occurrence(self):
        source = self.directory / 'reject.amae'
        source.write_text('''written by "cli test"
soul ana
    hear world into input
    ask world "true" into answer
    listen to world "true"
    read file "input" into text
    write "value" to file "output"
    append "value" to file "output"
    hear world into input
end
''')
        result = self.call(source, '--platform=bare', '-c')
        self.assertEqual(result.returncode, 1, result.stderr)
        # hear world is allowed on bare: the board's serial line is the world
        constructs = [None, 'ask world', 'listen to world', 'read file',
                      'write ... to file', 'append ... to file', None]
        self.assertNotIn('hear world needs', result.stderr)
        for line, construct in enumerate(constructs, 3):
            if construct is None:
                continue
            self.assertIn(f'amae: line {line}: {construct} needs an operating system, '
                          'and the bare platform has none;\n'
                          'build it without --platform=bare, or pass values on the kernel '
                          'command line and read them with world "NAME"\n', result.stderr)
        self.assertEqual(result.stdout, '')

    def test_world_value_is_allowed(self):
        source = self.directory / 'env.amae'
        source.write_text('written by "cli test"\nsoul ana\n say world "NAME"\nend\n')
        result = self.call(source, '--platform=bare', '-o', self.directory / 'env.o')
        self.assertEqual(result.returncode, 0, result.stderr)
