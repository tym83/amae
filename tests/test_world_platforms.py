"""`hear world` on bare and wasm: the world a board or a host feeds.

On hosted the world is standard input. On wasm the host feeds it with world
events (runtime/wasm/events.h); the reference hosts do so with --world=FILE.
On bare the kernel asks bare_world_read (runtime/bare/io.h), which by
default reads COM1 up to the byte 0x04. Every golden program whose only
operating-system construct is `hear world` runs here with its recorded input
on both wasm hosts and in QEMU, and must say exactly what it said on hosted,
on run counts 0 and 1."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
GOLDEN = Path(os.environ.get('AMAE_GOLDEN_ROOT', ROOT / 'tests/golden'))
WASM_BUILD = Path(os.environ.get('AMAE_WASM_BUILD', ROOT / 'build/wasm'))
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tests/bare'))
from test_reject import world_only  # noqa: E402 -- imported after sys.path is extended with the test helpers

ECHO = '''written by "world test"
soul listener
    hear world into line
    while line != 0
        say "heard " + line
        hear world into line
    end
    say "the world fell silent"
end
'''


def cases():
    names = sorted(world_only())
    if len(names) < 6:
        raise AssertionError(f'only {len(names)} golden programs hear the world alone: {names}')
    return [GOLDEN / name for name in names]


def arguments(case):
    args = ['--feelings']
    if (case / 'patience').exists():
        args.append('--patience=' + (case / 'patience').read_text().strip())
    env = [line for line in (case / 'environment').read_text().splitlines() if line] \
        if (case / 'environment').exists() else []
    return args, env


def recorded(case, k):
    return tuple((case / f'{part}{k}').read_bytes() for part in ('out', 'err', 'code'))


def world_of(case):
    return (case / 'input').read_bytes() if (case / 'input').exists() else b''


class WorldPlatforms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name)
        cls.env = dict(os.environ, AMAE_MEMORY=str(cls.work / 'memory'), AMAE_HISTORY=str(cls.work / 'history'))
        cls.env.pop('AMAE_PLATFORM', None)
        (cls.work / 'echo.amae').write_text(ECHO)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tc(self, source, *args):
        directory = self.work / Path(source).parent.name
        directory.mkdir(exist_ok=True)
        local = directory / 'source.amae'
        local.write_bytes(Path(source).read_bytes())    # recordings never travel with the source
        return local, subprocess.run([str(ROOT / 'bin/tc'), str(local), *map(str, args)], cwd=directory,
                                     env=self.env, capture_output=True)

    def test_kernel_platform_still_refuses(self):
        _, result = self.tc(self.work / 'echo.amae', '--platform=kernel', '-c')
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'amae: line 3: hear world needs an operating system, and the kernel platform has none;',
                      result.stderr)

    def hosts(self):
        hosts = [WASM_BUILD / f'host-{engine}' for engine in ('wasm3', 'wamr')]
        if not all(h.exists() for h in hosts):
            if os.environ.get('AMAE_REQUIRE_WASM') == '1':
                self.fail('the wasm reference hosts are not built (make wasm-hosts)')
            self.skipTest('the wasm reference hosts are not built (make wasm-hosts)')
        return hosts

    def wasm(self, source):
        local, result = self.tc(source, '--platform=wasm', '-o', 'prog.wasm')
        self.assertEqual(result.returncode, 0, result.stderr)
        return local.parent / 'prog.wasm'

    def test_wasm_echo(self):
        hosts = self.hosts()
        module = self.wasm(self.work / 'echo.amae')
        said = b'one\ntwo\n' + b'x' * 9000 + b'\nlast line without its end'
        expected = b'heard one\nheard two\nheard ' + b'x' * 9000 + b'\nheard last line without its end\n' \
            b'the world fell silent\n'
        for host in hosts:
            with self.subTest(host=host.name):
                run = subprocess.run([str(host), '--world=-', str(module)], input=said, capture_output=True,
                                     timeout=120)
                self.assertEqual((run.stdout, run.stderr, run.returncode), (expected, b'', 0))
                empty = subprocess.run([str(host), f'--world={os.devnull}', str(module)], capture_output=True,
                                       timeout=120)
                self.assertEqual((empty.stdout, empty.returncode), (b'the world fell silent\n', 0))
                # a host that feeds no world: the soul waits for it, and nothing can come
                none = subprocess.run([str(host), str(module)], capture_output=True, stdin=subprocess.DEVNULL,
                                      timeout=120)
                self.assertEqual(none.returncode, 70)
                self.assertIn(b'every soul waits for an event, and none can come', none.stderr)
                journal = self.work / f'echo-{host.name}.journal'
                recorded_run = subprocess.run([str(host), '--world=-', f'--journal-out={journal}', str(module)],
                                              input=said, capture_output=True, timeout=120)
                replay = subprocess.run([str(host), f'--journal-in={journal}', str(module)], capture_output=True,
                                        timeout=120)
                self.assertEqual((replay.stdout, replay.returncode), (recorded_run.stdout, 0))
                self.assertEqual(recorded_run.stdout, expected)

    def test_wasm_golden(self):
        hosts = self.hosts()
        for case in cases():
            module = self.wasm(case / 'prog.amae')
            args, env = arguments(case)
            world = self.work / f'{case.name}.world'
            world.write_bytes(world_of(case))
            options = [f'--world={world}']
            for pair in env:
                options += ['--env', pair]
            for host in hosts:
                for k in (0, 1):
                    with self.subTest(program=case.name, host=host.name, run=k):
                        run = subprocess.run([str(host), *options, f'--runs={k}', str(module), *args],
                                             capture_output=True, timeout=300)
                        self.assertEqual((run.stdout, run.stderr, str(run.returncode).encode()), recorded(case, k))

    @unittest.skipUnless(os.environ.get('AMAE_REQUIRE_QEMU') == '1' or
                         subprocess.run(['sh', '-c', 'command -v qemu-system-x86_64'],
                                        capture_output=True).returncode == 0, 'no QEMU')
    def test_bare(self):
        from runner import boot
        subprocess.run(['nice', 'make', '-j4', 'build/bare/libamae.a', 'runtime/bare/kernel.o'], cwd=ROOT,
                       check=True, capture_output=True)

        def image(source):
            local, result = self.tc(source, '--platform=bare', '-o', 'prog.o')
            self.assertEqual(result.returncode, 0, result.stderr)
            d = local.parent
            subprocess.run([os.environ.get('CC', 'cc'), '-nostdlib', '-static', '-no-pie',
                            str(ROOT / 'runtime/bare/kernel.o'), str(d / 'prog.o'), str(ROOT / 'build/bare/libamae.a'),
                            '-T', str(ROOT / 'runtime/bare/kernel.ld'), '-o', str(d / 'prog.elf')],
                           check=True, capture_output=True)
            subprocess.run(['objcopy', '-O', 'elf32-i386', str(d / 'prog.elf'), str(d / 'prog.mb')], check=True)
            return d / 'prog.mb'

        echo = image(self.work / 'echo.amae')
        self.assertEqual(boot(echo, timeout=60, world=b'one\ntwo\nlast'),
                         (b'heard one\nheard two\nheard last\nthe world fell silent\n', b'', 0))
        self.assertEqual(boot(echo, timeout=60, world=b''), (b'the world fell silent\n', b'', 0))
        for case in cases():
            mb = image(case / 'prog.amae')
            args, env = arguments(case)
            for k in (0, 1):
                with self.subTest(program=case.name, run=k):
                    out, err, code = boot(mb, args + env + [f'amae.runs={k}'], timeout=120, world=world_of(case))
                    self.assertEqual((out, err, str(code).encode()), recorded(case, k))


if __name__ == '__main__':
    unittest.main()
