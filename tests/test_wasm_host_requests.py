"""Pod-only integration test of requests through the real Amae wasm interpreter."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


def leb(n):
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def section(n, data):
    return bytes([n]) + leb(len(data)) + data


def string(value):
    return leb(len(value)) + value


def module():
    # (import "amae" "lineage_write" (func (param i32 i32 i32) (result i32)))
    # ask() calls it with request=7, pointer=32, length=3; answer(ptr) reads
    # the status word of the answer event. No external wasm engine is needed.
    types = b'\x03\x60\x03\x7f\x7f\x7f\x01\x7f\x60\x00\x01\x7f\x60\x01\x7f\x01\x7f'
    imports = b'\x01' + string(b'amae') + string(b'lineage_write') + b'\x00\x00'
    exports = b'\x03' + string(b'memory') + b'\x02\x00' + string(b'ask') + b'\x00\x01'
    exports += string(b'answer') + b'\x00\x02'
    ask = b'\x00\x41\x07\x41\x20\x41\x03\x10\x00\x0b'
    answer = b'\x00\x20\x00\x28\x02\x18\x0b'
    code = b'\x02' + leb(len(ask)) + ask + leb(len(answer)) + answer
    return (b'\x00asm\x01\x00\x00\x00' + section(1, types) + section(2, imports) +
            section(3, b'\x02\x01\x02') + section(5, b'\x01\x00\x01') + section(7, exports) +
            section(10, code) + section(11, b'\x01\x00\x41\x20\x0b\x03abc'))


class HostRequests(unittest.TestCase):
    def test_request_survives_until_host_answer(self):
        subprocess.run(['nice', 'make', '-j4', 'build/tc-core'], cwd=ROOT, check=True)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            binary = module()
            source = (ROOT / 'tests/wasm/host-requests.amae').read_text()
            source = source.replace('MODULE_SIZE', str(len(binary))).replace(
                'MODULE_BYTES', '\n'.join(f'    put byte {v} at {i} in bin' for i, v in enumerate(binary)))
            (work / 'probe.amae').write_text(source)
            subprocess.run(['cc', '-O2', '-c', str(ROOT / 'runtime/kernel/fp.c'), '-o', str(work / 'fp.o')], check=True)
            env = dict(os.environ, AMAE_MEMORY=str(work / 'memory'), AMAE_HISTORY=str(work / 'history'))
            subprocess.run([str(ROOT / 'bin/tc'), str(work / 'probe.amae'), '--link', str(work / 'fp.o'),
                            '-o', str(work / 'probe')], cwd=ROOT, env=env, check=True)
            result = subprocess.run([str(work / 'probe')], cwd=work, env=env, text=True,
                                    capture_output=True, timeout=120)
        print(result.stdout, end='')
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = ['load=', 'suspended=2', 'accepted=0', 'resumed=1', 'request=7,3,32,3,616263',
                    'pending=0,1', 'other-event=6', 'duplicate=-22', 'slot=8,2,77',
                    'snapshot2=3625469504693292353,197296', 'restore=', 'restored-bytes=616263',
                    'restored-pending=0,2', 'module-answer=23', 'remaining=1,8,77',
                    'default=5,-38', 'snapshot1=3553411910655364417,131816', 'restore1=',
                    'large=-22', 'bounds=-22', 'full=-11,16', 'max-payload=0,4084',
                    'too-many-pages=0', 'bad-flags=invalid host request flags']
        self.assertEqual(result.stdout.splitlines(), expected)


if __name__ == '__main__':
    unittest.main()
