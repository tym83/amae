"""Issuers, ClusterIssuers, solver selection, DNS-01 providers, wildcard
certificates, HTTP-01 through Ingress and Gateway API, cert-manager.io shapes
and ingress-shim, against the live controller.

The ACME peer verifies every JWS like tests/test_acme.py and validates
challenges for real: HTTP-01 by reading the token the controller published and
the route an Ingress or HTTPRoute gives it, DNS-01 by reading the TXT records
the providers wrote into a fake zone. nsupdate and dig are replaced by small
programs that speak the same command language; Cloudflare and Route 53 are
local HTTP servers that check their credentials, Route 53 by recomputing the
AWS Signature Version 4 of every request.
"""
import base64
import datetime
import hashlib
import hmac
import http.server
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse

from test_acme import ROOT, b64, unb64, Peer

KUBECTL = r'''#!/usr/bin/env python3
import json, os, sys, re
from pathlib import Path
p=Path(os.environ['FAKE_STATE'])
s=json.loads(p.read_text()); args=sys.argv[1:]
if '--context' in args:
 i=args.index('--context'); del args[i:i+2]
ns=None
if '-n' in args:
 i=args.index('-n'); ns=args[i+1]; del args[i:i+2]
s.setdefault('calls',[]).append(args)
KINDS={'issuers':'Issuer','clusterissuers':'ClusterIssuer','certificates':'Certificate','orders':'Order',
 'challenges':'Challenge','secrets':'Secret','configmaps':'ConfigMap','services':'Service',
 'deployments':'Deployment','ingresses':'Ingress','httproutes':'HTTPRoute','crd':'CustomResourceDefinition'}
CLUSTER={'ClusterIssuer','CustomResourceDefinition'}
def save():
 q=p.with_suffix('.tmp'); q.write_text(json.dumps(s)); q.replace(p)
def group_of(x):
 v=x['apiVersion']; return v.split('/')[0] if '/' in v else ''
def resource(r):
 plural,_,group=r.partition('.')
 return KINDS[plural],group
def key(kind,group,name,namespace): return '/'.join([namespace,kind,group,name])
def out(x): print(json.dumps(x))
def where(kind):
 return '' if kind in CLUSTER else (ns if ns is not None else 'default')
if args[0]=='get':
 kind,group=resource(args[1])
 items=[x for x in s['objects'].values() if x['kind']==kind and (not group or group_of(x)==group)
        and ('-A' in args or x['metadata'].get('namespace','')==where(kind))]
 if len(args)>2 and not args[2].startswith('-'):
  item=next((x for x in items if x['metadata']['name']==args[2]),None)
  if item: out(item)
 else: out({'items':items})
elif args[0]=='apply':
 x=json.load(sys.stdin); assert re.fullmatch(r'[a-z0-9]([-a-z0-9.]*[a-z0-9])?',x['metadata']['name'])
 k=key(x['kind'],group_of(x),x['metadata']['name'],x['metadata'].get('namespace',''))
 old=s['objects'].get(k,{})
 if x['kind']=='Secret':
  assert not old or old['type']==x['type'], 'Secret type is immutable'
  if x['type']=='kubernetes.io/tls': assert 'tls.key' in x['data'] and 'tls.crt' in x['data']
 x['metadata'].setdefault('uid',old.get('metadata',{}).get('uid','uid-'+x['metadata']['name']))
 x['metadata'].setdefault('generation',old.get('metadata',{}).get('generation',1))
 if 'status' in old: x['status']=old['status']
 for owner in x['metadata'].get('ownerReferences',[]): assert owner['controller'] is True
 for owner in x['metadata'].get('ownerReferences',[]): assert owner.get('blockOwnerDeletion', True) is True, owner
 s['objects'][k]=x; s.setdefault('writes',[]).append(x); out(x)
elif args[0]=='patch':
 assert '--subresource=status' in args
 kind,group=resource(args[1])
 k=key(kind,group,args[2],where(kind)); x=s['objects'][k]
 x.setdefault('status',{}).update(json.load(sys.stdin)['status'])
 s.setdefault('patches',[]).append(k); out(x)
elif args[0]=='delete':
 kind,group=resource(args[1])
 match=[k for k,x in s['objects'].items() if x['kind']==kind and (not group or group_of(x)==group)
        and x['metadata']['name']==args[2] and x['metadata'].get('namespace','')==where(kind)]
 for k in match: del s['objects'][k]
 s.setdefault('deletes',[]).append([kind,args[2]])
elif args[0]=='create' and '/events' in args[2]:
 x=json.load(sys.stdin); s.setdefault('events',[]).append(x); out(x)
elif args[0] in ('create','replace') and '/leases' in args[2]:
 x=json.load(sys.stdin); s['objects'][key('Lease','coordination.k8s.io',x['metadata']['name'],x['metadata']['namespace'])]=x; out(x)
else: raise AssertionError(args)
save()
'''

# nsupdate: the commands of one update file, applied to the fake zone.
NSUPDATE = r'''#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path
zone=Path(os.environ['FAKE_DNS'])
d=json.loads(zone.read_text())
script=Path(sys.argv[1]).read_text()
d.setdefault('updates',[]).append(script)
for line in script.splitlines():
 m=re.fullmatch(r'update (add|delete) (\S+)\.(?: 60)? TXT "([^"]*)"',line)
 if m:
  values=d['records'].setdefault(m.group(2),[])
  if m.group(1)=='add' and m.group(3) not in values: values.append(m.group(3))
  if m.group(1)=='delete' and m.group(3) in values: values.remove(m.group(3))
zone.write_text(json.dumps(d))
'''

