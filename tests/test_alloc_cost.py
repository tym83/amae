"""The cost of an allocation must not grow with the number of live blocks.

runtime/bare/alloc.c, which runtime/wasm/alloc.c includes, is built with
AMAE_ALLOC_STEPS and driven by tests/alloc/cost.c with 10 and with 10,000
live blocks. The blocks and size classes an allocation looks at, and the time
of an allocation and a free, must stay about the same; the first-fit walk this
allocator replaced looked at every block of the heap, live ones included.
"""
import ctypes
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
FEW, MANY = 10, 10000
# the steps per allocation may differ by a few for the holes the heap has
STEP_SLACK = 4.0
# the time per pair may grow by a cache miss or two, never by a walk
TIME_RATIO = 4.0


def measure(binary, live):
    out = subprocess.run([str(binary), str(live), '200000'], capture_output=True, text=True,
                         check=True, timeout=300).stdout.split()
    return float(out[1]), float(out[2])


class AllocationCost(unittest.TestCase):
    def test_cost_does_not_grow_with_live_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / 'cost'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-DAMAE_ALLOC_STEPS',
                            '-I' + str(ROOT / 'runtime'), str(ROOT / 'tests/alloc/cost.c'),
                            str(ROOT / 'runtime/bare/alloc.c'), str(ROOT / 'runtime/lib/mem.c'),
                            '-o', str(binary)], check=True)
            few_steps, few_ns = measure(binary, FEW)
            many_steps, many_ns = measure(binary, MANY)
            print(f'\nallocation cost: {FEW} live blocks {few_steps:.2f} steps {few_ns:.1f} ns, '
                  f'{MANY} live blocks {many_steps:.2f} steps {many_ns:.1f} ns')
            self.assertLessEqual(many_steps, few_steps + STEP_SLACK,
                                 f'an allocation looks at {many_steps} blocks with {MANY} live, '
                                 f'{few_steps} with {FEW}')
            self.assertLessEqual(many_ns, few_ns * TIME_RATIO,
                                 f'an allocation and a free take {many_ns:.1f} ns with {MANY} live blocks, '
                                 f'{few_ns:.1f} ns with {FEW}')

    def test_same_calls_same_addresses(self):
        """The same calls in the same order give the same offsets in the region."""
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / 'alloc.so'
            subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2', '-ffreestanding',
                            '-fno-builtin', '-Werror', str(ROOT / 'runtime/bare/alloc.c'),
                            str(ROOT / 'runtime/lib/mem.c'), '-o', str(lib)], check=True)
            api = ctypes.CDLL(str(lib))
            api.bare_alloc_init.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            api.pf_alloc.argtypes = [ctypes.c_size_t]
            api.pf_alloc.restype = ctypes.c_void_p
            api.pf_realloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            api.pf_realloc.restype = ctypes.c_void_p
            api.pf_free.argtypes = [ctypes.c_void_p]
            regions = [ctypes.create_string_buffer(1 << 18) for _ in range(2)]
            runs = []
            for region in regions:
                api.bare_alloc_init(region, len(region))
                base = (ctypes.addressof(region) + 15) & ~15
                rng = random.Random(0x5EED)
                live, offsets = [], []
                for _ in range(5000):
                    what = rng.randrange(4)
                    if live and what == 0:
                        api.pf_free(live.pop(rng.randrange(len(live))))
                        continue
                    if live and what == 1:
                        at = rng.randrange(len(live))
                        p = api.pf_realloc(live[at], rng.randrange(1, 3000))
                        if p:
                            live[at] = p
                        offsets.append(p - base if p else None)
                        continue
                    p = api.pf_alloc(rng.randrange(1, 3000))
                    if p:
                        live.append(p)
                    offsets.append(p - base if p else None)
                runs.append(offsets)
            self.assertEqual(runs[0], runs[1])


if __name__ == '__main__':
    unittest.main()
