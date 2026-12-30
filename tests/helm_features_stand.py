#!/usr/bin/env python3
"""Isolated feature scenarios on the stand. Builds the current controller inside pods.

Requires PyYAML and a locally built build/tc-core. No host container runtime.
All Kubernetes commands specify the stand kubeconfig and context explicitly.
"""
import argparse
import base64
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
KUBECONFIG = '/Users/tym83/projects/amae/tainted/.stand/kubeconfig'
CONTEXT = 'kubernetes-super-admin@kubernetes-stand'
GROUP = 'e2e-helm.amae.io'
RESOURCE = 'helmreleases.' + GROUP
LABEL = {'amae.io/e2e': 'helm'}


def bundle():
    source = (ROOT / 'operators/helm.amae').read_text().replace('helm.amae.io', GROUP)
    compiled = subprocess.run([str(ROOT / 'build/tc-core')], input=source,
                              text=True, capture_output=True, check=True,
                              env={**os.environ, 'AMAE_LIB': str(ROOT / 'lib'), 'AMAE_DIR': str(ROOT / 'operators'), 'AMAE_SOURCE': 'helm.amae', 'AMAE_PLATFORM': 'hosted', 'AMAE_MEMORY': str(ROOT / 'build/stand-compiler-memory.json'), 'AMAE_HISTORY': str(ROOT / 'build/stand-compiler-history.json')}).stdout
    files = {'controller.c': compiled.encode()}
    # runtime/amae.c is a unity build over the hosted runtime tree.
    runtime = [p for pattern in ('runtime/*.[ch]', 'runtime/core/*.[ch]', 'runtime/lib/*.[ch]')
               for p in sorted(ROOT.glob(pattern))]
    for name in [str(p.relative_to(ROOT)) for p in runtime] + ['tools/helm_io.py', 'tools/helm_leader.py']:
        files[name] = (ROOT / name).read_bytes()
    files.update({
        'chart/Chart.yaml': b'apiVersion: v2\nname: e2e-helm\nversion: 1.0.0\n',
        'chart/values.yaml': b'replicas: 1\nrole: false\npauseUpgrade: false\nfailTest: false\n',
        'chart/templates/deploy.yaml': b'''apiVersion: apps/v1
kind: Deployment
metadata: {name: '{{ .Release.Name }}'}
spec:
  replicas: {{ .Values.replicas }}
  selector: {matchLabels: {app: '{{ .Release.Name }}'}}
  template:
    metadata: {labels: {app: '{{ .Release.Name }}'}}
    spec:
      containers:
      - name: web
        image: nginx:1.27-alpine
        resources: {requests: {cpu: 5m, memory: 16Mi}, limits: {memory: 64Mi}}
''',
        'chart/templates/role.yaml': b'''{{ if .Values.role }}
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: e2e-helm-{{ .Release.Namespace }}-{{ .Release.Name }}
  labels: {amae.io/e2e: helm}
rules: [{apiGroups: [""], resources: [configmaps], verbs: [get]}]
{{ end }}
''',
        'chart/templates/test.yaml': b'''apiVersion: v1
kind: Pod
metadata:
  name: '{{ .Release.Name }}-test'
  annotations: {helm.sh/hook: test, helm.sh/hook-delete-policy: "before-hook-creation,hook-succeeded"}
spec:
  restartPolicy: Never
  containers:
  - name: test
    image: busybox:1.37
    command: [sh, -c, 'exit {{ if .Values.failTest }}1{{ else }}0{{ end }}']
''',
        'chart/templates/pause.yaml': b'''{{ if .Values.pauseUpgrade }}
apiVersion: batch/v1
kind: Job
metadata:
  name: '{{ .Release.Name }}-pause'
  annotations: {helm.sh/hook: pre-upgrade, helm.sh/hook-delete-policy: "before-hook-creation,hook-succeeded"}
spec:
  template:
    spec:
      restartPolicy: Never
      containers: [{name: pause, image: 'busybox:1.37', command: [sleep, '45']}]
{{ end }}
''',
        'chart/crds/widgets.yaml': yaml.safe_dump({
            'apiVersion': 'apiextensions.k8s.io/v1', 'kind': 'CustomResourceDefinition',
            'metadata': {'name': 'e2e-helm-widgets.' + GROUP, 'labels': LABEL},
            'spec': {'group': GROUP, 'scope': 'Namespaced',
                     'names': {'plural': 'e2e-helm-widgets', 'singular': 'e2e-helm-widget', 'kind': 'E2EHelmWidget'},
                     'versions': [{'name': 'v1', 'served': True, 'storage': True,
                                   'schema': {'openAPIV3Schema': {'type': 'object', 'properties': {'spec': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': True}}}}}]}}).encode()
    })
    # Both chart revisions are present on every replica, including replacements.
    for name, content in list(files.items()):
        if name.startswith('chart/'):
            if name.endswith('Chart.yaml'):
                content = content.replace(b'version: 1.0.0', b'version: 1.1.0')
            if name.endswith('role.yaml'):
                content = content.replace(b'verbs: [get]', b'verbs: [get, list]')
            if name.endswith('widgets.yaml'):
                doc = yaml.safe_load(content)
                doc['spec']['versions'][0]['schema']['openAPIV3Schema']['description'] = 'upgraded'
                content = yaml.safe_dump(doc).encode()
            files[name.replace('chart/', 'chart-v2/', 1)] = content
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w:gz') as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name); info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    if len(stream.getvalue()) > 700000:
        raise RuntimeError('source bundle too large for ConfigMap')
    return base64.b64encode(stream.getvalue()).decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cluster-only', action='store_true', help='Run the cluster chart/metadata regression only')
    args = parser.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    ns = 'helm-e2e-' + str(int(time.time()))
    role = ns + '-controller'
    prefix = ['kubectl', '--kubeconfig', KUBECONFIG, '--context', CONTEXT]
    results = []

    def kube(*argv, body=None, check=True):
        p = subprocess.run(prefix + list(argv), input=body, text=True, capture_output=True, timeout=180)
        with (out / 'commands.log').open('a') as f:
            f.write(json.dumps(prefix + list(argv)) + '\n' + p.stdout + p.stderr + f'EXIT {p.returncode}\n')
        if check and p.returncode:
            raise RuntimeError(p.stderr)
        return p.stdout

    def apply(obj):
        # Server-side apply: the source bundle is larger than the 256 KiB
        # last-applied annotation that client-side apply would add.
        return kube('apply', '--server-side', '--force-conflicts', '-f', '-', body=json.dumps(obj))

    def wait_for(description, check, timeout=300):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            value = check()
            if value:
                return value
            time.sleep(3)
        raise AssertionError('timeout: ' + description)

    def get(name):
        return json.loads(kube('get', RESOURCE, name, '-n', ns, '-o', 'json'))

    def ready(name):
        o = get(name)
        return o.get('status', {}).get('observedGeneration') == o['metadata']['generation'] and any(
            c['type'] == 'Ready' and c['status'] == 'True' for c in o.get('status', {}).get('conditions', []))

    def table():
        # Built from JSON: kubectl custom-columns drops every row once one release lacks status.
        rows = [('RELEASE', 'READY', 'REASON', 'CHART', 'REVISION', 'SOURCE')]
        for o in json.loads(kube('get', RESOURCE, '-n', ns, '-o', 'json', check=False) or '{"items": []}')['items']:
            status = o.get('status', {})
            ready = next((c for c in status.get('conditions', []) if c['type'] == 'Ready'), {})
            last = (status.get('history') or [{}])[0]
            rows.append((o['metadata']['name'], ready.get('status', '-'), ready.get('reason', '-'), last.get('chart', '-'),
                         str(last.get('revision', '-')), (status.get('lastAttemptedSourceRevision') or '-')[:12]))
        return ''.join('%-11s %-6s %-17s %-18s %-9s %s\n' % row for row in rows)

    def record(name):
        results.append({'scenario': name, 'result': 'PASS'})
        (out / 'results.json').write_text(json.dumps(results, indent=2))
        print('== ' + name, flush=True)
        # The terminal shows the evidence the recording illustrates; JSON keeps all of it.
        print(table(), end='')
        events = json.loads(kube('get', 'events', '-n', ns, '--sort-by=.lastTimestamp', '-o', 'json', check=False) or '{"items": []}')['items']
        for e in [e for e in events if e.get('involvedObject', {}).get('kind') == 'HelmRelease'][-4:]:
            print('  event %s/%s: %s' % (e['involvedObject']['name'], e.get('reason'), (e.get('message') or '')[:70]))
        print(name + ': PASS', flush=True)
        (out / (name + '.json')).write_text(kube('get', RESOURCE, '-n', ns, '-o', 'json'))

    def release(name, **extra):
        return {'apiVersion': GROUP + '/v1', 'kind': 'HelmRelease',
                'metadata': {'name': name, 'namespace': ns},
                'spec': {'chart': {'path': '/work/chart', 'version': '1.0.0'}, 'interval': 2, 'timeout': 120,
                         'install': {'crds': 'Skip', 'remediation': {'retries': 1}}, **extra}}

    created = False
    try:
        # Refuse collisions rather than changing a previous run's cluster objects.
        for name in [RESOURCE, 'e2e-helm-widgets.' + GROUP]:
            if kube('get', 'crd', name, '--ignore-not-found', '-o', 'name').strip():
                raise RuntimeError('existing isolated CRD requires inspection: ' + name)
        payload = bundle()
        apply({'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': ns, 'labels': LABEL}})
        created = True
        crd = yaml.safe_load((ROOT / 'deploy/base/crds/helm.amae.io/resources.yaml').read_text())
        crd['metadata'] = {'name': RESOURCE, 'labels': LABEL}; crd['spec']['group'] = GROUP
        apply(crd)
        kube('wait', '--for=condition=Established', '--timeout=60s', 'crd/' + RESOURCE)
        apply({'apiVersion': 'v1', 'kind': 'ServiceAccount', 'metadata': {'name': 'helm', 'namespace': ns}})
        apply({'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'ClusterRole',
               'metadata': {'name': role, 'labels': LABEL}, 'rules': [
                   {'apiGroups': [GROUP], 'resources': ['helmreleases'], 'verbs': ['get', 'list']},
                   {'apiGroups': ['apiextensions.k8s.io'], 'resources': ['customresourcedefinitions'], 'verbs': ['*']},
                   {'apiGroups': ['rbac.authorization.k8s.io'], 'resources': ['clusterroles', 'clusterrolebindings'], 'verbs': ['*']}]})
        apply({'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'ClusterRoleBinding',
               'metadata': {'name': role, 'labels': LABEL}, 'roleRef': {'apiGroup': 'rbac.authorization.k8s.io', 'kind': 'ClusterRole', 'name': role},
               'subjects': [{'kind': 'ServiceAccount', 'name': 'helm', 'namespace': ns}]})
        apply({'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'Role', 'metadata': {'name': 'helm', 'namespace': ns},
               'rules': [{'apiGroups': ['*'], 'resources': ['*'], 'verbs': ['*']}]})
        apply({'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'RoleBinding', 'metadata': {'name': 'helm', 'namespace': ns},
               'roleRef': {'apiGroup': 'rbac.authorization.k8s.io', 'kind': 'Role', 'name': 'helm'},
               'subjects': [{'kind': 'ServiceAccount', 'name': 'helm', 'namespace': ns}]})
        apply({'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'source', 'namespace': ns}, 'binaryData': {'source.tgz': payload}})
        config = {'apiVersion': 'v1', 'kind': 'Config', 'clusters': [{'name': 'stand', 'cluster': {'server': 'https://kubernetes.default.svc', 'certificate-authority': '/var/run/secrets/kubernetes.io/serviceaccount/ca.crt'}}], 'users': [{'name': 'pod', 'user': {'tokenFile': '/var/run/secrets/kubernetes.io/serviceaccount/token'}}], 'contexts': [{'name': 'in-cluster', 'context': {'cluster': 'stand', 'user': 'pod'}}], 'current-context': 'in-cluster'}
        apply({'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'config', 'namespace': ns}, 'data': {'config': json.dumps(config)}})
        apply({'apiVersion': 'apps/v1', 'kind': 'Deployment', 'metadata': {'name': 'controller', 'namespace': ns}, 'spec': {
            'replicas': 2, 'selector': {'matchLabels': {'app': 'controller'}}, 'template': {'metadata': {'labels': {'app': 'controller'}}, 'spec': {
                'serviceAccountName': 'helm', 'terminationGracePeriodSeconds': 5,
                'initContainers': [{'name': 'build', 'image': 'alpine/k8s:1.35.9',
                    'command': ['sh', '-ec', 'apk add --no-cache build-base; tar -xzf /bundle/source.tgz -C /work; cc -O1 -D_POSIX_C_SOURCE=200809L -D_DEFAULT_SOURCE -I/work/runtime /work/controller.c /work/runtime/amae.c -lm -o /work/helm-controller'],
                    'volumeMounts': [{'name': 'source', 'mountPath': '/bundle'}, {'name': 'work', 'mountPath': '/work'}]}],
                'containers': [{'name': 'controller', 'image': 'alpine/k8s:1.35.9',
                    'command': ['sh', '-ec', 'apk add --no-cache python3 py3-yaml git; exec python3 /work/tools/helm_leader.py /work/helm-controller --patience=0'],
                    'env': [{'name': k, 'value': v} for k, v in {'KUBECONFIG': '/config/config', 'KUBE_CONTEXT': 'in-cluster', 'HELM_IO': '/work/tools/helm_io.py', 'HELM_LEASE_NAMESPACE': ns, 'HELM_INTERVAL': '1', 'HOME': '/tmp'}.items()],
                    'resources': {'requests': {'cpu': '20m', 'memory': '64Mi'}, 'limits': {'memory': '512Mi'}},
                    'volumeMounts': [{'name': 'work', 'mountPath': '/work'}, {'name': 'config', 'mountPath': '/config'}]}],
                'volumes': [{'name': 'source', 'configMap': {'name': 'source'}}, {'name': 'work', 'emptyDir': {}}, {'name': 'config', 'configMap': {'name': 'config'}}]}}}})
        kube('rollout', 'status', 'deployment/controller', '-n', ns, '--timeout=180s')
        cluster = release('cluster', values={'role': True}, install={'crds': 'Create'}, upgrade={'crds': 'CreateReplace'})
        apply(cluster); wait_for('cluster chart install', lambda: ready('cluster'))
        kube('get', 'crd', 'e2e-helm-widgets.' + GROUP)
        kube('get', 'clusterrole', 'e2e-helm-' + ns + '-cluster')
        cluster['spec']['chart'] = {'path': '/work/chart-v2', 'version': '1.1.0'}
        cluster['spec']['values']['replicas'] = 2
        apply(cluster); wait_for('cluster chart upgrade', lambda: ready('cluster'))
        installed_crd = json.loads(kube('get', 'crd', 'e2e-helm-widgets.' + GROUP, '-o', 'json'))
        assert installed_crd['spec']['versions'][0]['schema']['openAPIV3Schema']['description'] == 'upgraded'
        installed_role = json.loads(kube('get', 'clusterrole', 'e2e-helm-' + ns + '-cluster', '-o', 'json'))
        assert 'list' in installed_role['rules'][0]['verbs']
        assert get('cluster')['status']['lastAttemptedRevision'] == '1.1.0'
        assert get('cluster')['status']['history'][0]['chart'] == 'e2e-helm-1.1.0'
        record('cluster-resources')
        if args.cluster_only:
            return
        dependent = release('dependent', dependsOn=[{'name': 'dependency'}])
        apply(dependent)
        wait_for('dependency wait', lambda: any(c['reason'] == 'DependencyNotReady' for c in get('dependent').get('status', {}).get('conditions', [])))
        apply(release('dependency')); wait_for('dependency install', lambda: ready('dependency'))
        wait_for('dependent install', lambda: ready('dependent')); record('dependencies')
        apply(release('git', chart={'git': {'url': 'https://github.com/helm/examples', 'ref': {'branch': 'main'}, 'path': 'charts/hello-world'}}))
        wait_for('public git chart', lambda: ready('git'))
        assert len(get('git')['status']['lastAttemptedSourceRevision']) == 40
        record('git-source')
        apply({'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'values', 'namespace': ns}, 'data': {'values.yaml': 'replicas: 2\n'}})
        apply(release('values', valuesFrom=[{'kind': 'ConfigMap', 'name': 'values'}], test={'enable': True}))
        wait_for('values and hooks', lambda: ready('values'))
        bad_test = release('bad-test', values={'failTest': True}, test={'enable': True}, install={'crds': 'Skip', 'remediation': {'retries': 0}})
        apply(bad_test)
        wait_for('failed test remediation', lambda: any(c['type'] == 'Ready' and c['status'] == 'False' and c['reason'] == 'InstallStalled' for c in get('bad-test').get('status', {}).get('conditions', [])))
        assert get('bad-test')['status']['installFailures'] == 1
        record('values-and-test-hooks')
        paused = release('suspended', suspend=True); apply(paused); time.sleep(5)
        assert 'status' not in get('suspended')
        paused['spec']['suspend'] = False; apply(paused)
        wait_for('resume', lambda: ready('suspended')); record('suspend')
        cluster['spec']['driftDetection'] = {'mode': 'enabled'}; apply(cluster)
        wait_for('drift configuration', lambda: ready('cluster'))
        kube('scale', 'deployment/cluster', '-n', ns, '--replicas=3')
        print('scaled deployment/cluster to 3 replicas by hand; the release says 2', flush=True)
        wait_for('drift corrected', lambda: json.loads(kube('get', 'deployment', 'cluster', '-n', ns, '-o', 'json'))['spec']['replicas'] == 2)
        wait_for('drift event', lambda: any(e.get('reason') == 'DriftCorrected' for e in json.loads(kube('get', 'events', '-n', ns, '-o', 'json'))['items']))
        record('drift-correction')
        cluster['spec']['values']['pauseUpgrade'] = True
        cluster['spec']['upgrade']['remediation'] = {'retries': 2}
        apply(cluster)
        wait_for('upgrade hook running', lambda: kube('get', 'job', 'cluster-pause', '-n', ns, '--ignore-not-found', '-o', 'name').strip())
        lease = json.loads(kube('get', 'lease', 'helm-controller', '-n', ns, '-o', 'json'))
        holder = lease['spec']['holderIdentity']
        pods = json.loads(kube('get', 'pods', '-n', ns, '-l', 'app=controller', '-o', 'json'))['items']
        active = next(p['metadata']['name'] for p in pods if holder.startswith(p['metadata']['name'] + '-'))
        kube('delete', 'pod', active, '-n', ns, '--wait=false')
        print('upgrade hook running; deleting lease holder pod ' + active, flush=True)
        wait_for('new lease holder', lambda: json.loads(kube('get', 'lease', 'helm-controller', '-n', ns, '-o', 'json'))['spec']['holderIdentity'] != holder)
        print('new lease holder: ' + json.loads(kube('get', 'lease', 'helm-controller', '-n', ns, '-o', 'json'))['spec']['holderIdentity'], flush=True)
        wait_for('upgrade recovered', lambda: ready('cluster'), timeout=420)
        record('leader-killed-mid-upgrade')
    finally:
        if created:
            for resource in [RESOURCE, 'events', 'leases', 'pods', 'deployments']:
                (out / (resource + '.json')).write_text(kube('get', resource, '-n', ns, '-o', 'json', check=False))
            (out / 'controller.log').write_text(kube('logs', '-n', ns, '-l', 'app=controller', '--all-containers', '--prefix', check=False))
            kube('delete', RESOURCE, '--all', '-n', ns, '--timeout=120s', check=False)
            # Keep the controller alive until release finalizers finish.
            kube('delete', 'namespace', ns, '--timeout=120s', check=False)
            for kind, name in [('clusterrolebinding', role), ('clusterrole', role),
                               ('clusterrole', 'e2e-helm-' + ns + '-cluster'),
                               ('crd', 'e2e-helm-widgets.' + GROUP), ('crd', RESOURCE)]:
                kube('delete', kind, name, '--ignore-not-found', check=False)


if __name__ == '__main__':
    main()
