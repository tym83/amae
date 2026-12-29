"""Run the compiled Amae state machine against a durable kubectl fake.

Side effects and lost replies survive process restarts, like the API and PGDATA.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_amae import ROOT, compile_source, setUpModule

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
p = os.environ['FAKE_STATE']
s = json.load(open(p))
a = sys.argv[1:]
assert a[:2] == ['--context', 'imagined'], a
a = a[2:]
assert '-A' not in a, a
if '-n' in a:
    assert a[a.index('-n')+1] == 'pg-e2e', a
    k=a.index('-n'); del a[k:k+2]
a=[x for x in a if not x.startswith('--request-timeout=')]
verb=a[0]; result={}; action=''
s.setdefault('calls',[]).append(a)
def save():
    json.dump(s,open(p,'w'))
def fail(message):
    save(); print(message,file=sys.stderr); sys.exit(1)
def merge(dst, src):
    for k,v in src.items():
        if isinstance(v,dict): merge(dst.setdefault(k,{}),v)
        elif v is None: dst.pop(k,None)
        else: dst[k]=v

OBJECTS=('persistentvolumeclaim','jobs.batch','backups.postgres.amae.io')
def pod(name,primary=False,upstream='demo-1',image='postgres:17.9-bookworm'):
    return {'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'namespace':'pg-e2e','uid':name+'-uid','labels':{'role':'primary' if primary else 'replica'},'annotations':{'postgres.amae.io/upstream':upstream}},'spec':{'containers':[{'image':image}]},'status':{'phase':'Running','conditions':[{'type':'Ready','status':'True'}]}}
def env_of(body):
    return {e['name']:e.get('value') for e in body['spec']['containers'][0]['env']}
if verb=='get':
    r=a[1]; name=a[2] if len(a)>2 and not a[2].startswith('-') else None
    if r=='leases.coordination.k8s.io':
        result=s.get('lease')
        if result and not s.get('foreign'):
            result['spec']['renewTime']='2000-01-01T00:00:00.000000Z'
    elif r=='clusters.postgres.amae.io': result=s['cluster'] if name else {'items':[s['cluster']]}
    elif r=='pods' and '-l' in a:
        sel=a[a.index('-l')+1].split('=',1)[1]
        result={'items':s.get('jobpods',{}).get(sel,[])}
    elif r=='pods': result=s.setdefault('pods',{}).get(name)
    elif r in OBJECTS:
        objs=s.setdefault('objects',{}).setdefault(r,{})
        result=objs.get(name) if name else {'items':list(objs.values())}
    elif r in ('secret','service'): result=s.setdefault('resources',{}).get(name)
    else: fail('unexpected get '+repr(a))
elif verb in ('create','replace'):
    body=json.load(sys.stdin); kind=body['kind']; name=body['metadata']['name']
    if kind=='Lease':
        s['lease']=body
    elif kind=='Event': s.setdefault('events',[]).append(body)
    elif kind=='Pod':
        assert body['spec']['automountServiceAccountToken'] is False
        assert body['metadata']['ownerReferences'][0]['controller'] is True
        assert name in s.get('objects',{}).get('persistentvolumeclaim',{}), 'pod before its volume'
        primary=body['metadata']['labels']['role']=='primary'
        s.setdefault('pods',{})[name]=pod(name,primary,body['metadata']['annotations']['postgres.amae.io/upstream'],body['spec']['containers'][0]['image'])
        s.setdefault('bodies',{})[name]=body
        restoring=primary and 'RECOVERY_BACKUP' in env_of(body) and not s.get('restored')
        s.setdefault('pg',{})[name]={'recovery':not primary or restoring,'receivedLSN':'0/300','replayedLSN':'0/300','flushLSN':'0/300'}
        action='create-pod'
    elif kind in ('PersistentVolumeClaim','Job','Backup'):
        r={'PersistentVolumeClaim':'persistentvolumeclaim','Job':'jobs.batch','Backup':'backups.postgres.amae.io'}[kind]
        objs=s.setdefault('objects',{}).setdefault(r,{})
        if name in objs: fail('AlreadyExists')
        body['metadata'].setdefault('uid',name+'-uid'); objs[name]=body
        action='create-'+kind.lower()
    else: s.setdefault('resources',{})[name]=body
elif verb=='patch':
    r,name=a[1:3]; body=json.load(sys.stdin)
    if r=='clusters.postgres.amae.io':
        if '--subresource=status' in a:
            assert body['metadata']['resourceVersion']==s['cluster']['metadata']['resourceVersion']
            action='status:'+body['status']['phase']
            s.setdefault('phases',[]).append(body['status']['phase'])
        merge(s['cluster'],body)
        s['cluster']['metadata']['resourceVersion']=str(int(s['cluster']['metadata']['resourceVersion'])+1)
        result=s['cluster']
    elif r=='pods':
        merge(s['pods'][name],body)
        action='label:'+body['metadata'].get('labels',{}).get('role','')
    elif r=='events': pass
    elif r=='backups.postgres.amae.io':
        assert '--subresource=status' in a
        merge(s['objects'][r][name],body); action='backup:'+body['status']['phase']
    else: fail('unexpected patch '+repr(a))
elif verb=='delete':
    name=a[2]; s['pods'].pop(name,None); s['pg'].pop(name,None); action='delete-pod'
elif verb=='exec':
    name=a[1]; script=a[-1]
    if s.get('unreachable')==name: fail('node unreachable')
    if name not in s['pods']: fail('pod missing')
    db=s['pg'][name]
    if script.startswith('printf %s "$POD_UID" > /data/fenced'):
        assert s['cluster']['status']['phase']=='Failover: fencing'
        if '/data/barrier; fi;' in script:
            assert 'host all all all reject' in script
            assert script.index('cp $PGDATA/pg_hba.conf /data/pg_hba.unfenced')<script.index('host all all all reject')
            s.setdefault('labels_at_stop',[]).append(s['pods'][name]['metadata']['labels']['role'])
        else:
            assert s['pods'][name]['metadata']['labels']['role']=='fenced'
        assert s['cluster']['metadata']['annotations']['postgres.amae.io/fencedInstances']==json.dumps([name],separators=(',',':'))
        db['stopped']=True; action='stop'
        result='0/300' if '/data/barrier; fi;' in script else ''
    elif db.get('stopped'): fail('postgres stopped')
    elif script.startswith('pg_isready'): result=''
    elif 'json_build_object' in script: result=json.dumps({k:v for k,v in db.items() if k!='stopped'})
    elif 'pg_last_wal_replay_lsn() >=' in script: result='f' if s.get('lagging') else 't'
    elif 'SELECT pg_is_in_recovery()' in script: result='t' if db['recovery'] else 'f'
    elif 'promote' in script:
        st=s['cluster']['status']
        assert st['phase']=='Failover: promoting' and st['fenceConfirmed']==1
        assert name==st['targetPrimary']
        assert all(v.get('stopped') or v['recovery'] for k,v in s['pg'].items() if k!=name)
        db['recovery']=False; s.setdefault('promotions',[]).append(name); action='promote'; result=''
    elif 'restart' in script: action='restart'; result=''
    elif 'ALTER ROLE postgres PASSWORD' in script:
        assert not db['recovery']; action='password'; result=''
    else: fail('unexpected exec '+script)
else: fail('unexpected '+repr(a))
if action:
    s.setdefault('actions',[]).append(action)
    if action==s.get('fail_after'):
        s.pop('fail_after'); fail('injected lost reply after '+action)
save()
print('' if result is None else result if isinstance(result,str) else json.dumps(result))
'''


def initial(stage='Healthy'):
    pods={}
    pg={}
    for i in range(1,4):
        name=f'demo-{i}'
        pods[name]={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'namespace':'pg-e2e','uid':name+'-uid','labels':{'role':'primary' if i==1 else 'replica'},'annotations':{'postgres.amae.io/upstream':'demo-1'}},'spec':{'containers':[{'image':'postgres:17.9-bookworm'}]},'status':{'phase':'Running','conditions':[{'type':'Ready','status':'True'}]}}
        pg[name]={'recovery':i!=1,'receivedLSN':f'0/{i}00','replayedLSN':f'0/{i}00','flushLSN':'0/300'}
    return {'cluster':{'apiVersion':'postgres.amae.io/v1','kind':'Cluster','metadata':{'name':'demo','namespace':'pg-e2e','uid':'cluster-uid','resourceVersion':'1','annotations':{}},'spec':{'instances':3,'image':'postgres:17.9-bookworm'},'status':{'phase':stage,'currentPrimary':'demo-1','targetPrimary':'','unhealthySince':1}},'pods':pods,'pg':pg,'resources':{n:{'kind':'Secret' if n.endswith('auth') else 'Service'} for n in ('demo-auth','demo-rw','demo-ro')},'objects':{'persistentvolumeclaim':{n:{'kind':'PersistentVolumeClaim','metadata':{'name':n}} for n in pods}}}


S3={'endpoint':'http://minio.pg-e2e:9000','bucket':'pg','path':'demo','secret':'s3-creds'}

def backup(name='b1',cluster='demo'):
    return {'apiVersion':'postgres.amae.io/v1','kind':'Backup','metadata':{'name':name,'namespace':'pg-e2e','uid':name+'-uid'},'spec':{'cluster':{'name':cluster}}}

def completed(name='b1'):
    b=backup(name)
    b['status']={'phase':'Completed','stoppedAt':'2026-12-29T09:00:00Z','destination':dict(S3,region='')}
    return b

def fresh(**spec):
    s=initial(); s['cluster'].pop('status'); s['pods']={}; s['pg']={}; s['resources']={}; s['objects']={}
    s['cluster']['spec'].update(spec); return s

def env_of(body):
    return {e['name']:e.get('value') for e in body['spec']['containers'][0]['env']}

def env_list(body):
    return {e['name']:e for e in body['spec']['containers'][0]['env']}


class DurableCases:
    """Volumes, backups, recovery and minor upgrades, run by Postgres below."""

    def backups(self): return self.read()['objects'].get('backups.postgres.amae.io',{})

    def test_bootstrap_creates_retained_volumes_and_sets_password(self):
        self.write(fresh(storage={'size':'2Gi','storageClass':'replicated'}))
        for _ in range(3): self.once()
        s=self.read(); pvcs=s['objects']['persistentvolumeclaim']
        self.assertEqual(sorted(pvcs),['demo-1','demo-2','demo-3'])
        for pvc in pvcs.values():
            self.assertEqual(pvc['spec']['resources']['requests']['storage'],'2Gi')
            self.assertEqual(pvc['spec']['storageClassName'],'replicated')
            self.assertNotIn('ownerReferences',pvc['metadata'])
        body=s['bodies']['demo-2']
        self.assertEqual(body['spec']['volumes'][0]['persistentVolumeClaim']['claimName'],'demo-2')
        self.assertNotIn('initContainers',body['spec'])
        self.assertIn('password',s['actions'])
        self.assertEqual(s['cluster']['status']['phase'],'Healthy')
        script=env_of(body)['PG_BOOT']
        self.assertLess(script.index('mv /data/pg_hba.unfenced'),script.index('pg_rewind'))
        for needle in ('pg_rewind','standby.signal','--data-checksums','include_if_exists'):
            self.assertIn(needle,script)
        # Kubernetes expands $(NAME) and $$ in env values and commands.
        self.assertNotIn('$(',script); self.assertNotIn('$$',script)
        self.assertEqual(env_list(body)['POD_UID']['valueFrom']['fieldRef']['fieldPath'],'metadata.uid')

    def test_delete_policy_lets_volumes_go_with_the_cluster(self):
        self.write(fresh(storage={'size':'1Gi','reclaimPolicy':'Delete'})); self.once(); self.once()
        pvc=self.read()['objects']['persistentvolumeclaim']['demo-1']
        self.assertEqual(pvc['metadata']['ownerReferences'][0]['kind'],'Cluster')

    def test_all_pods_deleted_come_back_on_their_volumes(self):
        s=initial(); s['pods']={}; s['pg']={}; self.write(s)
        self.env['PG_FAILOVER_DELAY']='1000'
        self.once(); s=self.read()
        self.assertEqual(list(s['pods']),['demo-1'])
        self.assertEqual(s['pods']['demo-1']['metadata']['labels']['role'],'primary')
        self.once(); s=self.read()
        self.assertEqual(sorted(s['pods']),['demo-1','demo-2','demo-3'])
        self.assertFalse(s.get('promotions'))
        self.assertEqual(s['cluster']['status']['currentPrimary'],'demo-1')

    def test_instances_archive_to_s3(self):
        self.write(fresh(backup={'s3':dict(S3)})); self.once(); self.once()
        body=self.read()['bodies']['demo-1']; env=env_list(body)
        self.assertEqual(env['S3_DEST']['value'],'dest:pg/demo')
        self.assertEqual(env['RCLONE_CONFIG_DEST_ENDPOINT']['value'],S3['endpoint'])
        self.assertEqual(env['RCLONE_CONFIG_DEST_SECRET_ACCESS_KEY']['valueFrom']['secretKeyRef'],{'name':'s3-creds','key':'secretAccessKey'})
        self.assertEqual(body['spec']['initContainers'][0]['image'],'rclone/rclone:1.71.2')
        self.assertIn('archive_command',env['PG_BOOT']['value'])

    def test_backup_runs_job_and_records_wal_range(self):
        s=initial(); s['cluster']['spec']['backup']={'s3':dict(S3)}
        s['objects']['backups.postgres.amae.io']={'b1':backup(),'other':backup('other','another')}; self.write(s)
        self.once(); s=self.read()
        self.assertEqual(sorted(s['objects']['jobs.batch']),['b1-backup'])
        job=s['objects']['jobs.batch']['b1-backup']
        self.assertEqual(job['metadata']['ownerReferences'][0]['kind'],'Backup')
        self.assertIs(job['spec']['template']['spec']['automountServiceAccountToken'],False)
        env={e['name']:e for e in job['spec']['template']['spec']['containers'][0]['env']}
        self.assertEqual(env['S3_DEST']['value'],'dest:pg/demo')
        self.assertEqual(env['BACKUP']['value'],'b1')
        self.once(); b=self.backups()['b1']
        self.assertEqual(b['status']['phase'],'Running')
        self.assertEqual(b['status']['destination']['bucket'],'pg')
        s=self.read()
        s['objects']['jobs.batch']['b1-backup']['status']={'succeeded':1,'conditions':[{'type':'Complete','status':'True'}]}
        msg=json.dumps({'startedAt':'2026-12-29T09:00:00Z','stoppedAt':'2026-12-29T09:00:05Z','beginLSN':'0/2000028','endLSN':'0/2000100','beginWal':'000000010000000000000002','endWal':'000000010000000000000002','timeline':1})
        s['jobpods']={'b1-backup':[{'status':{'containerStatuses':[{'name':'backup','state':{'terminated':{'exitCode':0,'message':msg}}}]}}]}
        self.write(s); self.once(); b=self.backups()['b1']
        self.assertEqual(b['status']['phase'],'Completed')
        self.assertEqual(b['status']['endWal'],'000000010000000000000002')
        self.assertEqual(b['status']['timeline'],1)
        self.assertNotIn('status',self.backups()['other'])
        self.once()
        self.assertEqual(sorted(self.read()['objects']['jobs.batch']),['b1-backup'])

    def test_backup_job_failure_is_recorded(self):
        s=initial(); s['cluster']['spec']['backup']={'s3':dict(S3)}
        s['objects']['backups.postgres.amae.io']={'b1':backup()}; self.write(s)
        self.once(); self.once(); s=self.read()
        s['objects']['jobs.batch']['b1-backup']['status']={'failed':2,'conditions':[{'type':'Failed','status':'True'}]}
        self.write(s); self.once()
        self.assertEqual(self.backups()['b1']['status']['phase'],'Failed')

    def test_backup_waits_for_a_healthy_cluster_and_needs_s3(self):
        s=initial('Initializing'); s['cluster']['spec']['backup']={'s3':dict(S3)}
        s['objects']['backups.postgres.amae.io']={'b1':backup()}; self.write(s)
        self.once(); self.assertFalse(self.read()['objects'].get('jobs.batch'))
        s=initial(); s['objects']['backups.postgres.amae.io']={'b1':backup()}; self.write(s)
        self.once(); self.assertEqual(self.backups()['b1']['status']['phase'],'Failed')

    def test_schedule_creates_one_backup_per_due_minute(self):
        at=1798538400   # 2026-12-29T10:00:00Z
        self.env['AMAE_CLOCK']=str(at+30)
        s=initial(); s['cluster']['spec']['backup']={'s3':dict(S3),'schedule':'*/5 * * * *'}
        s['cluster']['status']['lastScheduledBackup']=at-300; self.write(s)
        self.once(); self.once()
        self.assertEqual(sorted(self.backups()),['demo-202612291000'])
        self.assertEqual(self.read()['cluster']['status']['lastScheduledBackup'],at)
        self.assertEqual(self.backups()['demo-202612291000']['spec']['cluster']['name'],'demo')

    def recovering(self, **extra):
        s=fresh(bootstrap={'recovery':{'backup':{'name':'b1'},'targetTime':'2026-12-29T09:30:00Z'}},**extra)
        s['objects']['backups.postgres.amae.io']={'b1':completed()}; return s

    def test_recovery_restores_then_waits_for_promotion(self):
        self.write(self.recovering(backup={'s3':dict(S3,path='restored')}))
        for _ in range(3): self.once()
        s=self.read()
        self.assertEqual(list(s['pods']),['demo-1'])
        self.assertEqual(s['cluster']['status']['recoverySource']['backup'],'b1')
        env=env_of(s['bodies']['demo-1'])
        self.assertEqual(env['RECOVERY_BACKUP'],'src:pg/demo/base/b1')
        self.assertEqual(env['RECOVERY_WAL'],'src:pg/demo/wal')
        self.assertEqual(env['RECOVERY_TARGET_TIME'],'2026-12-29T09:30:00Z')
        self.assertEqual(env['S3_DEST'],'dest:pg/restored')
        self.assertNotIn('password',s.get('actions',[]))
        s['pg']['demo-1']['recovery']=False; s['restored']=True; self.write(s)
        self.once(); self.once(); s=self.read()
        self.assertEqual(sorted(s['pods']),['demo-1','demo-2','demo-3'])
        self.assertIn('password',s['actions'])

    def test_recovery_refuses_its_own_archive_and_early_targets(self):
        self.write(self.recovering(backup={'s3':dict(S3)})); self.once(); self.once()
        s=self.read(); self.assertFalse(s['pods'])
        self.assertEqual(s['cluster']['status']['conditions'][0]['reason'],'RecoveryRejected')
        s=self.recovering(); s['cluster']['spec']['bootstrap']['recovery']['targetTime']='2026-12-29T08:00:00Z'
        self.write(s); self.once(); self.once(); s=self.read(); self.assertFalse(s['pods'])
        self.assertIn('before Backup b1',s['cluster']['status']['conditions'][0]['message'])

    def test_recovery_waits_for_backup_completion(self):
        s=self.recovering(); s['objects']['backups.postgres.amae.io']={'b1':backup()}; self.write(s)
        self.once(); self.once(); s=self.read(); self.assertFalse(s['pods'])
        self.assertEqual(s['cluster']['status']['conditions'][0]['reason'],'RecoveryPending')

    def test_minor_upgrade_rolls_replicas_then_switches_over(self):
        s=initial(); s['cluster']['spec']['image']='postgres:17.10-bookworm'; self.write(s)
        for _ in range(40):
            self.once(); s=self.read()
            if s['cluster']['status']['phase']=='Healthy' and all(p['spec']['containers'][0]['image']=='postgres:17.10-bookworm' for p in s['pods'].values()):
                break
        else:
            self.fail(f'upgrade did not finish: {s["cluster"]["status"]["phase"]}')
        self.assertEqual(len(s['promotions']),1)
        promote=s['actions'].index('promote')
        self.assertEqual(s['actions'][:promote].count('delete-pod'),2)
        self.assertIn('Upgrading: demo-2',s['phases']); self.assertIn('Upgrading: demo-3',s['phases'])
        self.assertNotEqual(s['cluster']['status']['currentPrimary'],'demo-1')
        self.assertNotEqual(s['cluster']['status']['barrierLSN'],'')
        self.assertTrue(s['pg']['demo-1']['recovery'])


class Postgres(DurableCases, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary, error=compile_source(Path(ROOT,'operators/postgres.amae').read_text())
        if error: raise AssertionError(error)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name,'state.json')
        fake=Path(self.tmp.name,'kubectl'); fake.write_text(FAKE); fake.chmod(0o755)
        self.env=dict(os.environ,KUBECTL=str(fake),KUBE_CONTEXT='imagined',PG_NAMESPACE='pg-e2e',PG_LEASE_NAMESPACE='pg-e2e',PG_LOOKS='1',PG_INTERVAL='0',PG_FAILOVER_DELAY='0',FAKE_STATE=str(self.path),AMAE_HISTORY=str(Path(self.tmp.name,'history.json')))

    def write(self,s): self.path.write_text(json.dumps(s))
    def read(self): return json.loads(self.path.read_text())
    def once(self):
        r=subprocess.run([self.binary,'--patience=0'],env=self.env,capture_output=True,text=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        return r.stderr
    def finish(self):
        for _ in range(16):
            err=self.once(); s=self.read()
            if s['cluster']['status']['phase']=='Healthy': return s
        self.fail(f'did not finish: {s["cluster"]["status"]}; {err}')
    def down(self):
        s=initial(); s['pods'].pop('demo-1'); s['pg'].pop('demo-1'); return s

    def test_failover_chooses_highest_lsn_and_rebuilds(self):
        self.write(self.down()); self.once(); s=self.finish()
        self.assertEqual(s['cluster']['status']['currentPrimary'],'demo-3')
        self.assertEqual(s['promotions'],['demo-3'])
        self.assertEqual(s['cluster']['status']['unhealthySince'],0)
        self.assertEqual(s['cluster']['status']['conditions'][0]['status'],'True')
        self.assertTrue(s['pg']['demo-1']['recovery'])
        self.assertEqual(s['cluster']['metadata']['annotations']['postgres.amae.io/fencedInstances'],'[]')
        for stage in ('fencing','promoting','switching','rebuilding'):
            self.assertIn('Failover: '+stage,s['phases'])

    def test_lost_reply_after_each_step_resumes(self):
        for action in ('status:Failover: fencing','status:Failover: promoting','promote','status:Failover: switching','label:primary','status:Failover: rebuilding','restart','create-pod'):
            with self.subTest(action=action):
                s=self.down(); s['fail_after']=action; self.write(s)
                self.once(); s=self.finish()
                self.assertNotIn('fail_after',s)
                self.assertEqual(s['promotions'],['demo-3'])
                self.assertEqual(sum(not d['recovery'] and not d.get('stopped') for d in s['pg'].values()),1)

    def test_fence_failure_never_promotes(self):
        s=initial(); s['pods']['demo-1']['status']['conditions'][0]['status']='False'; s['unreachable']='demo-1'; self.write(s)
        for _ in range(4): self.once()
        s=self.read(); self.assertEqual(s['cluster']['status']['phase'],'Failover: fencing'); self.assertFalse(s.get('promotions'))
        self.assertEqual(s['pods']['demo-1']['metadata']['labels']['role'],'fenced')

    def test_planned_switchover_waits_for_barrier(self):
        s=initial(); s['cluster']['metadata']['annotations']['postgres.amae.io/switchover-to']='demo-2'; s['lagging']=True; s['fail_after']='stop'; self.write(s)
        for _ in range(4): self.once()
        s=self.read(); self.assertEqual(s['cluster']['status']['phase'],'Failover: promoting'); self.assertFalse(s.get('promotions'))
        self.assertTrue(s['pg']['demo-1']['stopped']); s['lagging']=False; self.write(s)
        s=self.finish(); self.assertEqual(s['promotions'],['demo-2'])
        self.assertEqual(s['labels_at_stop'][0],'primary')

    def test_spec_primary_uses_barrier_and_does_not_repeat(self):
        s=initial(); s['cluster']['spec']['primary']='demo-2'
        s['lagging']=True; self.write(s)
        for _ in range(4): self.once()
        s=self.read()
        self.assertEqual(s['cluster']['status']['phase'],'Failover: promoting')
        self.assertFalse(s.get('promotions'))
        s['lagging']=False; self.write(s)
        s=self.finish()
        self.assertEqual(s['promotions'],['demo-2'])
        self.once(); self.once()
        self.assertEqual(self.read()['promotions'],['demo-2'])

    def test_invalid_primary_does_not_fence(self):
        s=initial(); s['cluster']['spec']['primary']='another-2'; self.write(s)
        self.once()
        self.assertFalse(self.read().get('promotions'))
        self.assertNotIn('stop', self.read().get('actions', []))

    def test_foreign_lease_blocks_all_mutations(self):
        s=self.down(); s['foreign']=True; s['lease']={'apiVersion':'coordination.k8s.io/v1','kind':'Lease','metadata':{'name':'postgres'},'spec':{'holderIdentity':'other','renewTime':'2099-01-01T00:00:00.000000Z','leaseDurationSeconds':120}}
        self.write(s); self.once(); s=self.read(); self.assertFalse(s.get('actions'))

    def test_delay_survives_restart(self):
        s=self.down(); s['cluster']['status']['unhealthySince']=0; self.write(s)
        self.env['PG_FAILOVER_DELAY']='1000'; self.once(); first=self.read()['cluster']['status']['unhealthySince']; self.once()
        self.assertGreater(first,0); self.assertEqual(self.read()['cluster']['status']['unhealthySince'],first)
        self.assertFalse(self.read().get('promotions'))

    def test_target_uid_change_never_retargets(self):
        self.write(self.down()); self.once(); self.once(); s=self.read()
        self.assertEqual(s['cluster']['status']['phase'],'Failover: promoting')
        s['pods']['demo-3']['metadata']['uid']='replacement'; self.write(s); self.once()
        self.assertFalse(self.read().get('promotions'))

    def test_bootstrap_creates_bare_pods_and_secret(self):
        s=initial(); s['cluster'].pop('status'); s['pods']={}; s['pg']={}; s['resources']={}; self.write(s)
        self.once(); self.once(); s=self.read()
        self.assertEqual(len(s['pods']),3)
        self.assertIn('password',s['resources']['demo-auth']['stringData'])
        self.assertEqual(s['resources']['demo-rw']['spec']['selector']['role'],'primary')

    def test_rebuild_fenced_primary_even_when_upstream_matches(self):
        s=initial()
        s['pods']['demo-1']['metadata']['annotations']['postgres.amae.io/upstream']='demo-2'
        s['cluster']['metadata']['annotations']['postgres.amae.io/switchover-to']='demo-2'
        self.write(s); self.once(); s=self.finish()
        self.assertTrue(s['pg']['demo-1']['recovery'])
        self.assertIn('delete-pod',s['actions'])

    def test_lsn_high_word_beats_low_word(self):
        s=self.down()
        s['pg']['demo-2'].update(receivedLSN='1/0',replayedLSN='0/FFFFFFFF')
        s['pg']['demo-3'].update(receivedLSN='0/FFFFFFFF',replayedLSN='0/FFFFFFFF')
        self.write(s); self.once(); self.once()
        self.assertEqual(self.read()['cluster']['status']['targetPrimary'],'demo-2')

    def test_terminated_primary_is_deleted_before_promotion(self):
        s=initial(); s['pods']['demo-1']['status']['phase']='Failed'; self.write(s)
        self.once(); s=self.finish()
        self.assertLess(s['actions'].index('delete-pod'),s['actions'].index('promote'))

