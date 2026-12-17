#!/usr/bin/env python3
"""A relations kernel started again in the same partition (docs/design/kernel.md
6.2): the setup check of the kernel layer accepts the table and the boot
record of a second start, and when it refuses them it names every value it
compared beside the one it expected.

  tests/kernel/test_restart.py

The operating system's leader restarts kernel 2 with the image loaded again,
so the layer's state is zero and only the table and the record carry over.
tests/kernel/restart/setup.c runs the layer's own setup() in a hosted
process with the record and the table mapped at the operating system's
addresses (0x30020000 and 0x50000000); it needs cc, objcopy and Linux. The
checks:

  1. an intact table and record pass the check;
  2. a second start in the same partition with the same table passes it;
  3. after a copy of the table through 63-bit fixnums, which turns the magic
     4c42545053464c45 into cc42545053464c45 (what the graph kernel's copy of
     the table did before a restart of kernel 2), the refusal keeps the
     prefix "partition table of another version" and names the record, the
     table's address, the magic and the version, each with the value
     expected;
  4. a record that names another table is refused with that address, and the
     table is not read through it;
  5. a table of another spec version is refused with both versions;
  6. a record without its magic is refused with the magic read.
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CC = os.environ.get("CC", "cc")
# the image's linker symbols, inside partition 2 as runtime/kernel/kernel.ld places them
SYMBOLS = {"kl_text_start": 0x30100000, "kl_handoff": 0x30170000, "kl_text_end": 0x30180000,
           "kl_rodata_end": 0x301A0000, "kl_tls_start": 0x301B0000, "kl_data_end": 0x301C0000,
           "kl_stacks": 0x301C0000, "kl_image_end": 0x301EA000, "kl_tls_filesz": 0, "kl_tls_memsz": 0x100}
STUBS = r"""
#include <stdlib.h>
#include <unistd.h>
#include "platform.h"
void *pf_alloc(size_t n) { return malloc(n); }
void pf_free(void *p) { free(p); }
void pf_write(int stream, const char *s, size_t n) { (void)!write(stream == 1 ? 1 : 2, s, n); }
_Noreturn void pf_out_of_memory(void) { exit(1); }
"""
results = []


def check(name, ok, detail):
    results.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def build(work):
    flags = ["-std=c11", "-O1", "-fno-pie", "-fno-pic", "-I" + os.path.join(ROOT, "runtime"),
             "-DAMAE_INSTANCE_LOCAL=_Thread_local", "-fcf-protection=none"]
    harness = os.path.join(work, "setup.o")
    subprocess.run([CC, *flags, "-c", os.path.join(ROOT, "tests", "kernel", "restart", "setup.c"), "-o", harness],
                   check=True)
    # the layer's entry would collide with the C library's
    subprocess.run(["objcopy", "--redefine-sym", "_start=kl_layer_start", harness], check=True)
    stubs = os.path.join(work, "stubs.c")
    with open(stubs, "w") as f:
        f.write(STUBS)
    exe = os.path.join(work, "setup")
    lib = [os.path.join(ROOT, "runtime", "lib", n) for n in ("fmt.c", "num.c", "mem.c")]
    subprocess.run([CC, *flags, "-no-pie", harness, stubs, *lib, "-o", exe, "-lm"]
                   + [f"-Wl,--defsym={k}={v:#x}" for k, v in SYMBOLS.items()], check=True)
    return exe


def setup(exe, scenario):
    out = subprocess.run([exe, scenario], capture_output=True, text=True, timeout=30)
    lines = [l for l in out.stdout.splitlines() if l.startswith("setup: ")]
    return out.returncode, lines, out.stderr.strip()


def main():
    with tempfile.TemporaryDirectory() as work:
        exe = build(work)
        rc, lines, err = setup(exe, "intact")
        check("intact table", rc == 0 and lines == ["setup: ok"], f"rc={rc} {lines} {err}")
        rc, lines, err = setup(exe, "restart")
        check("second start in the same partition", rc == 0 and lines == ["setup: ok", "setup: ok"],
              f"rc={rc} {lines} {err}")
        rc, lines, err = setup(exe, "fixnum")
        want = ("setup: partition table of another version: record=30020000 table=50000000 want=50000000 "
                "magic=cc42545053464c45 want=4c42545053464c45 version=1 want=1")
        check("table copied through fixnums", rc == 0 and lines == ["setup: ok", want], f"rc={rc} {lines} {err}")
        rc, lines, err = setup(exe, "moved")
        ok = rc == 0 and len(lines) == 1 and re.fullmatch(
            r"setup: partition table of another version: record=30020000 table=50001000 want=50000000 "
            r"magic=0 want=4c42545053464c45 version=0 want=1", lines[0]) is not None
        check("table at another address", ok, f"rc={rc} {lines} {err}")
        rc, lines, err = setup(exe, "version")
        ok = rc == 0 and len(lines) == 1 and lines[0].endswith(
            "magic=4c42545053464c45 want=4c42545053464c45 version=2 want=1")
        check("table of another version", ok, f"rc={rc} {lines} {err}")
        rc, lines, err = setup(exe, "record")
        ok = rc == 0 and lines == ["setup: boot record without its magic: record=30020000 "
                                   "magic=1122334455667788 want=544f4f4253464c45"]
        check("record without its magic", ok, f"rc={rc} {lines} {err}")
    failed = [n for n, ok in results if not ok]
    print(f"restart: {len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
