"""The batch/v1 component of the CronJob controller renders with kubectl alone."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is absent')
class CronJobBatch(unittest.TestCase):
    def render(self, *components):
        with tempfile.TemporaryDirectory(dir=ROOT / 'deploy/overlays') as tmp:
            Path(tmp, 'kustomization.yaml').write_text(
                'apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources:\n- ../default\n'
                + ''.join(f'components:\n- ../../components/{c}\n' for c in components))
            out = subprocess.check_output(['kubectl', 'kustomize', tmp], cwd=ROOT, text=True)
        return [d for d in yaml.safe_load_all(out) if d]

    def test_component(self):
        docs = self.render('cronjob-batch')
        deploy, = [d for d in docs if d['kind'] == 'Deployment' and d['metadata']['name'] == 'amaenetes-cronjob']
        env = {e['name']: e.get('value') for e in deploy['spec']['template']['spec']['containers'][0]['env']}
        self.assertEqual(env['CRONJOB_BATCH'], '1')
        self.assertEqual(env['CRONJOB_BATCH_NAMESPACES'], 'amae.io/cronjob=amae')
        role, = [d for d in docs if d['kind'] == 'ClusterRole' and d['metadata']['name'] == 'amaenetes-cronjob-batch']
        self.assertIn({'apiGroups': ['batch'], 'resources': ['cronjobs/status'], 'verbs': ['get', 'patch', 'update']},
                      role['rules'])
        binding, = [d for d in docs if d['kind'] == 'ClusterRoleBinding' and d['metadata']['name'] == 'amaenetes-cronjob-batch']
        self.assertEqual(binding['subjects'], [{'kind': 'ServiceAccount', 'name': 'cronjob', 'namespace': 'amaenetes'}])

    def test_default_leaves_batch_alone(self):
        docs = self.render()
        deploy, = [d for d in docs if d['kind'] == 'Deployment' and d['metadata']['name'] == 'amaenetes-cronjob']
        names = {e['name'] for e in deploy['spec']['template']['spec']['containers'][0]['env']}
        self.assertNotIn('CRONJOB_BATCH', names)
        crd, = [d for d in docs if d['kind'] == 'CustomResourceDefinition'
                and d['metadata']['name'] == 'cronjobs.batch.tutorial.kubebuilder.io']
        spec = crd['spec']['versions'][0]['schema']['openAPIV3Schema']['properties']['spec']['properties']
        self.assertEqual([r['message'] for r in spec['timeZone']['x-kubernetes-validations']],
                         ['timeZone must be nil or non-empty string',
                          'timeZone must be an explicit time zone as defined in https://www.iana.org/time-zones'])
        self.assertEqual(spec['schedule']['x-kubernetes-validations'][0]['rule'], "!self.contains('TZ')")


if __name__ == '__main__':
    unittest.main()
