"""The batch/v1 CronJob controller, run with an API fake and a file clock.

Every expectation is what ControllerV2 of kube-controller-manager 1.35
(pkg/controller/cronjob) does for the same CronJob, Jobs and time: the Job
name and annotation, the status, and the events with their reasons and words.
"""
import datetime
import json
import os
import tempfile
import unittest

from test_amae import ROOT, run

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
p = os.environ['FAKE_STATE']
s = json.load(open(p))
a = sys.argv[1:]
assert a[:2] == ['--context', 'imagined'], a
a = a[2:]
s.setdefault('calls', []).append(a)
def save(): json.dump(s, open(p, 'w'))
def fail(message):
    save(); print(message, file=sys.stderr); sys.exit(1)
def where():
    return a[a.index('-n') + 1] if '-n' in a else None
result = None
if a[:1] == ['-n'] and a[2:4] == ['get', 'leases.coordination.k8s.io']:
    result = s.get('lease')
    save(); print('' if result is None else json.dumps(result)); sys.exit(0)
if a[:1] == ['-n'] and a[2:4] == ['patch', 'events']:
    body = json.load(sys.stdin)
    event = next((e for e in s.get('events', []) if e['metadata']['name'] == a[4]), None)
    if event is None:
        fail('Error from server (NotFound): events "%s" not found' % a[4])
    event.update(body)
    save(); print(json.dumps(event)); sys.exit(0)
if a[0] == 'get':
    resource = a[1]
    if resource == 'cronjobs.batch' and a[2] == '-A':
        s['looks'] = s.get('looks', 0) + 1
        if s.get('clocks'):
            with open(os.environ['CRONJOB_NOW'], 'w') as f:
                f.write(str(s['clocks'][min(s['looks'] - 1, len(s['clocks']) - 1)]))
        result = {'items': s['cronjobs']}
    elif resource == 'cronjobs.batch':
        result = next(c for c in s['cronjobs'] if c['metadata']['name'] == a[2] and c['metadata']['namespace'] == where())
        if s.get('fresh_status'):
            result = dict(result, status=s.pop('fresh_status'))
    elif resource == 'jobs.batch' and a[2] == '-A':
        result = {'items': s['jobs']}
    elif resource == 'jobs.batch':
        found = [j for j in s['jobs'] if j['metadata']['name'] == a[2] and j['metadata']['namespace'] == where()]
        if not found:
            if '--ignore-not-found' in a:
                save(); sys.exit(0)
            fail('Error from server (NotFound): jobs.batch "%s" not found' % a[2])
        result = found[0]
    elif resource == 'namespaces':
        selector = a[a.index('-l') + 1]
        key, value = selector.split('=')
        result = {'items': [n for n in s['namespaces'] if n['metadata'].get('labels', {}).get(key) == value]}
    else:
        raise AssertionError(a)
elif a[0] == 'create':
    body = json.load(sys.stdin)
    kind = body['kind']
    if kind == 'Lease':
        s['lease'] = body; result = body
    elif kind == 'Event':
        s.setdefault('events', []).append(body); result = body
    elif kind == 'Job':
        if s.get('create_error'):
            fail(s['create_error'])
        if any(j['metadata']['name'] == body['metadata']['name'] and
               j['metadata']['namespace'] == body['metadata']['namespace'] for j in s['jobs']):
            fail('Error from server (AlreadyExists): jobs.batch "%s" already exists' % body['metadata']['name'])
        body['metadata']['uid'] = 'uid-' + body['metadata']['name']
        body['metadata']['resourceVersion'] = str(100 + len(s.get('creates', [])))
        s['jobs'].append(body)
        s.setdefault('creates', []).append(body)
        s.setdefault('actions', []).append('create:' + body['metadata']['name'])
        result = body
    else:
        raise AssertionError(body)
elif a[0] == 'replace':
    body = json.load(sys.stdin)
    assert body['kind'] == 'Lease', body
    s['lease'] = body
    result = body
