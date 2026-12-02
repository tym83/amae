"""IO boundaries: typed values, CRD policy, Git isolation, drift and Lease CAS."""
import base64
import datetime as dt
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import helm_io as io
import helm_leader as leader


def result(text='', code=0):
    return subprocess.CompletedProcess([], code, text, '')


def obj(**spec):
    return {'metadata': {'name': 'web', 'namespace': 'demo'}, 'spec': spec}


class Values(unittest.TestCase):
    def test_order_types_inline_and_target(self):
        data = [result(json.dumps({'data': {'values.yaml': 'a: {x: 1, y: true}\nnil: null\n'}})),
                result(json.dumps({'data': {'override': base64.b64encode(b'a: {x: 2}\n').decode()}})),
                result(json.dumps({'data': {'count': '7'}}))]
        with patch.object(io, 'kube', side_effect=data):
            values = io.values(obj(values={'a': {'x': 3}, 'count': 1}, valuesFrom=[
                {'kind': 'ConfigMap', 'name': 'one'},
                {'kind': 'Secret', 'name': 'two', 'valuesKey': 'override'},
                {'kind': 'ConfigMap', 'name': 'three', 'valuesKey': 'count', 'targetPath': 'count'}]))
        self.assertEqual(values, {'a': {'x': 3, 'y': True}, 'nil': None, 'count': 7})

    def test_references_to_one_object_share_a_snapshot(self):
        refs = [{'kind': 'ConfigMap', 'name': 'one', 'valuesKey': key, 'targetPath': key} for key in ['a', 'b']]
        with patch.object(io, 'kube', return_value=result(json.dumps({'data': {'a': '1', 'b': '2'}}))) as kube:
            self.assertEqual(io.values(obj(valuesFrom=refs)), {'a': 1, 'b': 2})
            self.assertEqual(kube.call_count, 1)

    def test_optional_only_ignores_absence(self):
        ref = {'name': 'missing', 'kind': 'Secret', 'optional': True}
        with patch.object(io, 'kube', return_value=result('')):
            self.assertEqual(io.values(obj(valuesFrom=[ref])), {})
        with patch.object(io, 'kube', return_value=result('{"data":{}}')):
            with self.assertRaisesRegex(ValueError, 'valuesKey'):
                io.values(obj(valuesFrom=[ref]))
        with patch.object(io, 'kube', side_effect=RuntimeError('Forbidden')):
            with self.assertRaises(RuntimeError):
                io.values(obj(valuesFrom=[ref]))

    def test_target_values_use_helm_types(self):
        self.assertEqual(io.target_value('yes'), 'yes')
        self.assertEqual(io.target_value("'true'"), 'true')
        self.assertEqual(io.target_value('0123'), '0123')
        self.assertEqual(io.target_value('3.5'), '3.5')
        self.assertEqual(io.target_value('{a,true,3}'), ['a', True, 3])
        self.assertEqual(io.target_value(r'hello\,world'), 'hello,world')

    def test_target_escaped_keys_and_lists(self):
        values = {}
        io.set_target(values, r'app.env[0].a\.b', 'yes')
        self.assertEqual(values, {'app': {'env': [{'a.b': 'yes'}]}})
        for invalid in ['a[no]', 'a[999999]', '.a', 'a..b', 'a.']:
            with self.assertRaises(ValueError):
                io.set_target({}, invalid, 'bad')


class CRDs(unittest.TestCase):
    manifest = 'apiVersion: apiextensions.k8s.io/v1\nkind: CustomResourceDefinition\nmetadata: {name: samples.test}\n'

    def payload(self, policy, mode='Install'):
        return {'object': obj(**{mode.lower(): {'crds': policy}}), 'mode': mode,
                'parts': {'ref': './chart', 'repo': '', 'version': ''}}

    def test_skip_does_no_io(self):
        with patch.object(io, 'helm') as helm, patch.object(io, 'kube') as kube:
            io.crds(self.payload('Skip'))
            helm.assert_not_called()
            kube.assert_not_called()

    def test_create_never_replaces_existing(self):
        with patch.object(io, 'helm', return_value=self.manifest), patch.object(io, 'kube', return_value=result('{}')) as kube:
            io.crds(self.payload('Create'))
            self.assertEqual([c.args[0] for c in kube.call_args_list], ['get'])

    def test_create_and_replace_wait_for_establishment(self):
        for policy, expected in [('Create', ['get', 'create', 'wait']),
                                 ('CreateReplace', ['apply', 'wait'])]:
            with self.subTest(policy=policy), patch.object(io, 'helm', return_value=self.manifest), patch.object(io, 'kube', return_value=result()) as kube:
                io.crds(self.payload(policy, 'Upgrade'))
                self.assertEqual([c.args[0] for c in kube.call_args_list], expected)


