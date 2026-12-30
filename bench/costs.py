"""Amae's own costs, run by `python3 bench/run.py costs`.

What is measured:
  compiler    the seed compiling the compiler (make -B build/tc-core), the
              whole bootstrap (make -B bootstrap), and the sizes of the
              compiler, the runtime and the C the compiler makes;
  compile     bin/tc on each benchmark, against gcc -O2 on the C reference;
  platforms   three benchmarks hosted on glibc and on musl, as WebAssembly in
              wasm3 and WAMR, and bare in QEMU;
  fading      a loop of ordinary variables, of durable ones, and of ordinary
              ones recalled on every turn;
  words       a million words between two souls: answered, told tenderly,
              told plainly (fear), sent as letters, confided to a heart;
  courting    how long the courting of closeness.amae takes;
  root        a correctly rounded square root in Amae against a division.

Everything is written to bench/results/costs.json.
"""

import json
import os
import time
import re
import shutil
import statistics
import subprocess
import tempfile

import run

ROOT, HERE, WORK, RESULTS = run.ROOT, run.HERE, run.WORK, run.RESULTS
COSTS = os.path.join(HERE, "costs")
PROGRAMS = os.path.join(HERE, "programs")


def timed(cmd, cwd=ROOT, env=None, out=os.devnull):
    """One run with a fresh Amae history: wall seconds by the clock around
    it, CPU seconds (user and system) from the kernel's accounting of the
    process, peak resident memory from /usr/bin/time -v."""
    with tempfile.NamedTemporaryFile(dir=WORK, delete=False) as t:
        tpath = t.name
    e = dict(os.environ, AMAE_HISTORY=tpath + ".history", **(env or {}))
    with open(out, "wb") as o, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        p = subprocess.Popen(["/usr/bin/time", "-v", "-o", tpath] + cmd, cwd=cwd, env=e,
                             stdout=o, stderr=err, start_new_session=True)
        _, status, usage = os.wait4(p.pid, 0)
        wall = time.perf_counter() - start
        err.seek(0)
        stderr = err.read()
    text = open(tpath).read()
    for path in (tpath, tpath + ".history"):
        if os.path.exists(path):
            os.remove(path)
    # GNU time prints 0 for the programs linked with musl, and the kernel's figure
    # for the time process counts the Python fork before exec, so neither is
    # the program's: no figure is recorded then.
    rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", text).group(1)) or None
    return {"code": os.waitstatus_to_exitcode(status), "wall": round(wall, 4),
            "cpu": round(usage.ru_utime + usage.ru_stime, 4), "rss_kib": rss,
            "stderr": stderr.decode(errors="replace")[-300:]}


def median_of(cmd, runs, **kw):
    samples = [timed(cmd, **kw) for _ in range(runs)]
    return {"wall_s": [s["wall"] for s in samples], "cpu_s": [s["cpu"] for s in samples],
            "median_wall_s": statistics.median(s["wall"] for s in samples),
            "median_cpu_s": statistics.median(s["cpu"] for s in samples),
            "median_rss_kib": None if None in [s["rss_kib"] for s in samples]
                              else int(statistics.median(s["rss_kib"] for s in samples)),
            "exit_codes": sorted({s["code"] for s in samples})}


def lines_bytes(paths):
    n = b = 0
    for p in paths:
        data = open(p, "rb").read()
        n += data.count(b"\n")
        b += len(data)
    return {"lines": n, "bytes": b}


def tc(src, out, platform=None, cc=None):
    env = dict(os.environ, AMAE_FADE_WARNINGS="0", AMAE_LIB=PROGRAMS,
               AMAE_HISTORY=os.path.join(WORK, "compile-history.json"))
    if cc:
        env["CC"] = cc
    cmd = [os.path.join(ROOT, "bin", "tc"), src, "-o", out]
    if platform:
        cmd.insert(2, f"--platform={platform}")
    subprocess.run(cmd, check=True, cwd=ROOT, env=env)


