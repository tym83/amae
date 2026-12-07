"""The numeric oracle must detect a deliberately introduced one-ulp error."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class NumericMutation(unittest.TestCase):
    def test_one_ulp_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            mutant = Path(tmp) / 'num.c'
            source = (ROOT / 'runtime/lib/num.c').read_text()
            original = '(q & UINT64_C(0xfffffffffffff))'
            self.assertEqual(source.count(original), 1)
            mutant.write_text(source.replace(original, '((q ^ 1) & UINT64_C(0xfffffffffffff))'))
            exe = Path(tmp) / 'numcheck-mutant'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-ffreestanding',
                            '-fno-builtin', '-I' + str(ROOT / 'runtime/lib'),
                            str(ROOT / 'tests/num/check.c'), str(ROOT / 'tests/num/reference.c'),
                            str(mutant), str(ROOT / 'runtime/lib/mem.c'), '-lm', '-o', str(exe)], check=True)
            result = subprocess.run([str(exe), '0'], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('mismatch', result.stderr)
