"""Exercise the real slot allocator against a disjoint-byte ownership model."""
import ctypes
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class BareAllocator(unittest.TestCase):
    def test_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / 'alloc.so'
            subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2',
                            '-ffreestanding', '-fno-builtin', '-Werror',
                            str(ROOT / 'runtime/bare/alloc.c'),
                            str(ROOT / 'runtime/lib/mem.c'), '-o', str(lib)], check=True)
            api = ctypes.CDLL(str(lib))
            api.bare_alloc_init.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            api.pf_alloc.argtypes = [ctypes.c_size_t]
            api.pf_alloc.restype = ctypes.c_void_p
            api.pf_realloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            api.pf_realloc.restype = ctypes.c_void_p
            api.pf_free.argtypes = [ctypes.c_void_p]
            region = ctypes.create_string_buffer(65536)
            api.bare_alloc_init(region, len(region))
            model = {}
            rng = random.Random(0xA1AE)
            for step in range(20000):
                if model and rng.randrange(3):
                    old = rng.choice(list(model))
                    content = model[old]
                    self.assertEqual(ctypes.string_at(old, len(content)), content)
                    if rng.randrange(2):
                        api.pf_free(old)
                        del model[old]
                        continue
                    size = rng.randrange(1, 9000)
                    ptr = api.pf_realloc(old, size)
                    if not ptr:
                        self.assertEqual(ctypes.string_at(old, len(content)), content)
                        continue
                    self.assertEqual(ctypes.string_at(ptr, min(size, len(content))),
                                     content[:size])
                    del model[old]
                else:
                    size = rng.randrange(1, 9000)
                    ptr = api.pf_alloc(size)
                    if not ptr:
                        continue
                self.assertEqual(ptr % 16, 0)
                self.assertGreaterEqual(ptr, ctypes.addressof(region))
                self.assertLessEqual(ptr + size, ctypes.addressof(region) + len(region))
                for address, content in model.items():
                    self.assertTrue(ptr + size <= address or address + len(content) <= ptr,
                                    f'overlap at step {step}')
                    self.assertEqual(ctypes.string_at(address, len(content)), content)
                content = bytes([step % 251]) * size
                ctypes.memmove(ptr, content, size)
                model[ptr] = content
            for ptr in model:
                api.pf_free(ptr)
            # Exhaust the entire arena, then reclaim it as one block.
            ptr = api.pf_alloc(65504)
            self.assertIsNotNone(ptr)
            self.assertIsNone(api.pf_alloc(1))
            self.assertIsNone(api.pf_alloc(ctypes.c_size_t(-1).value))
            api.pf_free(ptr)
            self.assertIsNotNone(api.pf_alloc(65504))
