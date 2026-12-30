#!/usr/bin/env python3
"""Run the Amae benchmarks and the same programs in C, Go, Python 3 and Lua.

    python3 bench/run.py fetch            download the reference programs and outputs
    python3 bench/run.py check            every program at the Benchmarks Game's test size
    python3 bench/run.py bench [--runs N] [--only a,b]
                                          the measured runs, written to bench/results/
    python3 bench/run.py costs            Amae's own costs, written to bench/results/costs.json
    python3 bench/run.py tables           print the Markdown tables of the results

Everything is built under build/bench. The reference programs are fetched at
pinned commits and checked against pinned SHA-256 digests (reference.json).
Every Amae run starts with an empty history (AMAE_HISTORY points at a fresh
file), so every run is the program's first life and the order of souls is
the same in all of them.
"""

import argparse
import binascii
import gzip
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(ROOT, "build", "bench")
REF = os.path.join(WORK, "reference")
BIN = os.path.join(WORK, "bin")
RESULTS = os.path.join(HERE, "results")

with open(os.path.join(HERE, "reference.json")) as f:
    SPEC = json.load(f)

LANGS = ["amae", "c", "go", "python3", "lua"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def download(url, path, digest):
    if os.path.exists(path) and sha256(path) == digest:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as r, open(path + ".part", "wb") as out:
        shutil.copyfileobj(r, out)
    got = sha256(path + ".part")
    if got != digest:
        raise SystemExit(f"{url}: sha256 {got}, expected {digest}")
    os.replace(path + ".part", path)


def fetch():
    """The source archive of the current Benchmarks Game, its expected
    outputs, and the retired programs from the mirror of the old CVS tree."""
    arch = SPEC["archive"]
    zpath = os.path.join(REF, "benchmarksgame-sourcecode.zip")
    download(arch["url"], zpath, arch["sha256"])
    with zipfile.ZipFile(zpath) as z:
        for name, b in SPEC["benchmarks"].items():
            for lang, prog in b["programs"].items():
                if lang == "amae" or "member" not in prog:
                    continue
                dest = os.path.join(REF, name, os.path.basename(prog["member"]))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(prog["member"]) as src, open(dest, "wb") as out:
                    out.write(src.read())
                if sha256(dest) != prog["sha256"]:
                    raise SystemExit(f"{dest}: unexpected sha256 {sha256(dest)}")
    for name, b in SPEC["benchmarks"].items():
        for lang, prog in b["programs"].items():
            if "url" in prog:
                download(prog["url"], os.path.join(REF, name, os.path.basename(prog["url"])), prog["sha256"])
        out = b["expected"]
        download(out["url"], os.path.join(REF, name, "expected"), out["sha256"])
    print("reference programs and outputs are in", REF)


def ref_path(name, prog):
    base = os.path.basename(prog.get("member") or prog["url"])
    return os.path.join(REF, name, base)


def build(name, lang):
    """Build one program and give back the command that runs it."""
    b = SPEC["benchmarks"][name]
    prog = b["programs"][lang]
    os.makedirs(BIN, exist_ok=True)
    exe = os.path.join(BIN, f"{name}-{lang}")
    if lang == "amae":
        src = os.path.join(HERE, "programs", prog["file"])
        if not os.path.exists(exe) or os.path.getmtime(exe) < newest_amae():
            env = dict(os.environ, AMAE_FADE_WARNINGS="0", AMAE_HISTORY=os.path.join(WORK, "compile-history.json"))
            subprocess.run([os.path.join(ROOT, "bin", "tc"), src, "-o", exe], check=True, env=env, cwd=ROOT)
        return [exe, "--patience=0"]
    src = ref_path(name, prog)
    if lang == "c":
        if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
            subprocess.run(["gcc", "-O2", "-x", "c", src, "-o", exe, "-lm", "-lpthread"] + prog.get("cflags", []),
                           check=True, stderr=subprocess.DEVNULL)
        return [exe]
    if lang == "go":
        if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
            d = tempfile.mkdtemp(dir=WORK)
            shutil.copy(src, os.path.join(d, "main.go"))
            env = dict(os.environ, GOCACHE=os.path.join(WORK, "gocache"), GO111MODULE="off", GOPATH=os.path.join(WORK, "gopath"))
            subprocess.run(["go", "build", "-o", exe, "main.go"], check=True, cwd=d, env=env)
            shutil.rmtree(d)
        return [exe]
    if lang == "python3":
        return ["python3", src]
    if lang == "lua":
        return ["lua5.4", src]
    raise ValueError(lang)


def newest_amae():
    d = os.path.join(HERE, "programs")
    return max(os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d))


