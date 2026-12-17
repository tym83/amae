"""The compiler warns about variables it can see fading before they are read.

A variable fades when it is read 50 or more of the soul's steps after it was
last touched (docs/reference.md, "Memory"). The compiler counts the same
steps the runtime does, so every program here is also built and run: where
the compiler warns, the value has faded; where it does not, it has not.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))

HEAD = 'written by "fade test"\n\n'


def fillers(n, indent='    '):
    return ''.join(f'{indent}let filler = {k}\n' for k in range(n))


class FadeWarning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.env = dict(os.environ, AMAE_MEMORY=str(self.directory / 'memory'),
                        AMAE_HISTORY=str(self.directory / 'history'))
        for name in ('AMAE_PLATFORM', 'AMAE_FADE_WARNINGS'):
            self.env.pop(name, None)

    def build(self, body, **env):
        """Compile prog.amae; give back the warnings and the program."""
        source = self.directory / 'prog.amae'
        source.write_text(HEAD + body)
        program = self.directory / 'prog'
        result = subprocess.run([str(ROOT / 'bin/tc'), str(source), '-o', str(program)],
                                cwd=ROOT, env=dict(self.env, **env),
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr)
        warnings = [line for line in result.stderr.splitlines() if ': warning: ' in line]
        return warnings, program

    def run_program(self, program):
        result = subprocess.run([str(program)], cwd=self.directory, env=self.env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.split()

    def check(self, body, warned, said):
        warnings, program = self.build(body)
        if warned:
            self.assertEqual(len(warnings), 1, warnings)
        else:
            self.assertEqual(warnings, [])
        self.assertEqual(self.run_program(program), said)
        return warnings

    def test_straight_line_boundary(self):
        # `let x` is step 1; after n fillers `say x` is step n + 2, so it
        # reads x n + 1 steps after it was touched: 49 keeps it, 50 fades it.
        self.check('soul s\n    let x = 1999\n' + fillers(48) + '    say x\nend\n',
                   False, ['1999'])
        warnings = self.check('soul s\n    let x = 1999\n' + fillers(49) + '    say x\nend\n',
                              True, ['1990'])
        self.assertIn('amae: line 54 of prog.amae: warning: x is read at least 50 steps after '
                      'it was last touched, at line 4,', warnings[0])

    def test_a_ritual_is_one_step(self):
        ritual = 'ritual long\n' + fillers(30) + 'end\n\n'
        calls = '    perform long\n' * 20
        self.check(ritual + 'soul s\n    let x = 1999\n' + calls + fillers(28) + '    say x\nend\n',
                   False, ['1999'])
        self.check(ritual + 'soul s\n    let x = 1999\n' + calls + fillers(29) + '    say x\nend\n',
                   True, ['1990'])

    def test_parameters_are_set_before_the_first_step(self):
        # A parameter is set by the step that performs the ritual, one step
        # before the ritual's first instruction.
        ritual = 'ritual show x\n' + fillers(48) + '    say x\nend\n\n'
        self.check(ritual + 'soul s\n    perform show with 1999\nend\n', False, ['1999'])
        ritual = 'ritual show x\n' + fillers(49) + '    say x\nend\n\n'
        self.check(ritual + 'soul s\n    perform show with 1999\nend\n', True, ['1990'])

    def test_a_block_that_may_not_run(self):
        # The fewest steps pass when the block is passed by.
        self.check('soul s\n    let x = 1999\n    if runs > 100\n' + fillers(60, '        ')
                   + '    end\n    say x\nend\n', False, ['1999'])
        # Set at the end of a block that runs, it is fresh after it.
        self.check('soul s\n    let x = 1\n    if runs == 0\n' + fillers(60, '        ')
                   + '        x = 1999\n    end\n' + fillers(40) + '    say x\nend\n', False, ['1999'])

    def test_a_long_block_in_straight_line(self):
        self.check('soul s\n    let x = 1999\n    if runs == 0\n' + fillers(60, '        ')
                   + '        say x\n    end\nend\n', True, ['1990'])

    def test_a_loop_that_does_not_touch_it(self):
        loop = '    let i = 0\n    while i < 30\n        i = i + 1\n{}    end\n'
        warnings = self.check('soul s\n    let count = 7\n' + loop.format('') + '    say count\nend\n',
                              True, ['0'])
        self.assertIn('warning: count was last touched at line 4, before the loop at line 6, '
                      'which does not touch it', warnings[0])
        self.check('soul s\n    let count = 7\n' + loop.format('        recall count\n')
                   + '    say count\nend\n', False, ['7'])

    def test_the_loop_condition_touches_it(self):
        self.check('soul s\n    let limit = 30\n    let i = 0\n    while i < limit\n        i = i + 1\n'
                   '    end\n    say limit\nend\n', False, ['30'])

    def test_a_loop_passed_by(self):
        # The loop sits in a block that gives back: the read after the block
        # is reached only when the loop was not run.
        ritual = ('ritual pick x\n    let keep = 1999\n    if x > 0\n        let i = 0\n'
                  '        while i < 30\n            i = i + 1\n        end\n        give back i\n'
                  '    end\n    give back keep\nend\n\n')
        self.check(ritual + 'soul s\n    perform pick with 0 into v\n    say v\nend\n', False, ['1999'])

    def test_durable_and_bytes_never_fade(self):
        self.check('soul s\n    let x = 1999\n' + fillers(60) + '    say x\n    durable x = 1\nend\n',
                   False, ['1999'])
        self.check('soul s\n    let b = bytes 4\n    put u32 1999 at 0 in b\n' + fillers(60)
                   + '    say u32 0 of b\nend\n', False, ['1999'])

    def test_silenced(self):
        body = 'soul s\n    let x = 1999\n' + fillers(60) + '    say x\nend\n'
        warnings, _ = self.build(body, AMAE_FADE_WARNINGS='0')
        self.assertEqual(warnings, [])
        warnings, _ = self.build(body)
        self.assertEqual(len(warnings), 1)

    def test_c_output_is_the_same(self):
        source = self.directory / 'prog.amae'
        source.write_text(HEAD + 'soul s\n    let x = 1999\n' + fillers(60) + '    say x\nend\n')
        said = []
        for silenced in ('0', '1'):
            result = subprocess.run([str(ROOT / 'bin/tc'), str(source), '-c'], cwd=ROOT,
                                    env=dict(self.env, AMAE_FADE_WARNINGS=silenced),
                                    capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stderr)
            said.append(result.stdout)
        self.assertEqual(said[0], said[1])


    def test_own_sources_have_none(self):
        # The compiler and every library are compiled by programs that treat
        # any message on stderr as a failure (the operating system's kernel
        # build does), so Amae's own code must not trip its own warning.
        for name in ('bonds', 'kube', 'wasm'):
            with self.subTest(library=name):
                source = self.directory / 'prog.amae'
                source.write_text(HEAD + f'learn "{name}.amae"\n\nsoul s\n    say 1\nend\n')
                result = subprocess.run([str(ROOT / 'bin/tc'), str(source), '-c'], cwd=ROOT, env=self.env,
                                        capture_output=True, text=True, timeout=300)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([line for line in result.stderr.splitlines() if ': warning: ' in line], [])
        result = subprocess.run([str(ROOT / 'build' / 'tc-core')], stdin=open(ROOT / 'compiler.amae'),
                                cwd=ROOT, env=dict(self.env, AMAE_GIVE_HEART='1'),
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([line for line in result.stderr.splitlines() if ': warning: ' in line], [])


if __name__ == '__main__':
    unittest.main()
