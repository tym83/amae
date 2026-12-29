"""Exercise the compiled controller against persistent kubectl and PowerDNS fakes."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from test_amae import run, setUpModule, ROOT

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
from urllib.parse import unquote
p = os.environ['FAKE_STATE']
s = json.load(open(p))
a = sys.argv[1:]
result = {}
if os.path.basename(sys.argv[0]) == 'kubectl':
    assert a[:2] == ['--context', 'imagined'], a
    a = a[2:]
    s.setdefault('calls', []).append(a)
    if s.get('fail_list') and a[:2] == ['get', s.get('fail_resource', 'services')]:
        s.pop('fail_list')
        json.dump(s,open(p,'w'))
        print('injected list failure',file=sys.stderr)
        sys.exit(1)
    if 'get' in a:
        resource = a[a.index('get')+1]
        if resource == 'leases.coordination.k8s.io':
            result = s.get('lease')
        elif resource == 'services':
            n = s.get('looks', 0)
            s['looks'] = n + 1
            if 'snapshots' in s:
                s['services'] = s['snapshots'][min(n, len(s['snapshots'])-1)]
            result = {'items':s.get('services', [])}
        elif resource == 'ingresses.networking.k8s.io':
            result = {'items':s.get('ingresses', [])}
        elif resource in ('httproutes.gateway.networking.k8s.io', 'grpcroutes.gateway.networking.k8s.io', 'tlsroutes.gateway.networking.k8s.io'):
            result = {'items':s.get('routes', [])}
        elif resource == 'gateways.gateway.networking.k8s.io':
            result = {'items':s.get('gateways', [])}
        elif resource == 'dnsendpoints.externaldns.k8s.io':
            result = {'items':s.get('endpoints', [])}
        elif resource == 'endpointslices.discovery.k8s.io':
            result = {'items':s.get('slices', [])}
        else:
            raise AssertionError(a)
    elif a[0] in ('create', 'replace'):
        body = json.load(sys.stdin)
        if body['kind'] == 'Lease':
            s['lease'] = body
        elif body['kind'] == 'Event':
            s.setdefault('events', []).append(body)
        else:
            raise AssertionError(body)
    else:
        raise AssertionError(a)
else:
    assert a[a.index('-H')+1] == 'X-API-Key: fake-key'
    method = a[a.index('-X')+1]
    url = next(v for v in a if v.startswith('http://'))
    zone = unquote(url.split('/zones',1)[1].lstrip('/'))
    assert '/servers/localhost/zones' in url
    if method == 'GET':
        result = {'rrsets':s.get('rrsets',[])} if zone else s.get('zones', [{'id':'example.test.', 'name':'example.test.'}])
    elif method == 'POST':
        body=json.load(sys.stdin)
        s.setdefault('created_zones',[]).append(body)
        s.setdefault('zones',[]).append({'id':body['name'],'name':body['name']})
    elif method == 'PATCH':
        assert zone == 'example.test.', zone
        body = json.load(sys.stdin)
        if s.pop('fail_patch',False):
            json.dump(s,open(p,'w'))
            print('injected patch failure',file=sys.stderr)
            sys.exit(1)
        s.setdefault('patches', []).append(body)
        for rr in body['rrsets']:
            assert rr['changetype'] in ('REPLACE', 'DELETE')
            s['rrsets'] = [r for r in s.get('rrsets',[]) if (r['name'],r['type']) != (rr['name'],rr['type'])]
            if rr['changetype'] == 'REPLACE':
                assert all(r['disabled'] is False for r in rr['records']), rr
                s['rrsets'].append({k:v for k,v in rr.items() if k != 'changetype'})
    else:
        raise AssertionError(a)
json.dump(s, open(p,'w'))
print('' if result is None else json.dumps(result))
'''


class LiveExternalDNS(unittest.TestCase):
    def service(self, name='web', host='web.example.test', ip='192.0.2.10', **annotations):
        return {'apiVersion':'v1', 'kind':'Service',
                'metadata':{'name':name, 'namespace':'demo', 'uid':'uid-'+name,
                            'creationTimestamp':'2024-01-01T00:00:00Z',
                            'annotations':{'external-dns.alpha.kubernetes.io/hostname':host,
                                           **annotations}},
                'spec':{'type':'LoadBalancer'},
                'status':{'loadBalancer':{'ingress':[{'ip':ip}]}}}

    def reconcile(self, services=None, looks=1, env=None, expected_error=None, **state):
        with tempfile.TemporaryDirectory() as d:
            for name in ('kubectl', 'curl'):
                p = Path(d, name)
                p.write_text(FAKE)
                p.chmod(0o755)
            p = Path(d,'state.json')
            p.write_text(json.dumps(dict(services=services or [], **state)))
            life = run(Path(ROOT,'operators/external-dns.amae').read_text(),
                       flags=('--patience=0',), timeout=60,
                       env={'KUBECTL':str(Path(d,'kubectl')), 'PDNS_CURL':str(Path(d,'curl')),
                            'FAKE_STATE':str(p), 'KUBE_CONTEXT':'imagined',
                            'PDNS_API_URL':'http://fake', 'PDNS_API_KEY':'fake-key',
                            'EXTERNAL_DNS_LOOKS':str(looks), 'EXTERNAL_DNS_INTERVAL':'0.001',
                            **(env or {})})
            self.assertEqual(life.code,0,life.err)
            if expected_error:
                self.assertIn(expected_error,life.err)
            else:
                self.assertEqual(life.err,'')
            return json.loads(p.read_text())

    def test_service_and_steady_state(self):
        s = self.reconcile([self.service()], looks=3)
        self.assertEqual(len(s['patches']),1)
        a, txt = s['patches'][0]['rrsets']
        self.assertEqual((a['name'],a['type'],a['records'][0]['content']),
                         ('web.example.test.','A','192.0.2.10'))
        self.assertEqual(txt['name'],'a-web.example.test.')
        self.assertEqual(txt['records'][0]['content'],
            '"heritage=external-dns,external-dns/owner=amaenetes,external-dns/resource=service/demo/web"')
        self.assertEqual([e['reason'] for e in s['events']],['Created'])

    def test_ingress_cname(self):
        ing = self.service()
        ing.update(kind='Ingress',apiVersion='networking.k8s.io/v1',spec={'rules':[{'host':'web.example.test'}]})
        ing['metadata']['annotations'] = {}
        ing['status']['loadBalancer']['ingress'] = [{'hostname':'lb.provider.test'}]
        s = self.reconcile(ingresses=[ing])
        self.assertEqual(s['rrsets'][0]['type'],'CNAME')
        self.assertEqual(s['rrsets'][0]['records'][0]['content'],'lb.provider.test.')
        self.assertIn('ingress/demo/web',s['rrsets'][1]['records'][0]['content'])

    def test_ttl_and_ipv6_multiple_names(self):
        obj = self.service(host='web.example.test, other.example.test.', ip='2001:db8::1',
                           **{'external-dns.alpha.kubernetes.io/ttl':'90'})
        s = self.reconcile([obj],looks=2)
        self.assertEqual(len(s['patches']),1)
        self.assertEqual(len(s['rrsets']),4)
        self.assertTrue(all(r['ttl']==90 for r in s['rrsets']))
        self.assertEqual(s['rrsets'][0]['type'],'AAAA')

    def test_update_and_delete(self):
        old = self.service()
        new = self.service(ip='192.0.2.20')
        s = self.reconcile(looks=4,snapshots=[[old],[new],[],[]])
        self.assertEqual(len(s['patches']),3)
        self.assertEqual(s['patches'][1]['rrsets'][0]['records'][0]['content'],'192.0.2.20')
        self.assertTrue(all(r['changetype']=='DELETE' for r in s['patches'][2]['rrsets']))
        self.assertEqual(s['rrsets'],[])
        self.assertEqual([e['reason'] for e in s['events']],['Created','Updated','Deleted'])

    def test_upsert_only(self):
        s = self.reconcile(looks=2,snapshots=[[self.service()],[]],env={'EXTERNAL_DNS_POLICY':'upsert-only'})
        self.assertEqual(len(s['patches']),1)
        self.assertEqual(len(s['rrsets']),2)

    def test_foreign_owner_refused_once(self):
        first = self.reconcile([self.service()],env={'EXTERNAL_DNS_OWNER_ID':'other'})
        s = self.reconcile([self.service(ip='192.0.2.99')],looks=3,rrsets=first['rrsets'])
        self.assertNotIn('patches',s)
        self.assertEqual(s['rrsets'],first['rrsets'])
        self.assertEqual(len(s['events']),1)
        self.assertEqual(s['events'][0]['reason'],'Refused')
        self.assertEqual(s['events'][0]['message'],'web.example.test. belongs to other')

    def test_domain_filter(self):
        obj = self.service(host='web.example.test, web.notexample.test')
        s = self.reconcile([obj],env={'EXTERNAL_DNS_DOMAIN_FILTER':'other.test'})
        self.assertNotIn('patches',s)
        s = self.reconcile([obj],env={'EXTERNAL_DNS_DOMAIN_FILTER':'example.test,other.test'})
        self.assertEqual(len(s['rrsets']),2)

    def test_older_source_wins(self):
        old = self.service(name='old')
        young = self.service(name='young',ip='192.0.2.20')
        young['metadata']['creationTimestamp']='2024-02-01T00:00:00Z'
        s = self.reconcile([young,old],looks=3)
        self.assertEqual(s['rrsets'][0]['records'][0]['content'],'192.0.2.10')
        refused=[e for e in s['events'] if e['reason']=='Refused']
        self.assertEqual(len(refused),1)
        self.assertEqual(refused[0]['involvedObject']['name'],'young')

    def test_internal_opt_in(self):
        obj=self.service()
        obj['spec']={'type':'ClusterIP','clusterIP':'10.0.0.1'}
        s=self.reconcile([obj])
        self.assertNotIn('patches',s)
        s=self.reconcile([obj],env={'EXTERNAL_DNS_PUBLISH_INTERNAL':'1'})
        self.assertEqual(s['rrsets'][0]['records'][0]['content'],'10.0.0.1')

    def test_unowned_records_are_not_adopted(self):
        rr={'name':'web.example.test.','type':'A','ttl':300,'records':[{'content':'192.0.2.1','disabled':False}]}
        s=self.reconcile([self.service()],rrsets=[rr],looks=2)
        self.assertNotIn('patches',s)
        self.assertEqual(len(s['events']),1)

    def test_restart_delete_and_filter_protect(self):
        first=self.reconcile([self.service()])
        s=self.reconcile(rrsets=first['rrsets'])
        self.assertEqual(s['rrsets'],[])
        self.assertEqual(s['events'][0]['involvedObject']['kind'],'Service')
        s=self.reconcile(rrsets=first['rrsets'],env={'EXTERNAL_DNS_DOMAIN_FILTER':'other.test'})
        self.assertNotIn('patches',s)

    def test_single_instance_has_no_lease_calls(self):
        s=self.reconcile([self.service()],looks=2,env={'EXTERNAL_DNS_SINGLE_INSTANCE':'1'})
        self.assertNotIn('lease',s)
        self.assertFalse(any('leases.coordination.k8s.io' in c for c in s['calls']))
        self.assertEqual(len(s['patches']),1)

    def test_failed_list_never_deletes(self):
        first=self.reconcile([self.service()])
        s=self.reconcile(rrsets=first['rrsets'],fail_list=True,expected_error='injected list failure')
        self.assertNotIn('patches',s)
        self.assertEqual(s['rrsets'],first['rrsets'])

    def test_failed_patch_retries_without_success_event(self):
        s=self.reconcile([self.service()],looks=2,fail_patch=True,expected_error='injected patch failure')
        self.assertEqual(len(s['patches']),1)
        self.assertEqual([e['reason'] for e in s['events']],['Created'])

    def test_metadata_change_does_not_repeat_refusal(self):
        first=self.reconcile([self.service()],env={'EXTERNAL_DNS_OWNER_ID':'other'})
        old=self.service()
        new=self.service()
        new['metadata']['resourceVersion']='2'
        new['metadata']['annotations']['unrelated']='changed'
        s=self.reconcile(looks=3,snapshots=[[old],[new],[new]],rrsets=first['rrsets'])
        self.assertEqual(len(s['events']),1)

    def test_many_sources_survive_fading(self):
        objects=[self.service(name='web-'+str(i),host='web-'+str(i)+'.example.test') for i in range(24)]
        s=self.reconcile(objects,looks=2)
        self.assertEqual(len(s['patches']),1)
        self.assertEqual(len(s['rrsets']),48)
        self.assertEqual(len(s['events']),24)

    def test_create_only_keeps_existing_and_removed(self):
        old = self.service()
        new = self.service(ip='192.0.2.99')
        s = self.reconcile(looks=3, snapshots=[[old], [new], []],
                           env={'EXTERNAL_DNS_POLICY':'create-only'})
        self.assertEqual(len(s['patches']), 1)
        self.assertEqual(s['rrsets'][0]['records'][0]['content'], '192.0.2.10')

    def test_zone_id_filter(self):
        s = self.reconcile([self.service()], env={'EXTERNAL_DNS_ZONE_ID_FILTER':'other'})
        self.assertNotIn('patches', s)
        s = self.reconcile([self.service()], env={'EXTERNAL_DNS_ZONE_ID_FILTER':'example.test.'})
        self.assertEqual(len(s['rrsets']), 2)

    def test_external_name_and_target_override(self):
        obj = self.service()
        obj['spec'] = {'type':'ExternalName', 'externalName':'origin.example.org'}
        s = self.reconcile([obj])
        self.assertEqual(s['rrsets'][0]['records'][0]['content'], 'origin.example.org.')
        obj['metadata']['annotations']['external-dns.alpha.kubernetes.io/target']='192.0.2.40, 2001:db8::4'
        s = self.reconcile([obj])
        self.assertEqual({r['type'] for r in s['rrsets']}, {'A', 'AAAA', 'TXT'})

    def test_gateway_sources(self):
        for kind in ('HTTPRoute', 'GRPCRoute', 'TLSRoute'):
            with self.subTest(kind=kind):
                route = self.service()
                route.update(kind=kind, apiVersion='gateway.networking.k8s.io/v1',
                             spec={'hostnames':['route.example.test'], 'parentRefs':[{'name':'gw'}]})
                route['metadata']['annotations'] = {}
                gw = {'metadata':{'namespace':'demo','name':'gw'},
                      'status':{'addresses':[{'type':'IPAddress','value':'192.0.2.22'}]}}
                s = self.reconcile(routes=[route], gateways=[gw],
                    env={'EXTERNAL_DNS_GATEWAY_SOURCES':kind.lower()+'s'})
                self.assertEqual(s['rrsets'][0]['name'], 'route.example.test.')
                self.assertEqual(s['rrsets'][0]['records'][0]['content'], '192.0.2.22')

    def test_dnsendpoint(self):
        obj = self.service()
        obj.update(kind='DNSEndpoint', apiVersion='externaldns.k8s.io/v1alpha1',
                   spec={'endpoints':[{'dnsName':'crd.example.test', 'recordType':'A',
                                       'recordTTL':120, 'targets':['192.0.2.30']}]})
        s = self.reconcile(endpoints=[obj], env={'EXTERNAL_DNS_CRD_SOURCE':'1'})
        self.assertEqual(s['rrsets'][0]['name'], 'crd.example.test.')
        self.assertEqual(s['rrsets'][0]['ttl'], 120)

    def test_headless_ready_endpoints(self):
        obj = self.service()
        obj['spec']={'clusterIP':'None'}
        slices=[{'metadata':{'namespace':'demo','labels':{'kubernetes.io/service-name':'web'}},
                 'endpoints':[{'addresses':['192.0.2.31'], 'conditions':{'ready':True}},
                              {'addresses':['192.0.2.32'], 'conditions':{'ready':False}}]}]
        s = self.reconcile([obj], slices=slices, env={'EXTERNAL_DNS_HEADLESS':'1'})
        self.assertEqual(s['rrsets'][0]['records'][0]['content'],'192.0.2.31')
        self.assertEqual(len(s['rrsets'][0]['records']),1)

    def test_txt_affixes_and_apex(self):
        cases=[({'EXTERNAL_DNS_TXT_PREFIX':'_dns.'},'web.example.test','_dns.a-web.example.test.'),
               ({'EXTERNAL_DNS_TXT_SUFFIX':'-%{record_type}-owner'},'web.example.test','web-a-owner.example.test.'),
               ({'EXTERNAL_DNS_TXT_PREFIX':'_dns.%{record_type}.'},'example.test','_dns.a.example.test.')]
        for env,host,expected in cases:
            with self.subTest(env=env):
                s=self.reconcile([self.service(host=host)], looks=2, env=env)
                self.assertEqual(len(s['patches']),1)
                self.assertEqual(s['rrsets'][1]['name'],expected)
                deleted=self.reconcile(rrsets=s['rrsets'],env=env)
                self.assertEqual(deleted['rrsets'],[])
        refused=self.reconcile([self.service(host='example.test')])
        self.assertNotIn('patches',refused)
        self.assertEqual(refused['events'][0]['reason'],'Refused')

    def test_legacy_migration_retains_legacy_and_upsert_never_deletes(self):
        initial=self.reconcile([self.service()])
        legacy=initial['rrsets']
        legacy[1]['name']='web.example.test.'
        for policy in ('sync','upsert-only'):
            s=self.reconcile([self.service()],rrsets=legacy,looks=2,env={'EXTERNAL_DNS_POLICY':policy})
            self.assertEqual(len(s['patches']),1)
            self.assertTrue(all(r['changetype']=='REPLACE' for r in s['patches'][0]['rrsets']))
            self.assertEqual({r['name'] for r in s['rrsets'] if r['type']=='TXT'},
                             {'web.example.test.','a-web.example.test.'})
        legacy[1]['records'][0]['content']=legacy[1]['records'][0]['content'].replace('amaenetes','foreign')
        refused=self.reconcile([self.service()],rrsets=legacy)
        self.assertNotIn('patches',refused)

    def test_zone_creation(self):
        s=self.reconcile([self.service()],zones=[],env={
            'EXTERNAL_DNS_CREATE_ZONES':'1','EXTERNAL_DNS_DOMAIN_FILTER':'example.test',
            'PDNS_NAMESERVERS':'ns.example.test'})
        self.assertEqual(s['created_zones'][0]['name'],'example.test.')
        self.assertEqual(s['created_zones'][0]['kind'],'Native')
        self.assertEqual(len(s['rrsets']),2)

    def test_headless_per_pod(self):
        obj=self.service()
        obj['spec']={'clusterIP':'None'}
        slices=[{'metadata':{'namespace':'demo','labels':{'kubernetes.io/service-name':'web'}},
                 'endpoints':[{'hostname':'web-0','addresses':['192.0.2.31'],'conditions':{'ready':True}}]}]
        s=self.reconcile([obj],slices=slices,env={'EXTERNAL_DNS_HEADLESS':'1'})
        self.assertEqual({r['name'] for r in s['rrsets'] if r['type']=='A'},
                         {'web.example.test.','web-0.web.example.test.'})

    def test_migrated_records_are_removed_by_sync(self):
        initial=self.reconcile([self.service()])
        legacy=initial['rrsets']
        legacy[1]['name']='web.example.test.'
        migrated=self.reconcile([self.service()],rrsets=legacy)
        deleted=self.reconcile(rrsets=migrated['rrsets'])
        self.assertEqual(deleted['rrsets'],[])

    def test_unannotated_headless_does_not_abort_other_sources(self):
        obj=self.service(name='headless')
        obj['metadata']['annotations']={}
        obj['spec']={'clusterIP':'None'}
        slices=[{'metadata':{'namespace':'demo','labels':{'kubernetes.io/service-name':'headless'}},
                 'endpoints':[{'hostname':'pod','addresses':['192.0.2.31'],'conditions':{'ready':True}}]}]
        s=self.reconcile([obj,self.service()],slices=slices,env={'EXTERNAL_DNS_HEADLESS':'1'})
        self.assertEqual(len(s['rrsets']),2)

    def test_upsert_only_refuses_cname_type_transition(self):
        initial=self.reconcile([self.service()])
        obj=self.service()
        obj['spec']={'type':'ExternalName','externalName':'origin.example.org'}
        s=self.reconcile([obj],rrsets=initial['rrsets'],env={'EXTERNAL_DNS_POLICY':'upsert-only'})
        self.assertNotIn('patches',s)
        self.assertEqual(s['events'][0]['reason'],'Refused')

    def test_create_only_can_recover_missing_data_without_replacing_txt(self):
        initial=self.reconcile([self.service()])
        txt=next(r for r in initial['rrsets'] if r['type']=='TXT')
        s=self.reconcile([self.service()],rrsets=[txt],env={'EXTERNAL_DNS_POLICY':'create-only'})
        self.assertEqual(len(s['patches'][0]['rrsets']),1)
        self.assertEqual(s['patches'][0]['rrsets'][0]['type'],'A')
        self.assertIn(txt,s['rrsets'])

    def test_dnsendpoint_txt_steady_state_and_delete(self):
        obj=self.service()
        obj.update(kind='DNSEndpoint',apiVersion='externaldns.k8s.io/v1alpha1',
                   spec={'endpoints':[{'dnsName':'text.example.test','recordType':'TXT','targets':['"hello"']}]})
        s=self.reconcile(endpoints=[obj],looks=2,env={'EXTERNAL_DNS_CRD_SOURCE':'1'})
        self.assertEqual(len(s['patches']),1)
        self.assertEqual([e['reason'] for e in s['events']],['Created'])
        deleted=self.reconcile(rrsets=s['rrsets'],env={'EXTERNAL_DNS_CRD_SOURCE':'1'})
        self.assertEqual(deleted['rrsets'],[])

    def test_failed_optional_source_never_deletes(self):
        initial=self.reconcile([self.service()])
        s=self.reconcile(rrsets=initial['rrsets'],fail_list=True,
                         fail_resource='httproutes.gateway.networking.k8s.io',
                         env={'EXTERNAL_DNS_GATEWAY_SOURCES':'httproutes'},
                         expected_error='injected list failure')
        self.assertNotIn('patches',s)
        self.assertEqual(s['rrsets'],initial['rrsets'])

    def test_headless_publish_not_ready(self):
        obj=self.service()
        obj['spec']={'clusterIP':'None','publishNotReadyAddresses':True}
        slices=[{'metadata':{'namespace':'demo','labels':{'kubernetes.io/service-name':'web'}},
                 'endpoints':[{'hostname':'pod','addresses':['192.0.2.31'],'conditions':{'ready':False}}]}]
        s=self.reconcile([obj],slices=slices,env={'EXTERNAL_DNS_HEADLESS':'1'})
        self.assertEqual({r['name'] for r in s['rrsets'] if r['type']=='A'},
                         {'web.example.test.','pod.web.example.test.'})
