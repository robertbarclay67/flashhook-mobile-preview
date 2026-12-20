"""Synthetic GLB/HTTP regression checks; no real Shapecast export."""
import json
import struct
import unittest
from copy import deepcopy
from pathlib import Path
import http.client
from test_cloud import HTTPTests, test_temp
from coordinator import Store
from common import Problem
from previews import Previews, validate_glb


def triangle():
    return {'asset': {'version':'2.0'},'buffers':[{'byteLength':36}],
            'bufferViews':[{'buffer':0,'byteLength':36}],
            'accessors':[{'bufferView':0,'componentType':5126,'count':3,'type':'VEC3'}],
            'meshes':[{'primitives':[{'attributes':{'POSITION':0}}]}],
            'nodes':[{'mesh':0}],'scenes':[{'nodes':[0]}],'scene':0}


def glb(doc=None):
    j=json.dumps(doc or triangle()).encode()
    j+=b' '*(-len(j)%4)
    b=struct.pack('<9f',0.,0.,0.,1.,0.,0.,0.,1.,0.)
    return struct.pack('<4sII',b'glTF',2,28+len(j)+len(b))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(b),b'BIN\0')+b


def workflow(state='completed', wid='fixture'):
    return {'id':wid,'created':0,'state':'completed' if state=='completed' else 'running',
            'tasks':{'asset':{'state':state,'jobId':'fixture-job','nodeId':'gpu'},
                     'writing':{'state':'completed','output':'Fixture only','nodeId':'director'}}}


class PreviewStoreTests(unittest.TestCase):
    def test_container_and_external_uri_rejection(self):
        good=glb();validate_glb(good)
        for raw in (good[:-1],b'not a model',glb(dict(triangle(),extensionsRequired=['KHR_draco_mesh_compression'])),glb(dict(triangle(),images=[{'uri':'https://example.test/texture.png'}]))):
            with self.assertRaises(Problem):validate_glb(raw)

    def test_durable_immutable_job_bound_attachment(self):
        with test_temp() as tmp:
            store=Store(Path(tmp)/'test.sqlite3')
            store.create(workflow());store.create(workflow('running','active'))
            p=Previews(store)
            self.assertFalse(p.info('fixture')['attached'])
            with self.assertRaises(Problem):p.attach('active',glb())
            with self.assertRaises(Problem):p.attach('../fixture',glb())
            p.attach('fixture',glb())
            with self.assertRaises(Problem):p.attach('fixture',glb())
            self.assertEqual(Previews(Store(store.path)).read('fixture'),glb())
            store.change('fixture',lambda w:w['tasks']['asset'].update(jobId='different'))
            self.assertFalse(p.info('fixture')['attached'])
            with self.assertRaises(Problem):p.read('fixture')


class PreviewHTTPTests(HTTPTests):
    # Reuse the existing setup and auth helper without repeating base test cases.
    def test_authenticated_private_attach_and_second_session(self):
        self.cloud.store.create(workflow())
        url='/api/preview/'
        a=self.unlock()
        def upload(headers,raw):
            conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
            conn.request('POST',url+'attach/fixture',raw,{'Origin':self.server.origin,'Host':self.server.authority,'Content-Type':'model/gltf-binary',**headers})
            r=conn.getresponse();out=r.status,r.read();conn.close();return out
        self.assertEqual(self.request(url+'view/fixture',{})[0],401)
        self.assertEqual(self.request(url+'view/fixture',{},dict(a,Origin='https://example.test'))[0],403)
        self.assertEqual(upload(dict(a,**{'X-FlashHook-CSRF':'wrong'}),glb())[0],403)
        self.assertEqual(upload(a,b'not a glb')[0],413)
        self.assertEqual(upload(a,glb())[0],200)
        self.assertEqual(upload(a,glb())[0],409)
        b=self.unlock()
        code,headers,raw=self.request(url+'view/fixture',{},b)
        self.assertEqual((code,raw),(200,glb()))
        self.assertEqual(headers['Content-Type'],'model/gltf-binary')
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertTrue(json.loads(self.request(url+'info/fixture',{},b)[2])['attached'])
        self.assertEqual(self.request(url+'view/fixture',None,b)[0],405)
        self.assertEqual(self.engine.posts,0)

# unittest discovery imports HTTPTests as a class; remove it from this module's
# namespace and avoid re-running its inherited tests.
for name in ('test_authenticated_web_workflow_and_no_logging','test_origin_host_csrf_auth_and_legacy_generation_boundaries','test_static_csp_and_loopback'):
    setattr(PreviewHTTPTests,name,None)
del HTTPTests