def run_once(cmd, args, out_path):
    """One run: wall seconds by the clock around it, CPU seconds (user and
    system) from the kernel's accounting of the process, peak resident
    memory in KiB from /usr/bin/time -v. GNU time reports times only to
    the hundredth of a second, too coarse for the C and Go programs."""
    with tempfile.NamedTemporaryFile(dir=WORK, delete=False) as t:
        tpath = t.name
    hist = tpath + ".history"
    env = dict(os.environ, AMAE_HISTORY=hist)
    with open(out_path, "wb") as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        p = subprocess.Popen(["/usr/bin/time", "-v", "-o", tpath] + cmd + [str(a) for a in args],
                             stdout=out, stderr=err, env=env, start_new_session=True)
        _, status, usage = os.wait4(p.pid, 0)
        wall = time.perf_counter() - start
        p.returncode = os.waitstatus_to_exitcode(status)
        err.seek(0)
        stderr = err.read()
    with open(tpath) as f:
        text = f.read()
    for path in (tpath, hist):
        if os.path.exists(path):
            os.remove(path)
    m = re.search(r"Maximum resident set size \(kbytes\): (\d+)", text)
    return {"code": p.returncode, "wall": wall, "cpu": usage.ru_utime + usage.ru_stime,
            "rss_kib": int(m.group(1)), "stderr": stderr.decode(errors="replace")[-400:]}


def decoded(name, data):
    """mandelbrot in Amae writes the bitmap as hex after the header; give back the binary file."""
    if name != "mandelbrot" or not data.startswith(b"P4\n"):
        return data
    lines = data.split(b"\n")
    body = b"".join(lines[2:])
    try:
        return lines[0] + b"\n" + lines[1] + b"\n" + binascii.unhexlify(body)
    except binascii.Error:
        return data


def chameneos_ok(got, expected):
    """Which creature meets whom depends on scheduling, in the reference
    programs as in Amae; everything else must be the same: the complement
    table, the colour lines (leading and trailing spaces aside: C #2 writes
    "blue red yellow " where the expected output has " blue red yellow"),
    every creature having met itself zero times, the spelled totals, and each
    group's counts adding up to the total."""
    g, e = got.decode().split("\n"), expected.decode().split("\n")
    if len(g) != len(e):
        return False
    words = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
             "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
    total = 0
    for a, b in zip(g, e):
        if re.fullmatch(r"\d+ zero", b):
            if not re.fullmatch(r"\d+ zero", a):
                return False
            total += int(a.split()[0])
        elif re.fullmatch(r"( [a-z]+)+", b) and all(w in words for w in b.split()):
            if a != b or total != int("".join(words[w] for w in b.split())):
                return False
            total = 0
        elif a.strip() != b.strip():
            return False
    return True


def same_output(name, got, expected):
    got = decoded(name, got)
    if name == "chameneosredux":
        return chameneos_ok(got, expected)
    return got == expected


def check(langs=None, only=None):
    """Every program at the test size of the Benchmarks Game, compared with
    the expected output it publishes."""
    ok = True
    for name, b in SPEC["benchmarks"].items():
        if only and name not in only:
            continue
        expected = open(os.path.join(REF, name, "expected"), "rb").read()
        for lang in b["programs"]:
            if langs and lang not in langs:
                continue
            cmd = build(name, lang)
            out = os.path.join(WORK, f"{name}-{lang}.check")
            r = run_once(cmd, [b["check_size"]], out)
            same = same_output(name, open(out, "rb").read(), expected)
            ok = ok and same and r["code"] == 0
            print(f"{name:15} {lang:8} n={b['check_size']:<6} exit {r['code']}  {'matches' if same else 'DIFFERS'} the expected output")
    return ok


