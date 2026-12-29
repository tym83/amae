"""The cert-manager.io compatibility component renders with kubectl alone."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is absent')
class CertManagerCompat(unittest.TestCase):
    def test_component(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'deploy/overlays') as tmp:
            Path(tmp, 'kustomization.yaml').write_text(
                'apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources:\n- ../default\n'
                'components:\n- ../../components/cert-manager-compat\n')
            docs = subprocess.check_output(['kubectl', 'kustomize', tmp], cwd=ROOT, text=True).split('---\n')
        crds = [d for d in docs if '\nkind: CustomResourceDefinition\n' in d and 'group: cert-manager.io' in d]
        self.assertEqual(sorted(re.search(r'^  name: (.+)$', d, re.M)[1] for d in crds),
                         ['certificates.cert-manager.io', 'clusterissuers.cert-manager.io', 'issuers.cert-manager.io'])
        for doc in crds:
            # The controller serves cert-manager.io only for CRDs carrying this label.
            self.assertIn('acme.amae.io/served-by: amae', doc)
        self.assertTrue(any('\nkind: ClusterRoleBinding\n' in d and 'name: amaenetes-acme-cert-manager' in d
                            and 'name: acme\n  namespace: amaenetes' in d for d in docs))
        acme = [d for d in docs if '\nkind: CustomResourceDefinition\n' in d and 'name: clusterissuers.acme.amae.io' in d]
        self.assertEqual(len(acme), 1)
        self.assertIn('scope: Cluster', acme[0])


if __name__ == '__main__':
    unittest.main()
