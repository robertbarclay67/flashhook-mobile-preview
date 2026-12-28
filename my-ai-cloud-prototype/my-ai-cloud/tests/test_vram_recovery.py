import hashlib
from pathlib import Path
import time
import unittest
from unittest.mock import Mock,patch
import test_cloud as fx
import test_shape_compat
import image_retry as ir
import vram
from common import Problem
from coordinator import Coordinator,Store
from worker import Worker
from nodes import NodeClient


class Budget(unittest.TestCase):
    def test_pressure_and_stale(self):
        info=dict(vram.measurement(8192,1024,7168,'test'),at=time.time())
        self.assertTrue(vram.policy(info)['allowed'])
        self.assertFalse(vram.policy(dict(info,ollamaMiB=3))['allowed'])
        self.assertFalse(vram.policy(dict(info,freeMiB=512))['allowed'])
        self.assertFalse(vram.policy(dict(info,at=0))['allowed'])
        self.assertFalse(vram.policy({})['allowed'])
        failed=dict(totalMiB=8192,profile='standard',errorCode='out_of_vram',startFreeMiB=7168)
        self.assertFalse(vram.policy(info,[failed])['allowed'])
        self.assertTrue(vram.policy(info,[failed],'image-geometry')['allowed'])

    def test_legacy_history_only_counts_attributed_samples(self):
        from copy import deepcopy
        cloud=Mock()
        failed=dict(nodeId='gpu',profile='image-geometry',totalMiB=8192,
                    errorCode='out_of_vram',startFreeMiB=6400)
        older=dict(failed,startFreeMiB=8000)
        del older['nodeId']
        rows=[{},dict(tasks=None),dict(tasks={}),dict(assetAttempts=None),
              dict(assetAttempts=[older,None,'broken',dict(older,nodeId='other'),failed],
                   tasks=dict(asset=dict(nodeId='gpu',state='awaiting_review')))]
        original=deepcopy(rows)
        cloud.store.list.return_value=rows
        info=dict(at=time.time(),totalMiB=8192,freeMiB=6400,ollamaMiB=0)
        samples=list(vram.history(cloud,'gpu'))
        self.assertEqual(samples,[failed,rows[-1]['tasks']['asset']])
        gate=vram.policy(info,samples,'image-geometry')
        self.assertFalse(gate['allowed'])
        self.assertEqual(gate['requiredMiB'],6912)
        self.assertFalse(list(vram.history(cloud,None)))
        self.assertEqual(rows,original)

    def test_incomplete_readings_do_not_disable_floor(self):
        info=dict(at=time.time(),totalMiB=8192,freeMiB=5701)
        sample=dict(profile='standard',totalMiB=8192,state='completed',startUsedMiB=None,
                    peakMiB=None,errorCode='out_of_vram',startFreeMiB=None)
        for value in (None,'old',False,[],{}):
            gate=vram.policy(info,[dict(sample,peakMiB=value)])
            self.assertEqual(gate['requiredMiB'],6144)
            self.assertFalse(gate['allowed'])
        self.assertEqual(vram.policy(info,[dict(sample,peakMiB=7100)])['requiredMiB'],7612)
        self.assertFalse(vram.policy(dict(info,at=0),[sample])['allowed'])

    def test_memory_units(self):
        self.assertEqual(vram.provider_memory(dict(total=8192,free=7168)),{})
        self.assertEqual(vram.provider_memory(dict(total_bytes=8*1024**3,free_bytes=7*1024**3))['usedMiB'],1024)
        self.assertFalse(vram.provider_memory(dict(total_mib=500,free_mib=1000)))

    def test_form(self):
        raw=b'testimage'
        form=ir.payload(dict(mime='image/png',sha256=hashlib.sha256(raw).hexdigest()),'geometry')
        with patch('image_retry.http.client.HTTPConnection') as client:
            c=client.return_value
            r=c.getresponse.return_value
            r.status=200
            r.getheader.return_value='application/json'
            r.read.return_value=b'{"id":"new"}'
            self.assertEqual(ir.submit('private',form,raw)['id'],'new')
            method,path,data,headers=c.request.call_args.args
            self.assertEqual((method,path),('POST','/v1/jobs/from-image'))
            self.assertIn(b'name="image"',data)
            self.assertIn(raw,data)
            self.assertNotIn(b'private',data)
            self.assertNotIn(b'prompt',data)
            self.assertIn(b'geometry_only',data)


