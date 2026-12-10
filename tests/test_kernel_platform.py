"""The constructs of the kernel platform (docs/design/kernel.md 6.5, 6.7;
rollout step 4) where a golden recording cannot show them: the compiler's
answer on each platform. tests/golden/kernel-placement records what they do
on hosted; make test-kernel shows them in the kernel.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CORE = ROOT / 'build' / 'tc-core'
PROGRAM = (ROOT / 'tests' / 'golden' / 'kernel-placement' / 'prog.amae').read_text()


def setUpModule():
    subprocess.run(['make', '-s', '-C', str(ROOT), 'build/tc-core'], check=True)


def compile_for(platform, source=PROGRAM):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, AMAE_PLATFORM=platform, AMAE_LIB=str(ROOT / 'lib'),
                   AMAE_MEMORY=tmp + '/memory.json', AMAE_HISTORY=tmp + '/history.json')
        return subprocess.run([str(CORE)], input=source, capture_output=True, text=True, env=env)


class Platforms(unittest.TestCase):
    def test_wasm_names_every_kernel_construct(self):
        r = compile_for('wasm')
        self.assertNotEqual(r.returncode, 0)
        for construct in ('interrupts needs', 'when interrupt needs', 'dma address needs'):
            self.assertIn(construct, r.stderr)

    def test_hosted_bare_and_kernel_compile_it(self):
        for platform in ('hosted', 'bare', 'kernel'):
            r = compile_for(platform)
            self.assertEqual(r.returncode, 0, platform + ': ' + r.stderr)

    def test_kernel_emits_the_program_entry(self):
        out = compile_for('kernel').stdout
        self.assertIn('amae_program', out)
        self.assertIn('.entry=1', out.replace(' ', ''))
        self.assertIn('.place=2', out.replace(' ', ''))

    def test_placement_is_a_number_of_a_processor(self):
        r = compile_for('hosted', 'written by "tests"\nsoul a is on cpu x\n    say 1\nend\n')
        self.assertNotEqual(r.returncode, 0)

    def test_tc_knows_the_kernel_platform(self):
        r = subprocess.run([str(ROOT / 'bin' / 'tc'), '--help'], capture_output=True, text=True)
        self.assertIn('kernel', r.stdout)


if __name__ == '__main__':
    unittest.main()
