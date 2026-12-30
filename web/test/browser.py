#!/usr/bin/env python3
"""The labs in a real browser: every check passes with the solution and fails
with the starter and with a wrong answer.

    python3 web/test/browser.py <dist or URL> [--shots DIR]

With a directory it serves it itself; with a URL (the amae-lab or
amae-handbook application, for instance through a port-forward) it tests what
is deployed. Needs Playwright for Python with Chromium.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import pathlib
import sys
import threading
import time

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
LABS = ["souls", "meetings", "heart", "memory", "scars", "letters"]
# The first compile loads the compiler and Clang (about a hundred megabytes).
FIRST_TIMEOUT_MS = 300_000
TIMEOUT_MS = 120_000


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".wasm": "application/wasm", ".js": "text/javascript", ".o": "application/octet-stream"}

    def log_message(self, *args):  # noqa: D401 -- quiet server
        pass


def serve(directory: pathlib.Path) -> str:
    handler = functools.partial(Handler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/"


passed = failed = 0


def report(ok: bool, text: str, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ✅ {text}", flush=True)
    else:
        failed += 1
        print(f"  ❌ {text}", flush=True)
        if detail:
            print("     " + detail.replace("\n", "\n     ")[:1500], flush=True)


def attempt(page, source: str, timeout: int) -> tuple[str, str, str]:
    page.fill("#source", source)
    page.click("#check")
    page.wait_for_function(
        "() => !document.querySelector('#check').disabled && document.querySelector('#verdict').className !== 'verdict'",
        timeout=timeout)
    return (page.get_attribute("#verdict", "class") or "", page.inner_text("#verdict"), page.inner_text("#output"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--shots")
    a = ap.parse_args()
    base = a.target if a.target.startswith("http") else serve(pathlib.Path(a.target))
    base = base if base.endswith("/") else base + "/"
    shots = pathlib.Path(a.shots) if a.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        print("Handbook")
        for path, title in [("index.html", "Amae"), ("tutorial.html", "Learning Amae"),
                            ("reference.html", "Amae reference"), ("ru/tutorial.html", "Amae")]:
            r = page.goto(base + path)
            report(r is not None and r.ok and title in page.title(), f"{path} opens: {page.title()}")
        page.goto(base + "tutorial.html#5-trust-promises-and-bonds")
        report(page.locator('[id="5-trust-promises-and-bonds"]').count() == 1,
               "a tutorial anchor in GitHub's form leads to its chapter")
        if shots:
            page.goto(base + "index.html")
            page.screenshot(path=str(shots / "handbook-index.png"))
            page.goto(base + "tutorial.html#6-the-heart-and-the-knife")
            page.screenshot(path=str(shots / "handbook-tutorial.png"))

        print("\nLabs")
        first = True
        page.goto(base + "lab.html")
        page.evaluate("localStorage.clear()")
        for lab in LABS:
            page.goto(base + f"lab.html#{lab}")
            page.reload()
            page.wait_for_selector("#title:not(:empty)")
            starter = page.input_value("#source")
            t0 = time.time()
            cls, text, out = attempt(page, starter, FIRST_TIMEOUT_MS if first else TIMEOUT_MS)
            first = False
            report("bad" in cls, f"{lab}: the starter does not pass ({text.splitlines()[0] if text else '—'}), {time.time() - t0:.1f} s")
            if shots:
                page.screenshot(path=str(shots / f"lab-{lab}-starter.png"))
            wrong = HERE / "wrong" / f"{lab}.amae"
            if wrong.exists():
                cls, text, out = attempt(page, wrong.read_text(encoding="utf-8"), TIMEOUT_MS)
                report("bad" in cls, f"{lab}: a wrong answer does not pass ({text.splitlines()[0] if text else '—'})")
            t0 = time.time()
            cls, text, out = attempt(page, (HERE / "solutions" / f"{lab}.amae").read_text(encoding="utf-8"), TIMEOUT_MS)
            report("ok" in cls, f"{lab}: the solution passes, {time.time() - t0:.1f} s", f"{text}\n{out}")
            if shots:
                page.screenshot(path=str(shots / f"lab-{lab}-done.png"))
        done = page.locator(".lab-list .done").count()
        report(done == len(LABS), f"every lab is marked done in the list ({done} of {len(LABS)})")
        if shots:
            page.screenshot(path=str(shots / "lab-all-done.png"))
        report(not errors, "no script errors on the pages", "\n".join(errors))
        browser.close()

    print(f"\nTotal: passed {passed}, failed {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
