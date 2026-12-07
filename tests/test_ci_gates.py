"""Run the gate workflow's JavaScript with API fixtures, without GitHub writes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


class GateWorkflow(unittest.TestCase):
    def test_api_policy_and_push_revocation(self):
        import yaml
        workflow = yaml.safe_load((ROOT / '.github/workflows/gate-files.yml').read_text())
        steps = workflow['jobs']['gate-files']['steps']
        self.assertEqual(len(steps), 1)
        self.assertNotIn('checkout', steps[0]['uses'])
        script = steps[0]['with']['script']
        policy = (ROOT / 'tests/gate-files').read_text()
        fixtures = [
            ('ordinary', ['runtime/core/runtime.c'], [], 'opened', False, False),
            ('golden', ['tests/golden/a/out0'], [], 'opened', True, False),
            ('workflow', ['.github/workflows/ci.yml'], [], 'opened', True, False),
            ('harness', ['tests/test_num.py'], [], 'opened', True, False),
            ('wasm-host', ['tests/wasm/common/host.c'], [], 'opened', True, False),
            ('wasm-limits', ['tests/limits.json'], [], 'opened', True, False),
            ('wasm-exports', ['runtime/wasm/exports'], [], 'opened', True, False),
            ('wasm-runtime', ['runtime/wasm/wasm.c'], [], 'opened', False, False),
            ('approved', ['Makefile'], ['gate-approved'], 'labeled', False, False),
            ('push', ['Makefile'], ['gate-approved'], 'synchronize', True, True),
            ('removed', ['Makefile'], [], 'unlabeled', True, False),
            ('rename', ['README.md'], [], 'opened', True, False),
            ('truncated', ['README.md'], [], 'opened', True, False),
            ('stale', ['README.md'], ['gate-approved'], 'labeled', True, False),
        ]
        mock = r'''
const f = JSON.parse(process.env.FIXTURE);
let failed = false, removed = false;
const context = {repo: {owner: 'owner', repo: 'repo'}, payload: {action: f.action,
  pull_request: {number: 1, head: {sha: 'new'}}}};
const core = {info: () => {}, setFailed: () => {failed = true;}};
const github = {rest: {
  issues: {removeLabel: async () => {removed = true;}, listLabelsOnIssue: 'labels'},
  pulls: {get: async () => ({data: {head: {sha: f.name === 'stale' ? 'other' : 'new'},
    base: {sha: 'base'}, changed_files: f.files.length + (f.name === 'truncated' ? 1 : 0)}}), listFiles: 'files'},
  repos: {getContent: async (args) => {
    if (args.ref !== 'base' || args.path !== 'tests/gate-files') throw Error('untrusted policy');
    return {data: {type: 'file', encoding: 'base64', content: Buffer.from(f.policy).toString('base64')}};
  }}},
  paginate: async (kind) => kind === 'files' ? f.files.map(filename => ({filename,
    previous_filename: f.name === 'rename' ? 'tests/golden/a/out0' : undefined})) :
    (removed ? [] : f.labels).map(name => ({name}))};
(async () => {
  try { await (new Function('context', 'core', 'github', 'return (async () => {' + f.script + '\n})()'))(context, core, github); }
  catch (e) { failed = true; }
  console.log(JSON.stringify({failed, removed}));
})();
'''
        self.assertIsNotNone(shutil.which('node'), 'CI policy checks require the nodejs distribution package')
        for name, files, labels, action, fails, removes in fixtures:
            with self.subTest(name=name):
                fixture = dict(name=name, files=files, labels=labels, action=action, policy=policy, script=script)
                result = subprocess.run(['node', '-e', mock], env=dict(os.environ, FIXTURE=json.dumps(fixture)),
                                        check=True, capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), {'failed': fails, 'removed': removes})

    def test_real_git_recording_gate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('ci_selftest', ROOT / 'tests/ci/selftest.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.golden_gate()
