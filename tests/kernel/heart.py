#!/usr/bin/env python3
"""Pod QEMU regression: the implicit heart name keeps the beat moving."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    source = ROOT / 'build/kernel/heart-name.amae'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text((ROOT / 'kernel/relations.amae').read_text().replace('soul heart is heart', 'soul heart'))
    subprocess.run(['nice', 'make', '-j4', 'kernel', 'PROG=' + str(source)], cwd=ROOT, check=True)
    result = subprocess.run([sys.executable, 'tests/kernel/join.py', str(source.with_suffix('.elf'))], cwd=ROOT)
    logs = [(ROOT / f'build/kernel/join/com{n}.log').read_text() for n in (1, 2, 3)]
    beats = [int(n) for n in re.findall(r'^HB kernel=relations .*?beat=(\d+)', logs[2], re.M)]
    moving = len(beats) >= 2 and beats[-1] > beats[0] and beats[-1] >= 20
    quiet = all(not re.search(r'^SILENT ', log, re.M) for log in logs)
    print(f'{"PASS" if moving else "FAIL"} heart beat moves: {beats[:2]} ... {beats[-2:]}')
    print(f'{"PASS" if quiet else "FAIL"} no SILENT on any peer')
    print(f'heart: {int(moving) + int(quiet)} passed, {2 - int(moving) - int(quiet)} failed')
    return 0 if result.returncode == 0 and moving and quiet else 1


if __name__ == '__main__':
    sys.exit(main())
