"""Regions and ports on hosted (docs/design/kernel.md 6.1, 6.4, 12; ADR-K2).

A program reaches memory only through regions granted to it and ports only
through granted port ranges. On hosted the grants come from the file that
AMAE_REGIONS names, each backed by a file mapped shared, so these tests can
look at the memory a program wrote. They check that a region is a view (a
store through any name of it reaches the backing file), that every access
is checked against the grant's bounds and rights with an error that names
the line, the region and the offset, that MMIO regions take only aligned
32-bit accesses, that ports are checked against the granted ranges, that a
region in a letter binds the same memory in the other instance, that a
malformed grant file is refused, and that wasm rejects the constructs while
bare, which grants nothing, fails at run time.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CORE = ROOT / 'build' / 'tc-core'
HERE = ROOT / 'tests' / 'regions'

GRANTS = '''# grants of the region tests
shared, 4096, rw, shared.bin
table, 64, r, table.bin
boot record, 256, r, boot.bin
storage, 16, rw mmio, storage.bin
port com3, 1000, 8, rw, com3.bin
port pm timer, 0x608, 4, r, pm.bin
'''


def setUpModule():
    subprocess.run(['make', '-s', '-C', str(ROOT), 'build/tc-core'], check=True)


def grants(directory):
    """The grant file and its backing files in directory; its path."""
    directory = Path(directory)
    (directory / 'regions').write_text(GRANTS)
    (directory / 'shared.bin').write_bytes(bytes(4096))
    (directory / 'table.bin').write_bytes(bytes(range(64)))
    (directory / 'boot.bin').write_bytes(bytes(256))
    (directory / 'storage.bin').write_bytes(bytes(16))
    (directory / 'com3.bin').write_bytes(bytes(8))
    (directory / 'pm.bin').write_bytes(bytes([1, 2, 3, 4]))
    return directory / 'regions'


def environment(tmp, **extra):
    env = dict(os.environ, AMAE_LIB=str(ROOT / 'lib'), AMAE_MEMORY=str(Path(tmp) / 'memory.json'),
               AMAE_HISTORY=str(Path(tmp) / 'history.json'))
    env.pop('AMAE_REGIONS', None)
    env.pop('AMAE_PLATFORM', None)
    env.update(extra)
    return env


def build(source, tmp, platform='hosted'):
    exe = Path(tmp) / (Path(source).stem + ('.o' if platform == 'bare' else ''))
    result = subprocess.run([str(ROOT / 'bin/tc'), f'--platform={platform}', str(source), '-o', str(exe)],
                            capture_output=True, text=True, env=environment(tmp))
    if result.returncode:
        raise AssertionError(result.stderr)
    return exe


def run(source, tmp, regions=None):
    exe = build(source, tmp)
    extra = {'AMAE_REGIONS': str(regions)} if regions else {}
    result = subprocess.run([str(exe)], capture_output=True, text=True, cwd=tmp, timeout=60,
                            env=environment(tmp, **extra))
    return result.returncode, result.stdout, result.stderr


class Regions(unittest.TestCase):
    def test_a_region_is_a_view(self):
        """A store through a second name, a ritual's parameter or a list item
        reaches the backing file; copy is how bytes leave a region."""
        with tempfile.TemporaryDirectory() as tmp:
            regions = grants(tmp)
            code, out, err = run(HERE / 'binding.amae', tmp, regions)
            self.assertEqual((code, err), (0, ''))
            self.assertEqual(out.splitlines(), [
                '305419896', '7', '255', 'region "shared"', '["region \\"shared\\""]', '4096', '1', '0',
                '78563412', '305419896', '99', '13398', '50462976'])
            memory = (Path(tmp) / 'shared.bin').read_bytes()
            self.assertEqual(memory[0], 255)
            self.assertEqual(memory[8:12], (305419896).to_bytes(4, 'little'))
            self.assertEqual(memory[12:16], bytes([7, 0, 0, 0]))
            self.assertEqual(memory[16:20], bytes([0xab] * 4))
            self.assertEqual(memory[20:24], (99).to_bytes(4, 'little'))
            self.assertEqual(memory[24:26], bytes([0x56, 0x34]))
            self.assertEqual(memory[26:], bytes(4096 - 26))
            self.assertEqual((Path(tmp) / 'table.bin').read_bytes(), bytes(range(64)))

    def test_bounds_and_rights(self):
        """Out of bounds, a write to a read-only region, the ICR offset in a
        short region and MMIO widths: each an error with the region and the
        offset, which endure catches; unendured, the line and exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            regions = grants(tmp)
            code, out, err = run(HERE / 'errors.amae', tmp, regions)
            self.assertEqual(out.splitlines(), [
                '5',
                'u32 at offset 4094 does not fit in region "shared" of length 4096',
                'byte at offset 0 is a write into region "table", which is granted read-only',
                'the target of copy at offset 0 is a write into region "table", which is granted read-only',
                'fill at offset 0 is a write into region "table", which is granted read-only',
                'u32 at offset 768 does not fit in region "boot record" of length 256',
                'u16 at offset 4: region "storage" holds a device\'s registers and takes only aligned u32 accesses',
                'u32 at offset 2: region "storage" holds a device\'s registers and takes only aligned u32 accesses',
                'the source of copy at offset 0: region "storage" holds a device\'s registers and takes only aligned u32 accesses',
                'no region "apic" is granted to this program',
                'region needs a name in words, not 7',
                '0'])
            self.assertEqual(code, 1)
            self.assertEqual(err, 'amae: line 62, ana: u32 at offset 4096 does not fit in region "shared" of length 4096\n')
            self.assertEqual((Path(tmp) / 'table.bin').read_bytes(), bytes(range(64)))
            self.assertEqual((Path(tmp) / 'boot.bin').read_bytes(), bytes(256))
            self.assertEqual((Path(tmp) / 'storage.bin').read_bytes(), bytes([0, 0, 0, 0, 5]) + bytes(11))
            self.assertEqual((Path(tmp) / 'shared.bin').read_bytes(), bytes(4096))

    def test_ports(self):
        """in and out reach every port of a granted range, little-endian, and
        nothing else; a read-only range refuses out."""
        with tempfile.TemporaryDirectory() as tmp:
            regions = grants(tmp)
            code, out, err = run(HERE / 'ports.amae', tmp, regions)
            self.assertEqual(out.splitlines(), [
                '1000', '65', '16706', '1', '67305985', '4',
                'out u8 at port 1544 is a write into port range "pm timer", which is granted read-only',
                'in u8 at port 1008 is outside every port range granted to this program',
                'in u16 at port 1007 is outside every port range granted to this program',
                'no port range "com1" is granted to this program',
                'out u8 works on whole numbers, not x'])
            self.assertEqual(code, 1)
            self.assertEqual(err, 'amae: line 40, ana: out u8 at port 1544 is a write into port range "pm timer", '
                                  'which is granted read-only\n')
            self.assertEqual((Path(tmp) / 'com3.bin').read_bytes(), bytes([0x41, 0x42, 0x41, 0, 1, 0, 0, 0]))
            self.assertEqual((Path(tmp) / 'pm.bin').read_bytes(), bytes([1, 2, 3, 4]))

    def test_nothing_granted(self):
        """Without AMAE_REGIONS nothing is granted; region, port and out stay
        names where no construct follows them."""
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(HERE / 'unset.amae', tmp)
            self.assertEqual((code, out), (1, '12\n'))
            self.assertEqual(err, 'amae: line 8, ana: no region "shared" is granted to this program\n')

    def test_malformed_grants(self):
        cases = [
            ('x, 10, rw', 'line 1: a region takes four fields: name, size, rights, file'),
            ('x, 0, rw, shared.bin', 'line 1: the size is a number of bytes from 1, not "0"'),
            ('x, ten, rw, shared.bin', 'line 1: the size is a number of bytes from 1, not "ten"'),
            ('x, 10, rx, shared.bin', 'line 1: rights are r or rw, or r mmio or rw mmio, not "rx"'),
            ('x, 10, rw, missing.bin', 'line 1: cannot open {tmp}/missing.bin: No such file or directory'),
            ('x, 9000, rw, shared.bin', 'line 1: {tmp}/shared.bin holds 4096 bytes, fewer than the 9000 granted'),
            ('# two\nx, 1, r, shared.bin\nx, 2, r, shared.bin', 'line 3: region "x" is granted twice'),
            (', 1, r, shared.bin', 'line 1: the grant has no name'),
            ('port c, 70000, 1, rw, shared.bin', 'line 1: the first port is a number from 0 to 65535, not "70000"'),
            ('port c, 65535, 2, rw, shared.bin',
             'line 1: the count of ports is a number from 1 that ends the range by port 65535, not "2"'),
            ('port c, 1, 1, rw mmio, shared.bin', 'line 1: rights are r or rw, not "rw mmio"'),
            ('port c, 1, 1, rw', 'line 1: a port range takes five fields: port NAME, first port, count, rights, file'),
            ('port, 1, 1, r, shared.bin', 'line 1: the grant has no name'),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            exe = build(HERE / 'unset.amae', tmp)
            (Path(tmp) / 'shared.bin').write_bytes(bytes(4096))
            bad = Path(tmp) / 'bad'
            for text, message in cases:
                with self.subTest(grant=text):
                    bad.write_text(text + '\n')
                    result = subprocess.run([str(exe)], capture_output=True, text=True, cwd=tmp,
                                            env=environment(tmp, AMAE_REGIONS=str(bad)))
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stderr, 'amae: line 8, ana: AMAE_REGIONS %s, %s\n' % (
                        bad, message.format(tmp=tmp)))
            result = subprocess.run([str(exe)], capture_output=True, text=True, cwd=tmp,
                                    env=environment(tmp, AMAE_REGIONS=str(Path(tmp) / 'none')))
            self.assertEqual(result.stderr, 'amae: line 8, ana: AMAE_REGIONS %s/none: cannot read it: '
                                            'No such file or directory\n' % tmp)

    def test_a_region_in_a_letter_binds_the_same_memory(self):
        """Two instances that share a grant: a region sent as a letter arrives
        as the receiver's region of that name, and its store reaches the
        sender's view."""
        with tempfile.TemporaryDirectory() as tmp:
            regions = grants(tmp)
            ana, vera = build(HERE / 'letter-ana.amae', tmp), build(HERE / 'letter-vera.amae', tmp)
            common = dict(AMAE_REGIONS=str(regions), AMAE_MACHINE=str(Path(tmp) / 'machine'))
            first = subprocess.Popen([str(ana)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp,
                                     env=environment(tmp, AMAE_INSTANCE='0', **common))
            try:
                second = subprocess.run([str(vera)], capture_output=True, text=True, cwd=tmp, timeout=60,
                                        env=environment(tmp, AMAE_INSTANCE='1', **common))
                out, err = first.communicate(timeout=60)
            finally:
                if first.poll() is None:
                    first.kill()
                    first.wait()
            self.assertEqual((second.returncode, second.stdout, second.stderr), (0, 'region "shared"\n', ''))
            self.assertEqual((first.returncode, out, err), (0, 'stored\n77\n', ''))
            self.assertEqual((Path(tmp) / 'shared.bin').read_bytes()[:4], (77).to_bytes(4, 'little'))

    def test_wasm_rejects_every_construct(self):
        source = ('written by "tests"\n\nsoul ana\n    let r = region "x"\n    let p = port "y"\n'
                  '    say in u8 of p\n    out u16 1 to p\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([str(CORE)], input=source, capture_output=True, text=True,
                                    env=environment(tmp, AMAE_PLATFORM='wasm'))
            tail = 'build it for hosted or bare: a WebAssembly module reaches the machine only through the seven amae imports\n'
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr,
                             'amae: line 4: region needs memory granted to the program, and the wasm platform has none;\n' + tail +
                             'amae: line 5: port needs a port range granted to the program, and the wasm platform has none;\n' + tail +
                             'amae: line 6: in u8 needs a port range granted to the program, and the wasm platform has none;\n' + tail +
                             'amae: line 7: out u16 needs a port range granted to the program, and the wasm platform has none;\n' + tail)

    def test_bare_grants_nothing(self):
        """The bare test kernel has no partition record: the program compiles
        and fails at run time as hosted does without AMAE_REGIONS."""
        subprocess.run(['nice', 'make', '-s', '-C', str(ROOT), 'build/bare/libamae.a', 'runtime/bare/kernel.o'],
                       check=True)
        sys.path.insert(0, str(ROOT / 'tests/bare'))
        from golden import compile_image
        from runner import boot
        with tempfile.TemporaryDirectory() as tmp:
            image, result = compile_image(HERE / 'unset.amae', Path(tmp))
            self.assertIsNotNone(image, result.stderr)
            self.assertEqual(boot(image, ['--feelings']), (
                b'12\n', b'amae: line 8, ana: no region "shared" is granted to this program\n', 1))


if __name__ == '__main__':
    unittest.main()
