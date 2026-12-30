"""Love stops growing at 10^15 instead of overflowing 64 bits.

Every stretch of close steps adds 1 + love / 5 to the love between two souls,
so love multiplies. A pair that keeps talking reaches 10^15 after about six
thousand answered words; before the ceiling, love passed 2^63 a little later,
turned negative, and the pair's words began to wait for their distance again.

The program is not a golden recording: reaching the ceiling takes some thirty
thousand rounds, and the wasm harness, which takes a snapshot every seven
rounds and alternates engines, cannot run that many calls in its time limit.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_amae import ROOT, run, setUpModule  # noqa: E402,F401 -- setUpModule is imported so unittest builds the compiler and runtime for this module too

CEILING = 10 ** 15


class LoveCeiling(unittest.TestCase):
    def test_love_stops_at_the_ceiling(self):
        with open(os.path.join(ROOT, "tests", "love", "ceiling.amae")) as f:
            life = run(f.read(), timeout=120)
        self.assertEqual(life.code, 0, life.err)
        loves = [int(line.split("love ")[1].split(",")[0]) for line in life.lines]
        self.assertEqual(loves[:6], [0, 1328, 545788, 268650947, 110196931115, 45201268167710])
        self.assertEqual(loves[6:], [CEILING] * 4)
        self.assertTrue(all(line.endswith("love") or "last word" in line for line in life.lines[1:]))
        self.assertTrue(life.lines[-1].endswith("last word 9000"))
        self.assertEqual(life.feelings[("ada", "ben")]["bond"], "romantic love")


if __name__ == "__main__":
    unittest.main()
