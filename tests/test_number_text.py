"""The rule by which numbers are said (docs/reference.md, Values): no two
unequal numbers look alike. tests/num/unique.c checks the formatter of
runtime/lib/num.c on random, whole-valued and near-whole decimals."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class NumberText(unittest.TestCase):
    def test_unequal_numbers_never_look_alike(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'unique'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-ffreestanding', '-fno-builtin',
                            '-I' + str(ROOT / 'runtime/lib'), str(ROOT / 'tests/num/unique.c'),
                            str(ROOT / 'runtime/lib/num.c'), str(ROOT / 'runtime/lib/mem.c'), '-lm', '-o', str(exe)],
                           check=True)
            result = subprocess.run([str(exe), '300000'], capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stderr)
        print(result.stdout, end='')


if __name__ == '__main__':
    unittest.main()
