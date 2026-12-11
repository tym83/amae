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
            # assembly (the kernel layer's _start, stubs and inline asm)
            # names registers and operands such as %cr0, %ds and %0, which
            # are not conversions
            text = re.sub(r'(?s)__asm__\s*(?:volatile\s*)?\(.*?\);', '', source.read_text())
            for literal in re.findall(r'"(?:[^"\\]|\\.)*"', text):
                if CONVERSION.search(literal):
                    formats.add(literal)
        self.assertGreater(len(formats), 25)
        source_count = len(formats)
        # Decimal text currently bypasses printf in the core; still exercise
        # the formatter's supported %g paths rather than leaving them idle.
        formats.update(('"%g"', '"%.*g"'))
        calls = []
        for literal in sorted(formats):
            args = []
            for match in CONVERSION.finditer(literal):
                spec = match.group()
                if spec == '%%':
                    continue
                if '.*' in spec:
                    args.append('precision')
                if spec.endswith('s'):
                    args.append('"sample text"')
                elif spec.endswith('g'):
                    args.append('values[value_index]')
                elif spec.endswith('c'):
                    args.append("'Q'")
                elif 'll' in spec:
                    args.append('(long long)integers[value_index % integer_count]')
                elif 'z' in spec:
                    args.append('(size_t)integers[value_index % integer_count]')
                elif 'l' in spec:
                    args.append('(long)integers[value_index % integer_count]')
                elif spec.endswith(('x', 'u')):
                    args.append('(unsigned)integers[value_index % integer_count]')
                else:
                    args.append('(int)integers[value_index % integer_count]')
            suffix = ', ' + ', '.join(args) if args else ''
            count = 'value_count' if any(m.group().endswith('g') for m in CONVERSION.finditer(literal)) else 'integer_count'
            calls.append(f'''for (size_t value_index = 0; value_index < {count}; value_index++)
              for (int precision = 0; precision <= 17; precision++) {{ char a[4096], b[4096];
                for (size_t cap = 0; cap <= sizeof a; cap = cap == 0 ? 1 : cap == 1 ? 4 : cap == 4 ? sizeof a : sizeof a + 1) {{
                    memset(a, 0x5a, sizeof a); memset(b, 0x5a, sizeof b);
                    int x = amae_snprintf(a, cap, {literal}{suffix});
                    int y = reference_format(b, cap, {literal}{suffix});
                    if (x != y || memcmp(a, b, sizeof a)) {{ fprintf(stderr, "format case {len(calls)} failed: value=%a precision=%d cap=%zu\\n", values[value_index], precision, cap); return 1; }}
                }}
            }}''')
        source = '''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <limits.h>
#include <float.h>
#include <math.h>
#include "fmt.h"
void *pf_alloc(size_t n) { return malloc(n); }
void pf_free(void *p) { free(p); }
void pf_write(int stream, const char *s, size_t n) { (void)stream; (void)s; (void)n; }
_Noreturn void pf_out_of_memory(void) { exit(1); }
int reference_format(char *, size_t, const char *, ...);
int main(void) {
    double values[4096] = {0.0, -0.0, 0x1p-1074, -0x1p-1074,
        0x0.fffffffffffffp-1022, -0x0.fffffffffffffp-1022,
        DBL_MIN, -DBL_MIN, DBL_MAX, -DBL_MAX, INFINITY, -INFINITY, NAN,
        0x1p53-1, 0x1p53, 0x1p53+2, 0x1p63, -0x1p63};
    size_t value_count = 18;
    /* Every decimal exponent includes the %g switches at -4 and precision,
       and the requested 1e15/16/17/21 boundaries, on both sides and signs. */
    for (int e = -324; e <= 308; e++) {
        char text[32]; snprintf(text, sizeof text, "1e%d", e);
        double d = strtod(text, NULL);
        values[value_count++] = d; values[value_count++] = -d;
        values[value_count++] = nextafter(d, INFINITY);
        values[value_count++] = -nextafter(d, INFINITY);
        values[value_count++] = nextafter(d, 0);
        values[value_count++] = -nextafter(d, 0);
    }
    int64_t integers[] = {0, 1, -1, INT_MIN, INT_MAX, UINT_MAX,
        INT64_C(9007199254740991), INT64_C(9007199254740992),
        INT64_C(9007199254740993), -INT64_C(9007199254740993),
        INT64_MIN, INT64_MAX};
    size_t integer_count = sizeof integers / sizeof *integers;

''' + '\n'.join(calls) + '\nreturn 0; }\n'
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'fmt.c'; c.write_text(source)
            ref = Path(tmp) / 'reference.c'
            ref.write_text('#include <stdio.h>\n#include <stdarg.h>\nint reference_format(char *s, size_t n, const char *f, ...) { va_list ap; va_start(ap, f); int r=vsnprintf(s,n,f,ap); va_end(ap); return r; }\n')
            exe = Path(tmp) / 'fmt'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-fno-builtin',
                            '-I' + str(ROOT / 'runtime/lib'), str(c), str(ref),
                            *map(str, (ROOT / 'runtime/lib').glob('*.c')),
                            '-lm', '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
        print(f'formatter: {source_count} source formats + 2 decimal formats; 3816 double boundaries, 12 integer boundaries, 18 precisions x 4 capacities agree with libc')
