#!/usr/bin/env python3
"""Helm IO adapters. Reconciliation and status ownership remain in Amae."""
import base64
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import yaml


def command(argv, body=None, check=True, env=None):
    p = subprocess.run(argv, input=body, text=True, capture_output=True,
                       timeout=120, env=env)
    if check and p.returncode:
        # Do not echo argv, response bodies or credentials into controller logs.
        raise RuntimeError(f'{Path(argv[0]).name} failed (exit {p.returncode})')
    return p


def kube(*args, body=None, check=True):
    argv = [os.environ.get('KUBECTL', 'kubectl')]
    if os.environ.get('KUBECONFIG'):
        argv += ['--kubeconfig', os.environ['KUBECONFIG']]
    if os.environ.get('KUBE_CONTEXT'):
        argv += ['--context', os.environ['KUBE_CONTEXT']]
    return command(argv + list(args), body, check)


def helm(*args):
    argv = [os.environ.get('HELM', 'helm')]
    if os.environ.get('KUBECONFIG'):
        argv += ['--kubeconfig', os.environ['KUBECONFIG']]
    if os.environ.get('KUBE_CONTEXT'):
        argv += ['--kube-context', os.environ['KUBE_CONTEXT']]
    return command(argv + list(args)).stdout


def merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


def target_tokens(path):
    # Helm-style escaped dots and list indexes; reject ambiguous syntax.
    tokens, key, i = [], '', 0
    while i < len(path):
        ch = path[i]
        if ch == '\\':
            i += 1
            if i == len(path):
                raise ValueError('unfinished targetPath escape')
            key += path[i]
        elif ch == '.':
            if key:
                tokens.append(key)
                key = ''
            elif i == 0 or path[i - 1] != ']':
                raise ValueError('empty targetPath key')
        elif ch == '[':
            if key:
                tokens.append(key)
                key = ''
            end = path.find(']', i)
            if end < 0 or not path[i + 1:end].isdigit():
                raise ValueError('invalid targetPath index')
            index = int(path[i + 1:end])
            if index > 65536:
                raise ValueError('targetPath index too large')
            tokens.append(index)
            i = end
        else:
            key += ch
        i += 1
    if key:
        tokens.append(key)
    if not tokens or not isinstance(tokens[0], str) or path.endswith('.'):
        raise ValueError('invalid targetPath')
    return tokens


def set_target(dst, path, value):
    tokens = target_tokens(path)
    node = dst
    for i, token in enumerate(tokens):
        if isinstance(node, list):
            if not isinstance(token, int):
                raise ValueError('targetPath list requires index')
            while len(node) <= token:
                node.append(None)
        elif not isinstance(token, str):
            raise ValueError('targetPath index requires list')
        if i == len(tokens) - 1:
            node[token] = value
        else:
            expected = list if isinstance(tokens[i + 1], int) else dict
            child = node[token] if isinstance(node, list) else node.get(token)
            if not isinstance(child, expected):
                node[token] = expected()
            node = node[token]


def target_value(text):
    """The scalar/list part of Helm strvals; YAML's yes/no/date rules do not apply."""
    quoted = len(text) >= 2 and text[0] in (chr(34), chr(39)) and text[-1] == text[0]
    if quoted:
        text = text.strip(chr(34) + chr(39))

    def scalar(value):
        if quoted:
            return value
        if value.lower() == 'true':
            return True
        if value.lower() == 'false':
            return False
        if value.lower() == 'null':
            return None
        if value == '0' or (value and value[0] != '0' and re.fullmatch(r'-?[0-9]+', value)):
            number = int(value)
            if -(2 ** 63) <= number < 2 ** 63:
                return number
        return value

    def split(value):
        parts, current, escaped = [], '', False
        for character in value:
            if escaped:
                current += character
                escaped = False
            elif character == '\\':
                escaped = True
            elif character == ',':
                parts.append(current)
                current = ''
            else:
                current += character
        if escaped:
            raise ValueError('unfinished target value escape')
        parts.append(current)
        return parts

    if text.startswith('{') and text.endswith('}'):
        return [scalar(v) for v in split(text[1:-1])]
    parts = split(text)
    if len(parts) != 1:
        raise ValueError('target value must escape commas outside a list')
    return scalar(parts[0])


def values(obj):
    result, targets, resources = {}, [], {}
    ns = obj['metadata']['namespace']
    for ref in obj['spec'].get('valuesFrom', []):
        kind = ref.get('kind', 'Secret')
        if kind not in ('Secret', 'ConfigMap'):
            raise ValueError('valuesFrom kind must be Secret or ConfigMap')
        # --ignore-not-found suppresses only absence, not Forbidden/transport errors.
        resource_key = (kind, ref['name'])
        if resource_key not in resources:
            resources[resource_key] = kube('get', kind.lower(), ref['name'], '-n', ns,
                                           '--ignore-not-found', '-o', 'json').stdout
        raw = resources[resource_key]
        if not raw.strip() and ref.get('optional', False):
            continue
        if not raw.strip():
            raise ValueError('required values reference is missing')
        data = json.loads(raw).get('data', {})
        key = ref.get('valuesKey', 'values.yaml')
        if key not in data:
            raise ValueError('valuesKey is missing')
        text = data[key]
        if kind == 'Secret':
            text = base64.b64decode(text, validate=True).decode()
        if ref.get('targetPath'):
            value = target_value(text)
            targets.append((ref['targetPath'], value))
        else:
            value = yaml.safe_load(text)
            if not isinstance(value, dict):
                raise ValueError('values document must be a mapping')
            merge(result, value)
    merge(result, obj['spec'].get('values', {}))
    # targetPath takes precedence over inline values, in reference order.
    for path, value in targets:
        set_target(result, path, value)
    return result