def gz_size(path, lang):
    """Source size as the Benchmarks Game measures it: comments removed,
    runs of whitespace made one, then gzip at its lowest level."""
    text = open(path, encoding="utf-8", errors="replace").read()
    if lang in ("c", "go"):
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        text = re.sub(r"//[^\n]*", " ", text)
    elif lang in ("python3", "amae"):
        text = re.sub(r"(?m)^\s*#[^\n]*", " ", text)
        text = re.sub(r"(?m)(\s)#(?=[^\"\n]*$)[^\n]*", r"\1", text)
    elif lang == "lua":
        text = re.sub(r"--\[\[.*?\]\]", " ", text, flags=re.S)
        text = re.sub(r"--[^\n]*", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return len(gzip.compress(text.encode(), compresslevel=1, mtime=0))


def amae_sources(b):
    """An Amae program with the files it learns, as the compiler reads them."""
    prog = b["programs"]["amae"]
    files = [prog["file"]] + prog.get("learns", [])
    return [os.path.join(HERE, "programs", f) for f in files]


def machine():
    def sh(cmd):
        try:
            return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()
        except OSError:
            return ""
    quota = sh("cat /sys/fs/cgroup/cpu.max")
    return {
        "cpu": sh("lscpu | sed -n 's/^Model name: *//p'"),
        "logical_cpus_on_host": os.cpu_count(),
        "cgroup_cpu_max": quota,
        "cgroup_memory_max": sh("cat /sys/fs/cgroup/memory.max"),
        "kernel": platform.release(),
        "load_average": open("/proc/loadavg").read().split()[:3],
        "gcc": sh("gcc --version | head -1"),
        "go": sh("go version"),
        "python3": sh("python3 --version"),
        "lua": sh("lua5.4 -v"),
        "amae_commit": sh(f"git -C {ROOT} rev-parse HEAD 2>/dev/null") or os.environ.get("AMAE_COMMIT", ""),
        "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def startup(runs):
    """What starting an empty program costs in every language: the floor
    under the times of the fast programs."""
    os.makedirs(BIN, exist_ok=True)
    empty_c = os.path.join(WORK, "empty.c")
    open(empty_c, "w").write("int main(void) { return 0; }\n")
    subprocess.run(["gcc", "-O2", empty_c, "-o", os.path.join(BIN, "empty-c")], check=True)
    d = tempfile.mkdtemp(dir=WORK)
    open(os.path.join(d, "main.go"), "w").write("package main\n\nfunc main() {}\n")
    env = dict(os.environ, GOCACHE=os.path.join(WORK, "gocache"), GO111MODULE="off", GOPATH=os.path.join(WORK, "gopath"))
    subprocess.run(["go", "build", "-o", os.path.join(BIN, "empty-go"), "main.go"], check=True, cwd=d, env=env)
    shutil.rmtree(d)
    env = dict(os.environ, AMAE_FADE_WARNINGS="0", AMAE_HISTORY=os.path.join(WORK, "compile-history.json"))
    subprocess.run([os.path.join(ROOT, "bin", "tc"), os.path.join(HERE, "costs", "empty.amae"), "-o",
                    os.path.join(BIN, "empty-amae")], check=True, env=env, cwd=ROOT)
    cmds = {"amae": [os.path.join(BIN, "empty-amae")], "c": [os.path.join(BIN, "empty-c")],
            "go": [os.path.join(BIN, "empty-go")], "python3": ["python3", "-c", "pass"], "lua": ["lua5.4", "-e", ""]}
    result = {}
    for lang, cmd in cmds.items():
        samples = [run_once(cmd, [], os.devnull) for _ in range(runs)]
        result[lang] = {"median_wall_s": round(statistics.median(x["wall"] for x in samples), 4),
                        "median_cpu_s": round(statistics.median(x["cpu"] for x in samples), 4),
                        "median_rss_kib": int(statistics.median(x["rss_kib"] for x in samples))}
        print(f"startup {lang:8} {result[lang]['median_wall_s']} s", flush=True)
    with open(os.path.join(RESULTS, "startup.json"), "w") as f:
        json.dump(result, f, indent=1)
        f.write("\n")


def bench(runs, only=None, langs=None):
    os.makedirs(RESULTS, exist_ok=True)
    if not only:
        startup(runs)
    for name, b in SPEC["benchmarks"].items():
        if only and name not in only:
            continue
        size = b["bench_size"]
        result = {"benchmark": name, "size": size, "runs": runs, "machine_before": machine(), "languages": {}}
        baseline = None
        for lang in b["programs"]:
            if langs and lang not in langs:
                continue
            prog = b["programs"][lang]
            cmd = build(name, lang)
            out = os.path.join(WORK, f"{name}-{lang}.out")
            samples = []
            for i in range(runs):
                r = run_once(cmd, [size], out)
                samples.append(r)
                print(f"{name:15} {lang:8} n={size:<9} run {i + 1}: {r['wall']:.2f} s wall, {r['cpu']:.2f} s CPU, {r['rss_kib']} KiB, exit {r['code']}", flush=True)
            data = open(out, "rb").read()
            shutil.copy(out, out + ".kept")
            if lang == "amae":
                sources = amae_sources(b)
                gz = sum(gz_size(p, "amae") for p in sources)
                source = [os.path.relpath(p, ROOT) for p in sources]
            else:
                gz = gz_size(ref_path(name, prog), lang)
                source = prog.get("page") or prog.get("url")
            result["languages"][lang] = {
                "program": prog.get("id", prog.get("file")),
                "source": source,
                "gz_bytes": gz,
                "output_sha256": hashlib.sha256(decoded(name, data)).hexdigest(),
                "exit_codes": sorted({s["code"] for s in samples}),
                "wall_s": [round(s["wall"], 4) for s in samples],
                "cpu_s": [round(s["cpu"], 4) for s in samples],
                "rss_kib": [s["rss_kib"] for s in samples],
                "median_wall_s": round(statistics.median(s["wall"] for s in samples), 4),
                "median_cpu_s": round(statistics.median(s["cpu"] for s in samples), 4),
                "median_rss_kib": int(statistics.median(s["rss_kib"] for s in samples)),
            }
        compare(name, result)
        result["machine_after"] = {"load_average": open("/proc/loadavg").read().split()[:3]}
        path = os.path.join(RESULTS, f"{name}.json")
        if only and os.path.exists(path):
            old = json.load(open(path))
            if old.get("size") == size:
                old["languages"].update(result["languages"])
                result["languages"] = {k: old["languages"][k] for k in LANGS if k in old["languages"]}
        with open(path, "w") as f:
            json.dump(result, f, indent=1)
            f.write("\n")


def compare(name, result):
    """Every language's output of the last measured run, compared with C's."""
    path = lambda lang: os.path.join(WORK, f"{name}-{lang}.out.kept")
    if not os.path.exists(path("c")):
        return
    baseline = decoded(name, open(path("c"), "rb").read())
    for lang, x in result["languages"].items():
        if not os.path.exists(path(lang)):
            continue
        data = decoded(name, open(path(lang), "rb").read())
        if name == "chameneosredux":
            x["output_same_as_c"] = chameneos_ok(data, baseline)
        else:
            x["output_same_as_c"] = data == baseline


def ratio(a, b):
    q = a / max(b, 0.0001)
    return f"{q:.0f}x" if q >= 10 else f"{q:.1f}x"


def tables():
    """The table of RESULTS.md: medians of every benchmark in every language,
    with Amae's time as a multiple of each language's, by the clock and by
    the processor (the programs that use several cores differ in the two)."""
    print("| Benchmark | n | Language | Program | Wall, s | CPU, s | Peak RSS, MiB | Source, gz bytes | Amae / it, wall | Amae / it, CPU |")
    print("|---|---|---|---|---:|---:|---:|---:|---:|---:|")
    for name in SPEC["benchmarks"]:
        path = os.path.join(RESULTS, f"{name}.json")
        if not os.path.exists(path):
            continue
        r = json.load(open(path))
        amae = r["languages"].get("amae")
        for lang in LANGS:
            if lang not in r["languages"]:
                continue
            x = r["languages"][lang]
            wall = cpu = ""
            if amae and lang != "amae":
                wall = ratio(amae["median_wall_s"], x["median_wall_s"])
                cpu = ratio(amae["median_cpu_s"], x["median_cpu_s"])
            mark = "" if x["output_same_as_c"] in (True, None) else " (output differs)"
            print(f"| {name} | {r['size']} | {lang} | {x['program']}{mark} | {x['median_wall_s']:.3f} | {x['median_cpu_s']:.3f} | "
                  f"{x['median_rss_kib'] / 1024:.1f} | {x['gz_bytes']} | {wall} | {cpu} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["fetch", "check", "bench", "costs", "tables", "compare"])
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--only", default="")
    ap.add_argument("--langs", default="")
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    only = [x for x in a.only.split(",") if x]
    langs = [x for x in a.langs.split(",") if x]
    if a.what == "fetch":
        fetch()
    elif a.what == "check":
        sys.exit(0 if check(langs, only) else 1)
    elif a.what == "bench":
        bench(a.runs, only, langs)
    elif a.what == "compare":
        for name in SPEC["benchmarks"]:
            path = os.path.join(RESULTS, f"{name}.json")
            if os.path.exists(path):
                r = json.load(open(path))
                compare(name, r)
                with open(path, "w") as f:
                    json.dump(r, f, indent=1)
                    f.write("\n")
    elif a.what == "costs":
        import costs
        costs.main(a.runs, a.only.split(",") if a.only else None)
    else:
        tables()


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    main()
