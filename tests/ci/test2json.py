#!/usr/bin/env python3
"""The test results of a pull request in the event format agent-proof reads.

agent-proof judges a bug fix by its new tests: each must fail on the base
code and pass on the head (rule AP-TEST-006). It reads the results as a
stream of JSON events, one per line, in the format of `go test -json`
({Time, Action, Package, Test, Output, Elapsed}); for a test that is not Go,
Package is the path of the test file from the root of the repository and
Test is the name of the test.

    test2json.py run --root TREE --out FILE TEST_FILE...
        run every test of the files, with the tree TREE as the code under
        test (AMAE_TEST_ROOT), and write the events to FILE
    test2json.py list --root TREE --out FILE TEST_FILE...
        write [{"Package", "Test"}] for the tests the files define in TREE;
        a file that TREE does not have defines none

The test files are named by their path from the root of the repository and
are read from TREE. The workflow runs this script from the trusted copy of
the base branch: on the head with the head's tests, and on a copy of the
base whose test files are replaced by the head's, so the new tests meet the
old code.
"""
import argparse
import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
import unittest

FILE_TIMEOUT = 3600


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load(root, name):
    """The unittest suite of the test file `name` in `root`."""
    path = root / name
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(Path(name).stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return unittest.TestLoader().loadTestsFromModule(module)


def names(suite):
    """Test ids as Class.method, in order."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from names(test)
        elif not isinstance(test, unittest.case._SubTest):
            yield test.id().split('.', 1)[1] if test.id().count('.') > 1 else test.id()


class Events(unittest.TestResult):
    """A unittest result that writes go test -json events."""

    def __init__(self, package, out):
        super().__init__()
        self.package, self.out, self.started = package, out, {}

    def emit(self, action, test=None, output=None, elapsed=None):
        event = {'Time': now(), 'Action': action, 'Package': self.package}
        if test is not None:
            event['Test'] = test
        if output is not None:
            event['Output'] = output
        if elapsed is not None:
            event['Elapsed'] = round(elapsed, 3)
        self.out.write(json.dumps(event) + '\n')
        self.out.flush()

    @staticmethod
    def name(test):
        return next(names([test]))

    def startTest(self, test):
        super().startTest(test)
        self.started[test.id()] = time.monotonic()
        self.emit('run', self.name(test))

    def finish(self, test, action, output=None):
        if output:
            self.emit('output', self.name(test), output)
        self.emit(action, self.name(test), elapsed=time.monotonic() - self.started.get(test.id(), time.monotonic()))

    def addSuccess(self, test):
        super().addSuccess(test)
        self.finish(test, 'pass')

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.finish(test, 'fail', ''.join(traceback.format_exception(*err)))

    def addError(self, test, err):
        super().addError(test, err)
        if isinstance(test, unittest.suite._ErrorHolder):
            # setUpClass or a module fixture failed: every test of it fails
            self.emit('output', None, ''.join(traceback.format_exception(*err)))
            return
        self.finish(test, 'fail', ''.join(traceback.format_exception(*err)))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.finish(test, 'skip', reason + '\n')

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.finish(test, 'pass')

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.finish(test, 'fail', 'unexpected success\n')


def run_file(root, name, out):
    """Run one file in this process (the child of `run`)."""
    os.environ['AMAE_TEST_ROOT'] = str(root)
    os.chdir(root)
    result = Events(name, out)
    start = time.monotonic()
    try:
        suite = load(root, name)
    except Exception:
        result.emit('output', None, traceback.format_exc())
        result.emit('fail', elapsed=time.monotonic() - start)
        return
    expected = list(names(suite))
    suite.run(result)
    seen = {e for e in result.started}
    # a test whose class fixture failed never started: report it failed
    for test_name in expected:
        if not any(i.endswith(test_name) for i in seen):
            result.emit('run', test_name)
            result.emit('fail', test_name, elapsed=0)
    result.emit('pass' if result.wasSuccessful() else 'fail', elapsed=time.monotonic() - start)


def run(root, files, out_path):
    with open(out_path, 'w') as out:
        for name in files:
            if not (root / name).exists():
                continue
            child = [sys.executable, __file__, 'one', '--root', str(root), name]
            try:
                r = subprocess.run(child, capture_output=True, text=True, timeout=FILE_TIMEOUT,
                                   start_new_session=True)
                out.write(r.stdout)
                if r.returncode and not r.stdout.strip():
                    out.write(json.dumps({'Time': now(), 'Action': 'output', 'Package': name,
                                          'Output': r.stderr[-4000:]}) + '\n')
                    out.write(json.dumps({'Time': now(), 'Action': 'fail', 'Package': name}) + '\n')
            except subprocess.TimeoutExpired as e:
                out.write((e.stdout or b'').decode() if isinstance(e.stdout, bytes) else (e.stdout or ''))
                out.write(json.dumps({'Time': now(), 'Action': 'fail', 'Package': name,
                                      'Elapsed': FILE_TIMEOUT}) + '\n')


def listing(root, files, out_path):
    tests = []
    for name in files:
        if (root / name).exists():
            tests += [{'Package': name, 'Test': t} for t in names(load(root, name))]
    Path(out_path).write_text(json.dumps(tests, indent=1) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', choices=('run', 'list', 'one'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--out')
    parser.add_argument('files', nargs='+')
    args = parser.parse_args()
    root = args.root.resolve()
    if args.mode == 'one':
        # the events go to the real stdout; whatever the tests print goes to stderr
        events = os.fdopen(os.dup(1), 'w', buffering=1)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        run_file(root, args.files[0], events)
    elif args.mode == 'run':
        run(root, args.files, args.out)
    else:
        listing(root, args.files, args.out)


if __name__ == '__main__':
    main()