elif a[0] == 'patch':
    assert a[1] == 'cronjobs.batch' and '--subresource=status' in a, a
    body = json.load(sys.stdin)
    s.setdefault('patches', []).append(body)
    parent = next(c for c in s['cronjobs'] if c['metadata']['name'] == a[2] and c['metadata']['namespace'] == where())
    status = dict(parent.get('status', {}))
    for k, v in body['status'].items():
        if v is None:
            status.pop(k, None)
        else:
            status[k] = v
    parent['status'] = status
    result = parent
elif a[0] == 'delete':
    assert a[1] == 'jobs.batch' and '--cascade=background' in a, a
    found = [j for j in s['jobs'] if (j['metadata']['namespace'], j['metadata']['name']) == (where(), a[2])]
    if not found:
        fail('Error from server (NotFound): jobs.batch "%s" not found' % a[2])
    s.setdefault('deletes', []).append(a[2])
    s.setdefault('actions', []).append('delete:' + a[2])
    s['jobs'] = [j for j in s['jobs'] if j not in found]
    result = {}
else:
    raise AssertionError(a)
save()
print('' if result is None else json.dumps(result))
'''

# 2026-12-29T08:00:30Z: 09:00:30 in Berlin, a winter Tuesday.
NOW = 1798531230


def stamp(text):
    return int(datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp())


def berlin(minutes):
    return 1798531200 + minutes * 60


class BatchCronJob(unittest.TestCase):
    @staticmethod
    def source():
        with open(os.path.join(ROOT, 'operators', 'cronjob.amae')) as f:
            return f.read()

    def cronjob(self, name='hello', namespace='demo', **spec):
        body = {'apiVersion': 'batch/v1', 'kind': 'CronJob',
                'metadata': {'name': name, 'namespace': namespace, 'uid': 'cj-' + name,
                             'creationTimestamp': '2026-12-29T07:30:00Z'},
                'spec': {'schedule': '0 9 * * *', 'timeZone': 'Europe/Berlin', 'concurrencyPolicy': 'Allow',
                         'suspend': False, 'successfulJobsHistoryLimit': 3, 'failedJobsHistoryLimit': 1,
                         'jobTemplate': {'metadata': {'labels': {'app': name}, 'annotations': {'keep': 'yes'}},
                                         'spec': {'template': {'spec': {'restartPolicy': 'Never', 'containers': [
                                             {'name': 'c', 'image': 'busybox', 'command': ['true']}]}}}}}}
        body['spec'].update(spec)
        return body

    def job(self, name, condition=None, start=None, completion=None, uid=None, cronjob='hello'):
        job = {'apiVersion': 'batch/v1', 'kind': 'Job',
               'metadata': {'name': name, 'namespace': 'demo', 'uid': uid or 'uid-' + name,
                            'ownerReferences': [{'apiVersion': 'batch/v1', 'kind': 'CronJob', 'name': cronjob,
                                                 'uid': 'cj-' + cronjob, 'controller': True}]},
               'status': {}}
        if condition:
            job['status']['conditions'] = [{'type': 'SuccessCriteriaMet', 'status': 'True'},
                                           {'type': condition, 'status': 'True'}]
        if start:
            job['status']['startTime'] = start
        if completion:
            job['status']['completionTime'] = completion
        return job

    def ref(self, name):
        return {'kind': 'Job', 'namespace': 'demo', 'name': name, 'uid': 'uid-' + name,
                'apiVersion': 'batch/v1', 'resourceVersion': '7'}

    def reconcile(self, cronjobs=None, jobs=(), looks=1, clock=NOW, expected_error='', env=None, **extra):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, 'kubectl')
            with open(fake, 'w') as f:
                f.write(FAKE)
            os.chmod(fake, 0o755)
            state = os.path.join(d, 'state.json')
            if cronjobs is None:
                cronjobs = [self.cronjob()]
            with open(state, 'w') as f:
                json.dump(dict(cronjobs=cronjobs, jobs=list(jobs), **extra), f)
            clock_file = os.path.join(d, 'clock')
            with open(clock_file, 'w') as f:
                f.write(str(clock))
            life = run(self.source(), flags=('--patience=0',), timeout=120,
                       env={'KUBECTL': fake, 'KUBE_CONTEXT': 'imagined', 'FAKE_STATE': state,
                            'CRONJOB_NOW': clock_file, 'CRONJOB_LOOKS': str(looks),
                            'CRONJOB_INTERVAL': '0.001', 'CRONJOB_TUTORIAL': '0', 'CRONJOB_BATCH': '1',
                            'CRONJOB_ZONEINFO': os.path.join(ROOT, 'tests', 'cron', 'zoneinfo', 'fat'),
                            **(env or {})})
            self.assertEqual(life.code, 0, life.err)
            if expected_error:
                self.assertIn(expected_error, life.err)
            else:
                self.assertEqual(life.err, '')
            with open(state) as f:
                return json.load(f)

    @staticmethod
    def events(s):
        return [(e['type'], e['reason'], e['message']) for e in s.get('events', [])]

    def test_job_name_annotation_status_and_event(self):
        s = self.reconcile(looks=2)
        job, = s['creates']
        self.assertEqual(job['metadata']['name'], 'hello-%d' % (berlin(0) // 60))
        self.assertEqual(job['metadata']['annotations'], {
            'keep': 'yes', 'batch.kubernetes.io/cronjob-scheduled-timestamp': '2026-12-29T09:00:00+01:00'})
        self.assertEqual(job['metadata']['labels'], {'app': 'hello'})
        self.assertEqual(job['metadata']['ownerReferences'], [{
            'apiVersion': 'batch/v1', 'kind': 'CronJob', 'name': 'hello', 'uid': 'cj-hello',
            'controller': True, 'blockOwnerDeletion': True}])
        self.assertEqual(job['spec'], self.cronjob()['spec']['jobTemplate']['spec'])
        st = s['cronjobs'][0]['status']
        self.assertEqual(st, {'active': [{'kind': 'Job', 'namespace': 'demo', 'name': job['metadata']['name'],
                                          'uid': job['metadata']['uid'], 'apiVersion': 'batch/v1',
                                          'resourceVersion': '100'}],
                              'lastScheduleTime': '2026-12-29T08:00:00Z'})
        self.assertEqual(self.events(s), [('Normal', 'SuccessfulCreate', 'Created job ' + job['metadata']['name'])])
        self.assertEqual(s['events'][0]['involvedObject']['kind'], 'CronJob')
        self.assertEqual(len(s['patches']), 1)

    def test_utc_without_time_zone_and_daylight_saving_time(self):
        cj = self.cronjob(schedule='30 2 * * *')
        cj['metadata']['creationTimestamp'] = '2026-12-28T12:00:00Z'
        del cj['spec']['timeZone']
        s = self.reconcile([cj], clock=berlin(-6 * 60 + 31))
        self.assertEqual(s['creates'][0]['metadata']['annotations']['batch.kubernetes.io/cronjob-scheduled-timestamp'],
                         '2026-12-29T02:30:00Z')
        # 02:30 does not exist in Berlin on 2026-03-29: robfig skips that day.
        cj = self.cronjob(schedule='30 2 * * *')
        cj['metadata']['creationTimestamp'] = '2026-03-28T12:00:00Z'
        s = self.reconcile([cj], clock=stamp('2026-03-29T23:00:00Z'))
        self.assertFalse(s.get('creates'))
        s = self.reconcile([cj], clock=stamp('2026-03-30T00:31:00Z'))
        self.assertEqual(s['creates'][0]['metadata']['annotations']['batch.kubernetes.io/cronjob-scheduled-timestamp'],
                         '2026-03-30T02:30:00+02:00')
        # 02:30 happens twice on 2026-10-25, and robfig/cron, so the built-in
        # controller too, starts a Job at each of them.
        cj['metadata']['creationTimestamp'] = '2026-10-24T12:00:00Z'
        s = self.reconcile([cj], clock=stamp('2026-10-25T01:31:00Z'), looks=2,
                           clocks=[stamp('2026-10-25T00:31:00Z'), stamp('2026-10-25T01:31:00Z')])
        self.assertEqual([j['metadata']['annotations']['batch.kubernetes.io/cronjob-scheduled-timestamp']
                          for j in s['creates']], ['2026-10-25T02:30:00+02:00', '2026-10-25T02:30:00+01:00'])

    def test_finished_job_leaves_active_then_sets_last_successful_time(self):
        name = 'hello-%d' % (berlin(0) // 60)
        job = self.job(name, 'Complete', start='2026-12-29T08:00:01Z', completion='2026-12-29T08:00:09Z')
        cj = self.cronjob()
        cj['status'] = {'active': [self.ref(name)], 'lastScheduleTime': '2026-12-29T08:00:00Z'}
        s = self.reconcile([cj], [job], looks=2)
        self.assertEqual(self.events(s), [('Normal', 'SawCompletedJob', f'Saw completed job: {name}, condition: Complete')])
        self.assertEqual(s['cronjobs'][0]['status'], {'lastScheduleTime': '2026-12-29T08:00:00Z',
                                                      'lastSuccessfulTime': '2026-12-29T08:00:09Z'})
        self.assertEqual(len(s['patches']), 2)
        self.assertFalse(s.get('creates'))

    def test_missing_and_unexpected_jobs(self):
        cj = self.cronjob()
        cj['status'] = {'active': [self.ref('gone')], 'lastScheduleTime': '2026-12-29T08:00:00Z'}
        s = self.reconcile([cj], [self.job('stray')])
        self.assertEqual(self.events(s), [
            ('Warning', 'UnexpectedJob', 'Saw a job that the controller did not create or forgot: stray'),
            ('Normal', 'MissingJob', 'Active job went missing: gone')])
        self.assertNotIn('active', s['cronjobs'][0]['status'])

    def test_stale_list_is_read_again(self):
        cj = self.cronjob()
        cj['status'] = {'lastScheduleTime': '2026-12-29T08:00:00Z'}
        s = self.reconcile([cj], [self.job('late')], fresh_status={
            'active': [self.ref('late')], 'lastScheduleTime': '2026-12-29T08:00:00Z'})
        self.assertFalse(s.get('events'))

    def test_concurrency_policies(self):
        name = 'hello-%d' % (berlin(0) // 60)
        for policy in ['Forbid', 'Replace', 'Allow']:
            with self.subTest(policy=policy):
                cj = self.cronjob(concurrencyPolicy=policy, schedule='* * * * *')
                cj['status'] = {'active': [self.ref('old')], 'lastScheduleTime': '2026-12-29T07:59:00Z'}
                s = self.reconcile([cj], [self.job('old', start='2026-12-29T07:59:01Z')])
                if policy == 'Forbid':
                    self.assertFalse(s.get('creates'))
                    self.assertEqual(self.events(s), [('Normal', 'JobAlreadyActive',
                        'Not starting job because prior execution is running and concurrency policy is Forbid')])
                elif policy == 'Replace':
                    self.assertEqual(s['actions'], ['delete:old', 'create:' + name])
                    self.assertEqual([e[1] for e in self.events(s)], ['SuccessfulDelete', 'SuccessfulCreate'])
                    self.assertEqual([r['name'] for r in s['cronjobs'][0]['status']['active']], [name])
                else:
                    self.assertEqual([r['name'] for r in s['cronjobs'][0]['status']['active']], ['old', name])

    def test_starting_deadline_and_too_many_missed(self):
        # The deadline moves the earliest time considered past 09:00, so the
        # run is not found at all and, as in ControllerV2, nothing is said.
        s = self.reconcile([self.cronjob(startingDeadlineSeconds=10)])
        self.assertFalse(s.get('creates'))
        self.assertFalse(s.get('events'))
        s = self.reconcile([self.cronjob(startingDeadlineSeconds=60)])
        self.assertEqual(len(s['creates']), 1)
        cj = self.cronjob(schedule='* * * * *')
        cj['metadata']['creationTimestamp'] = '2026-12-28T00:00:00Z'
        s = self.reconcile([cj])
        self.assertEqual([e[1] for e in self.events(s)], ['TooManyMissedTimes', 'SuccessfulCreate'])
        self.assertEqual(s['cronjobs'][0]['status']['lastScheduleTime'], '2026-12-29T08:00:00Z')

    def test_invalid_specs(self):
        cases = [
            (dict(timeZone='Mars/Olympus'), ('Warning', 'UnknownTimeZone',
                'invalid timeZone: "Mars/Olympus": unknown time zone Mars/Olympus')),
            (dict(schedule='0 25 * * *'), ('Warning', 'UnparseableSchedule',
                'unparseable schedule: "0 25 * * *" : end of range (25) above maximum (23): 25')),
            (dict(schedule='0 0 30 2 *'), ('Warning', 'InvalidSchedule',
                'invalid schedule: 0 0 30 2 * : time difference between two schedules is less than 1 second')),
        ]
        for spec, event in cases:
            with self.subTest(spec=spec):
                s = self.reconcile([self.cronjob(**spec)])
                self.assertFalse(s.get('creates'))
                self.assertEqual(self.events(s), [event])

    def test_legacy_tz_prefix_is_honoured_with_a_warning(self):
        cj = self.cronjob(schedule='CRON_TZ=Asia/Kathmandu 45 13 * * *')
        del cj['spec']['timeZone']
        s = self.reconcile([cj])
        self.assertEqual(self.events(s)[0][:2], ('Warning', 'UnsupportedSchedule'))
        self.assertIn('CRON_TZ or TZ used in schedule "CRON_TZ=Asia/Kathmandu 45 13 * * *" is not officially supported',
                      self.events(s)[0][2])
        # 13:45 in Kathmandu is 08:00 UTC; the annotation is in UTC, as
        # getJobFromTemplate2 formats it without spec.timeZone.
        self.assertEqual(s['creates'][0]['metadata']['name'], 'hello-%d' % (berlin(0) // 60))

    def test_suspend_and_history_limits(self):
        jobs = [self.job('ok-a', 'Complete', start='2026-12-29T07:00:00Z'),
                self.job('ok-b', 'Complete'),
                self.job('ok-c', 'Complete', start='2026-12-29T06:00:00Z'),
                self.job('ok-d', 'Complete', start='2026-12-29T06:00:00Z'),
                self.job('bad-a', 'Failed', start='2026-12-29T05:00:00Z'),
                self.job('bad-b', 'Failed', start='2026-12-29T04:00:00Z')]
        s = self.reconcile([self.cronjob(suspend=True, successfulJobsHistoryLimit=2, failedJobsHistoryLimit=1)], jobs)
        self.assertEqual(s['deletes'], ['ok-c', 'ok-d', 'bad-b'])
        self.assertFalse(s.get('creates'))
        self.assertEqual([e[1] for e in self.events(s)], ['SuccessfulDelete'] * 3)

    def test_already_exists_is_adopted_once(self):
        name = 'hello-%d' % (berlin(0) // 60)
        existing = self.job(name)
        s = self.reconcile(jobs=[existing], fresh_status={})
        self.assertFalse(s.get('creates'))
        self.assertEqual(s['cronjobs'][0]['status']['active'][0]['name'], name)
        self.assertNotIn('SuccessfulCreate', [e[1] for e in self.events(s)])
        foreign = self.job(name, cronjob='other')
        s = self.reconcile(jobs=[foreign])
        self.assertNotIn('active', s['cronjobs'][0].get('status', {}))

    def test_namespace_selector(self):
        cronjobs = [self.cronjob('a', 'chosen'), self.cronjob('b', 'other')]
        namespaces = [{'metadata': {'name': 'chosen', 'labels': {'amae.io/cronjob': 'amae'}}},
                      {'metadata': {'name': 'other'}}]
        s = self.reconcile(cronjobs, namespaces=namespaces, env={'CRONJOB_BATCH_NAMESPACES': 'amae.io/cronjob=amae'})
        self.assertEqual([j['metadata']['namespace'] for j in s['creates']], ['chosen'])

    def test_create_failure_is_reported(self):
        s = self.reconcile(create_error='Error from server (Forbidden): jobs.batch is forbidden: exceeded quota')
        self.assertEqual(self.events(s), [('Warning', 'FailedCreate', 'Error creating job: jobs.batch is forbidden: exceeded quota')])
        self.assertFalse(s.get('patches'))


if __name__ == '__main__':
    unittest.main()