class Engine(fx.Engine):
    def __call__(self,engine,path,*args,**kwargs):
        if path=='/v1/jobs/original':
            return dict(id='original',status='failed',kind='prop',error_code='out_of_vram',selected_ref_file_id='second')
        if path=='/v1/jobs/new':return dict(id='new',status='completed')
        return super().__call__(engine,path,*args,**kwargs)


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=fx.test_temp()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.engine=e=Engine()
        e.doc=test_shape_compat.Compatibility().doc()
        e.doc['paths'][ir.JOB]=e.doc['paths'][ir.FILE]={'get':{}}
        e.doc['paths'][ir.ROUTE]=dict(post=dict(requestBody=dict(required=True,content={
            'multipart/form-data':dict(schema={'$ref':'#/components/schemas/'+ir.NAME})})))
        e.doc['components']['schemas'][ir.NAME]=ir.reviewed_schema()
        self.worker=worker=Worker(root,'gpu',['shapecast'],e,lambda:'synthetic-secret')
        with worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('before','ticket','failed','original','hash',1)")
        self.store=store=Store(root/'projects.sqlite3')
        store.create(dict(id='boat',state='needs_attention',created=1,brief='Tugboat',constraints='',plan=fx.PLAN,
            dispatchId='before',tasks=dict(asset=dict(nodeId='gpu',state='failed',jobId='original',finished=2),
            writing=dict(state='completed',output='preserved',nodeId='pull-offline'))))
        node=dict(id='gpu',transport='local',label='GPU',capabilities=['shapecast'])
        self.cloud=Coordinator(dict(director='gpu',nodes=[node]),dict(gpu=NodeClient(node,root,worker)),store,.03)
        self.addCleanup(self.cloud.close)
        self.session={}
        self.auth=self.mock('auth',True)
        self.pic=self.mock('picture',(b'bytes',hashlib.sha256(b'bytes').hexdigest()))
        self.send=self.mock('submit',{'id':'new'})

    def mock(self,key,value):
        obj=patch.object(ir,key,return_value=value)
        self.addCleanup(obj.stop)
        return obj.start()

    def prepare(self):
        reviewed=ir.recovery(self.cloud,dict(action='inspect',workflowId='boat'),self.session,'owner')
        self.assertEqual(reviewed['reference']['file'],'second')
        req=dict(action='queue',workflowId='boat',ticket=reviewed['ticket'],mode='geometry')
        ir.recovery(self.cloud,req,self.session,'owner')
        with self.assertRaises(Problem):ir.recovery(self.cloud,req,self.session,'owner')
        return self.wait('awaiting_approval')['review']['id']

    def wait(self,state):
        return fx.wait_for(lambda:self.store.get('boat'),lambda w:w['state']==state)

    def test_retry_after_upgrade_handles_unattributed_attempt(self):
        from maintenance import idle
        from copy import deepcopy
        self.prepare()
        self.cloud.close()
        def prior_failure(w):
            w.pop('review')
            w['assetAttempts'][0].pop('nodeId')
            w['tasks']['asset']['state']='awaiting_review'
            w.update(state='awaiting_review',diagnostic='Worker rejected request validation or its protocol. Check its installed schema and upgrade both coordinator and worker together.')
        self.store.change('boat',prior_failure)
        self.store.release_gpu('boat')
        before=deepcopy(self.store.get('boat'))
        self.assertTrue(idle(self.store))
        self.cloud=Coordinator(self.cloud.config,self.cloud.clients,self.store,.03)
        self.addCleanup(self.cloud.close)
        restored=self.store.get('boat')
        self.assertNotIn('upgrade both',restored['diagnostic'])
        self.assertNotIn('prepareRequest',restored)
        self.assertNotIn('dispatchId',restored)
        self.assertTrue(idle(self.store))
        # Use the production reader and admission policy with synthetic readings.
        gate=object.__new__(vram.Monitor)
        gate.nid='gpu'
        gate.cloud=self.cloud
        gate.read=Mock(return_value=dict(at=time.time(),totalMiB=8192,freeMiB=5701,ollamaMiB=0))
        self.cloud.resources['gpu']=self.worker.resources=gate
        self.cloud.set_priority('gpu',True)
        self.cloud.prepare('boat',{},'new-session')
        waiting=fx.wait_for(lambda:self.store.get('boat'),
                            lambda w:w['tasks']['asset']['state']=='waiting_for_worker')
        self.assertIn('443 MiB',waiting['tasks']['asset']['diagnostic'])
        self.send.assert_not_called()
        gate.read.return_value=dict(at=time.time(),totalMiB=8192,freeMiB=7168,ollamaMiB=0)
        w=self.wait('awaiting_approval')
        self.assertEqual(w['review']['payload']['reference'],before['retrySource'])
        self.assertTrue(w['review']['payload']['fields']['geometry_only'])
        self.assertEqual(w['assetAttempts'],before['assetAttempts'])
        self.assertEqual(w['tasks']['writing'],before['tasks']['writing'])
        self.assertNotIn('dispatchId',w)
        self.assertNotIn('approved',w)
        self.send.assert_not_called()
        self.assertFalse(any(c[1] in ('/api/chat','/v1/jobs') for c in self.engine.calls))

    def test_validation_reports_stage_and_redacts_private_details(self):
        gate=Mock()
        gate.check.side_effect=KeyError('private-value')
        self.cloud.resources['gpu']=gate
        reviewed=ir.recovery(self.cloud,dict(action='inspect',workflowId='boat'),self.session,'owner')
        ir.recovery(self.cloud,dict(action='queue',workflowId='boat',ticket=reviewed['ticket'],mode='geometry'),self.session,'owner')
        w=self.wait('awaiting_review')
        self.assertEqual(w['diagnostic'],'GPU memory check failed. No generation was submitted.')
        self.assertEqual(w['diagnostic'],w['tasks']['asset']['diagnostic'])
        self.assertNotIn('dispatchId',w)
        gate.check.side_effect=None
        gate.check.return_value=dict(allowed=True)
        self.auth.return_value=False
        self.cloud.prepare('boat',{},'owner')
        w=self.wait('awaiting_review')
        self.assertIn('Saved image and Shapecast validation failed',w['diagnostic'])
        self.assertNotIn('dispatchId',w)
        self.send.assert_not_called()

    def test_cancel_does_not_restore_invalid_live_route(self):
        self.prepare()
        self.store.change('boat',lambda w:w['assetAttempts'][-1].pop('nodeId'))
        before=self.store.get('boat')
        with self.assertRaises(Problem):self.cloud.cancel('boat')
        self.assertEqual(self.store.get('boat'),before)
        self.send.assert_not_called()

    def test_same_project_no_qwen(self):
        ticket=self.prepare()
        self.send.assert_not_called()
        with self.assertRaises(Problem):self.cloud.start('boat',ticket,True,'other')
        self.cloud.start('boat',ticket,True,'owner')
        w=self.wait('completed')
        self.assertEqual(w['result']['writing'],'preserved')
        self.assertEqual(w['assetAttempts'][0]['jobId'],'original')
        self.assertEqual(w['tasks']['asset']['jobId'],'new')
        self.send.assert_called_once()
        self.assertFalse(any(c[1] in ('/api/chat','/v1/jobs') for c in self.engine.calls))

    def test_hash_change(self):
        ticket=self.prepare()
        self.pic.return_value=(b'changed','changed')
        self.cloud.start('boat',ticket,True,'owner')
        self.wait('awaiting_review')
        self.send.assert_not_called()

    def test_uncertain(self):
        ticket=self.prepare()
        self.send.side_effect=TimeoutError
        self.cloud.start('boat',ticket,True,'owner')
        w=self.wait('needs_attention')
        self.assertEqual(w['tasks']['asset']['state'],'uncertain')
        self.assertTrue(self.store.reservations())
        self.send.assert_called_once()

    def test_schema_and_auth(self):
        self.auth.return_value=False
        with self.assertRaises(Problem):self.prepare()
        self.auth.return_value=True
        self.engine.doc['components']['schemas'][ir.NAME]['required'].append('extra')
        with self.assertRaises(Problem):self.prepare()
        self.assertEqual(self.store.get('boat')['dispatchId'],'before')
        self.send.assert_not_called()

    def test_failed_asset_survives_restart_and_is_idle(self):
        from maintenance import idle
        self.assertTrue(idle(self.store))
        self.assertEqual(self.store.get('boat')['tasks']['asset']['state'],'failed')
        self.store.change('boat',lambda w:w['tasks']['asset'].update(state='uncertain'))
        self.assertFalse(idle(self.store))

    def test_queue_and_last_second_pressure(self):
        gate=Mock()
        blocked=dict(allowed=False,reason='Waiting for free VRAM.')
        ready=dict(allowed=True,totalMiB=8192,usedMiB=1024,freeMiB=7168)
        gate.check.return_value=blocked
        self.cloud.resources['gpu']=self.worker.resources=gate
        reviewed=ir.recovery(self.cloud,dict(action='inspect',workflowId='boat'),self.session,'owner')
        ir.recovery(self.cloud,dict(action='queue',workflowId='boat',ticket=reviewed['ticket'],mode='standard'),self.session,'owner')
        fx.wait_for(lambda:self.store.get('boat'),lambda w:w['tasks']['asset']['state']=='waiting_for_worker')
        self.send.assert_not_called()
        gate.check.return_value=ready
        w=self.wait('awaiting_approval')
        gate.check.return_value=blocked
        self.cloud.start('boat',w['review']['id'],True,'owner')
        fx.wait_for(lambda:self.store.get('boat'),lambda w:w['tasks']['asset']['state']=='busy')
        self.send.assert_not_called()
        gate.check.return_value=ready
        w=self.wait('completed')
        self.assertEqual(w['tasks']['asset']['startFreeMiB'],7168)
        self.send.assert_called_once()

    def test_cancel_retry_restores_project(self):
        self.prepare()
        self.cloud.cancel('boat')
        w=self.store.get('boat')
        self.assertEqual(w['tasks']['writing']['output'],'preserved')
        self.assertEqual(w['tasks']['writing']['state'],'completed')
        self.assertEqual(w['dispatchId'],'before')
        self.assertEqual(w['tasks']['asset']['jobId'],'original')
        self.assertFalse(self.store.reservations())
        self.send.assert_not_called()

    def test_retry_release_is_opt_in_and_once(self):
        gate=Mock()
        gate.check.return_value=dict(allowed=False,totalMiB=8192,ollamaMiB=3000,reason='pressure')
        self.cloud.resources['gpu']=self.worker.resources=gate
        self.cloud.clients['gpu'].spec['capabilities'].append('qwen')
        reviewed=ir.recovery(self.cloud,dict(action='inspect',workflowId='boat'),self.session,'owner')
        request=dict(action='queue',workflowId='boat',ticket=reviewed['ticket'],mode='geometry',releaseQwen=True)
        with self.assertRaises(Problem):ir.recovery(self.cloud,request,self.session,'owner')
        self.cloud.set_priority('gpu',True)
        with patch('vram.unload_local_qwen',return_value='Checking') as release:
            ir.recovery(self.cloud,request,self.session,'owner')
            fx.wait_for(lambda:gate.check.call_count,lambda count:count>=3)
            release.assert_called_once()
            self.send.assert_not_called()
            gate.check.return_value=dict(allowed=True,totalMiB=8192,usedMiB=1000,freeMiB=7000)
            self.wait('awaiting_approval')
            self.send.assert_not_called()
            self.cloud.cancel('boat')
            self.assertFalse(self.cloud.snapshot('owner')['priority']['gpu']['active'])

class Relief(unittest.TestCase):
    def test_damien_pressure(self):
        r=vram.policy(dict(totalMiB=8192,freeMiB=5701,ollamaMiB=0,at=time.time()))
        self.assertFalse(r['allowed'])
        self.assertIn('443 MiB',r['reason'])

    def test_release_limits(self):
        with patch('vram.read_json') as resident, patch('vram.http.client.HTTPConnection') as conn:
            model=dict(name='qwen3:4b',size_vram=1234567)
            for models in ([],[model,model],[dict(model,name='other')],[dict(model,size_vram=0)]):
                resident.return_value=dict(models=models)
                vram.unload_local_qwen()
                conn.assert_not_called()
            resident.return_value=dict(models=[model])
            resp=conn.return_value.getresponse.return_value
            resp.status=200
            resp.read.return_value=b'{"done_reason":"unload"}'
            self.assertIn('unloaded',vram.unload_local_qwen())
            conn.assert_called_once_with('127.0.0.1',11434,timeout=5)
            method,path,body,_=conn.return_value.request.call_args.args
            self.assertEqual((method,path),('POST','/api/generate'))
            self.assertEqual(vram.strict_json(body),dict(model='qwen3:4b',keep_alive=0,stream=False))
