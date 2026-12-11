#!/usr/bin/env python3
"""make test-kernel join: the relations kernel joins the operating system's
rounds (docs/design/kernel.md 6.9, 14 step 4; shared/spec.md section 5).

  tests/kernel/join.py build/kernel/relations.elf

The operating system at the pin of tests/limits.json (tests/kernel/os.sh,
build/kernel/os) builds its time and graph kernels, its UEFI boot disk and
the idle round fixture; the relations image takes the third partition in
the lineage disk, where the interim graph-b would be. The machine is the
operating system's own milestone-1 machine (tests/m1a.py) without the build
service. The test passes when

  1. the relations kernel builds its page tables, loads them and brings up
     both processors (COM3);
  2. time and graph receive its boot letter and hear it in their heartbeats,
     and it hears both of them (COM1, COM2, COM3);
  3. the page tables live on both of its processors, read over QMP, map
     only its own partition and the regions the partition table grants it,
     with the writer's rights, never the local APIC, nothing for user mode,
     and code only in the image's text (ADR-K2);
  4. the three still hear each other after thirty seconds;
  5. no FAULT, STOP, WEDGE, CORRUPT or SILENT line appears on COM3.
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OS = os.path.abspath(os.environ.get("AMAE_OS_DIR", os.path.join(ROOT, "build", "kernel", "os")))
sys.path.insert(0, os.path.join(OS, "tests"))
sys.path.insert(0, os.path.join(OS, "tools"))
import m1a  # noqa: E402 -- the operating system's machine, importable only after its path is set
from m0 import C  # noqa: E402 -- the same

TARGETS = ["build/time.elf", "build/graph-g1.elf", "build/m1a/boot.img", "build/rounds/idle.wasm"]
results = []


def check(name, ok, detail):
    results.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


class Join(m1a.Machine):
    """The milestone-1 machine with the relations image as kernel 2."""

    def __init__(self, image):
        self.dir = os.path.join(ROOT, "build", "kernel", "join")
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.disk = os.path.join(self.dir, "lineage.img")
        b = os.path.join(OS, "build")
        subprocess.run([sys.executable, os.path.join(OS, "tools", "mkdisk.py"), "lineage", self.disk,
                        "--image", "time=" + os.path.join(b, "time.elf"),
                        "--image", "graph=" + os.path.join(b, "graph-g1.elf"),
                        "--image", "graphb=" + image,
                        "--protocol", os.path.join(b, "rounds", "idle.wasm"),
                        "--source-hash", m1a.tree_hash()], check=True)
        shutil.copy(os.path.join(b, "m1a", "boot.img"), os.path.join(self.dir, "boot.img"))
        shutil.copy(m1a.OVMF_VARS, os.path.join(self.dir, "vars.fd"))
        self.service_on = False
        self.boots = 0
        self.vm = self.svc = None


def S(name):
    """A constant or field offset of the spec, by its C name (SO_PTABLE_NREGION)."""
    return C[name.lower().replace("_", "-")]


def field(data, struct_name, name, fmt, base=0):
    return struct.unpack_from("<" + fmt, data, base + S(f"SO_{struct_name}_{name}"))[0]


def page_tables(qmp, text):
    """ADR-K2 on live hardware: walk CR3 of kernel 2's processors and check
    every leaf against the partition table, which alone is trusted."""
    table = qmp.mem(S("PTABLE_ADDR"), S("SIZEOF_SO_PTABLE"))
    me = S("KERNEL_TABLE")
    p = S("SO_PTABLE_PARTS") + me * S("SIZEOF_SO_PARTITION")
    base, size = field(table, "PARTITION", "BASE", "Q", p), field(table, "PARTITION", "SIZE", "Q", p)
    ncpus = field(table, "PARTITION", "NCPUS", "B", p)
    apics = table[p + S("SO_PARTITION_APIC_IDS"):p + S("SO_PARTITION_APIC_IDS") + ncpus]
    lapic = field(table, "PTABLE", "LAPIC_BASE", "Q")
    regions = []
    for i in range(field(table, "PTABLE", "NREGION", "B")):
        r = S("SO_PTABLE_REGIONS") + i * S("SIZEOF_SO_REGION")
        regions.append((field(table, "REGION", "BASE", "Q", r), field(table, "REGION", "SIZE", "Q", r),
                        field(table, "REGION", "TYPE", "I", r), field(table, "REGION", "WRITER", "B", r),
                        field(table, "REGION", "READERS", "B", r)))
    registers = qmp.cmd("human-monitor-command", **{"command-line": "info registers -a"})
    roots = {}
    for block in re.split(r"\nCPU#", "\n" + registers)[1:]:
        cpu = int(block.split("\n", 1)[0])
        roots[cpu] = int(re.search(r"CR3=([0-9a-f]+)", block).group(1), 16) & ~4095
    cache = {}

    def entries(address):
        if address not in cache:
            cache[address] = struct.unpack("<512Q", qmp.mem(address, 4096))
        return cache[address]

    def walk(address, level):
        for entry in entries(address):
            if not entry & 1:
                continue
            physical = entry & 0x000FFFFFFFFFF000
            if level == 1 or (level in (2, 3) and entry & 128):
                length = 1 << (12 + (level - 1) * 9)
                yield physical & ~(length - 1), length, entry
            else:
                if entry & 4:
                    raise AssertionError(f"table entry {entry:x} open to user mode")
                yield from walk(physical, level - 1)

    leaves = 0
    for cpu in apics:
        if roots[cpu] < base or roots[cpu] >= base + size:
            raise AssertionError(f"CPU{cpu}: CR3 {roots[cpu]:x} is not in the relations partition")
        maps = list(walk(roots[cpu], 4))
        for physical, length, entry in maps:
            leaves += 1
            writable, user, code = bool(entry & 2), bool(entry & 4), not entry >> 63
            if user:
                raise AssertionError(f"CPU{cpu}: {physical:x} is mapped for user mode")
            if physical <= lapic < physical + length:
                raise AssertionError(f"CPU{cpu}: the local APIC page {lapic:x} is mapped")
            if code and not (text[0] <= physical and physical + length <= text[1]):
                raise AssertionError(f"CPU{cpu}: {physical:x}+{length:x} is executable outside the image text")
            if code and writable:
                raise AssertionError(f"CPU{cpu}: {physical:x} is writable and executable")
            if base <= physical and physical + length <= base + size:
                continue
            region = next((r for r in regions if r[0] <= physical and physical + length <= r[0] + r[1]), None)
            if region is None:
                raise AssertionError(f"CPU{cpu}: foreign mapping {physical:x}+{length:x}")
            writer = region[3] in (me, S("KERNEL_ALL"))
            if writable and not writer or not (writer or region[4] >> me & 1):
                raise AssertionError(f"CPU{cpu}: {physical:x}+{length:x} writable={writable}, region={region}")
    return f"{leaves} leaf mappings on {len(apics)} processors: own partition and granted regions only, " \
           f"no APIC page {lapic:x}, no user pages, code only in {text[0]:x}-{text[1]:x}"


# what tools/build-wasm-host.sh of the operating system provides
ENGINES = ("deps/wabt-1.0.36/bin/wat2wasm", "deps/wabt-1.0.36/bin/wasm-validate", "deps/wasm3/source/wasm3.h")


def symbol(image, name):
    out = subprocess.check_output(["nm", image], text=True)
    return int(next(l.split()[0] for l in out.splitlines() if l.split()[-1] == name), 16)


def main():
    image = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "build", "kernel", "relations.elf"))
    if not all(os.path.exists(os.path.join(OS, tool)) for tool in ENGINES):
        # a fresh checkout has none of the engines its kernels and modules need;
        # the operating system's own script fetches and builds them at its pins
        subprocess.run(["sh", os.path.join(OS, "tools", "build-wasm-host.sh")], check=True)
    subprocess.run(["nice", "make", "-s", "-C", OS, "-j4"] + TARGETS, check=True)
    text = (symbol(image, "kl_text_start"), symbol(image, "kl_text_end"))
    m = Join(image).start()
    try:
        t0 = time.monotonic()
        def line(found):
            return found.string if found else None

        paging = line(m.com[3].wait(r"^PAGING kernel=relations", 600)[1])
        check("page tables built", bool(paging and "grants=" in paging), paging or "no PAGING line on COM3")
        cpu1 = line(m.com[3].wait(r"^CPU kernel=relations cpu=1 ", 120)[1])
        check("two worlds", cpu1 is not None, cpu1 or "processor 1 did not come up")
        peer_t = line(m.com[1].wait(r"^PEER kernel=time peer=graph-b gen=\d+ booted", 300)[1])
        check("time reads the boot letter", peer_t is not None, peer_t or "no PEER line on COM1")
        peer_g = line(m.com[2].wait(r"^PEER kernel=graph peer=graph-b gen=\d+ booted", 300)[1])
        check("graph reads the boot letter", peer_g is not None, peer_g or "no PEER line on COM2")
        hb_t = line(m.com[1].wait(r"^HB kernel=time .*hears=time.*graph-b", 300)[1])
        check("time hears the relations kernel", hb_t is not None, hb_t or "time never heard kernel 2")
        hb_g = line(m.com[2].wait(r"^HB kernel=graph .*graph-b", 300)[1])
        check("graph hears the relations kernel", hb_g is not None, hb_g or "graph never heard kernel 2")
        hb_r = line(m.com[3].wait(r"^HB kernel=relations .*hears=relations,time,graph", 300)[1])
        check("the relations kernel hears both", hb_r is not None, hb_r or "no HB line hearing time and graph")
        letters = line(m.com[3].wait(r"^LETTERS from=time to=relations data=\d+ bad=0", 600)[1])
        check("data letters from time", letters is not None, letters or "time's data letters did not all arrive")
        start = len(m.com[1].lines())
        steady = line(m.com[3].wait(r"^HB kernel=relations t=(3\d|[4-9]\d) .*hears=relations,time,graph", 600)[1])
        later = line(m.com[1].wait(r"^HB kernel=time .*hears=time.*graph-b", 60, start)[1])
        check("thirty seconds in the rounds", bool(steady and later), f"{steady}; {later}" if steady and later
              else "the relations kernel or time stopped hearing the other within thirty seconds")
        try:
            check("page tables (ADR-K2)", True, page_tables(m.qmp, text))
        except AssertionError as e:
            check("page tables (ADR-K2)", False, str(e))
        bad = [l for l in m.com[3].lines() if re.match(r"^(FAULT|STOP|WEDGE|CORRUPT|SILENT) ", l)]
        check("no fault on COM3", not bad, "; ".join(bad[:3]) or f"{len(m.com[3].lines())} lines, {time.monotonic() - t0:.0f} s")
    finally:
        m.stop()
        for n in (1, 2, 3):
            shutil.copy(m.com[n].path, os.path.join(m.dir, f"com{n}.log"))
    failed = [n for n, ok in results if not ok]
    print(f"join: {len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