def compiler(results):
    print("compiler: make -B build/tc-core, make -B bootstrap", flush=True)
    results["compiler"] = {
        "seed_compiles_compiler": timed(["make", "-B", "build/tc-core"]),
        "bootstrap": timed(["make", "-B", "bootstrap"]),
        "compiler_amae": lines_bytes([os.path.join(ROOT, "compiler.amae")]),
        "compiler_c": lines_bytes([os.path.join(ROOT, "build", "tc-core.c")]),
        "seed_c": lines_bytes([os.path.join(ROOT, "boot", "tc.c")]),
        "runtime_c": lines_bytes([os.path.join(d, f) for d in (os.path.join(ROOT, "runtime"), os.path.join(ROOT, "runtime", "core"))
                                  for f in sorted(os.listdir(d)) if f.endswith((".c", ".h"))]),
    }


def compile_times(results, runs):
    print("compile: bin/tc and gcc -O2", flush=True)
    out = {}
    env = {"AMAE_FADE_WARNINGS": "0", "AMAE_LIB": PROGRAMS}
    for name, b in run.SPEC["benchmarks"].items():
        src = os.path.join(PROGRAMS, b["programs"]["amae"]["file"])
        exe = os.path.join(WORK, "compile-" + name)
        csrc = run.ref_path(name, b["programs"]["c"])
        gen = os.path.join(WORK, name + ".c")
        with open(gen, "wb") as g:
            subprocess.run([os.path.join(ROOT, "bin", "tc"), src, "-c"], cwd=ROOT, stdout=g, check=True,
                           env=dict(os.environ, AMAE_FADE_WARNINGS="0", AMAE_HISTORY=os.path.join(WORK, "compile-history.json")))
        out[name] = {
            "amae_source": run.amae_sources(b) and lines_bytes(run.amae_sources(b)),
            "generated_c": lines_bytes([gen]),
            "bin_tc": median_of([os.path.join(ROOT, "bin", "tc"), src, "-o", exe], runs, env=env),
            "gcc_O2_reference": median_of(["gcc", "-O2", "-x", "c", csrc, "-o", exe + "-c", "-lm", "-lpthread"], runs),
        }
    results["compile"] = out


# Small sizes: the WAMR host is WAMR's classic interpreter
# (tests/wasm/build.sh, WAMR_BUILD_FAST_INTERP=0), which runs these programs
# 35 to 50 times slower than wasm3.
PLATFORM_CASES = [("nbody", 20), ("fannkuchredux", 6), ("spectralnorm", 30)]


