"""`read bytes file`: a whole file as bytes, for binary formats such as TZif."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class ReadBytes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.env = dict(os.environ, AMAE_MEMORY=str(self.directory / 'memory'),
                        AMAE_HISTORY=str(self.directory / 'history'))
        self.env.pop('AMAE_PLATFORM', None)

    def build(self, program, *flags):
        source = self.directory / 'prog.amae'
        source.write_text(program)
        return subprocess.run([str(ROOT / 'bin/tc'), str(source), *flags],
                              cwd=self.directory, env=self.env, capture_output=True, text=True)

    def run_program(self, program):
        result = self.build(program, '-o', str(self.directory / 'prog'))
        self.assertEqual(result.returncode, 0, result.stderr)
        return subprocess.run([str(self.directory / 'prog')], cwd=self.directory,
                              env=self.env, capture_output=True)

    def test_every_byte_survives(self):
        data = bytes(range(256)) + b'\x00TZif\xff\xe2\x82'
        (self.directory / 'data.bin').write_bytes(data)
        result = self.run_program('''written by "read bytes test"
soul reader
    read bytes file "data.bin" into b
    say length of b
    say byte 0 of b
    say byte 255 of b
    say byte 256 of b
    say u32 257 of b
    say byte 263 of b
    put byte 7 at 0 in b
    say byte 0 of b
    read bytes file "data.bin" into again
    say byte 0 of again
    say hash of again == hash of b
end
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode().splitlines(),
                         [str(len(data)), '0', '255', '0',
                          str(int.from_bytes(b'TZif', 'little')), '130', '7', '0', '0'])

    def test_text_reading_is_unchanged(self):
        (self.directory / 'data.bin').write_bytes(b'ab\xffc')
        result = self.run_program('''written by "read bytes test"
soul reader
    read file "data.bin" into text
    read bytes file "data.bin" into b
    say length of text
    say length of b
    say b
end
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode().splitlines(), ['4', '4', '6162ff63'])

    def test_empty_and_missing_files(self):
        (self.directory / 'empty').write_bytes(b'')
        result = self.run_program('''written by "read bytes test"
soul reader
    read bytes file "empty" into b
    say length of b
    say b == bytes 0
    endure
        read bytes file "missing" into m
    when it hurts as pain
        say pain
    end
end
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.decode().splitlines()
        self.assertEqual(lines[:2], ['0', '1'])
        self.assertIn('there is no reading missing: No such file or directory', lines[2])

    def test_needs_an_operating_system(self):
        for platform in ('bare', 'wasm', 'kernel'):
            with self.subTest(platform=platform):
                result = self.build('written by "read bytes test"\nsoul reader\n'
                                    '    read bytes file "data.bin" into b\nend\n',
                                    f'--platform={platform}', '-c')
                self.assertEqual(result.returncode, 1)
                self.assertIn(f'amae: line 3: read bytes file needs an operating system, '
                              f'and the {platform} platform has none;\n', result.stderr)


if __name__ == '__main__':
    unittest.main()
