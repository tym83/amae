"""Liveness stamping belongs to the soul, including sends inside rituals."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class HeartDuty(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['nice', 'make', '-j4', 'build/tc-core'], cwd=ROOT, check=True)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name)
        # Keep the real runtime and hosted platform; replace only its no-op
        # pf_beat so the observable count tests the send path, not generated C.
        includes = ['lib/mem.c', 'lib/num.c', 'lib/fmt.c', 'core/runtime.c', 'core/elsewhere.c']
        code = ''.join(f'#include "{ROOT / "runtime" / name}"\n' for name in includes)
        code += '#define pf_beat unused_hosted_beat\n'
        code += f'#include "{ROOT / "runtime/hosted.c"}"\n'
        code += '#undef pf_beat\nvoid pf_beat(void) { puts("STAMP"); }\n'
        (cls.work / 'runtime.c').write_text(code)
        cls.flags = ['-std=c11', '-D_POSIX_C_SOURCE=200809L', '-D_DEFAULT_SOURCE', '-O1', '-w',
                     '-I' + str(ROOT / 'runtime')]
        subprocess.run(['cc', *cls.flags, '-c', str(cls.work / 'runtime.c'), '-o',
                        str(cls.work / 'runtime.o')], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def compile(self, source):
        env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=str(self.work / 'memory'),
                   AMAE_HISTORY=str(self.work / 'history'))
        return subprocess.run([str(ROOT / 'build/tc-core')], input=source, text=True,
                              capture_output=True, env=env)

    def test_names_declaration_and_ritual(self):
        for name, declaration, expected in [('heart', '', 1), ('heartbeat', '', 1),
                                             ('pulse', ' is heart', 1),
                                             ('pulse', ' is heart on cpu 0', 1), ('pulse', '', 0)]:
            with self.subTest(name=name, declaration=declaration):
                source = f'''written by "test"
soul {name}{declaration}
    meet sink
    perform post
end
ritual post
    send sink 1
end
soul sink
    meet {name}
    receive from {name} into value
    say value
end
'''
                compiled = self.compile(source)
                self.assertEqual(compiled.returncode, 0, compiled.stderr)
                (self.work / 'prog.c').write_text(compiled.stdout)
                subprocess.run(['cc', *self.flags, str(self.work / 'prog.c'), str(self.work / 'runtime.o'),
                                '-lm', '-o', str(self.work / 'prog')], check=True)
                result = subprocess.run([str(self.work / 'prog')], cwd=self.work, text=True,
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.count('STAMP\n'), expected, result.stdout)
                self.assertIn('1\n', result.stdout)

    def test_only_souls_declare_the_duty(self):
        result = self.compile('written by "test"\nritual pulse is heart\nend\nsoul a\nend\n')
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
