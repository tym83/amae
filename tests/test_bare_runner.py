"""A QEMU process exit alone is never mistaken for a program exit."""
import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
spec = importlib.util.spec_from_file_location('amae_bare_runner', ROOT / 'tests/bare/runner.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ExitRecords(unittest.TestCase):
    def test_missing_record_fails(self):
        with patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'', b'')):
            with self.assertRaisesRegex(RuntimeError, 'without a valid COM4'):
                runner.boot('unused.mb')

    def test_invalid_or_repeated_records_fail(self):
        for record in (b'exit 256\n', b'exit -1\n', b'exit 0\nexit 0\n', b'exit 0'):
            def run(command, **kwargs):
                Path(command[-1].removeprefix('file:')).write_bytes(record)
                return subprocess.CompletedProcess(command, 1, b'', b'')
            with self.subTest(record=record), patch.object(runner.subprocess, 'run', side_effect=run):
                with self.assertRaisesRegex(RuntimeError, 'without a valid COM4'):
                    runner.boot('unused.mb')

    def test_timeout_fails(self):
        with patch.object(runner.subprocess, 'run', side_effect=subprocess.TimeoutExpired('qemu', 30)):
            with self.assertRaisesRegex(RuntimeError, 'exceeded 30s'):
                runner.boot('unused.mb')
