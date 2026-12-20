"""Automatic preview exercises real worker ledgers, chunk transfer and coordinator storage."""
import copy
import json
from pathlib import Path
import unittest

from common import PROTOCOL, Problem
from coordinator import Coordinator, Store
from exports import WorkerExports, REVIEWED, check_contract, CHUNK
from nodes import NodeClient
from worker import Worker
from test_cloud import Engine, config, test_temp, wait_for
from test_previews import glb

JOB = '11111111-1111-4111-8111-111111111111'
ASSET = '22222222-2222-4222-8222-222222222222'
FILE = '33333333-3333-4333-8333-333333333333'


class ExportAPI:
    def __init__(self):
        self.raw = glb(); self.posts = 0; self.ready = False; self.lost = False
        self.wrong_job = False; self.auth = True; self.calls = []; self.job_status = 'completed'
    def verify_export_auth(self, token, asset): return self.auth
    def __call__(self, path, token, body=None, binary=False):
        self.calls.append(path)
        if path == '/openapi.json':
            return {'info':copy.deepcopy(REVIEWED['info']), 'paths':copy.deepcopy(REVIEWED['paths']), 'components':{'schemas':copy.deepcopy(REVIEWED['schemas'])}}
        if path == '/v1/jobs/' + JOB: return {'id':JOB,'status':self.job_status,'files':[]}
        if path == '/v1/assets?limit=500': return [{'id':ASSET,'job_id':JOB}]
        if path == '/v1/assets/' + ASSET:
            return {'id':ASSET,'job_id':'different' if self.wrong_job else JOB,
                    'files':[{'id':FILE,'content_type':'model/gltf-binary','storage_key':'private/lighthouse.glb','size_bytes':len(self.raw)}] if self.ready else []}
        if path == '/v1/assets/' + ASSET + '/export':
            assert body == {'formats':['glb']}; self.posts += 1; self.ready = True
            if self.lost: raise Problem(502,'Synthetic export response lost.')
            return {}
        if path == '/v1/files/' + FILE + '/download': return self.raw
        raise AssertionError(path)


class AutoPreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp(); self.root = Path(self.tmp.name); self.api = ExportAPI()
        self.worker = Worker(self.root/'gpu','gpu',['shapecast'],Engine(),lambda:'fixture-export-token',self.api)
        with self.worker.connect() as db:
            db.execute('INSERT INTO dispatches VALUES (?,?,?,?,?,?)',('dispatch','ticket','completed',JOB,'hash',0))
    def tearDown(self): self.tmp.cleanup()
    def call(self, op, **data):
        return self.worker.handle(dict(protocol=PROTOCOL,nodeId='gpu',operation=op,dispatchId='dispatch',**data))['result']
    def test_export_once_then_cached_manifest_and_exact_chunks(self):
        result = self.call('model_export')
        self.assertEqual((result['state'],result['jobId'],self.api.posts),('ready',JOB,1))
        chunk = self.call('model_chunk',offset=0)
        import base64
        self.assertEqual(base64.b64decode(chunk['data']),self.api.raw)
        self.assertEqual(self.call('model_export'),result)
        self.assertEqual(self.api.posts,1)
        with self.assertRaises(Problem): self.call('model_chunk',offset=1)
        with self.assertRaises(Problem): self.call('model_chunk',offset=CHUNK)
    def test_lost_response_recovers_existing_export_without_second_post(self):
        self.api.lost=True
        with self.assertRaises(Problem): self.call('model_export')
        self.worker=Worker(self.root/'gpu','gpu',['shapecast'],Engine(),lambda:'fixture-export-token',self.api)
        self.assertEqual(self.call('model_export')['state'],'ready')
        self.assertEqual(self.api.posts,1)
    def test_identity_auth_and_incomplete_dispatch_do_not_export(self):
        self.api.wrong_job=True
        with self.assertRaises(Problem): self.call('model_export')
        self.api.wrong_job=False;self.api.auth=False
        with self.assertRaises(Problem): self.call('model_export')
        self.assertEqual(self.api.posts,0)
        self.api.auth=True
        with self.worker.connect() as db: db.execute("UPDATE dispatches SET state='uncertain'")
        with self.assertRaises(Problem): self.call('model_export')
        self.assertEqual(self.api.posts,0)
    def test_contract_change_and_ambiguous_files_are_refused(self):
        doc=self.api('/openapi.json','fixture');doc['paths']['/v1/assets/{asset_id}/export']['post']['servers']=[{'url':'https://example.test'}]
        with self.assertRaises(Problem):check_contract(doc)
        f={'id':FILE,'size_bytes':100,'storage_key':'model.glb'}
        with self.assertRaises(Problem):WorkerExports.glb([f,dict(f,id=ASSET)])
    def test_large_model_uses_bounded_chunks_and_existing_glb_skips_export(self):
        import json,struct,base64
        from test_previews import triangle
        doc=triangle();binary=bytes(2*CHUNK+36);doc['buffers'][0]['byteLength']=len(binary)
        encoded=json.dumps(doc).encode();encoded+=b' '*(-len(encoded)%4)
        self.api.raw=(struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(binary))+
                      struct.pack('<I4s',len(encoded),b'JSON')+encoded+
                      struct.pack('<I4s',len(binary),b'BIN\0')+binary)
        self.api.ready=True
        result=self.call('model_export');parts=[]
        for offset in range(0,result['bytes'],CHUNK):
            part=self.call('model_chunk',offset=offset);parts.append(base64.b64decode(part['data']))
            self.assertLessEqual(len(parts[-1]),CHUNK)
        self.assertEqual(b''.join(parts),self.api.raw)
        self.assertEqual(self.api.posts,0)
    def test_native_final_export_preferred_over_intermediate_models(self):
        final={'id':FILE,'file_kind':'final_glb','content_type':'model/gltf-binary','size_bytes':len(self.api.raw)}
        shape=dict(final,id=ASSET,file_kind='shape_glb',size_bytes=40*1024*1024)
        texture=dict(final,id=JOB,file_kind='textured_glb')
        self.assertEqual(WorkerExports.glb([shape,texture,final]),final)
        self.assertIsNone(WorkerExports.glb([shape,texture]))
        with self.assertRaises(Problem):WorkerExports.glb([final,dict(final,id=ASSET)])
    def test_real_job_stage_metadata_downloads_only_final_without_export_post(self):
        original=self.api.__class__.__call__
        class NativeJobAPI(ExportAPI):
            def __call__(self,path,token,body=None,binary=False):
                if path=='/v1/jobs/'+JOB:
                    return {'id':JOB,'status':'complete','files':[
                        {'id':ASSET,'file_kind':'shape_glb','content_type':'model/gltf-binary','size_bytes':6877516},
                        {'id':JOB,'file_kind':'textured_glb','content_type':'model/gltf-binary','size_bytes':5710752},
                        {'id':FILE,'file_kind':'final_glb','content_type':'model/gltf-binary','size_bytes':len(self.raw)}]}
                return original(self,path,token,body,binary)
        self.api.__class__=NativeJobAPI
        self.assertEqual(self.call('model_export')['state'],'ready')
        self.assertEqual(self.api.posts,0)
        self.assertIn('/v1/files/'+FILE+'/download',self.api.calls)
        self.assertNotIn('/v1/files/'+ASSET+'/download',self.api.calls)
    def test_coordinator_background_attachment_and_existing_model_preservation(self):
        cfg=config();store=Store(self.root/'coordinator.sqlite3')
        store.create({'id':'workflow','created':0,'brief':'Fixture','state':'completed','dispatchId':'dispatch',
                      'tasks':{'asset':{'state':'completed','jobId':JOB,'nodeId':'gpu'},'writing':{'state':'completed','nodeId':'director','output':'Fixture'}}})
        clients={'gpu':NodeClient(cfg['nodes'][1],self.root,self.worker),'director':NodeClient(cfg['nodes'][0],self.root,Worker(self.root/'director','director',['qwen'],Engine(),lambda:'fixture'))}
        cloud=Coordinator(cfg,clients,store,poll_interval=.02)
        try:
            cloud.request_preview('workflow')
            wait_for(lambda:cloud.previews.info('workflow'),lambda x:x['attached'])
            self.assertEqual(cloud.previews.read('workflow'),self.api.raw)
            self.assertTrue(cloud.request_preview('workflow')['ready'])
            self.assertEqual(self.api.posts,1)
            self.assertEqual(store.get('workflow')['tasks']['asset']['jobId'],JOB)
        finally:cloud.close()
    def test_phone_request_approval_automatically_attaches_completed_job(self):
        self.api.job_status = 'complete'
        class PhoneEngine(Engine):
            def __call__(self, engine, path, token='', body=None, timeout=6):
                if path == '/v1/jobs':
                    self.posts += 1
                    return {'id':JOB}
                if path == '/v1/jobs/' + JOB:
                    return {'status':'complete'}
                return super().__call__(engine,path,token,body,timeout)
        engine=PhoneEngine()
        doc=self.api('/openapi.json','fixture');doc['openapi']='3.1.0'
        doc['components']['schemas']['JobCreate']=json.loads((Path(__file__).resolve().parents[2]/'local-bridge'/'shapecast-0.3.31-job-create.json').read_text())
        doc['paths']['/v1/jobs']={'post':{'requestBody':{'required':True,'content':{'application/json':{'schema':{'$ref':'#/components/schemas/JobCreate'}}}}}}
        engine.doc=doc
        cfg=config();store=Store(self.root/'phone.sqlite3')
        clients={n['id']:NodeClient(n,self.root,Worker(self.root/('phone-'+n['id']),n['id'],n['capabilities'],engine,lambda:'phone-fixture-token',self.api)) for n in cfg['nodes']}
        cloud=Coordinator(cfg,clients,store,poll_interval=.02)
        try:
            wid=cloud.create('Synthetic phone workflow','','gpu','director')['workflowId']
            wait_for(lambda:store.get(wid),lambda w:w['state']=='awaiting_review')
            cloud.prepare(wid,{'concept_auto':True,'rig':False},'owner')
            review=wait_for(lambda:store.get(wid),lambda w:w['state']=='awaiting_approval')['review']
            self.assertTrue(review['payload']['concept_auto']);self.assertFalse(review['payload']['rig'])
            self.assertEqual(engine.posts,0)
            cloud.start(wid,review['id'],True,'owner')
            wait_for(lambda:cloud.previews.info(wid) if store.get(wid)['tasks']['asset']['state']=='completed' else {'attached':False},lambda info:info['attached'])
            self.assertEqual((engine.posts,self.api.posts),(1,1))
            self.assertEqual(cloud.previews.read(wid),self.api.raw)
        finally:cloud.close()

    def test_approved_first_reference_continues_then_attaches_without_second_writing(self):
        from references import REVIEWED as REFS
        api=self.api; api.selection_posts=0; api.job_status='awaiting_selection'
        original_call=api.__class__.__call__
        class ContinueAPI(ExportAPI):
            def __call__(self,path,token,body=None,binary=False):
                if path=='/openapi.json':
                    doc=original_call(self,path,token)
                    doc['paths'].update(copy.deepcopy(REFS['paths']))
                    doc['components']['schemas'].update(copy.deepcopy(REFS['schemas']))
                    return doc
                if path=='/v1/jobs/'+JOB:
                    return {'id':JOB,'status':self.job_status,'files':[{'id':FILE,'file_kind':'ref_variant','content_type':'image/png'}]}
                if path=='/v1/jobs/'+JOB+'/select-variant':
                    self.selection_posts+=1;self.job_status='complete'
                    return {'id':JOB,'status':'generating_mesh'}
                return original_call(self,path,token,body,binary)
        api.__class__=ContinueAPI
        class PhoneEngine(Engine):
            def __call__(self,engine,path,token='',body=None,timeout=6):
                if path=='/v1/jobs':self.posts+=1;return {'id':JOB}
                if path=='/v1/jobs/'+JOB:
                    self.status_reads=getattr(self,'status_reads',0)+1
                    return {'status':'new_provider_stage' if self.status_reads<3 else api.job_status}
                return super().__call__(engine,path,token,body,timeout)
        engine=PhoneEngine();doc=api('/openapi.json','fixture');doc['openapi']='3.1.0'
        doc['components']['schemas']['JobCreate']=json.loads((Path(__file__).resolve().parents[2]/'local-bridge'/'shapecast-0.3.31-job-create.json').read_text())
        doc['paths']['/v1/jobs']={'post':{'requestBody':{'required':True,'content':{'application/json':{'schema':{'$ref':'#/components/schemas/JobCreate'}}}}}}
        engine.doc=doc;cfg=config();store=Store(self.root/'reference-phone.sqlite3')
        clients={n['id']:NodeClient(n,self.root,Worker(self.root/('reference-'+n['id']),n['id'],n['capabilities'],engine,lambda:'phone-fixture-token',api)) for n in cfg['nodes']}
        cloud=Coordinator(cfg,clients,store,poll_interval=.02)
        try:
            wid=cloud.create('Synthetic phone continuation','','gpu','director')['workflowId']
            wait_for(lambda:store.get(wid),lambda w:w['state']=='awaiting_review')
            cloud.prepare(wid,{'concept_auto':True,'rig':False},'owner')
            review=wait_for(lambda:store.get(wid),lambda w:w['state']=='awaiting_approval')['review']
            cloud.start(wid,review['id'],True,'owner')
            wait_for(lambda:cloud.previews.info(wid) if store.get(wid)['tasks']['asset']['state']=='completed' else {'attached':False},lambda x:x['attached'])
            self.assertEqual((engine.posts,api.selection_posts,api.posts),(1,1,1))
            self.assertEqual(sum(path=='/api/chat' and 'summary' not in body.get('format',{}).get('properties',{}) for _,path,body in engine.calls if body),1)
            self.assertEqual(cloud.previews.read(wid),api.raw)
        finally:cloud.close()