def platforms(results, runs):
    print("platforms: glibc, musl, wasm3, WAMR, QEMU", flush=True)
    wasm = os.path.join(ROOT, "build", "wasm")
    bare_dir = os.path.join(WORK, "bare")
    os.makedirs(bare_dir, exist_ok=True)
    subprocess.run(["make", "--no-print-directory", "-s", "all", "build/bare/libamae.a", "runtime/bare/kernel.o"], cwd=ROOT, check=True)
    out = {}
    hello = os.path.join(COSTS, "empty.amae")
    for name, n in [("empty", 0)] + PLATFORM_CASES:
        src = hello if name == "empty" else os.path.join(PROGRAMS, run.SPEC["benchmarks"][name]["programs"]["amae"]["file"])
        base = os.path.join(WORK, "platform-" + name)
        tc(src, base + "-glibc")
        tc(src, base + "-musl", cc="musl-gcc")
        tc(src, base + ".wasm", platform="wasm")
        tc(src, base + ".o", platform="bare")
        elf, image = base + ".elf", base + ".mb"
        subprocess.run(["cc", "-nostdlib", "-static", "-no-pie", os.path.join(ROOT, "runtime/bare/kernel.o"), base + ".o",
                        os.path.join(ROOT, "build/bare/libamae.a"), "-T", os.path.join(ROOT, "runtime/bare/kernel.ld"), "-o", elf],
                       check=True, cwd=ROOT)
        subprocess.run(["objcopy", "-O", "elf32-i386", elf, image], check=True)
        args = [str(n), "--patience=0"]
        outputs = {}
        row = {"n": n}
        for label, cmd in [("hosted glibc", [base + "-glibc"] + args),
                           ("hosted musl", [base + "-musl"] + args),
                           ("wasm3", [os.path.join(wasm, "host-wasm3"), base + ".wasm"] + args),
                           ("WAMR", [os.path.join(wasm, "host-wamr"), base + ".wasm"] + args),
                           ("bare QEMU", ["python3", os.path.join(ROOT, "tests", "bare", "runner.py"), image] + args)]:
            o = os.path.join(WORK, f"platform-{name}-{label.replace(' ', '-')}.out")
            row[label] = median_of(cmd, runs, out=o)
            outputs[label] = open(o, "rb").read()
        row["outputs_identical"] = len(set(outputs.values())) == 1
        row["wasm_bytes"] = os.path.getsize(base + ".wasm")
        row["glibc_bytes"] = os.path.getsize(base + "-glibc")
        row["musl_bytes"] = os.path.getsize(base + "-musl")
        row["bare_image_bytes"] = os.path.getsize(image)
        out[name] = row
        print(f"  {name}: " + ", ".join(f"{k} {v['median_wall_s']} s" for k, v in row.items() if isinstance(v, dict)), flush=True)
    results["platforms"] = out


def micro(results, runs):
    print("fading, words, courting, root", flush=True)
    out = {}
    # A soul keeps every letter it has read (runtime.c, t_receive), and
    # looks through all of them for the next one, so letters are measured
    # at three sizes to show how the cost grows.
    cases = [("fade-let", 10000000), ("fade-durable", 10000000), ("fade-recall", 10000000),
             ("answered", 1000000), ("tender", 1000000), ("pressing", 1000000), ("confided", 1000000),
             ("letters", 10000), ("letters", 20000), ("letters", 40000)]
    for name, n in cases:
        exe = os.path.join(WORK, "cost-" + name)
        tc(os.path.join(COSTS, name + ".amae"), exe)
        o = os.path.join(WORK, f"cost-{name}.out")
        r = median_of([exe, str(n), "--patience=0"], runs, out=o)
        r["n"] = n
        r["output"] = open(o).read().strip()
        r["ns_per_unit"] = round(r["median_cpu_s"] / n * 1e9, 1)
        out[name if name != "letters" else f"letters-{n}"] = r
        print(f"  {name}: {r['median_wall_s']} s for {n}", flush=True)
    exe = os.path.join(WORK, "cost-root")
    tc(os.path.join(COSTS, "root.amae"), exe)
    for how in ("root", "divide"):
        o = os.path.join(WORK, f"cost-root-{how}.out")
        r = median_of([exe, "1000000", how, "--patience=0"], runs, out=o)
        r["n"] = 1000000
        r["output"] = open(o).read().strip()
        out["root-" + how] = r
    # Courting alone: the benchmarks with no work to do.
    for name, n in [("threadring", 0), ("nbody", 0)]:
        exe = os.path.join(run.BIN, f"{name}-amae")
        r = median_of([exe, str(n), "--patience=0"], runs)
        r["n"] = n
        out["courting-" + name] = r
    results["micro"] = out


def main(runs, only=None):
    os.makedirs(RESULTS, exist_ok=True)
    for name in run.SPEC["benchmarks"]:
        run.build(name, "amae")
    path = os.path.join(RESULTS, "costs.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    results["machine"] = run.machine()
    results["runs"] = runs
    for step in (micro, platforms, compile_times):
        if only and step.__name__ not in only:
            continue
        step(results, runs)
        json.dump(results, open(path, "w"), indent=1)
    if not only or "compiler" in only:
        compiler(results)
    with open(path, "w") as f:
        json.dump(results, f, indent=1)
        f.write("\n")
    print("written", path)
