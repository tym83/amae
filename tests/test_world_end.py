#!/usr/bin/env python3
"""The end of standard input wakes a soul that waits to hear the world.

A hosted program reads standard input as a world source. When the source
ended between the moment the core said every soul waits and the platform's
first look at its sources, the runtime marked it closed without running a
round, then slept with nothing left to wake it: the program waited forever.
test_amae.Parting met this as a timeout now and then, because it closes the
operator's input right after reading its last answer, as this test does.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))

PROGRAM = '''written by "test"

soul reader
    hear world into line
    while line != 0
        say "got " + line
        # a little work after the answer, as an operator finishes its tick,
        # so the input ends while the soul is busy and before it waits again
        durable i = 0
        while i < number of word 2 of line
            i = i + 1
        end
        hear world into line
    end
    say "the end"
end
'''

RUNS = int(os.environ.get('AMAE_WORLD_END_RUNS', '300'))


class WorldEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        source = Path(cls.tmp.name) / 'reader.amae'
        source.write_text(PROGRAM)
        cls.program = Path(cls.tmp.name) / 'reader'
        subprocess.run([str(ROOT / 'bin' / 'tc'), str(source), '-o', str(cls.program)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_once(self, k):
        env = dict(os.environ, AMAE_HISTORY=str(Path(self.tmp.name) / 'history.json'))
        life = subprocess.Popen([str(self.program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env,
                                start_new_session=True)
        try:
            life.stdin.write(f'line {k % 400}\n')
            life.stdin.flush()
            self.assertEqual(life.stdout.readline().strip(), f'got line {k % 400}')
            # close at once, while the program has just gone back to waiting
            life.stdin.close()
            try:
                life.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.fail(f'run {k}: the program did not end after its input ended')
            self.assertEqual(life.stdout.read().strip(), 'the end')
            self.assertEqual(life.returncode, 0)
        finally:
            if life.poll() is None:
                os.killpg(life.pid, 9)
                life.wait()

    def test_the_end_of_input_ends_the_program(self):
        for k in range(RUNS):
            self.run_once(k)


if __name__ == '__main__':
    unittest.main()
