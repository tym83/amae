"""A list put into itself holds the list as it was (docs/design/no-copy.md).

The copying runtime grew the list before it copied the value, so the copy held
one item more than the list had, read from the grown array; the injection test
compares with that runtime, so this case lives here and not in tests/golden.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
PROGRAM = '''written by "tests"

soul keeper
    durable x = [1, [2]]
    put x into x
    x[2][1] = 20
    say json of x
    durable z = [1, 2]
    z[1] = z
    z[1][2] = 99
    say json of z
    durable m = {"a": 1}
    m["self"] = m
    m["self"]["a"] = 2
    say json of m
end
'''
EXPECTED = '[1, [20], [1, [2]]]\n[[1, 99], 2]\n{"a": 1, "self": {"a": 2}}\n'


class SharedValues(unittest.TestCase):
    def test_a_value_put_into_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, binary = Path(tmp) / 'self.amae', Path(tmp) / 'self'
            source.write_text(PROGRAM)
            env = dict(os.environ, AMAE_MEMORY=str(Path(tmp) / 'memory.json'),
                       AMAE_HISTORY=str(Path(tmp) / 'history.json'))
            subprocess.run([str(ROOT / 'bin/tc'), str(source), '-o', str(binary)], check=True, env=env,
                           capture_output=True)
            r = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, EXPECTED)


if __name__ == '__main__':
    unittest.main()