# dig: +short answers from the fake zone. FAKE_DNS_HIDE hides TXT answers
# for that many queries, as a slow secondary would.
DIG = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
zone=Path(os.environ['FAKE_DNS'])
d=json.loads(zone.read_text())
args=sys.argv[1:]; words=[]; server=None; i=0
while i<len(args):
 a=args[i]
 if a=='-p': server=(server or '')+':'+args[i+1]; i+=2; continue
 if a.startswith('@'): server=a[1:]+(server or ''); i+=1; continue
 if not a.startswith('+'): words.append(a)
 i+=1
name,kind=words[-2].rstrip('.'),words[-1]
d.setdefault('queries',[]).append([server,name,kind])
if kind=='TXT':
 if d.get('hide',0)>0:
  d['hide']-=1
 else:
  for v in d['records'].get(name,[]): print('"'+v+'"')
elif kind=='SOA' and name in d['zones']: print('ns1.'+name+'. admin.'+name+'. 1 60 60 60 60')
elif kind=='NS' and name in d['zones']: print('ns1.'+name+'.')
zone.write_text(json.dumps(d))
'''


class AcmePeer(Peer):
    """The verifying RFC 8555 peer, with DNS-01 and wildcard identifiers."""

    def __init__(self, state, directory, zone):
        super().__init__(state, directory)
        self.RequestHandlerClass = Handler
        self.zone = zone
        self.order_payloads = []
        self.validated = []
        self.reuse = False


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, code=200, location=None, pem=False):
        raw = body.encode() if pem else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Replay-Nonce', self.server.nonce())
        self.send_header('Content-Type', 'application/pem-certificate-chain' if pem else 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        if location:
            self.send_header('Location', self.server.url + location)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(raw)

    def do_HEAD(self):
        self.server.requests.append(('HEAD', self.path))
        self.reply({})

    def do_GET(self):
        self.server.requests.append(('GET', self.path))
        if self.server.down:
            self.reply({'type': 'test:down'}, 503)
            return
        self.reply({k: self.server.url + '/' + k for k in ('newNonce', 'newAccount', 'newOrder')})

    def do_POST(self):
        try:
            self.handle_post()
        except Exception as e:
            self.server.errors.append(repr(e))
            self.reply({'type': 'test:assertion', 'detail': repr(e)}, 400)

    def verify(self):
        s = self.server
        assert self.headers['Content-Type'] == 'application/jose+json'
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        protected = json.loads(unb64(body['protected']))
        assert protected['url'] == s.url + self.path
        assert protected['alg'] == 'RS256'
        assert protected['nonce'] in s.nonces, ('nonce replay', protected)
        s.nonces.remove(protected['nonce'])
        if self.path == '/newAccount':
            jwk = protected['jwk']
        else:
            assert 'jwk' not in protected
            jwk = s.accounts[protected['kid']]
        n, e = int.from_bytes(unb64(jwk['n']), 'big'), int.from_bytes(unb64(jwk['e']), 'big')
        encoded = pow(int.from_bytes(unb64(body['signature']), 'big'), e, n).to_bytes((n.bit_length()+7)//8, 'big')
        digest = hashlib.sha256((body['protected']+'.'+body['payload']).encode()).digest()
        tail = bytes.fromhex('3031300d060960864801650304020105000420') + digest
        assert encoded == b'\0\1' + b'\xff'*(len(encoded)-len(tail)-3) + b'\0' + tail, 'bad signature'
        payload = json.loads(unb64(body['payload'])) if body['payload'] else None
        return jwk, payload

    def validate(self, auth, challenge, thumb):
        s = self.server
        key_auth = challenge['token'] + '.' + thumb
        name = auth['identifier']['value']
        objects = json.loads(s.state.read_text())['objects'].values()
        if challenge['type'] == 'dns-01':
            want = b64(hashlib.sha256(key_auth.encode()).digest())
            records = json.loads(s.zone.read_text())['records']
            assert want in records.get('_acme-challenge.' + name, []), ('TXT record', name, records)
        else:
            tokens = {k: v for x in objects if x['kind'] == 'ConfigMap' for k, v in x['data'].items()}
            assert tokens[challenge['token']] == key_auth, 'key authorization / RFC7638 thumbprint'
            path = '/.well-known/acme-challenge/' + challenge['token']
            routed = [x['kind'] for x in objects if x['kind'] in ('Ingress', 'HTTPRoute') and (
                any(r['host'] == name and p['path'] == path for r in x['spec'].get('rules', [])
                    for p in r.get('http', {}).get('paths', []))
                or (name in x['spec'].get('hostnames', []) and any(
                    m['path']['value'] == path for r in x['spec'].get('rules', []) for m in r['matches'])))]
            s.validated.append((name, challenge['type'], routed))
            return
        s.validated.append((name, challenge['type'], []))

    def handle_post(self):
        s = self.server
        s.requests.append(('POST', self.path))
        jwk, payload = self.verify()
        thumb = b64(hashlib.sha256(json.dumps(jwk, sort_keys=True, separators=(',', ':')).encode()).digest())
        if self.path == '/newAccount':
            assert payload['termsOfServiceAgreed'] is True
            key = s.url + '/account/' + b64(hashlib.sha256(json.dumps(jwk, sort_keys=True).encode()).digest())
            exists = key in s.accounts
            s.accounts[key] = jwk
            s.contacts = payload.get('contact')
            self.reply({'status': 'valid'}, 200 if exists else 201, key[len(s.url):])
        elif self.path == '/newOrder':
            s.order_payloads.append(payload)
            ident = str(len(s.orders)+1)
            auths = []
            for i, identifier in enumerate(payload['identifiers']):
                assert identifier['type'] == 'dns'
                a = ident+'-'+str(i)
                wildcard = identifier['value'].startswith('*.')
                value = identifier['value'][2:] if wildcard else identifier['value']
                types = ['dns-01'] if wildcard else ['http-01', 'dns-01']
                auth = {'identifier': {'type': 'dns', 'value': value}, 'status': 'valid' if s.reuse else 'pending',
                        'challenges': [{'type': t, 'url': s.url+'/challenge/'+a+'/'+t, 'token': 'token-'+a+'-'+t[:3],
                                        'status': 'pending'} for t in types]}
                if wildcard:
                    auth['wildcard'] = True
                s.auths[a] = auth
                auths.append(s.url+'/auth/'+a)
            s.orders[ident] = {'status': 'pending', 'authorizations': auths, 'finalize': s.url+'/finalize/'+ident}
            self.reply(s.orders[ident], 201, '/order/'+ident)
        elif self.path.startswith('/auth/'):
            assert payload is None
            self.reply(s.auths[self.path.split('/')[-1]])
        elif self.path.startswith('/challenge/'):
            assert payload == {}
            a, kind = self.path.split('/')[-2:]
            auth = s.auths[a]
            challenge = next(c for c in auth['challenges'] if c['type'] == kind)
            self.validate(auth, challenge, thumb)
            auth['status'] = 'invalid' if s.invalid else 'valid'
            challenge['status'] = auth['status']
            self.reply(challenge)
        elif self.path.startswith('/order/'):
            assert payload is None
            order = s.orders[self.path.split('/')[-1]]
            if order['status'] == 'pending' and all(s.auths[x.split('/')[-1]]['status'] == 'valid' for x in order['authorizations']):
                order['status'] = 'ready'
            self.reply(order)
        elif self.path.startswith('/finalize/'):
            ident = self.path.split('/')[-1]
            order = s.orders[ident]
            assert order['status'] == 'ready'
            (s.directory/'request.der').write_bytes(unb64(payload['csr']))
            s.sign(['req', '-inform', 'DER', '-in', 'request.der', '-verify', '-noout'])
            s.sign(['req', '-inform', 'DER', '-in', 'request.der', '-out', 'request.pem'])
            s.sign(['x509', '-req', '-in', 'request.pem', '-CA', 'ca.pem', '-CAkey', 'ca.key',
                    '-set_serial', ident, '-days', str(s.lifetime), '-copy_extensions', 'copy', '-out', 'cert-'+ident+'.pem'])
            order.update(status='valid', certificate=s.url+'/cert/'+ident)
            self.reply(order)
        elif self.path.startswith('/cert/'):
            ident = self.path.split('/')[-1]
            self.reply((s.directory/('cert-'+ident+'.pem')).read_text()+(s.directory/'ca.pem').read_text(), pem=True)
        else:
            raise AssertionError(self.path)


class DNSAPI(http.server.ThreadingHTTPServer):
    """Cloudflare or Route 53, writing into the same fake zone."""

    def __init__(self, zone, handler):
        super().__init__(('127.0.0.1', 0), handler)
        self.url = 'http://127.0.0.1:' + str(self.server_port)
        self.zone = zone
        self.requests, self.errors = [], []

    def records(self, change=None):
        d = json.loads(self.zone.read_text())
        if change:
            change(d['records'])
            self.zone.write_text(json.dumps(d))
        return d['records']


class Cloudflare(http.server.BaseHTTPRequestHandler):
    ZONES = {'example.test': 'zone-example'}

    def log_message(self, *args):
        pass

    def answer(self, result, code=200):
        raw = json.dumps({'success': code < 300, 'errors': [], 'result': result}).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_any(self):
        s = self.server
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        s.requests.append((self.command, url.path, query))
        if self.headers['Authorization'] != 'Bearer cf-token':
            self.answer([], 403)
            return
        parts = url.path.strip('/').split('/')
        if parts == ['zones']:
            self.answer([{'id': i, 'name': n} for n, i in self.ZONES.items() if n == query['name']])
            return
        zone = next(n for n, i in self.ZONES.items() if i == parts[1])
        records = s.records()
        ids = s.ids
        if self.command == 'GET':
            name = query['name']
            self.answer([{'id': rid, 'type': 'TXT', 'name': n, 'content': v} for rid, (n, v) in ids.items()
                         if n == name and v in records.get(n, [])])
        elif self.command == 'POST':
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            assert body['type'] == 'TXT' and body['name'].endswith(zone) and body['ttl'] == 120, body
            rid = 'rec-' + str(len(ids) + 1)
            ids[rid] = (body['name'], body['content'])
            s.records(lambda r: r.setdefault(body['name'], []).append(body['content']))
            self.answer({'id': rid})
        elif self.command == 'DELETE':
            name, value = ids.pop(parts[3])
            s.records(lambda r: r[name].remove(value))
            self.answer({'id': parts[3]})

    def wrap(self):
        try:
            self.handle_any()
        except Exception as e:
            self.server.errors.append(repr(e))
            self.answer([], 500)
    do_GET = do_POST = do_DELETE = wrap


def sigv4_check(handler, body, secret):
    """Recompute AWS Signature Version 4 for the request and compare."""
    auth = handler.headers['Authorization']
    algorithm, rest = auth.split(' ', 1)
    assert algorithm == 'AWS4-HMAC-SHA256', auth
    fields = dict(x.strip().split('=', 1) for x in rest.split(','))
    access_key, date, region, service, terminal = fields['Credential'].split('/')
    assert (access_key, region, service, terminal) == ('AKIDTEST', 'us-east-1', 'route53', 'aws4_request'), fields
    url = urllib.parse.urlsplit(handler.path)
    pairs = sorted(urllib.parse.parse_qsl(url.query, keep_blank_values=True))
    query = '&'.join(urllib.parse.quote(k, safe='-_.~') + '=' + urllib.parse.quote(v, safe='-_.~') for k, v in pairs)
    signed = fields['SignedHeaders']
    assert 'host' in signed.split(';') and 'x-amz-date' in signed.split(';'), signed
    headers = ''.join(h + ':' + ' '.join(handler.headers[h].split()) + '\n' for h in signed.split(';'))
    canonical = '\n'.join([handler.command, url.path, query, headers, signed, hashlib.sha256(body).hexdigest()])
    stamp = handler.headers['X-Amz-Date']
    scope = '/'.join([date, region, service, terminal])
    to_sign = '\n'.join(['AWS4-HMAC-SHA256', stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = ('AWS4' + secret).encode()
    for part in (date, region, service, terminal):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    assert hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest() == fields['Signature'], ('signature', canonical)


class Route53(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, xml, code=200):
        raw = ('<?xml version="1.0"?>\n' + xml).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'text/xml')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_any(self):
        s = self.server
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        sigv4_check(self, body, 'aws/secret+key')
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        s.requests.append((self.command, url.path, query, body.decode()))
        if url.path == '/2013-04-01/hostedzonesbyname':
            name = query['dnsname'] + '.'
            zones = [('Z0EXAMPLE', 'example.test.'), ('Z1OTHER', 'other.test.')]
            listed = [z for z in zones if z[1] >= name][:1]
            self.answer('<ListHostedZonesByNameResponse><HostedZones>' + ''.join(
                f'<HostedZone><Id>/hostedzone/{i}</Id><Name>{n}</Name><CallerReference>x</CallerReference></HostedZone>'
                for i, n in listed) + '</HostedZones><IsTruncated>false</IsTruncated><MaxItems>1</MaxItems></ListHostedZonesByNameResponse>')
            return
        assert url.path.startswith('/2013-04-01/hostedzone/Z0EXAMPLE/rrset'), url.path
        records = s.records()
        if self.command == 'GET':
            name = query['name'].rstrip('.')
            sets = sorted((n, v) for n, v in records.items() if n >= name and v)
            xml = ''.join(f'<ResourceRecordSet><Name>{n}.</Name><Type>TXT</Type><TTL>60</TTL><ResourceRecords>' +
                          ''.join(f'<ResourceRecord><Value>"{x}"</Value></ResourceRecord>' for x in v) +
                          '</ResourceRecords></ResourceRecordSet>' for n, v in sets[:1])
            self.answer('<ListResourceRecordSetsResponse><ResourceRecordSets>' + xml +
                        '</ResourceRecordSets><IsTruncated>false</IsTruncated><MaxItems>1</MaxItems></ListResourceRecordSetsResponse>')
            return
        text = body.decode()
        action = text.split('<Action>')[1].split('</Action>')[0]
        name = text.split('<Name>')[1].split('</Name>')[0].rstrip('.')
        values = [v.split('</Value>')[0].strip('"') for v in text.split('<Value>')[1:]]
        if action == 'DELETE':
            assert sorted(records.get(name, [])) == sorted(values), ('DELETE must match the set', records, values)
            s.records(lambda r: r.pop(name))
        else:
            assert action == 'UPSERT', action
            s.records(lambda r: r.__setitem__(name, values))
        self.answer('<ChangeResourceRecordSetsResponse><ChangeInfo><Id>/change/C1</Id><Status>PENDING</Status></ChangeInfo></ChangeResourceRecordSetsResponse>')

    def wrap(self):
        try:
            self.handle_any()
        except Exception as e:
            self.server.errors.append(repr(e))
            self.answer('<ErrorResponse/>', 400)
    do_GET = do_POST = wrap


def issuer(kind, name, solvers, ns='demo', group='acme.amae.io', **acme):
    meta = {'name': name, 'uid': 'uid-issuer-'+name, 'generation': 1}
    if kind == 'Issuer':
        meta['namespace'] = ns
    return {'apiVersion': group + '/v1', 'kind': kind, 'metadata': meta,
            'spec': {'acme': {'server': None, 'email': 'a@example.test',
                              'privateKeySecretRef': {'name': 'account-' + name}, 'solvers': solvers, **acme}}}


def certificate(name, names, ref, group='acme.amae.io', **spec):
    return {'apiVersion': group + '/v1', 'kind': 'Certificate',
            'metadata': {'name': name, 'namespace': 'demo', 'uid': '12345678-1234-1234-1234-'+name.ljust(12, '0')[:12], 'generation': 1},
            'spec': {'secretName': name + '-tls', 'dnsNames': names, 'issuerRef': ref, **spec}}


RFC2136 = {'dns01': {'rfc2136': {'nameserver': '127.0.0.1:5353', 'tsigKeyName': 'amae-key',
                                 'tsigAlgorithm': 'HMACSHA256', 'tsigSecretSecretRef': {'name': 'tsig', 'key': 'secret'}}}}


class Solvers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['make', '-s', 'build/acme'], cwd=ROOT, check=True)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d = Path(self.temp.name)
        self.state = self.d/'state.json'
        self.zone = self.d/'zone.json'
        self.zone.write_text(json.dumps({'zones': ['example.test'], 'records': {}}))
        self.peer = AcmePeer(self.state, self.d, self.zone)
        self.peer.down = False
        self.serve(self.peer)
        self.now = int(time.time())
        self.clock = self.d/'clock'
        self.clock.write_text(str(self.now))
        for name, text in (('kubectl', KUBECTL), ('nsupdate', NSUPDATE), ('dig', DIG)):
            (self.d/name).write_text(text)
            (self.d/name).chmod(0o755)
        self.objects = {}
        self.add({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque',
                  'metadata': {'name': 'tsig', 'namespace': 'amaenetes'},
                  'data': {'secret': base64.b64encode(b'c2VjcmV0LXRzaWcta2V5').decode()}})

    def serve(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def add(self, x):
        if x['kind'] in ('Issuer', 'ClusterIssuer') and x['spec']['acme']['server'] is None:
            x['spec']['acme']['server'] = self.peer.url + '/directory'
        group = x['apiVersion'].split('/')[0] if '/' in x['apiVersion'] else ''
        k = '/'.join([x['metadata'].get('namespace', ''), x['kind'], group, x['metadata']['name']])
        self.objects[k] = x
        self.state.write_text(json.dumps({'objects': self.objects}))
        return x

    def read(self):
        return json.loads(self.state.read_text())

    def write(self, s):
        self.state.write_text(json.dumps(s))

    def get(self, s, kind, name, ns='demo', group='acme.amae.io'):
        return s['objects']['/'.join([ns, kind, group, name])]

    def dns(self):
        return json.loads(self.zone.read_text())

    def run_controller(self, looks=16, **overrides):
        env = dict(os.environ, KUBECTL=str(self.d/'kubectl'), KUBE_CONTEXT='fake', FAKE_STATE=str(self.state),
                   FAKE_DNS=str(self.zone), ACME_NSUPDATE=str(self.d/'nsupdate'), ACME_DIG=str(self.d/'dig'),
                   ACME_NO_LEASE='1', ACME_NOW=str(self.clock), ACME_LOOKS=str(looks), ACME_NAMESPACE='demo',
                   ACME_INTERVAL='0.001', ACME_POLL_BASE='0', ACME_POLL_CAP='0', ACME_PRESENT_DELAY='0',
                   ACME_CERT_MANAGER='0', AMAE_HISTORY=str(self.d/'history'))
        env.update(overrides)
        result = subprocess.run([str(ROOT/'build/acme'), '--patience=0'], env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual(self.peer.errors, [])
        return self.read()

    def issued(self, s, cert='leaf', group='acme.amae.io'):
        c = self.get(s, 'Certificate', cert, group=group)
        st = c['status']
        self.assertEqual(st['state'], 'Issued', st)
        ready = [x for x in st['conditions'] if x['type'] == 'Ready']
        self.assertEqual((ready[0]['status'], ready[0]['reason']), ('True', 'Ready'))
        self.assertNotIn('Issuing', [x['type'] for x in st['conditions']])
        secret = self.get(s, 'Secret', c['spec']['secretName'], group='')
        self.assertEqual(secret['type'], 'kubernetes.io/tls')
        pem = self.d/'download.pem'
        pem.write_bytes(base64.b64decode(secret['data']['tls.crt']))
        subprocess.run(['openssl', 'verify', '-CAfile', str(self.d/'ca.pem'), str(pem)], check=True, capture_output=True)
        text = subprocess.run(['openssl', 'x509', '-in', str(pem), '-noout', '-ext', 'subjectAltName'],
                              check=True, capture_output=True, text=True).stdout
        for name in c['spec']['dnsNames']:
            self.assertIn('DNS:' + name, text)
        key = base64.b64decode(secret['data']['tls.key'])
        a = subprocess.run(['openssl', 'pkey', '-pubout'], input=key, capture_output=True, check=True).stdout
        b = subprocess.run(['openssl', 'x509', '-in', str(pem), '-pubkey', '-noout'], capture_output=True, check=True).stdout
        self.assertEqual(a, b)
        return st, secret

    def test_wildcard_dns01_rfc2136_with_cluster_issuer(self):
        self.add(issuer('ClusterIssuer', 'dns', [RFC2136]))
        self.add(certificate('leaf', ['*.example.test', 'example.test'], {'name': 'dns', 'kind': 'ClusterIssuer'}))
        s = self.run_controller()
        self.issued(s)
        ci = self.get(s, 'ClusterIssuer', 'dns', ns='')
        self.assertEqual(ci['status']['conditions'][0]['type'], 'Ready')
        self.assertEqual(ci['status']['conditions'][0]['status'], 'True')
        self.assertEqual(ci['status']['conditions'][0]['reason'], 'ACMEAccountRegistered')
        self.assertTrue(ci['status']['acme']['uri'].startswith(self.peer.url + '/account/'))
        # The ClusterIssuer's account and TSIG secret live in the cluster resource namespace.
        self.get(s, 'Secret', 'account-dns', ns='amaenetes', group='')
        challenges = [x for x in s['objects'].values() if x['kind'] == 'Challenge']
        self.assertEqual(sorted((c['spec']['type'], c['spec']['wildcard'], c['spec']['fqdn']) for c in challenges),
                         [('dns-01', 0, '_acme-challenge.example.test'), ('dns-01', 1, '_acme-challenge.example.test')])
        self.assertEqual(sorted(t for _, t, _ in self.peer.validated), ['dns-01', 'dns-01'])
        dns = self.dns()
        adds = [u for u in dns['updates'] if 'update add' in u]
        self.assertEqual(len(adds), 2)
        for script in dns['updates']:
            self.assertTrue(script.startswith('server 127.0.0.1 5353\nkey hmac-sha256:amae-key c2VjcmV0LXRzaWcta2V5\n'), script)
            self.assertTrue(script.endswith('send\n'))
        # Both TXT values were present together, then removed after the order.
        self.assertEqual(dns['records'].get('_acme-challenge.example.test'), [])
        self.assertEqual(len([u for u in dns['updates'] if 'update delete' in u]), 2)
        # Propagation was checked on the RFC2136 nameserver itself.
        self.assertTrue(all(q[0] == '127.0.0.1:5353' for q in dns['queries']))
        self.assertTrue(all(c['status']['cleanedUp'] == 1 for c in challenges))

    def test_propagation_is_awaited(self):
        self.add(issuer('Issuer', 'ca', [RFC2136], ns='demo'))
        self.add({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque', 'metadata': {'name': 'tsig', 'namespace': 'demo'},
                  'data': {'secret': base64.b64encode(b'c2VjcmV0LXRzaWcta2V5').decode()}})
        self.add(certificate('leaf', ['www.example.test'], {'name': 'ca'}))
        d = self.dns()
        d['hide'] = 10**6
        self.zone.write_text(json.dumps(d))
        s = self.run_controller(12)
        self.assertFalse(any(p.startswith('/challenge/') for _, p in self.peer.requests))
        challenge = next(x for x in s['objects'].values() if x['kind'] == 'Challenge')
        self.assertEqual((challenge['status']['state'], challenge['status']['reason']), ('Presented', 'WaitingForPropagation'))
        cert = self.get(s, 'Certificate', 'leaf')
        issuing = [x for x in cert['status']['conditions'] if x['type'] == 'Issuing']
        self.assertEqual(issuing[0]['status'], 'True')
        d = self.dns()
        d['hide'] = 0
        self.zone.write_text(json.dumps(d))
        self.issued(self.run_controller())

    def test_cloudflare(self):
        api = DNSAPI(self.zone, Cloudflare)
        api.ids = {}
        self.serve(api)
        self.add({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque', 'metadata': {'name': 'cloudflare', 'namespace': 'demo'},
                  'data': {'api-token': base64.b64encode(b'cf-token').decode()}})
        self.add(issuer('Issuer', 'cf', [{'dns01': {'cloudflare': {'apiTokenSecretRef': {'name': 'cloudflare', 'key': 'api-token'}}}}]))
        self.add(certificate('leaf', ['a.b.example.test'], {'name': 'cf'}))
        s = self.run_controller(ACME_CLOUDFLARE_API=api.url, ACME_DNS01_RECURSIVE_NAMESERVERS='127.0.0.1:5300')
        self.issued(s)
        self.assertEqual(api.errors, [])
        lookups = [q['name'] for m, p, q in api.requests if p == '/zones']
        self.assertEqual(lookups[:2], ['a.b.example.test', 'b.example.test'])
        methods = [m for m, p, _ in api.requests if p.startswith('/zones/zone-example/dns_records')]
        self.assertIn('POST', methods)
        self.assertIn('DELETE', methods)
        self.assertEqual(self.dns()['records']['_acme-challenge.a.b.example.test'], [])
        # The SOA walk found example.test and asked its nameserver, not the recursive one, for TXT.
        txt = [q for q in self.dns()['queries'] if q[2] == 'TXT']
        self.assertTrue(txt and all(q[0] == 'ns1.example.test:53' for q in txt), txt)

    def test_route53_shares_the_rrset(self):
        api = DNSAPI(self.zone, Route53)
        self.serve(api)
        self.add({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque', 'metadata': {'name': 'aws', 'namespace': 'demo'},
                  'data': {'secret-access-key': base64.b64encode(b'aws/secret+key').decode()}})
        self.add(issuer('Issuer', 'r53', [{'dns01': {'route53': {'region': 'us-east-1', 'accessKeyID': 'AKIDTEST',
                                                                 'secretAccessKeySecretRef': {'name': 'aws', 'key': 'secret-access-key'}}}}]))
        self.add(certificate('leaf', ['*.example.test', 'example.test'], {'name': 'r53'}))
        s = self.run_controller(ACME_ROUTE53_ENDPOINT=api.url, ACME_DNS01_RECURSIVE_ONLY='1',
                                ACME_DNS01_RECURSIVE_NAMESERVERS='127.0.0.1:5300')
        self.issued(s)
        self.assertEqual(api.errors, [])
        changes = [b for m, p, q, b in api.requests if m == 'POST']
        upserts = [b for b in changes if '<Action>UPSERT</Action>' in b]
        # The second value joined the first in one record set instead of replacing it.
        self.assertTrue(any(b.count('<ResourceRecord>') == 2 for b in upserts), upserts)
        self.assertTrue(any('<Action>DELETE</Action>' in b for b in changes))
        self.assertNotIn('_acme-challenge.example.test', self.dns()['records'])
        zones = [q['dnsname'] for m, p, q, b in api.requests if p.endswith('hostedzonesbyname')]
        self.assertEqual(zones[0], 'example.test')

    def test_solver_selection(self):
        self.add(issuer('Issuer', 'mixed', [
            {'http01': {'standalone': True}},
            {'selector': {'dnsZones': ['example.test']}, **RFC2136},
            {'selector': {'dnsNames': ['www.example.test']}, 'http01': {'ingress': {'ingressClassName': 'nginx'}}},
            {'selector': {'dnsZones': ['example.test'], 'matchLabels': {'tier': 'gold'}}, 'http01': {'gatewayHTTPRoute': {
                'parentRefs': [{'name': 'web', 'namespace': 'gateways', 'kind': 'Gateway'}]}}}]))
        self.add({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque', 'metadata': {'name': 'tsig', 'namespace': 'demo'},
                  'data': {'secret': base64.b64encode(b'c2VjcmV0LXRzaWcta2V5').decode()}})
        self.add(certificate('leaf', ['www.example.test', 'api.example.test', '*.example.test', 'other.test'], {'name': 'mixed'}))
        s = self.run_controller()
        self.issued(s)
        chosen = sorted((c['spec']['dnsName'], c['spec']['wildcard'], c['spec']['type'], c['spec']['solverIndex'])
                        for c in s['objects'].values() if c['kind'] == 'Challenge')
        self.assertEqual(chosen, [('api.example.test', 0, 'dns-01', 2), ('example.test', 1, 'dns-01', 2),
                                  ('other.test', 0, 'http-01', 1), ('www.example.test', 0, 'http-01', 3)])
        routed = {name: kinds for name, _, kinds in self.peer.validated}
        self.assertEqual(routed['www.example.test'], ['Ingress'])
        self.assertEqual(routed['other.test'], [])
        # Labels add a matching solver for the same zone, and the longer match wins.
        s = self.read()
        cert = self.get(s, 'Certificate', 'leaf')
        cert['metadata']['labels'] = {'tier': 'gold'}
        cert['metadata']['generation'] = 2
        self.write(s)
        s = self.run_controller()
        self.issued(s)
        latest = {c['spec']['dnsName']: c['spec']['solverIndex'] for c in s['objects'].values()
                  if c['kind'] == 'Challenge' and c['metadata']['name'].endswith(tuple('-' + str(i) for i in range(1, 5)))
                  and '-2-' in c['metadata']['name']}
        self.assertEqual(latest['api.example.test'], 4)

    def test_http01_ingress_and_gateway(self):
        self.add(issuer('Issuer', 'web', [
            {'selector': {'dnsNames': ['ing.example.test']}, 'http01': {'ingress': {'ingressClassName': 'nginx', 'serviceType': 'NodePort'}}},
            {'selector': {'dnsNames': ['gw.example.test']}, 'http01': {'gatewayHTTPRoute': {
                'parentRefs': [{'name': 'web', 'namespace': 'gateways', 'kind': 'Gateway'}], 'labels': {'team': 'a'}}}}]))
        self.add(certificate('leaf', ['ing.example.test', 'gw.example.test'], {'name': 'web'}))
        s = self.run_controller(4)
        ingress = next(x for x in s['objects'].values() if x['kind'] == 'Ingress')
        route = next(x for x in s['objects'].values() if x['kind'] == 'HTTPRoute')
        service = next(x for x in s['objects'].values() if x['kind'] == 'Service')
        self.assertEqual(ingress['spec']['ingressClassName'], 'nginx')
        self.assertEqual(ingress['spec']['rules'][0]['http']['paths'][0]['backend']['service'],
                         {'name': service['metadata']['name'], 'port': {'number': 80}})
        self.assertEqual(ingress['spec']['rules'][0]['http']['paths'][0]['pathType'], 'Exact')
        self.assertEqual(service['spec']['type'], 'NodePort')
        self.assertEqual(route['apiVersion'], 'gateway.networking.k8s.io/v1')
        self.assertEqual(route['spec']['parentRefs'], [{'name': 'web', 'namespace': 'gateways', 'kind': 'Gateway'}])
        self.assertEqual(route['spec']['hostnames'], ['gw.example.test'])
        self.assertEqual(route['metadata']['labels']['team'], 'a')
        s = self.run_controller()
        self.issued(s)
        routed = {name: kinds for name, _, kinds in self.peer.validated}
        self.assertEqual(routed, {'ing.example.test': ['Ingress'], 'gw.example.test': ['HTTPRoute']})
        # The routes go with the order; the standalone service stays with the Certificate.
        self.assertFalse(any(x['kind'] in ('Ingress', 'HTTPRoute') for x in s['objects'].values()))
        self.assertEqual(sorted(k for k, _ in s['deletes']), ['HTTPRoute', 'Ingress'])

    def test_cert_manager_shapes(self):
        crd = {'apiVersion': 'apiextensions.k8s.io/v1', 'kind': 'CustomResourceDefinition',
               'metadata': {'name': 'certificates.cert-manager.io', 'labels': {'acme.amae.io/served-by': 'amae'}}}
        self.add(crd)
        self.add(issuer('Issuer', 'cm', [{'http01': {'standalone': True}}], group='cert-manager.io', enableDurationFeature=True))
        self.add(certificate('leaf', ['cm.example.test'], {'name': 'cm', 'kind': 'Issuer', 'group': 'cert-manager.io'},
                             group='cert-manager.io', duration='1440h0m0s', commonName='cm.example.test',
                             privateKey={'algorithm': 'ECDSA', 'size': 384}))
        overrides = dict(ACME_CERT_MANAGER='')
        s = self.run_controller(**overrides)
        st, secret = self.issued(s, group='cert-manager.io')
        self.assertEqual(st['revision'], 1)
        notbefore = datetime.datetime.fromisoformat(st['notBefore'].replace('Z', '+00:00'))
        expiry = datetime.datetime.fromisoformat(st['notAfter'].replace('Z', '+00:00'))
        renewal = datetime.datetime.fromisoformat(st['renewalTime'].replace('Z', '+00:00'))
        self.assertEqual(renewal, expiry - (expiry - notbefore) / 3)
        self.assertIn('notAfter', self.peer.order_payloads[0])
        self.assertEqual(secret['metadata']['annotations']['cert-manager.io/issuer-group'], 'cert-manager.io')
        self.assertEqual(secret['metadata']['annotations']['cert-manager.io/alt-names'], 'cm.example.test')
        self.assertEqual(secret['metadata']['annotations']['cert-manager.io/certificate-name'], 'leaf')
        key = base64.b64decode(secret['data']['tls.key'])
        self.assertIn(b'NIST CURVE: P-384', subprocess.run(['openssl', 'pkey', '-noout', '-text'], input=key,
                                                          capture_output=True, check=True).stdout)
        cn = subprocess.run(['openssl', 'x509', '-noout', '-subject'], input=base64.b64decode(secret['data']['tls.crt']).decode(),
                            capture_output=True, check=True, text=True).stdout
        self.assertIn('cm.example.test', cn)
        # cert-manager.io defaults to rotationPolicy Always: renewal brings a new key.
        self.peer.lifetime = 120
        self.clock.write_text(str(self.now + 45*86400))
        s = self.run_controller(**overrides)
        st, renewed = self.issued(s, group='cert-manager.io')
        self.assertEqual(st['revision'], 2)
        self.assertNotEqual(renewed['data']['tls.key'], secret['data']['tls.key'])
        self.assertFalse(any(x['kind'] == 'Secret' and x['metadata']['name'].endswith('-key') for x in s['objects'].values()))
        # Without the label, cert-manager.io objects belong to a real cert-manager and are left alone.
        s = self.read()
        s['objects']['/CustomResourceDefinition/apiextensions.k8s.io/certificates.cert-manager.io']['metadata'].pop('labels')
        other = certificate('other', ['other.example.test'], {'name': 'cm', 'group': 'cert-manager.io'}, group='cert-manager.io')
        s['objects']['demo/Certificate/cert-manager.io/other'] = other
        self.write(s)
        s = self.run_controller(3, **overrides)
        self.assertNotIn('status', self.get(s, 'Certificate', 'other', group='cert-manager.io'))

    def test_rotation_never_follows_algorithm(self):
        self.add(issuer('Issuer', 'ca', [{'http01': {'standalone': True}}]))
        self.add(certificate('leaf', ['k.example.test'], {'name': 'ca'}))
        s = self.run_controller()
        _, first = self.issued(s)
        cert = self.get(s, 'Certificate', 'leaf')
        cert['spec']['privateKey'] = {'algorithm': 'Ed25519', 'rotationPolicy': 'Never'}
        cert['metadata']['generation'] = 2
        self.write(s)
        s = self.run_controller()
        _, second = self.issued(s)
        key = base64.b64decode(second['data']['tls.key'])
        self.assertIn(b'ED25519', subprocess.run(['openssl', 'pkey', '-noout', '-text'], input=key,
                                                 capture_output=True, check=True).stdout)
        self.assertEqual(self.get(s, 'Certificate', 'leaf')['status']['revision'], 2)

    def test_ingress_shim(self):
        self.add(issuer('ClusterIssuer', 'dns', [RFC2136]))
        ingress = {'apiVersion': 'networking.k8s.io/v1', 'kind': 'Ingress',
                   'metadata': {'name': 'web', 'namespace': 'demo', 'uid': 'uid-ingress-web',
                                'annotations': {'cert-manager.io/cluster-issuer': 'dns',
                                                'cert-manager.io/private-key-algorithm': 'ECDSA',
                                                'cert-manager.io/renew-before': '360h'}},
                   'spec': {'tls': [{'hosts': ['shim.example.test'], 'secretName': 'shim-tls'},
                                    {'hosts': ['two.example.test'], 'secretName': 'two-tls'}],
                            'rules': [{'host': 'shim.example.test'}]}}
        self.add(ingress)
        s = self.run_controller()
        for name in ('shim-tls', 'two-tls'):
            cert = self.get(s, 'Certificate', name)
            self.assertEqual(cert['metadata']['ownerReferences'][0]['uid'], 'uid-ingress-web')
            self.assertEqual(cert['spec']['issuerRef'], {'name': 'dns', 'kind': 'ClusterIssuer'})
            self.assertEqual(cert['spec']['privateKey'], {'algorithm': 'ECDSA'})
            self.assertEqual(cert['spec']['renewBefore'], '360h')
            self.issued(s, name)
        writes = len(s['writes'])
        s = self.run_controller(2)
        self.assertEqual(len(s['writes']), writes)
        ing = self.get(s, 'Ingress', 'web', group='networking.k8s.io')
        ing['spec']['tls'] = ing['spec']['tls'][:1]
        self.write(s)
        s = self.run_controller(2)
        self.assertIn(['Certificate', 'two-tls'], s['deletes'])
        self.assertNotIn('demo/Certificate/acme.amae.io/two-tls', s['objects'])
        self.assertIn('demo/Certificate/acme.amae.io/shim-tls', s['objects'])

    def test_issuer_registration_failure(self):
        self.peer.down = True
        self.add(issuer('Issuer', 'ca', [{'http01': {'standalone': True}}]))
        s = self.run_controller(3)
        st = self.get(s, 'Issuer', 'ca')['status']
        self.assertEqual(st['conditions'][0]['status'], 'False')
        self.assertEqual(st['conditions'][0]['reason'], 'ErrRegisterACMEAccount')
        self.assertEqual(st['retryAt'], self.now + 60)
        self.assertTrue(any(e['type'] == 'Warning' and e['reason'] == 'Failed' for e in s['events']))
        self.peer.down = False
        self.clock.write_text(str(self.now + 60))
        s = self.run_controller(2)
        self.assertEqual(self.get(s, 'Issuer', 'ca')['status']['conditions'][0]['status'], 'True')

    def test_no_solver_and_failed_issuing_condition(self):
        self.add(issuer('Issuer', 'ca', [{'http01': {'standalone': True}}]))
        self.add(certificate('leaf', ['*.example.test'], {'name': 'ca'}))
        s = self.run_controller(4)
        st = self.get(s, 'Certificate', 'leaf')['status']
        self.assertEqual(st['reason'], 'NoSolver')
        self.assertEqual(st['failedIssuanceAttempts'], 1)
        self.assertIn('lastFailureTime', st)
        issuing = [x for x in st['conditions'] if x['type'] == 'Issuing']
        self.assertEqual((issuing[0]['status'], issuing[0]['reason']), ('False', 'Failed'))

    def test_reused_authorizations_need_no_solver(self):
        self.peer.reuse = True
        self.add(issuer('Issuer', 'ca', [RFC2136]))
        self.add(certificate('leaf', ['r.example.test'], {'name': 'ca'}))
        self.issued(self.run_controller())
        self.assertNotIn('updates', self.dns())


if __name__ == '__main__':
    unittest.main()
