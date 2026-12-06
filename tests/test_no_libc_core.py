"""The freestanding boundary is checked on objects, not source call names."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class FreestandingCore(unittest.TestCase):
    def test_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            objects = []
            for source in sorted((ROOT / 'runtime/core').glob('*.c')) + sorted((ROOT / 'runtime/lib').glob('*.c')) + [ROOT / 'runtime/lib/jmp.S']:
                obj = Path(tmp) / (source.stem + '.o')
                subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2',
                                '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
                                '-Werror=implicit-function-declaration', '-c', str(source),
                                '-o', str(obj)], check=True)
                objects.append(obj)
            defined = set()
            for obj in objects:
                if obj.stem != 'runtime':
                    output = subprocess.check_output(['nm', '--defined-only', str(obj)], text=True)
                    defined.update(line.split()[-1] for line in output.splitlines() if len(line.split()) == 3)
            for obj in objects:
                output = subprocess.check_output(['nm', '-u', str(obj)], text=True)
                for line in output.splitlines():
                    symbol = line.split()[-1]
                    self.assertTrue(symbol.startswith('pf_') or symbol in defined,
                                    f'{obj.name} refers outside the platform/library boundary: {symbol}')
            for source in (ROOT / 'runtime/core').glob('*.c'):
                self.assertNotRegex(source.read_text(), re.compile(r'^\s*#\s*(?:if|ifdef|ifndef)\b', re.M))
                for header in re.findall(r'#include\s*[<"]([^>"]+)', source.read_text()):
                    self.assertTrue(header in ('stdint.h', 'stddef.h', 'stdarg.h', '../platform.h')
                                    or header.startswith('../lib/'), header)

    def test_unity_assembly_matches(self):
        import sys
        sys.path.insert(0, str(ROOT / 'tools'))
        import gen_jmp
        self.assertEqual((ROOT / 'runtime/lib/jmp-inline.h').read_text(), gen_jmp.render())
