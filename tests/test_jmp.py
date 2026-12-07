"""Non-local return, stack restoration and preserved register state on both ABIs."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
SOURCE = r'''
#include "jmp.h"
#include <stdint.h>
static amae_jmp_buf outer, inner;
static volatile int visited;
__attribute__((noinline)) static void descend(int depth, int value) {
    volatile uint64_t stack[64];
    for (int i = 0; i < 64; i++) stack[i] = (uint64_t)depth + i;
    if (depth) descend(depth - 1, value);
    visited++;
    amae_longjmp(inner, value);
    (void)stack;
}
__attribute__((noinline)) static int attempt(int value) {
    volatile uint64_t guard[64];
    for (int i = 0; i < 64; i++) guard[i] = 0x12340000u + i;
    int result = amae_setjmp(inner);
    if (!result) descend(20, value);
    for (int i = 0; i < 64; i++) if (guard[i] != 0x12340000u + i) return -1;
    return result;
}
int main(void) {
    int result = amae_setjmp(outer);
    if (result) return result == 43 && visited == 2 ? 0 : 1;
    if (attempt(0) != 1 || attempt(42) != 42) return 2;
    amae_longjmp(outer, 43);
}
'''


class NonlocalReturn(unittest.TestCase):
    def check_abi(self, compiler, runner):
        with tempfile.TemporaryDirectory() as tmp:
            source, exe = Path(tmp) / 'jmp.c', Path(tmp) / 'jmp'
            source.write_text(SOURCE)
            subprocess.run([compiler, '-O2', '-static', '-fno-stack-protector',
                            '-I' + str(ROOT / 'runtime/lib'), str(source),
                            str(ROOT / 'runtime/lib/jmp.S'), '-o', str(exe)], check=True)
            subprocess.run([*runner, str(exe)], check=True)

    def test_native(self):
        self.check_abi(os.environ.get('CC', 'cc'), [])

    @unittest.skipUnless(shutil.which('aarch64-linux-gnu-gcc') and shutil.which('qemu-aarch64'),
                         'AArch64 cross compiler and user emulator are not installed')
    def test_aarch64(self):
        self.check_abi('aarch64-linux-gnu-gcc', ['qemu-aarch64'])
