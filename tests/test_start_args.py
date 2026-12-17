"""Positional start arguments (`arguments`) and AMAE_CLOCK=monotonic on every
platform: hosted, bare (QEMU), wasm (wasm3, WAMR and lib/wasm.amae through
amae-wasm) and kernel (compiled; make test-kernel runs the image).

The wasm case is the operating system's protocol module (shared/spec.md
section 10 of self-modifying-os): a start event with the arguments
`protocol 0` must reach the program, and its step must not end the instance
with 256 + 64, the usage error.

Bare and wasm checks skip when QEMU or the wasm hosts are missing, unless
AMAE_REQUIRE_BARE=1 or AMAE_REQUIRE_WASM=1 asks for them.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
WASM_BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build' / 'wasm'))
sys.path.insert(0, str(ROOT / 'tests' / 'bare'))
import runner  # noqa: E402 -- the bare runner lives beside the bare tests, found once sys.path holds them

ARGS = '''written by "tests"
soul s
 let given = arguments
 say length of given
 let i = 1
 while i <= length of given
  say "[" + given[i] + "]"
  i = i + 1
 end
end
'''
# `arguments` stays an ordinary name for a soul that has a variable of it.
SHADOW = '''written by "tests"
soul s
 let arguments = 3
 say arguments + 1
end
'''
CLOCK = '''written by "tests"
soul s
 let t0 = now
 wait 1 seconds
 let waited = now - t0
 if waited >= 1 and waited < 30
  say "a second"
 else
  say "moved by " + waited
 end
end
'''
NOW = '''written by "tests"
soul s
 say now
end
'''


def env_for(tmp, **extra):
    env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=str(Path(tmp) / 'memory.json'),
               AMAE_HISTORY=str(Path(tmp) / 'history.json'))
    for name in ('AMAE_PLATFORM', 'AMAE_CLOCK', 'AMAE_FATE', 'AMAE_DETERMINISTIC'):
        env.pop(name, None)
    env.update(extra)
    return env


def build(source, tmp, platform=None):
    """Compile `source` with bin/tc; the output path, or a failure."""
    tmp = Path(tmp)
    src = tmp / 'prog.amae'
    src.write_text(source)
    out = tmp / ('prog.wasm' if platform == 'wasm' else 'prog.o' if platform else 'prog')
    flags = [f'--platform={platform}'] if platform else []
    r = subprocess.run([str(ROOT / 'bin' / 'tc'), *flags, str(src), '-o', str(out)],
                       capture_output=True, text=True, env=env_for(tmp))
    if r.returncode:
        raise AssertionError(f'bin/tc {" ".join(flags)} failed: {r.stderr}')
    return out


def setUpModule():
    subprocess.run(['make', '-s', '-C', str(ROOT), 'build/tc-core'], check=True)


class Hosted(unittest.TestCase):
    def run_args(self, source, args, **env):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-') as tmp:
            prog = build(source, tmp)
            return subprocess.run([str(prog), *args], capture_output=True, text=True, timeout=30,
                                  env=env_for(tmp, **env))

    def test_no_arguments_is_an_empty_list(self):
        r = self.run_args(ARGS, [])
        self.assertEqual((r.stdout, r.stderr, r.returncode), ('0\n', '', 0))

    def test_positional_arguments_reach_the_program(self):
        r = self.run_args(ARGS, ['protocol', '0'])
        self.assertEqual((r.stdout, r.returncode), ('2\n[protocol]\n[0]\n', 0), r.stderr)

    def test_flags_stay_flags_and_double_dash_ends_them(self):
        r = self.run_args(ARGS, ['a', '--patience=1000', 'b c', '--feelings', '--', '--patience=1', '-x'])
        self.assertEqual((r.stdout, r.returncode), ('4\n[a]\n[b c]\n[--patience=1]\n[-x]\n', 0), r.stderr)

    def test_unknown_flag_is_still_a_usage_error(self):
        r = self.run_args(ARGS, ['protocol', '--nope'])
        self.assertEqual((r.stdout, r.stderr, r.returncode), ('', 'unknown flag --nope\n', 64))

    def test_lineage_still_ends_before_the_program(self):
        r = self.run_args(ARGS, ['x', '--lineage'])
        self.assertEqual(r.returncode, 0)
        self.assertNotIn('[x]', r.stdout)

    def test_a_variable_named_arguments_keeps_its_meaning(self):
        r = self.run_args(SHADOW, ['x'])
        self.assertEqual((r.stdout, r.returncode), ('4\n', 0), r.stderr)

    def test_monotonic_clock_ends_a_wait(self):
        began = time.monotonic()
        r = self.run_args(CLOCK, [], AMAE_CLOCK='monotonic')
        self.assertEqual((r.stdout, r.stderr, r.returncode), ('a second\n', '', 0))
        self.assertGreaterEqual(time.monotonic() - began, 1.0)

    def test_monotonic_now_is_the_monotonic_clock(self):
        r = self.run_args(NOW, [], AMAE_CLOCK='monotonic')
        # CLOCK_MONOTONIC counts from an arbitrary point, here the boot of the
        # machine, never from 1970
        self.assertLess(float(r.stdout), 1e9, r.stdout)
        self.assertLess(abs(float(r.stdout) - time.clock_gettime(time.CLOCK_MONOTONIC)), 60)

    def test_a_number_keeps_its_meaning(self):
        r = self.run_args(NOW, [], AMAE_CLOCK='12.5')
        self.assertEqual((r.stdout, r.returncode), ('12.5\n', 0))


def wasm_hosts():
    hosts = [('wasm3', [str(WASM_BUILD / 'host-wasm3')]), ('wamr', [str(WASM_BUILD / 'host-wamr')]),
             ('lib/wasm.amae', [sys.executable, str(ROOT / 'tests' / 'wasm' / 'host-amae' / 'amae-wasm')])]
    present = (WASM_BUILD / 'host-wasm3').exists() and (WASM_BUILD / 'host-wamr').exists()
    if not present:
        if os.environ.get('AMAE_REQUIRE_WASM') == '1':
            raise AssertionError('the wasm hosts are missing; run make wasm-hosts')
        raise unittest.SkipTest('the wasm hosts are not built (make wasm-hosts)')
    return hosts


class Wasm(unittest.TestCase):
    def setUp(self):
        # Check the hosts before building: the module needs wasm-ld, which only the wasm job installs.
        wasm_hosts()

    def test_protocol_start_event_reaches_the_program(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-wasm-') as tmp:
            module = build(ARGS, tmp, 'wasm')
            for name, host in wasm_hosts():
                steps = Path(tmp) / f'steps-{name.replace("/", "-")}'
                r = subprocess.run([*host, f'--steps-out={steps}', str(module), 'protocol', '0'],
                                   capture_output=True, text=True, timeout=300, env=env_for(tmp))
                with self.subTest(host=name):
                    self.assertEqual((r.stdout, r.returncode), ('2\n[protocol]\n[0]\n', 0), r.stderr)
                    first = steps.read_text().splitlines()[0].split()
                    # the start event (kind 1) ends the program with 256 + 0, not 256 + 64
                    self.assertEqual(first, ['1', '256'])

    def test_unknown_flag_ends_the_start_with_64(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-wasm-') as tmp:
            module = build(ARGS, tmp, 'wasm')
            for name, host in wasm_hosts()[:2]:
                r = subprocess.run([*host, str(module), 'protocol', '--nope'],
                                   capture_output=True, text=True, timeout=60, env=env_for(tmp))
                with self.subTest(host=name):
                    self.assertEqual((r.stdout, r.returncode), ('', 64), r.stderr)
                    self.assertIn('unknown flag --nope', r.stderr)

    def test_monotonic_clock_is_the_event_clock(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-wasm-') as tmp:
            module = build(CLOCK, tmp, 'wasm')
            for name, host in wasm_hosts():
                began = time.monotonic()
                r = subprocess.run([*host, '--env', 'AMAE_CLOCK=monotonic', '--wall-ns=5000000000000',
                                    str(module)], capture_output=True, text=True, timeout=300, env=env_for(tmp))
                with self.subTest(host=name):
                    self.assertEqual((r.stdout, r.returncode), ('a second\n', 0), r.stderr)
                    self.assertGreaterEqual(time.monotonic() - began, 1.0)


class Bare(unittest.TestCase):
    def setUp(self):
        if not shutil.which('qemu-system-x86_64'):
            if os.environ.get('AMAE_REQUIRE_BARE') == '1':
                raise AssertionError('qemu-system-x86_64 is missing')
            self.skipTest('qemu-system-x86_64 is not installed')
        subprocess.run(['make', '-s', '-C', str(ROOT), 'build/bare/libamae.a', 'runtime/bare/kernel.o'],
                       check=True, capture_output=True)

    def image(self, source, tmp):
        obj = build(source, tmp, 'bare')
        elf, mb = Path(tmp) / 'prog.elf', Path(tmp) / 'prog.mb'
        subprocess.run([os.environ.get('CC', 'cc'), '-ffreestanding', '-nostdlib', '-mno-red-zone', '-fno-pic',
                        '-no-pie', '-static', str(ROOT / 'runtime/bare/kernel.o'), str(obj),
                        str(ROOT / 'build/bare/libamae.a'), '-T', str(ROOT / 'runtime/bare/kernel.ld'),
                        '-o', str(elf)], check=True, capture_output=True)
        subprocess.run(['objcopy', '-O', 'elf32-i386', str(elf), str(mb)], check=True, capture_output=True)
        return mb

    def test_arguments_on_the_boot_command_line(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-bare-') as tmp:
            out, err, code = runner.boot(self.image(ARGS, tmp), ['protocol', '0', '--', '--x', 'NAME=v'])
            # a NAME=value word is the environment on bare, even after --
            self.assertEqual((out, code), (b'3\n[protocol]\n[0]\n[--x]\n', 0), err)
            out, err, code = runner.boot(self.image(ARGS, tmp), ['--nope'])
            self.assertEqual((out, err, code), (b'', b'unknown flag --nope\n', 64))

    def test_monotonic_clock_ends_a_wait(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-bare-') as tmp:
            out, err, code = runner.boot(self.image(CLOCK, tmp), ['AMAE_CLOCK=monotonic'], timeout=60)
            self.assertEqual((out, code), (b'a second\n', 0), err)


class Kernel(unittest.TestCase):
    def test_kernel_compiles_arguments(self):
        with tempfile.TemporaryDirectory(prefix='amae-start-args-kernel-') as tmp:
            self.assertTrue(build(ARGS, tmp, 'kernel').exists())


if __name__ == '__main__':
    unittest.main()
