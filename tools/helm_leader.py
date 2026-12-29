#!/usr/bin/env python3
"""Lease supervisor for the Amae controller and its blocking CLI descendants.

A separate watchdog kills the controller process group on supervisor death or
missing heartbeats. No graceful release: a successor always waits for expiry.
"""
import datetime as dt
import json
import os
import select
import signal
import socket
import subprocess
import sys
import time
import uuid

from helm_io import kube

DURATION = 30
RENEW = 5
DEADLINE = 15


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z')


def acquire(namespace, name, identity):
    started = time.monotonic()
    raw = kube('get', 'lease', name, '-n', namespace, '--ignore-not-found', '-o', 'json').stdout
    existing = json.loads(raw) if raw.strip() else None
    if existing:
        spec = existing.get('spec', {})
        holder = spec.get('holderIdentity', '')
        renewed = spec.get('renewTime') or spec.get('acquireTime')
        if holder and holder != identity:
            if not renewed:
                return False
            expiry = dt.datetime.fromisoformat(renewed.replace('Z', '+00:00')).timestamp()
            if time.time() < expiry + spec.get('leaseDurationSeconds', DURATION):
                return False
    body = {'apiVersion': 'coordination.k8s.io/v1', 'kind': 'Lease',
            'metadata': {'name': name, 'namespace': namespace},
            'spec': {'holderIdentity': identity, 'leaseDurationSeconds': DURATION,
                     'renewTime': stamp()}}
    if existing:
        body['metadata']['resourceVersion'] = existing['metadata']['resourceVersion']
    result = kube('replace' if existing else 'create', '-f', '-',
                  body=json.dumps(body), check=False)
    return result.returncode == 0 and time.monotonic() - started < RENEW


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def guard_loop(reader, argv):
    """Start no controller until a fresh heartbeat arrives; own its process group."""
    child = None
    last = time.monotonic() - DEADLINE
    try:
        while True:
            readable, _, _ = select.select([reader], [], [], 1)
            if readable:
                payload = os.read(reader, 4096)
                if not payload:
                    break
                last = float(payload.splitlines()[-1])
            if time.monotonic() - last >= DEADLINE:
                break
            if child is None:
                child = subprocess.Popen(argv, close_fds=True)
            if child.poll() is not None:
                break
    finally:
        # The guard itself is in the same session, so detached shell orphans
        # cannot outlive their controller. All controller CLIs use this group.
        kill_group(os.getpid())


def guarded_child(argv):
    reader, writer = os.pipe()
    try:
        child = subprocess.Popen([sys.executable, __file__, '--guard', str(reader), *argv],
                                 start_new_session=True, pass_fds=(reader,))
    except BaseException:
        os.close(writer)
        raise
    finally:
        os.close(reader)
    return child, writer


def heartbeat(writer):
    os.write(writer, (str(time.monotonic()) + '\n').encode())


def main():
    namespace = os.environ.get('HELM_LEASE_NAMESPACE', 'amaenetes')
    name = os.environ.get('HELM_LEASE_NAME', 'helm-controller')
    identity = (os.environ.get('HOSTNAME') or socket.gethostname()) + '-' + str(uuid.uuid4())
    argv = sys.argv[1:] or ['/opt/amae/bin/helm-controller', '--patience=0']
    stop = False

    def stopping(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, stopping)
    signal.signal(signal.SIGINT, stopping)
    while not stop:
        acquired_at = time.monotonic()
        try:
            won = acquire(namespace, name, identity)
        except Exception:
            won = False
        if not won:
            time.sleep(RENEW)
            continue
        child, pulse = guarded_child(argv)
        try:
            if time.monotonic() - acquired_at >= RENEW:
                raise RuntimeError("leadership acquisition took too long")
            heartbeat(pulse)
            while not stop and child.poll() is None:
                time.sleep(RENEW)
                if stop or not acquire(namespace, name, identity):
                    break
                heartbeat(pulse)
        except Exception:
            pass
        finally:
            os.close(pulse)
            kill_group(child.pid)
            child.wait()
        # Do not reacquire with this identity after loss; exit for pod restart.
        return child.returncode if child.returncode >= 0 else 1
    return 0


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--guard':
        guard_loop(int(sys.argv[2]), sys.argv[3:])
    else:
        sys.exit(main())
