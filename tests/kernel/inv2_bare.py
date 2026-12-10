#!/usr/bin/env python3
"""Invariant 2 of the operating system on a bare image of this tree.

docs/design/kernel.md (6.2, rollout step 1): the checker of
tym83/self-modifying-os runs on the bare image of PR 1 from the first step,
so that a false positive in the core (a C structure with a field at offset
0x300, a constant that looks like a LAPIC address) shows up long before the
relations kernel links the same core.

The bare image is the Multiboot test kernel of freestanding.md, which owns
the whole machine: it programs the local APIC and its timer itself and has
no .handoff section, so the checker rejects it. This script runs the
checker unchanged, attributes every reported address to the object it was
linked from (the linker map), and fails when any problem lies outside the
test kernel: in runtime/core, runtime/lib or the compiled program. Problems
without an address must be exactly the missing .handoff section. The test
kernel's own problems are counted, and there must be some, so a checker
that silently checks nothing cannot pass.

    inv2_bare.py --checker OS/tools/check-inv2.sh --map image.map --bare-sources runtime/bare image.elf
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys

SECTION = re.compile(r'^ (\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S.*)$')
SECTION_NAME = re.compile(r'^ (\.\S+)\s*$')
CONTINUED = re.compile(r'^\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S.*)$')
ADDRESS = re.compile(r'(\.[A-Za-z0-9_.]+)\+0x([0-9a-f]+)')
# Problems of the whole image that only a joining kernel avoids.
IMAGE_LEVEL = {'no single .handoff section'}


def input_sections(map_text):
    """(start, end, file) of every input section the linker placed."""
    out = []
    pending = None
    for line in map_text.splitlines():
        m = SECTION.match(line)
        if m:
            start, size = int(m.group(2), 16), int(m.group(3), 16)
            if size:
                out.append((start, start + size, m.group(4).strip()))
            pending = None
            continue
        m = SECTION_NAME.match(line)
        if m:
            pending = m.group(1)
            continue
        m = CONTINUED.match(line)
        if m and pending:
            start, size = int(m.group(1), 16), int(m.group(2), 16)
            if size:
                out.append((start, start + size, m.group(3).strip()))
        pending = None
    return sorted(out)


def owner(sections, address):
    for start, end, name in sections:
        if start <= address < end:
            return name
    return None


def test_kernel(name, bare_members):
    """Whether an input file belongs to the Multiboot test kernel (runtime/bare)."""
    if name.endswith('runtime/bare/kernel.o'):
        return True
    m = re.search(r'\(([^)]+)\.o\)$', name)
    return bool(m) and m.group(1) in bare_members


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--checker', required=True)
    parser.add_argument('--map', required=True, type=Path)
    parser.add_argument('--bare-sources', required=True, type=Path)
    parser.add_argument('image')
    args = parser.parse_args()
    bare_members = {p.stem for p in args.bare_sources.glob('*.c')} | {p.stem for p in args.bare_sources.glob('*.S')}
    sections = input_sections(args.map.read_text())
    result = subprocess.run(['sh', args.checker, args.image], capture_output=True, text=True)
    lines = result.stdout.splitlines()
    if not lines or not lines[0].startswith('inv2 '):
        print(result.stdout + result.stderr, file=sys.stderr)
        raise SystemExit('inv2: the checker did not report on the image')
    problems = [line.strip() for line in lines[1:] if line.strip()]
    if lines[0].startswith('inv2 ok'):
        raise SystemExit('inv2: the checker passed the bare test kernel, which programs the local APIC itself; '
                         'it cannot have looked at the image')
    kernel, core, image = [], [], []
    for problem in problems:
        m = ADDRESS.search(problem)
        if not m:
            (image if problem in IMAGE_LEVEL else core).append(problem)
            continue
        name = owner(sections, int(m.group(2), 16))
        if name and test_kernel(name, bare_members):
            kernel.append(problem)
        else:
            core.append(f'{problem} (in {name or "no input section"})')
    if image != sorted(IMAGE_LEVEL):
        core += [f'expected image-level problem missing: {p}' for p in sorted(IMAGE_LEVEL - set(image))]
    if not kernel:
        core.append('no problem in the test kernel: the attribution or the checker is broken')
    for problem in core:
        print('inv2 FAIL outside the test kernel:', problem)
    print(f'inv2 {args.image}: {len(kernel)} problems in the bare test kernel (expected: it owns the APIC), '
          f'{len(image)} of the whole image (no .handoff), {len(core)} in the core, the libraries or the program')
    return 1 if core else 0


if __name__ == '__main__':
    sys.exit(main())
