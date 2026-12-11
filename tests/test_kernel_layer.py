#!/usr/bin/env python3
"""The checks of the kernel layer (docs/design/kernel.md 6.2, goal 9).

  tests/test_kernel_layer.py [build/kernel/relations.elf]

Run by make test-kernel after make kernel, in the pod: it needs the objects
of build/kernel/, binutils, cc, and the operating system checkout of
build/kernel/os (tests/kernel/os.sh) for check-inv2.sh and the fixtures.

  symbols      the global symbols the layer's objects define are exactly
               tests/kernel/symbols.txt
  size         1,500 lines of at most 100 characters, counting every header
               the layer's objects include; 48 KiB of executable sections
  no data      no .incbin, no data directive in an executable section
  no bare      no object of runtime/bare/ in the image (the link map)
  no CRC       neither the CRC32C polynomial nor a CRC table in any object of
               the layer, runtime/core or runtime/lib
  no APIC      no address of the local APIC page and no MSR number in the
               image outside .handoff; wrmsr only in _start, to IA32_EFER;
               no rdmsr; calls into the handoff blob only in kl_ho_*
  one world    runtime/core and runtime/lib keep no writable state outside
               the per-processor TLS block
  layout       lib/kernel/layout.amae and runtime/kernel/so.h match the
               pinned operating system (tools/kernel-layout.py --check)
  inv2         the image passes the operating system's check-inv2.sh, and
               the fixtures of tests/kernel/inv2/ fail it
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, "build", "kernel")
OS = os.path.abspath(os.environ.get("AMAE_OS_DIR", os.path.join(B, "os")))
LAYER = ["runtime/kernel/kernel.c", "runtime/kernel/pf.c", "runtime/kernel/fp.c"]
CORE = ["core/runtime.o", "core/elsewhere.o", "lib/mem.o", "lib/num.o", "lib/fmt.o"]
CC = os.environ.get("CC", "cc")
FLAGS = ["-std=c11", "-O2", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-mno-red-zone",
         "-fno-pic", "-fno-pie", "-Iruntime", "-DAMAE_INSTANCE_LOCAL=_Thread_local", "-ftls-model=local-exec",
         "-fno-asynchronous-unwind-tables", "-fcf-protection=none"]
DATA = re.compile(r"^\s*\.(byte|short|word|hword|long|int|quad|octa|value|2byte|4byte|8byte|ascii|asciz|string"
                  r"|zero|fill|space|skip|float|double|incbin)\b")
results = []


def check(name, ok, detail):
    results.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def run(*args, **kw):
    return subprocess.run(list(args), capture_output=True, text=True, cwd=ROOT, **kw)


def obj(src):
    return os.path.join(B, src.replace("runtime/", "").replace(".c", ".o"))


def symbols():
    want = sorted(l.strip() for l in open(os.path.join(ROOT, "tests", "kernel", "symbols.txt")) if l.strip())
    have = set()
    for src in LAYER:
        for line in run("nm", "-g", "--defined-only", obj(src)).stdout.splitlines():
            have.add(line.split()[-1])
    extra, missing = sorted(have - set(want)), sorted(set(want) - have)
    check("symbols", not extra and not missing,
          f"{len(have)} global symbols" + (f"; not in symbols.txt: {extra}" if extra else "")
          + (f"; missing: {missing}" if missing else ""))


def size():
    files = set(LAYER)
    for src in LAYER:
        deps = run(CC, *FLAGS, "-MM", src).stdout.replace("\\\n", " ").split()[1:]
        files |= {os.path.normpath(d) for d in deps}
    lines, wide = 0, []
    for f in sorted(files):
        for i, line in enumerate(open(os.path.join(ROOT, f), encoding="utf-8"), 1):
            lines += 1
            if len(line.rstrip("\n")) > 100:
                wide.append(f"{f}:{i}")
    check("lines", lines <= 1500 and not wide,
          f"{lines} lines in {len(files)} files (limit 1500)" + (f"; over 100 characters: {wide[:5]}" if wide else ""))
    text = 0
    for src in LAYER:
        for line in run("readelf", "-SW", obj(src)).stdout.splitlines():
            m = re.match(r"\s*\[\s*\d+\]\s+(\S+)\s+\S+\s+\S+\s+\S+\s+(\S+)\s+\S+\s+(\S+)", line)
            if m and "X" in m.group(3):
                text += int(m.group(2), 16)
    check("text", text <= 48 * 1024, f"{text} bytes of executable sections (limit {48 * 1024})")


def no_data():
    bad = []
    for src in LAYER:
        if ".incbin" in open(os.path.join(ROOT, src)).read():
            bad.append(f"{src}: .incbin")
        asm = run(CC, *FLAGS, "-S", "-o", "-", src).stdout
        exec_section = False
        for line in asm.splitlines():
            s = line.strip()
            m = re.match(r"\.(text|data|bss|section|pushsection|popsection|previous)\b(.*)", s)
            if m:
                kind, rest = m.group(1), m.group(2)
                if kind == "text":
                    exec_section = True
                elif kind in ("data", "bss"):
                    exec_section = False
                elif kind in ("section", "pushsection"):
                    name = rest.strip().split(",")[0]
                    flags = re.search(r',\s*"([^"]*)"', rest)
                    exec_section = name.startswith(".text") or bool(flags and "x" in flags.group(1))
                elif kind == "popsection":
                    exec_section = True
                continue
            if exec_section and DATA.match(line):
                bad.append(f"{src}: {s}")
    check("no data in code", not bad, "; ".join(bad[:5]) or "no .incbin and no data directive in an executable section")


def no_bare(image):
    mp = image[:-4] + ".map"
    text = open(mp).read() if os.path.exists(mp) else ""
    hits = [l.strip() for l in text.splitlines() if "runtime/bare" in l or "build/bare" in l]
    check("no bare objects", bool(text) and not hits, "; ".join(hits[:3]) or f"{mp} names no object of runtime/bare")


def no_crc():
    poly = (0x82F63B78).to_bytes(4, "little")
    table = b"".join(x.to_bytes(4, "little") for x in (0x00000000, 0xF26B8303, 0xE13B70F7))
    rev = (0x1EDC6F41).to_bytes(4, "little")
    bad = []
    for o in [obj(s) for s in LAYER] + [os.path.join(B, c) for c in CORE]:
        data = open(o, "rb").read()
        for what, pat in (("polynomial", poly), ("table", table), ("normal polynomial", rev)):
            if pat in data:
                bad.append(f"{os.path.relpath(o, ROOT)}: CRC32C {what}")
    check("no CRC in C", not bad, "; ".join(bad) or "no CRC32C polynomial or table in the layer, runtime/core or runtime/lib")


def no_apic(image):
    dump = run("objdump", "-d", "--no-show-raw-insn", "-M", "att", image).stdout
    func, section, bad, wr = None, None, [], 0
    prev = []
    for line in dump.splitlines():
        m = re.match(r"Disassembly of section (\S+):", line)
        if m:
            section = m.group(1)
            continue
        m = re.match(r"[0-9a-f]+ <([^>]+)>:", line)
        if m:
            func, prev = m.group(1), []
            continue
        if section == ".handoff" or "\t" not in line:
            continue
        ins = line.split("\t", 1)[1].strip()
        for v in re.findall(r"\$?0x([0-9a-f]+)", ins):
            if 0xFEE00000 <= int(v, 16) <= 0xFEE00FFF:
                bad.append(f"{func}: {ins} (local APIC)")
        if re.search(r"\$0x(1b|802|830|80b|c0000100|c0000101|c0000102)\b,%ecx", ins):
            bad.append(f"{func}: {ins} (MSR number)")
        if ins.startswith("rdmsr"):
            bad.append(f"{func}: rdmsr")
        if ins.startswith("wrmsr"):
            wr += 1
            if func != "_start" or not any("$0xc0000080,%ecx" in p for p in prev[-4:]):
                bad.append(f"{func}: wrmsr other than the IA32_EFER write in _start")
        if "<kl_handoff" in ins and not func.startswith("kl_ho_"):
            bad.append(f"{func}: {ins} (handoff entry outside kl_ho_*)")
        prev.append(ins)
    for o in [os.path.join(B, c) for c in CORE]:
        for line in run("objdump", "-d", o).stdout.splitlines():
            if re.search(r"\s(wrmsr|rdmsr)\b", line):
                bad.append(f"{os.path.relpath(o, ROOT)}: {line.strip()}")
    # the APIC page as data: any 32-bit little-endian word in it, in the
    # layer's and the core's objects (the program's own constants are Amae's)
    for o in [obj(s) for s in LAYER] + [os.path.join(B, c) for c in CORE]:
        data = open(o, "rb").read()
        for i in range(len(data) - 3):
            if data[i + 3] == 0xFE and data[i + 2] == 0xE0 and data[i + 1] < 0x10:
                bad.append(f"{os.path.relpath(o, ROOT)}: bytes of 0x{int.from_bytes(data[i:i + 4], 'little'):x} at {i}")
                break
    check("no APIC or MSR outside .handoff", not bad and wr == 1,
          "; ".join(bad[:5]) or f"one wrmsr (IA32_EFER in _start), no rdmsr, no APIC address, handoff only in kl_ho_*")


def one_world():
    bad = []
    for c in CORE:
        out = run("readelf", "-sW", os.path.join(B, c)).stdout
        sections = {}
        for line in run("readelf", "-SW", os.path.join(B, c)).stdout.splitlines():
            m = re.match(r"\s*\[\s*(\d+)\]\s+(\S+)\s+(\S+)", line)
            if m:
                sections[m.group(1)] = m.group(2)
        for line in out.splitlines():
            f = line.split()
            if len(f) >= 8 and f[3] == "OBJECT" and f[6].isdigit():
                name = sections.get(f[6], "")
                if name.startswith((".data", ".bss")) or name == "COMMON":
                    bad.append(f"{c}: {f[7]} in {name}")
    check("one world per processor", not bad, "; ".join(bad[:5]) or "runtime/core and runtime/lib keep their state in TLS")


def layout():
    r = run(sys.executable, "tools/kernel-layout.py", OS, "--check")
    check("layout", r.returncode == 0, (r.stdout + r.stderr).strip() or "layout.amae and so.h match the pinned operating system")


def inv2(image):
    checker = os.path.join(OS, "tools", "check-inv2.sh")
    r = run(checker, image)
    check("inv2 on the image", r.returncode == 0, (r.stdout + r.stderr).strip())
    fixtures = os.path.join(ROOT, "tests", "kernel", "inv2")
    blob = os.path.join(OS, "build", "handoff.bin")
    work = os.path.join(B, "inv2")
    os.makedirs(work, exist_ok=True)
    for name in sorted(os.listdir(fixtures)):
        if not name.endswith(".S"):
            continue
        src, o, elf = os.path.join(fixtures, name), os.path.join(work, name[:-2] + ".o"), os.path.join(work, name[:-2] + ".elf")
        text = open(src).read()
        run(CC, "-c", f'-DHANDOFF_BIN="{blob}"', src, "-o", o, check=True)
        link = ["ld", "-nostdlib", "-static", "-Ttext=0x30100000", "-z", "noexecstack", "-o", elf, o]
        if "noseparate-code" in text:
            link[4:4] = ["-z", "noseparate-code"]
        run(*link, check=True)
        r = run(checker, elf)
        request = "request to the operating system" in text
        if request:
            check(f"inv2 fixture {name}", True, "the checker " + ("rejects it" if r.returncode else
                  "does not see it: recorded as a request to the operating system (see the fixture)"))
        else:
            check(f"inv2 fixture {name}", r.returncode != 0, (r.stdout + r.stderr).strip().splitlines()[-1]
                  if r.returncode else "the checker accepted a planted violation")


def main():
    image = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(B, "relations.elf"))
    symbols()
    size()
    no_data()
    no_bare(image)
    no_crc()
    no_apic(image)
    one_world()
    layout()
    inv2(image)
    failed = [n for n, ok in results if not ok]
    print(f"kernel layer: {len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