def git_source(obj):
    source = obj['spec']['chart']['git']
    url = source['url']
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.username or parsed.password:
        raise ValueError('Git requires an HTTPS URL without embedded credentials')
    directory = Path(tempfile.mkdtemp(prefix='amae-helm-git.'))
    try:
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')
        # Empty credential helper prevents using credentials of the host user.
        git = ['git', '-c', 'credential.helper=', '-c', 'http.followRedirects=false']
        if source.get('secretRef'):
            secret = json.loads(kube('get', 'secret', source['secretRef']['name'],
                                    '-n', obj['metadata']['namespace'], '-o', 'json').stdout)
            data = secret['data']
            env['AMAE_GIT_USERNAME'] = base64.b64decode(data['username']).decode()
            env['AMAE_GIT_PASSWORD'] = base64.b64decode(data['password']).decode()
            askpass = directory / 'askpass'
            askpass.write_text('#!/bin/sh\ncase "$1" in *Username*) printf "%s\\n" "$AMAE_GIT_USERNAME";; *) printf "%s\\n" "$AMAE_GIT_PASSWORD";; esac\n')
            askpass.chmod(0o700)
            env['GIT_ASKPASS'] = str(askpass)
        repo = directory / 'repo'
        command(git + ['init', '-q', str(repo)], env=env)
        git += ['-C', str(repo)]
        ref = source.get('ref', {})
        if len(ref) > 1:
            raise ValueError('choose one Git branch, tag or commit')
        revision = ref.get('commit') or ('refs/tags/' + ref['tag'] if 'tag' in ref else
                                       'refs/heads/' + ref['branch'] if 'branch' in ref else 'HEAD')
        if revision.startswith('-') or '\n' in revision:
            raise ValueError('invalid Git ref')
        command(git + ['fetch', '--depth=1', '--', url, revision], env=env)
        command(git + ['checkout', '--detach', 'FETCH_HEAD'], env=env)
        sha = command(git + ['rev-parse', 'HEAD'], env=env).stdout.strip()
        chart = (repo / source.get('path', '.')).resolve()
        if not chart.is_relative_to(repo.resolve()) or not (chart / 'Chart.yaml').is_file():
            raise ValueError('Git chart path must stay inside repository and contain Chart.yaml')
        # Reject links escaping the checkout before Helm reads templates/values.
        for child in chart.rglob('*'):
            if child.is_symlink() and not child.resolve().is_relative_to(repo.resolve()):
                raise ValueError('chart symlink escapes repository')
        (directory / 'askpass').unlink(missing_ok=True)
        return {'path': str(chart), 'directory': str(directory), 'revision': sha}
    except BaseException:
        shutil.rmtree(directory)
        raise


def crds(payload):
    obj, parts = payload['object'], payload['parts']
    install = payload['mode'] == 'Install'
    policy = obj['spec'].get('install' if install else 'upgrade', {}).get(
        'crds', 'Create' if install else 'Skip')
    if policy == 'Skip':
        return {}
    if policy not in ('Create', 'CreateReplace'):
        raise ValueError('unknown CRD policy')
    args = ['show', 'crds', parts['ref']]
    if parts['repo']:
        args += ['--repo', parts['repo']]
    if parts['version']:
        args += ['--version', parts['version']]
    for doc in yaml.safe_load_all(helm(*args)):
        if not doc:
            continue
        if doc.get('kind') != 'CustomResourceDefinition':
            raise ValueError('chart crds directory contains a non-CRD')
        name = doc['metadata']['name']
        if policy == 'Create':
            existing = kube('get', 'customresourcedefinition', name,
                            '--ignore-not-found', '-o', 'json').stdout
            if existing.strip():
                continue
            kube('create', '-f', '-', body=json.dumps(doc))
        else:
            kube('apply', '--server-side', '--field-manager=amae-helm-crds',
                 '--force-conflicts', '-f', '-', body=json.dumps(doc))
        kube('wait', '--for=condition=Established', '--timeout=60s',
             'customresourcedefinition/' + name)
    return {}


def drift(obj):
    ns, name = obj['metadata']['namespace'], obj['metadata']['name']
    mode = obj['spec'].get('driftDetection', {}).get('mode', 'disabled')
    if mode not in ('enabled', 'warn'):
        return {}
    manifest = helm('get', 'manifest', name, '-n', ns)
    # Diff exit 1 is drift; exit >1 is an error, never permission to mutate.
    args = ['--server-side', '--field-manager=amae-helm-drift', '--force-conflicts',
            '-n', ns, '-f', '-']
    result = kube('diff', *args, body=manifest, check=False)
    if result.returncode > 1:
        raise RuntimeError('drift comparison failed')
    detected = result.returncode == 1
    if detected and mode == 'enabled':
        kube('apply', *args, body=manifest)
        check = kube('diff', *args, body=manifest, check=False)
        if check.returncode:
            raise RuntimeError('drift correction did not converge')
    return {'detected': detected, 'corrected': detected and mode == 'enabled'}


def main():
    action = sys.argv[1]
    payload = json.load(sys.stdin)
    actions = {'values': values, 'git': git_source, 'crds': crds, 'drift': drift}
    print(json.dumps(actions[action](payload)))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Parser exceptions can contain secret values; report only the class.
        sys.exit(f"Helm IO failed ({type(error).__name__})")
