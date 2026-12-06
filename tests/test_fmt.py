"""Every runtime format string becomes a libc comparison, including truncation."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CONVERSION = re.compile(r'%(?:0?[0-9]*)(?:\.(?:\*|[0-9]+))?(?:ll|l|z)?[sdixugc%]')


class Formatter(unittest.TestCase):
    def test_source_formats(self):
        formats = set()
        for source in (ROOT / 'runtime').rglob('*.c'):
            for literal in re.findall(r'"(?:[^"\\]|\\.)*"', source.read_text()):
                if CONVERSION.search(literal):
                    formats.add(literal)
        self.assertGreater(len(formats), 25)
        calls = []
        for literal in sorted(formats):
            args = []
            for match in CONVERSION.finditer(literal):
                spec = match.group()
                if spec == '%%':
                    continue
                if '.*' in spec:
                    args.append('3')
                if spec.endswith('s'):
                    args.append('"sample text"')
                elif spec.endswith('g'):
                    args.append('1.2345678901234567e21')
                elif spec.endswith('c'):
                    args.append("'Q'")
                elif 'll' in spec:
                    args.append('-9223372036854775807LL')
                elif 'z' in spec:
                    args.append('(size_t)123456789')
                elif 'l' in spec:
                    args.append('(long)-123456789')
                elif spec.endswith(('x', 'u')):
                    args.append('0x89abcdefU')
                else:
                    args.append('-12345')
            suffix = ', ' + ', '.join(args) if args else ''
            calls.append(f'''{{ char a[4096], b[4096];
                for (size_t cap = 0; cap <= sizeof a; cap = cap == 0 ? 1 : cap == 1 ? 4 : cap == 4 ? sizeof a : sizeof a + 1) {{
                    memset(a, 0x5a, sizeof a); memset(b, 0x5a, sizeof b);
                    int x = amae_snprintf(a, cap, {literal}{suffix});
                    int y = snprintf(b, cap, {literal}{suffix});
                    if (x != y || memcmp(a, b, sizeof a)) {{ fprintf(stderr, "format case {len(calls)} failed\\n"); return 1; }}
                }}
            }}''')
        source = '''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fmt.h"
void *pf_alloc(size_t n) { return malloc(n); }
void pf_free(void *p) { free(p); }
void pf_write(int stream, const char *s, size_t n) { (void)stream; (void)s; (void)n; }
_Noreturn void pf_exit(int code) { exit(code); }
int main(void) {
''' + '\n'.join(calls) + '\nreturn 0; }\n'
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'fmt.c'; c.write_text(source)
            exe = Path(tmp) / 'fmt'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-fno-builtin',
                            '-I' + str(ROOT / 'runtime/lib'), str(c),
                            *map(str, (ROOT / 'runtime/lib').glob('*.c')),
                            '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
        print(f'formatter: {len(formats)} source formats x 4 capacities agree with libc')
