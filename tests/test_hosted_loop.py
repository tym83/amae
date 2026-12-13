#!/usr/bin/env python3
"""The hosted loop runs the rounds after it hands over a world line.

tests/hosted/loop.c builds runtime/hosted.c with a stand-in core whose only
soul waits to hear the world. A line is already on standard input when the
core first says every soul waits; the loop hands it over at its first look,
and must then run a round instead of sleeping. The old loop slept watching
standard input, whose line it had already taken, and never woke: the same
window in which test_amae.Parting timed out now and then.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
HERE = Path(__file__).resolve().parent


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which(os.environ.get('CC', 'cc')),
                     'needs Linux and a C compiler')
class HostedLoop(unittest.TestCase):
    def test_a_line_handed_over_while_every_soul_waits_runs_a_round(self):
        with tempfile.TemporaryDirectory() as tmp:
            loop = Path(tmp) / 'loop'
            # the loop of the tree under test, with the stand-in core next to this file
            source = Path(tmp) / 'loop.c'
            source.write_text((HERE / 'hosted' / 'loop.c').read_text().replace(
                '#include "../../runtime/hosted.c"', f'#include "{ROOT / "runtime" / "hosted.c"}"'))
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-D_POSIX_C_SOURCE=200809L',
                            '-D_DEFAULT_SOURCE', '-O2', f'-I{ROOT / "runtime"}', str(source), '-o', str(loop),
                            '-lm', '-lpthread'], check=True)
            read, write = os.pipe()
            os.write(write, b'a line\n')         # waiting before the loop first looks
            try:
                life = subprocess.run([str(loop)], stdin=read, capture_output=True, timeout=10)
            except subprocess.TimeoutExpired:
                self.fail('the loop slept with the line it had taken and never ran a round')
            finally:
                os.close(read)
                os.close(write)
            self.assertEqual(life.returncode, 0, life.stderr.decode())


if __name__ == '__main__':
    unittest.main()