class Drift(unittest.TestCase):
    def test_warn_never_corrects(self):
        with patch.object(io, 'helm', return_value='manifest'), patch.object(io, 'kube', return_value=result(code=1)) as kube:
            self.assertEqual(io.drift(obj(driftDetection={'mode': 'warn'})), {'detected': True, 'corrected': False})
            self.assertEqual(kube.call_count, 1)

    def test_enabled_corrects_and_verifies(self):
        with patch.object(io, 'helm', return_value='manifest'), patch.object(io, 'kube', side_effect=[result(code=1), result(), result()]) as kube:
            self.assertTrue(io.drift(obj(driftDetection={'mode': 'enabled'}))['corrected'])
            self.assertEqual([c.args[0] for c in kube.call_args_list], ['diff', 'apply', 'diff'])
            self.assertTrue(all(c.kwargs['body'] == 'manifest' for c in kube.call_args_list))

    def test_api_error_is_not_drift(self):
        with patch.object(io, 'helm', return_value='manifest'), patch.object(io, 'kube', return_value=result(code=2)) as kube:
            with self.assertRaises(RuntimeError):
                io.drift(obj(driftDetection={'mode': 'enabled'}))
            self.assertEqual(kube.call_count, 1)


class Git(unittest.TestCase):
    def test_credentials_and_non_https_rejected(self):
        for url in ['http://example.com/chart', 'https://user:pass@example.com/chart', 'file:///tmp/chart']:
            with self.assertRaises(ValueError):
                io.git_source(obj(chart={'git': {'url': url}}))

    def test_fetch_ref_revision_and_cleanup(self):
        for ref, expected in [({'branch': 'main'}, 'refs/heads/main'),
                              ({'tag': 'v1'}, 'refs/tags/v1'), ({'commit': 'a' * 40}, 'a' * 40)]:
            calls = []
            def command(args, **kwargs):
                calls.append(args)
                if 'init' in args:
                    directory = Path(args[-1]); directory.mkdir()
                    (directory / 'Chart.yaml').write_text('name: hello\nversion: 1.0.0\n')
                return result('a' * 40 + '\n' if 'rev-parse' in args else '')
            with patch.object(io, 'command', side_effect=command):
                prepared = io.git_source(obj(chart={'git': {'url': 'https://example.com/chart', 'ref': ref}}))
            self.assertEqual(prepared['revision'], 'a' * 40)
            self.assertEqual(next(c for c in calls if 'fetch' in c)[-1], expected)
            io.shutil.rmtree(prepared['directory'])

    def test_path_escape_cleans_checkout(self):
        directories = []
        def command(args, **kwargs):
            if 'init' in args:
                repo = Path(args[-1]); repo.mkdir(); directories.append(repo.parent)
            return result('a' * 40)
        with patch.object(io, 'command', side_effect=command):
            with self.assertRaises(ValueError):
                io.git_source(obj(chart={'git': {'url': 'https://example.com/chart', 'path': '../..'}}))
        self.assertTrue(all(not d.exists() for d in directories))


class Lease(unittest.TestCase):
    def lease(self, age, holder='other'):
        renewed = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age)).isoformat()
        return {'metadata': {'resourceVersion': '42'}, 'spec': {'holderIdentity': holder,
                'renewTime': renewed, 'leaseDurationSeconds': 30}}

    def test_live_holder_excludes_replica(self):
        with patch.object(leader, 'kube', return_value=result(json.dumps(self.lease(1)))) as kube:
            self.assertFalse(leader.acquire('ns', 'lease', 'me'))
            self.assertEqual(kube.call_count, 1)

    def test_expired_takeover_uses_resource_version(self):
        with patch.object(leader, 'kube', side_effect=[result(json.dumps(self.lease(60))), result()]) as kube:
            self.assertTrue(leader.acquire('ns', 'lease', 'me'))
            body = json.loads(kube.call_args.kwargs['body'])
            self.assertEqual(body['metadata']['resourceVersion'], '42')
            self.assertEqual(body['spec']['holderIdentity'], 'me')

    def test_conflicting_contender_cannot_lead(self):
        with patch.object(leader, 'kube', side_effect=[result(''), result(code=1)]):
            self.assertFalse(leader.acquire('ns', 'lease', 'me'))

    def test_watchdog_kills_blocking_descendants_on_heartbeat_loss(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory, 'ticks')
            grandchild = "import time; from pathlib import Path; p=Path(" + repr(str(marker)) + ");\nwhile True:\n p.write_text(str(time.monotonic())); time.sleep(0.02)"
            controller = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', " + repr(grandchild) + "]); time.sleep(60)"
            child, pulse = leader.guarded_child([sys.executable, '-c', controller])
            try:
                leader.heartbeat(pulse)
                deadline = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(marker.exists(), 'controller descendant did not start')
            finally:
                os.close(pulse)
            self.assertEqual(child.wait(timeout=5), -signal.SIGKILL)
            content = marker.read_text()
            time.sleep(0.1)
            self.assertEqual(marker.read_text(), content, 'descendant survived leadership loss')
