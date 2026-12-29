#!/usr/bin/env python3
"""Stand scenarios for the external-dns operator, isolated in an xdns-e2e-* namespace.

Builds this checkout's generated C in an init container, runs the controller
inside its own namespace, saves real commands/output, and always cleans up.
Gateway status is patched manually: no Gateway implementation is assumed.
"""
import argparse
import json
import os
from pathlib import Path
import base64
import io
import subprocess
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LABEL = {'amae.io/e2e': 'external-dns'}
CONTEXT = 'kubernetes-super-admin@kubernetes-stand'
KUBECONFIG = '/Users/tym83/projects/amae/tainted/.stand/kubeconfig'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('/Users/tym83/projects/amae/logs/external-dns'))
    args = parser.parse_args()
    ns = 'xdns-e2e-' + str(int(time.time()))
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    prefix = ['kubectl', '--kubeconfig', KUBECONFIG, '--context', CONTEXT]
    created_crds = []
    results = []

    def call(argv, body=None, check=True, timeout=300):
        p = subprocess.run(argv, input=body, text=True, capture_output=True, timeout=timeout, cwd=ROOT)
        with (out / 'commands.log').open('a') as f:
            f.write(json.dumps(argv)+'\n'+p.stdout+p.stderr+f'EXIT {p.returncode}\n')
        if check and p.returncode:
            raise RuntimeError(p.stderr)
        return p

    def kube(*argv, **kwargs):
        return call(prefix+list(argv), **kwargs)

    def apply(obj):
        kube('apply','-f','-',body=json.dumps(obj))

    def record(name, passed):
        results.append({'scenario':name,'result':'PASS' if passed else 'FAIL'})
        (out/'results.json').write_text(json.dumps(results,indent=2))
        print(name+': '+('PASS' if passed else 'FAIL'),flush=True)
        if not passed:
            raise AssertionError(name)

    def ensure_crd(name, source):
        if kube('get','crd',name,check=False).returncode==0:
            return
        doc=json.loads(kube('create','--dry-run=client','-f',source,'-o','json').stdout)
        doc['metadata'].setdefault('labels',{}).update(LABEL)
        apply(doc)
        created_crds.append(name)
        kube('wait','--for=condition=Established','crd/'+name,'--timeout=90s')

    try:
        apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':ns,'labels':LABEL}})
        for name in ('gateways','httproutes'):
            ensure_crd(name+'.gateway.networking.k8s.io',
                       'https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/v1.2.1/config/crd/standard/gateway.networking.k8s.io_'+name+'.yaml')
        ensure_crd('dnsendpoints.externaldns.k8s.io',str(ROOT/'deploy/crds/dnsendpoint.yaml'))
        apply({'apiVersion':'v1','kind':'ServiceAccount','metadata':{'name':'controller','namespace':ns}})
        apply({'apiVersion':'rbac.authorization.k8s.io/v1','kind':'Role','metadata':{'name':'controller','namespace':ns},
               'rules':[{'apiGroups':['','networking.k8s.io','gateway.networking.k8s.io','externaldns.k8s.io'],
                         'resources':['services','ingresses','httproutes','dnsendpoints'],'verbs':['get','list']},
                        {'apiGroups':[''],'resources':['events'],'verbs':['create','patch']}]})
        apply({'apiVersion':'rbac.authorization.k8s.io/v1','kind':'RoleBinding','metadata':{'name':'controller','namespace':ns},
               'roleRef':{'apiGroup':'rbac.authorization.k8s.io','kind':'Role','name':'controller'},
               'subjects':[{'kind':'ServiceAccount','name':'controller','namespace':ns}]})
        apply({'apiVersion':'rbac.authorization.k8s.io/v1','kind':'ClusterRole','metadata':{'name':ns,'labels':LABEL},
               'rules':[{'apiGroups':['gateway.networking.k8s.io'],'resources':['gateways'],'verbs':['get','list']}]})
        apply({'apiVersion':'rbac.authorization.k8s.io/v1','kind':'ClusterRoleBinding','metadata':{'name':ns,'labels':LABEL},
               'roleRef':{'apiGroup':'rbac.authorization.k8s.io','kind':'ClusterRole','name':ns},
               'subjects':[{'kind':'ServiceAccount','name':'controller','namespace':ns}]})
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'AMAE_MEMORY':tmp+'/memory','AMAE_HISTORY':tmp+'/history'}
            c=subprocess.check_output([str(ROOT/'bin/tc'),'operators/external-dns.amae','-c'],cwd=ROOT,env=env,text=True)
        # runtime/amae.c is a unity build over the hosted runtime tree.
        stream=io.BytesIO()
        with tarfile.open(fileobj=stream,mode='w:gz') as archive:
            members={'operator.c':c.encode()}
            for pattern in ('runtime/*.[ch]','runtime/core/*.[ch]','runtime/lib/*.[ch]'):
                for path in sorted(ROOT.glob(pattern)):
                    members[str(path.relative_to(ROOT))]=path.read_bytes()
            for name,content in members.items():
                info=tarfile.TarInfo(name); info.size=len(content)
                archive.addfile(info,io.BytesIO(content))
        apply({'apiVersion':'v1','kind':'ConfigMap','metadata':{'name':'source','namespace':ns},
               'binaryData':{'source.tgz':base64.b64encode(stream.getvalue()).decode()}})
        # Alpine ships the SQLite schema in pdns-doc, not in the backend package.
        pdns='''apk add --no-cache pdns pdns-backend-sqlite3 pdns-doc sqlite
schema=$(find /usr/share -name 'schema.sqlite3.sql' -print -quit)
test -n "$schema"
mkdir -p /tmp/pdns
sqlite3 /tmp/pdns/pdns.sqlite3 < "$schema"
# pdns_server drops to the pdns user; it needs the database and its directory.
chown -R pdns:pdns /tmp/pdns
exec pdns_server --daemon=no --guardian=no --launch=gsqlite3 --gsqlite3-database=/tmp/pdns/pdns.sqlite3 --api=yes --api-key=e2e-key --webserver=yes --webserver-address=0.0.0.0 --webserver-allow-from=127.0.0.1 --local-port=5300
'''
        runtime='''apk add --no-cache curl jq bind-tools
cat > /tmp/kubeconfig <<EOF
{"apiVersion":"v1","kind":"Config","clusters":[{"name":"stand","cluster":{"server":"https://kubernetes.default.svc","certificate-authority":"/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"}}],"users":[{"name":"sa","user":{"tokenFile":"/var/run/secrets/kubernetes.io/serviceaccount/token"}}],"contexts":[{"name":"kubernetes-super-admin@kubernetes-stand","context":{"cluster":"stand","user":"sa"}}]}
EOF
touch /tmp/ready
exec sleep 86400
'''
        apply({'apiVersion':'v1','kind':'Pod','metadata':{'name':'controller','namespace':ns},'spec':{
            'serviceAccountName':'controller','restartPolicy':'Never',
            'initContainers':[{'name':'compile','image':'alpine:3.20','command':['sh','-ec','apk add --no-cache build-base; mkdir -p /build; tar -xzf /source/source.tgz -C /build; cc -O1 -D_POSIX_C_SOURCE=200809L -D_DEFAULT_SOURCE -I/build/runtime /build/operator.c /build/runtime/amae.c -lm -o /out/external-dns'],
                               'volumeMounts':[{'name':'source','mountPath':'/source'},{'name':'bin','mountPath':'/out'}]}],
            'containers':[{'name':'powerdns','image':'alpine:3.20','command':['sh','-ec',pdns],
                           'readinessProbe':{'tcpSocket':{'port':8081},'initialDelaySeconds':5,'periodSeconds':2}},
                          {'name':'operator','image':'alpine/k8s:1.35.9','command':['sh','-ec',runtime],
                           'volumeMounts':[{'name':'bin','mountPath':'/out'}],
                           'readinessProbe':{'exec':{'command':['test','-f','/tmp/ready']}}}],
            'volumes':[{'name':'source','configMap':{'name':'source'}},{'name':'bin','emptyDir':{}}]}})
        kube('wait','-n',ns,'--for=condition=Ready','pod/controller','--timeout=300s')

        def inside(*argv, body=None):
            return kube('exec','-i','-n',ns,'controller','-c','operator','--',*argv,body=body)

        def api(method,path='',body=None):
            argv=['curl','--fail','--silent','--show-error','-H','X-API-Key: e2e-key','-H','Content-Type: application/json','-X',method,
                  'http://127.0.0.1:8081/api/v1/servers/localhost/zones'+path]
            if body is not None:
                argv += ['--data-binary','@-']
            return inside(*argv,body=None if body is None else json.dumps(body)).stdout

        def reconcile(policy='sync', provider='powerdns'):
            env=['env','KUBECONFIG=/tmp/kubeconfig','KUBE_CONTEXT='+CONTEXT,'EXTERNAL_DNS_SINGLE_INSTANCE=1',
                 'EXTERNAL_DNS_NAMESPACE='+ns,'EXTERNAL_DNS_DOMAIN_FILTER=example.test','EXTERNAL_DNS_LOOKS=1',
                 'EXTERNAL_DNS_GATEWAY_SOURCES=httproutes','EXTERNAL_DNS_CRD_SOURCE=1',
                 'EXTERNAL_DNS_POLICY='+policy,'EXTERNAL_DNS_PROVIDER='+provider,
                 'PDNS_API_URL=http://127.0.0.1:8081','PDNS_API_KEY=e2e-key','AMAE_HISTORY=/tmp/history',
                 'RFC2136_HOST=127.0.0.1','RFC2136_PORT=5353','RFC2136_ZONES=example.test']
            p=inside(*env,'/out/external-dns','--patience=0')
            if 'external-dns zone:' in p.stderr or 'external-dns:' in p.stderr:
                raise RuntimeError(p.stderr)

        def rrsets(label):
            data=json.loads(api('GET','/example.test.'))
            (out/(label+'.json')).write_text(json.dumps(data,indent=2))
            # The terminal shows the zone the recording illustrates; JSON keeps all of it.
            print('== PowerDNS zone example.test. after '+label,flush=True)
            for r in sorted(data['rrsets'],key=lambda r:(r['name'],r['type'])):
                if r['type'] in ('SOA','NS'):
                    continue
                for item in r['records']:
                    print('  %-34s %-5s %5s  %s'%(r['name'],r['type'],r['ttl'],item['content'][:60]),flush=True)
            return data['rrsets']

        api('POST',body={'name':'example.test.','kind':'Native','nameservers':['ns.example.test.']})
        apply({'apiVersion':'gateway.networking.k8s.io/v1','kind':'Gateway','metadata':{'name':'manual','namespace':ns},
               'spec':{'gatewayClassName':'amae-e2e-external-dns','listeners':[{'name':'http','protocol':'HTTP','port':80}]}})
        kube('patch','gateway','manual','-n',ns,'--subresource=status','--type=merge','-p',json.dumps({'status':{'addresses':[{'type':'IPAddress','value':'192.0.2.20'}]}}))
        apply({'apiVersion':'gateway.networking.k8s.io/v1','kind':'HTTPRoute','metadata':{'name':'route','namespace':ns},
               'spec':{'hostnames':['gateway.example.test'],'parentRefs':[{'name':'manual'}],'rules':[]}})
        apply({'apiVersion':'externaldns.k8s.io/v1alpha1','kind':'DNSEndpoint','metadata':{'name':'record','namespace':ns},
               'spec':{'endpoints':[{'dnsName':'crd.example.test','recordType':'A','recordTTL':90,'targets':['192.0.2.30']}]}})
        print('Gateway manual status.addresses=192.0.2.20; HTTPRoute gateway.example.test; DNSEndpoint crd.example.test',flush=True)
        reconcile()
        rr=rrsets('gateway-crd')
        record('HTTPRoute with manually patched Gateway status',any(r['name']=='gateway.example.test.' and r['type']=='A' for r in rr))
        record('DNSEndpoint',any(r['name']=='crd.example.test.' and r['ttl']==90 for r in rr))
        txt=next(r for r in rr if r['name']=='a-crd.example.test.' and r['type']=='TXT')
        api('PATCH','/example.test.',{'rrsets':[{'name':txt['name'],'type':'TXT','changetype':'DELETE'},
                                              {**txt,'name':'crd.example.test.','changetype':'REPLACE'}]})
        print('replaced the TXT a-crd.example.test. with a legacy TXT on crd.example.test.; reconciling',flush=True)
        reconcile('upsert-only')
        rr=rrsets('legacy-migrated')
        record('Legacy TXT migration',any(r['name']=='a-crd.example.test.' for r in rr))
        kube('delete','httproute','route','-n',ns)
        kube('delete','dnsendpoint','record','-n',ns)
        print('deleted the HTTPRoute and the DNSEndpoint; reconciling with policy upsert-only',flush=True)
        reconcile('upsert-only')
        record('upsert-only retains removed sources',rrsets('upsert-retained')==rr)
        print('reconciling with policy sync',flush=True)
        reconcile()
        record('sync deletes owned records',not any(r['name']=='crd.example.test.' for r in rrsets('sync-deleted')))
        # Separate BIND process supplies AXFR and RFC2136 updates inside the same pod.
        bind='''apk add --no-cache bind
mkdir -p /tmp/bind
cat > /tmp/bind/named.conf <<EOF
options { directory "/tmp/bind"; listen-on port 5353 { 127.0.0.1; }; listen-on-v6 { none; }; recursion no; pid-file "/tmp/bind/named.pid"; };
zone "example.test" { type primary; file "zone"; allow-update { 127.0.0.1; }; allow-transfer { 127.0.0.1; }; };
EOF
printf 'example.test. 300 IN SOA ns.example.test. admin.example.test. 1 60 60 60 60\nexample.test. 300 IN NS ns.example.test.\nns.example.test. 300 IN A 127.0.0.1\n' > /tmp/bind/zone
named -c /tmp/bind/named.conf -u root
'''
        inside('sh','-ec',bind)
        apply({'apiVersion':'externaldns.k8s.io/v1alpha1','kind':'DNSEndpoint','metadata':{'name':'rfc','namespace':ns},
               'spec':{'endpoints':[{'dnsName':'rfc.example.test','recordType':'A','targets':['192.0.2.40']}]}})
        reconcile(provider='rfc2136')
        answer=inside('dig','@127.0.0.1','-p','5353','rfc.example.test','A','+short').stdout
        print('dig @127.0.0.1 -p 5353 rfc.example.test A +short -> '+answer.strip(),flush=True)
        record('RFC2136 BIND update',answer.strip()=='192.0.2.40')
    finally:
        (out/'namespace.yaml').write_text(kube('get','all,events','-n',ns,'-o','yaml',check=False).stdout)
        (out/'pod.log').write_text(kube('logs','-n',ns,'controller','--all-containers=true','--prefix',check=False).stdout)
        kube('delete','namespace',ns,'--wait=true','--timeout=120s',check=False)
        kube('delete','clusterrolebinding',ns,check=False)
        kube('delete','clusterrole',ns,check=False)
        # Only definitions this run installed are removed; pre-existing ones stay.
        (out/'installed-crds.json').write_text(json.dumps(created_crds))
        for name in created_crds:
            kube('delete','crd',name,'--ignore-not-found',check=False)


if __name__=='__main__':
    main()
