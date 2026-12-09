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
            for source in sorted((ROOT / 'runtime/core').glob('*.c')) + sorted((ROOT / 'runtime/lib').glob('*.c')):
                obj = Path(tmp) / (source.stem + '.o')
                subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2',
                                '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
                                '-Werror=implicit-function-declaration', '-c', str(source),
                                '-o', str(obj)], check=True)
                objects.append(obj)
            defined, core = set(), set()
            for obj in objects:
                output = subprocess.check_output(['nm', '--defined-only', str(obj)], text=True)
                names = {line.split()[-1] for line in output.splitlines() if len(line.split()) == 3}
                (core if obj.stem in ('runtime', 'elsewhere') else defined).update(names)
            for obj in objects:
                output = subprocess.check_output(['nm', '-u', str(obj)], text=True)
                # the core's two files may use each other; the library may not use the core
                allowed = defined | core if obj.stem in ('runtime', 'elsewhere') else defined
                for line in output.splitlines():
                    symbol = line.split()[-1]
                    self.assertTrue(symbol.startswith('pf_') or symbol in allowed,
                                    f'{obj.name} refers outside the platform/library boundary: {symbol}')
            for source in (ROOT / 'runtime/core').glob('*.c'):
                self.assertNotRegex(source.read_text(), re.compile(r'^\s*#\s*(?:if|ifdef|ifndef)\b', re.M))
                for header in re.findall(r'#include\s*[<"]([^>"]+)', source.read_text()):
                    self.assertTrue(header in ('stdint.h', 'stddef.h', 'stdarg.h', '../platform.h', '../core.h')
                                    or header.startswith('../lib/'), header)

    def test_complete_bare_image_symbols(self):
        subprocess.run(['nice', 'make', '-j4', 'all', 'build/bare/libamae.a',
                        'runtime/bare/kernel.o'], cwd=ROOT, check=True)
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / 'program.o'
            subprocess.run([str(ROOT / 'bin/tc'), '--platform=bare',
                            str(ROOT / 'examples/hello.amae'), '-o', str(obj)], cwd=ROOT, check=True)
            inputs = [ROOT / 'build/bare/libamae.a', ROOT / 'runtime/bare/kernel.o', obj]
            undefined = set()
            for path in inputs:
                output = subprocess.check_output(['nm', '-g', '-u', str(path)], text=True)
                for line in output.splitlines():
                    fields = line.split()
                    if len(fields) >= 2 and not line.endswith(':'):
                        undefined.add(fields[-1])
            image = Path(tmp) / 'program.elf'
            subprocess.run(['cc', '-nostdlib', '-static', '-no-pie', *map(str, inputs[1:]),
                            str(inputs[0]), '-T', str(ROOT / 'runtime/bare/kernel.ld'),
                            '-o', str(image)], check=True)
            output = subprocess.check_output(['nm', '-g', '--defined-only', str(image)], text=True)
            defined = {line.split()[-1] for line in output.splitlines() if len(line.split()) == 3}
            # the linker provides the GOT that per-instance (thread-local) state refers to
            undefined.discard('_GLOBAL_OFFSET_TABLE_')
            self.assertFalse(undefined - defined, f'unresolved image symbols: {sorted(undefined - defined)}')
            self.assertTrue({'memcpy', 'memset', 'memmove', 'memcmp'} <= defined)
            self.assertEqual(subprocess.check_output(['nm', '-u', str(image)]), b'')
