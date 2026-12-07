"""Every third-party action in the workflows is pinned by a full commit SHA."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USES = re.compile(r'^\s*-?\s*uses:\s*([^\s#]+)', re.M)


class ActionPins(unittest.TestCase):
    def test_pins_are_full_shas(self):
        bad = []
        for wf in sorted((ROOT / '.github' / 'workflows').glob('*.yml')):
            for ref in USES.findall(wf.read_text()):
                if ref.startswith('./'):
                    continue
                _, _, pin = ref.partition('@')
                if not re.fullmatch(r'[0-9a-f]{40}', pin):
                    bad.append(f'{wf.name}: {ref}')
        self.assertEqual(bad, [], 'actions must be pinned by a 40-character commit SHA')


if __name__ == '__main__':
    unittest.main()
