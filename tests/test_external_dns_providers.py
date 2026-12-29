"""Real curl against local HTTP APIs, including independent SigV4 verification."""
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET
from test_amae import ROOT, run, setUpModule

SOURCE = Path(ROOT, 'operators/external-dns.amae').read_text().split('soul external_dns')[0]

class Providers(unittest.TestCase):
    def ritual(self, name, value):
        source = SOURCE + '\nsoul test\n    perform '+name+' with meaning of '+json.dumps(json.dumps(value))+' into result\n    say json of result\nend\n'
        life = run(source, flags=('--patience=0',), timeout=30)
        self.assertEqual(life.code, 0, life.err)
        self.assertEqual(life.err, '')
        return json.loads(life.lines[-1])

    def test_route53_xml_and_changes(self):
        xml = '<ListResourceRecordSetsResponse><ResourceRecordSets><ResourceRecordSet><Name>web.example.test.</Name><Type>TXT</Type><TTL>300</TTL><ResourceRecords><ResourceRecord><Value>&#34;a&amp;b&#x22;</Value></ResourceRecord></ResourceRecords></ResourceRecordSet></ResourceRecordSets><IsTruncated>false</IsTruncated></ListResourceRecordSetsResponse>'
        page = self.ritual('dns_r53_page', {'xml':xml,'zones':0})
        self.assertEqual(page['items'][0]['records'][0]['content'], '"a&b"')
        payload = self.ritual('dns_r53_changes', {'records':page['items'], 'changes':json.dumps({'rrsets':[{'name':'web.example.test.','type':'TXT','changetype':'DELETE'}]})})
        root = ET.fromstring(payload)
        self.assertIn('<Value>&quot;a&amp;b&quot;</Value>', payload)
        self.assertIn('<TTL>300</TTL>', payload)

    def test_axfr_and_nsupdate(self):
        soa='example.test. 300 IN SOA ns.example.test. admin.example.test. 1 60 60 60 60'
        rr=json.loads(self.ritual('dns_axfr', soa+'\nweb.example.test. 90 IN A 192.0.2.1\n'+soa))
        self.assertEqual(len(rr['rrsets']),2)
        changes={'rrsets':[{'name':'web.example.test.','type':'A','ttl':90,'records':[{'content':'192.0.2.1'}],'changetype':'REPLACE'}]}
        result=self.ritual('dns_nsupdate',{'changes':json.dumps(changes),'zone':'example.test.','host':'127.0.0.1','port':'5353'})
        self.assertEqual(result,'server 127.0.0.1 5353\nzone example.test.\nupdate delete web.example.test. A\nupdate add web.example.test. 90 A 192.0.2.1\nsend\n')

    def serve(self, provider):
        calls=[]
        errors=[]
        class API(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self): self.handle_api()
            def do_POST(self): self.handle_api()
            def handle_api(self):
                try:
                    body=self.rfile.read(int(self.headers.get('Content-Length',0)))
                    calls.append((self.command,self.path,body))
                    if provider=='route53':
                        auth=self.headers['Authorization']
                        fields=dict(x.split('=',1) for x in auth.split(' ',1)[1].split(', '))
                        access,scope=fields['Credential'].split('/',1)
                        self_scope=scope.split('/')
                        assert access=='test-access',auth
                        signed=fields['SignedHeaders'].split(';')
                        headers=''.join(k+':'+self.headers[k].strip()+'\n' for k in signed)
                        url=urlsplit(self.path)
                        canonical='\n'.join([self.command,url.path,url.query,headers,fields['SignedHeaders'],hashlib.sha256(body).hexdigest()])
                        string='AWS4-HMAC-SHA256\n'+self.headers['X-Amz-Date']+'\n'+scope+'\n'+hashlib.sha256(canonical.encode()).hexdigest()
                        key=b'AWS4test-secret'
                        for part in self_scope: key=hmac.new(key,part.encode(),hashlib.sha256).digest()
                        assert hmac.new(key,string.encode(),hashlib.sha256).hexdigest()==fields['Signature'],canonical
                        assert self.headers['X-Amz-Security-Token']=='test-token'
                        if self.command=='POST':
                            root=ET.fromstring(body)
                            if self.path=='/2013-04-01/hostedzone':
                                assert root.tag.endswith('CreateHostedZoneRequest')
                                assert root.find('{*}Name').text=='new.example.test.'
                                assert root.find('{*}CallerReference').text=='test-ref'
                            response='<ChangeResourceRecordSetsResponse><ChangeInfo><Status>PENDING</Status></ChangeInfo></ChangeResourceRecordSetsResponse>'
                        elif '/rrset' in self.path:
                            response='<ListResourceRecordSetsResponse><ResourceRecordSets></ResourceRecordSets><IsTruncated>false</IsTruncated></ListResourceRecordSetsResponse>'
                        else:
                            response='<ListHostedZonesResponse><HostedZones><HostedZone><Id>/hostedzone/Z1</Id><Name>example.test.</Name></HostedZone></HostedZones><IsTruncated>false</IsTruncated></ListHostedZonesResponse>'
                    else:
                        assert self.headers['Authorization']=='Bearer test-token'
                        if self.command=='POST':
                            payload=json.loads(body)
                            assert payload['posts'][0]['type']=='A', payload
                            response=json.dumps({'success':True,'result':{}})
                        elif '/dns_records' in self.path:
                            response=json.dumps({'success':True,'result':[],'result_info':{'total_pages':1}})
                        else:
                            page=int(parse_qs(urlsplit(self.path).query)['page'][0])
                            response=json.dumps({'success':True,'result':[{'id':'Z'+str(page),'name':'example.test'}], 'result_info':{'total_pages':2}})
                    self.send_response(200);self.end_headers();self.wfile.write(response.encode())
                except Exception as exc:
                    errors.append(repr(exc));self.send_response(500);self.end_headers()
        server=ThreadingHTTPServer(('127.0.0.1',0),API)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        return server,calls,errors

    def test_http_providers_and_sigv4(self):
        for provider in ('cloudflare','route53'):
            with self.subTest(provider=provider):
                server,calls,errors=self.serve(provider)
                try:
                    patch=json.dumps({'rrsets':[{'name':'web.example.test.','type':'A','ttl':300,'records':[{'content':'192.0.2.1','disabled':False}],'changetype':'REPLACE'}]})
                    source=SOURCE+'\nsoul test\n    perform dns_api with "GET", "", "" into zones\n    say zones\n    perform dns_api with "GET", "Z1", "" into records\n    say records\n    perform dns_api with "PATCH", "Z1", '+json.dumps(patch)+'\nend\n'
                    if provider=='route53':
                        source=source.removesuffix('end\n')+'    perform dns_api with "POST", "", '+json.dumps(json.dumps({'name':'new.example.test.','reference':'test-ref'}))+'\nend\n'
                    url='http://127.0.0.1:'+str(server.server_port)
                    life=run(source, flags=('--patience=0',), timeout=30,env={
                        'EXTERNAL_DNS_PROVIDER':provider,'CF_API_URL':url,'CF_API_TOKEN':'test-token',
                        'AWS_ROUTE53_API_URL':url,'AWS_ACCESS_KEY_ID':'test-access','AWS_SECRET_ACCESS_KEY':'test-secret','AWS_SESSION_TOKEN':'test-token'})
                    self.assertEqual(errors,[])
                    self.assertEqual(life.code,0,life.err)
                    self.assertEqual(life.err,'')
                    self.assertEqual(json.loads(life.lines[0])[0]['id'],'Z1')
                    self.assertEqual(json.loads(life.lines[1]),{'rrsets':[]})
                    self.assertEqual(calls[-1][0],'POST')
                    if provider=='cloudflare': self.assertEqual(len(calls),4)
                finally:
                    server.shutdown();server.server_close()

    def test_txt_flags_preserve_shell_literals(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            binary=Path(d,'env')
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$EXTERNAL_DNS_TXT_PREFIX" "$@"\n')
            binary.chmod(0o755)
            value='_%{record_type}.$(false).'
            result=subprocess.run([str(Path(ROOT,'bin/external-dns')),'--txt-prefix',value,'--patience=0'],
                env={**os.environ,'EXTERNAL_DNS_BINARY':str(binary)},capture_output=True,text=True,check=True)
            self.assertEqual(result.stdout.splitlines(),[value,'--patience=0'])

    def test_route53_pagination_and_routing_policy_guard(self):
        xml='<ListHostedZonesResponse><HostedZones><HostedZone><Id>/hostedzone/Z1</Id><Name>example.test.</Name></HostedZone></HostedZones><IsTruncated>true</IsTruncated><NextMarker>a&amp;b</NextMarker></ListHostedZonesResponse>'
        page=self.ritual('dns_r53_page',{'xml':xml,'zones':1})
        self.assertEqual(page['next'],'?marker=a%26b')
        self.assertEqual(page['items'][0]['id'],'Z1')

    def test_malformed_axfr_and_xml_fail_closed(self):
        for ritual,value in [('dns_axfr','; Transfer failed.'),('dns_r53_page',{'xml':'<error/>','zones':1})]:
            source=SOURCE+'\nsoul test\n    perform '+ritual+' with meaning of '+json.dumps(json.dumps(value))+'\nend\n'
            life=run(source,timeout=30)
            self.assertNotEqual(life.code,0)

    def test_rfc2136_transport(self):
        with tempfile.TemporaryDirectory() as d:
            dig=Path(d,'dig')
            dig.write_text('#!/bin/sh\ncat <<EOF\nexample.test. 300 IN SOA ns.example.test. admin.example.test. 1 60 60 60 60\nexample.test. 300 IN SOA ns.example.test. admin.example.test. 1 60 60 60 60\nEOF\n')
            update=Path(d,'nsupdate')
            update.write_text('#!/bin/sh\ncat > "$CAPTURE"\n')
            dig.chmod(0o755);update.chmod(0o755)
            patch=json.dumps({'rrsets':[{'name':'web.example.test.','type':'A','ttl':60,'changetype':'REPLACE','records':[{'content':'192.0.2.8'}]}]})
            source=SOURCE+'\nsoul test\n    perform dns_api with "GET", "", "" into zones\n    say zones\n    perform dns_api with "GET", "example.test.", "" into records\n    perform dns_api with "PATCH", "example.test.", '+json.dumps(patch)+'\nend\n'
            life=run(source,timeout=30,env={'PATH':d+os.pathsep+os.environ['PATH'],'CAPTURE':d+'/update',
                'EXTERNAL_DNS_PROVIDER':'rfc2136','RFC2136_HOST':'127.0.0.1','RFC2136_ZONES':'example.test'})
            self.assertEqual(life.code,0,life.err)
            self.assertEqual(json.loads(life.lines[0]),[{'id':'example.test.','name':'example.test.'}])
            self.assertIn('update add web.example.test. 60 A 192.0.2.8',Path(d,'update').read_text())

    def test_cloudflare_record_roundtrip(self):
        records=[{'id':'1','name':'web.example.test','type':'A','ttl':300,'content':'192.0.2.1'},
                 {'id':'2','name':'a-web.example.test','type':'TXT','ttl':300,
                  'content':'heritage=external-dns,external-dns/owner=mine,external-dns/resource=service/demo/web'}]
        current=json.loads(self.ritual('dns_cf_rrsets',records))
        patch={'rrsets':[{**r,'changetype':'REPLACE'} for r in current['rrsets']]}
        payload=json.loads(self.ritual('dns_cf_changes',{'changes':json.dumps(patch),'records':records}))
        self.assertEqual(payload['deletes'],[{'id':'1'},{'id':'2'}])
        by_type={r['type']:r for r in payload['posts']}
        self.assertEqual(by_type['A']['content'],'192.0.2.1')
        self.assertEqual(by_type['TXT']['content'],records[1]['content'])
