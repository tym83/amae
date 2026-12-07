"""Render the same assembly as C global asm for legacy unity consumers."""
import json
from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[1]


def render():
    lines = ['/* Generated from jmp.S: keep assembly and unity builds identical. */']
    for line in (ROOT / 'runtime/lib/jmp.S').read_text().splitlines():
        if line.startswith('#'):
            if line.startswith('#define SYM'):
                line = line.replace('_##x', '"_" #x').replace('SYM(x) x', 'SYM(x) #x')
            lines.append(line)
        elif '/*' in line or line.lstrip().startswith('*'):
            lines.append(line)
        else:
            parts = re.split(r'SYM\((\w+)\)', line)
            expr = ' '.join('SYM(' + v + ')' if i % 2 else json.dumps(v) for i, v in enumerate(parts))
            lines.append('__asm__(' + expr + ' "\\n");')
    lines.extend(['', '__asm__(".text\\n");'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    (ROOT / 'runtime/lib/jmp-inline.h').write_text(render())
