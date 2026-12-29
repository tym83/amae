"""Exclusions are justified by language constructs, never golden output."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
GOLDEN = Path(os.environ.get('AMAE_GOLDEN_ROOT', ROOT / 'tests/golden'))
CONSTRUCTS = re.compile(r'^\s*(hear\s+world|ask\s+world|listen\s+to\s+world|read\s+file|(?:write|append)\b.*\bto\s+file)\b', re.M)


def exclusions():
    return {line.strip() for line in (ROOT / 'tests/excluded').read_text().splitlines()
            if line.strip() and not line.startswith('#')}


def world_only():
    """The excluded programs whose only operating-system construct is `hear
    world`, which bare and wasm allow when the board or the host feeds the
    world; the golden harnesses of bare and wasm do not feed it."""
    names = set()
    for name in exclusions():
        text = (GOLDEN / name / 'prog.amae').read_text()
        for learned in re.findall(r'^learn "([^"]+)"', text, re.M):
            text += (ROOT / 'lib' / learned).read_text()
        found = {re.sub(r'\s+', ' ', m.group(1)) for m in CONSTRUCTS.finditer(text)}
        if found == {'hear world'}:
            names.add(name)
    return names


class BareRejections(unittest.TestCase):
    def test_exclusions(self):
        excluded = exclusions()
        all_cases = {p.parent.name for p in GOLDEN.glob('*/prog.amae')}
        self.assertTrue(excluded <= all_cases)
        limits = json.loads((ROOT / 'tests/limits.json').read_text())
        self.assertGreaterEqual(len(all_cases - excluded), limits['bare_eligible_min'])
        for name in sorted(excluded):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / 'prog.amae'
                source.write_bytes((GOLDEN / name / 'prog.amae').read_bytes())
                self.assertRegex(source.read_text(), CONSTRUCTS)
                result = subprocess.run([str(ROOT / 'bin/tc'), '--platform=bare', '-c', str(source)],
                                        capture_output=True, text=True,
                                        env=dict(os.environ, AMAE_MEMORY=tmp + '/memory', AMAE_HISTORY=tmp + '/history'))
                if name in world_only():
                    # bare hears the world on its serial line; tests/test_world_platforms.py runs these
                    self.assertEqual(result.returncode, 0, result.stderr)
                    continue
                self.assertEqual(result.returncode, 1)
                self.assertRegex(result.stderr, r'amae: line [0-9]+(?: of [^:]+)?: (?:hear world|ask world|listen to world|read file|write \.\.\. to file|append \.\.\. to file) needs an operating system, and the bare platform has none;\n'
                                 r'build it without --platform=bare, or pass values on the kernel command line and read them with world "NAME"\n')
        print(f'bare exclusions: {len(all_cases - excluded)} eligible, {len(excluded)} excluded')

    def test_world_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'env.amae'
            source.write_text('written by "bare test"\nsoul ana\n say world "NAME"\nend\n')
            result = subprocess.run([str(ROOT / 'bin/tc'), '--platform=bare', str(source), '-o', tmp + '/env.o'],
                                    capture_output=True, env=dict(os.environ, AMAE_MEMORY=tmp + '/memory', AMAE_HISTORY=tmp + '/history'))
            self.assertEqual(result.returncode, 0, result.stderr)
