import json
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
import test_cloud as fixtures
from common import Problem
from laptop import process, origin_for
from outbound import VERSION
from coordinator import Coordinator, Store
from server import CloudServer
from nodes import NodeClient
from worker import Worker


class OutboundTests(unittest.TestCase):
    request = fixtures.HTTPTests.request
    unlock = fixtures.HTTPTests.unlock

    def setUp(self):
        tmp = fixtures.test_temp()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = fixtures.Engine()
        self.store = Store(self.root/'test.db')
        self.launch()
        self.addCleanup(self.close)
        self.auth = self.unlock()

    def launch(self):
        spec = dict(id='damien',label='DAMIEN',transport='local',capabilities=['qwen','shapecast'])
        client = NodeClient(spec,self.root,Worker(self.root,'damien',spec['capabilities'],self.engine,lambda:'synthetic-test-only'))
        self.cloud = Coordinator(dict(director='damien',nodes=[spec]),{'damien':client},self.store,poll_interval=.04)
        self.server = CloudServer(0,'test-cloud-passphrase',self.cloud,private_origin='https://demo.test.ts.net')
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.cloud.close()

    def ui(self,route,expected=200,**args):
        status,_,body=self.request('/api/cloud/'+route,args,self.auth)
        self.assertEqual(status,expected,body)
        return json.loads(body)

    def agent(self,action,expected=200,**args):
        headers={}
        if action!='pair':
            headers['Authorization']='Bearer '+self.token
            args['id']=self.nid
        status,_,body=self.request('/api/worker',dict(action=action,version=VERSION,**args),headers)
        self.assertEqual(status,expected)
        return json.loads(body)

    def pair(self):
        code=self.ui('pairing',action='issue')['code']
        r=self.agent('pair',name='Laptop',code=code)
        self.nid,self.token=r['id'],r['token']
        self.agent('pair',403,name='Second',code=code)
        self.agent('poll',ready=True)
        return Worker(self.root,self.nid,['qwen'],self.engine)

    def test_worker_gpu_limits_and_stale(self):
        self.pair()
        def reading():
            return self.ui('snapshot')['devices'][self.nid]['vram']
        self.assertIsNone(reading())
        self.agent('poll',ready=True,vram=dict(totalMiB=8192,freeMiB=5701,usedMiB=2324,token='never',at=1))
        m=reading()
        self.assertEqual(m['freeMiB'],5701)
        self.assertNotIn('token',m)
        self.assertGreater(m['at'],1)
        self.server.paired.workers[self.nid].sampled-=20
        self.assertIsNone(reading())
        self.agent('poll',ready=True,vram=dict(totalMiB=1,freeMiB=20,usedMiB=1))
        self.assertIsNone(reading())

    def test_security(self):
        self.assertEqual(self.request('/api/cloud/pairing',dict(action='issue'))[0],401)
        self.assertEqual(self.request('/api/cloud/pairing',dict(action='issue'),dict(self.auth,Origin='https://wrong.test'))[0],403)
        code=self.ui('pairing',action='issue')['code']
        self.server.paired.deadline=0
        self.agent('pair',403,name='Laptop',code=code)
        code=self.ui('pairing',action='issue')['code']
        for _ in range(6):
            self.agent('pair',403,name='Laptop',code='incorrect')
        self.agent('pair',403,name='Laptop',code=code)
        worker=self.pair()
        with self.assertRaises(ValueError):process(worker,dict(operation='submit',data={}))
        with self.assertRaises(Problem):self.cloud.clients[self.nid].call('submit')
        for bad in ('http://example.tail.ts.net','https://example.test','https://a.b.ts.net@bad.test','https://a.b.ts.net/extra'):
            with self.assertRaises(ValueError):origin_for(bad)
        self.token='0'*64
        self.agent('poll',403,ready=True)

    def test_reconnect_revoke_and_offline(self):
        self.pair()
        self.close()
        self.launch()
        self.auth=self.unlock()
        self.assertIsNone(self.ui('nodes')['split'])
        self.agent('poll',ready=False)
        self.ui('create',409,brief='Harbor',constraints='',assetNode='damien',textNode=self.nid)
        self.agent('poll',ready=True)
        self.assertEqual(self.ui('nodes')['split']['textNode'],self.nid)
        self.ui('pairing',action='revoke',id=self.nid)
        self.agent('poll',403,ready=True)
        self.assertIsNone(self.ui('nodes')['split'])

    def test_two_devices(self):
        worker=self.pair()
        self.engine.overlap=True
        wid=self.ui('create',brief='Harbor',constraints='',assetNode='damien',textNode=self.nid)['workflowId']
        def read():return self.store.get(wid)
        def deliver(op):
            job=fixtures.wait_for(lambda:self.agent('poll',ready=True)['task'],bool)
            self.assertEqual(job['operation'],op)
            self.assertIsNone(self.agent('poll',ready=True)['task'])
            self.agent('telemetry',409,task='wrong')
            self.agent('telemetry',task=job['id'],cpu=42,memory=101,gpu=0)
            info=self.ui('snapshot')['devices'][self.nid]
            self.assertEqual(info['load'],dict(cpu=42,gpu=0))
            self.assertEqual(info['picked'],op)
            self.server.paired.workers[self.nid].sampled-=20
            self.assertEqual(self.ui('snapshot')['devices'][self.nid]['load'],{})
            result=process(worker,job)
            self.agent('finish',task=job['id'],result=result)
            self.agent('finish',409,task=job['id'],result=result)
        deliver('plan')
        fixtures.wait_for(read,lambda w:w['state']=='awaiting_review')
        self.ui('prepare',workflowId=wid,payload={})
        w=fixtures.wait_for(read,lambda w:w['state']=='awaiting_approval')
        args=dict(workflowId=wid,approved=True,reviewId=w['review']['id'])
        self.server.paired.workers[self.nid].last-=20
        self.ui('start',409,**args)
        self.assertEqual(self.engine.posts,0)
        self.agent('poll',ready=True)
        self.ui('start',**args)
        deliver('write')
        fixtures.wait_for(read,lambda w:w['tasks']['asset'].get('jobId'))
        self.engine.state='completed'
        self.ui('reconcile',workflowId=wid)
        w=fixtures.wait_for(read,lambda w:w['state']=='completed')
        self.assertEqual(w['planner'],self.nid)
        for record in (w['planningTiming'],w['tasks']['writing']):
            self.assertEqual(record['returnedBy'],self.nid)
            self.assertGreaterEqual(record['finished'],record['started'])
        self.assertEqual(w['tasks']['asset']['acceptedBy'],'damien')

        self.assertEqual(self.engine.posts,1)
        self.assertTrue(self.engine.write_seen.is_set() and self.engine.submit_seen.is_set())
        self.assertNotIn(self.token,str(self.ui('snapshot')))

    def test_gpu_engines(self):
        from telemetry import busiest
        self.assertEqual(busiest([('pid_1_luid_a',30),('pid_2_luid_a',25),('pid_1_luid_b',40)]),55)
        self.assertIsNone(busiest([]))

    def test_friendly_names(self):
        self.pair()
        def rename(name,status=200,node=None):
            return self.ui('pairing',status,action='rename',id=node or self.nid,name=name)
        rename('This Device',400)
        rename('this pc',400)
        rename('damien',409)
        rename('a'*41,400)
        rename('Laptop',404,'not-enrolled')
        rename('AI Studio',node='damien')
        rename('Big Bob Laptop')
        self.assertEqual(self.ui('nodes')['split']['textNode'],self.nid)
        self.assertEqual(self.ui('pairing',action='list')['workers'][0]['label'],'Big Bob Laptop')
        self.close()
        self.launch()
        self.auth=self.unlock()
        self.assertEqual([n['label'] for n in self.ui('snapshot')['nodes']],['AI Studio','Big Bob Laptop'])
        failure=self.ui('create',409,brief='Test',constraints='',assetNode='damien',textNode=self.nid)
        self.assertIn('Big Bob Laptop',failure['error'])
        self.assertIn('Offline',failure['error'])
        self.agent('poll',ready=True)
        self.assertEqual(self.ui('nodes')['split']['textNode'],self.nid)
        self.assertEqual(rename('')['label'],'Laptop')
        self.assertEqual(rename('',node='damien')['label'],'DAMIEN')

    def test_local_name(self):
        with patch('outbound.socket.gethostname',return_value='Damien'):
            spec=self.server.paired.display(dict(id='local',label='This PC · Qwen and Shapecast',transport='local'))
            self.assertEqual(spec['label'],'DAMIEN')

    def test_update_requires_opt_in_and_idle(self):
        self.pair()
        self.server.paired.release='b'*40
        self.assertNotIn('release',self.agent('poll',ready=True,revision='a'*40))
        self.store.reserve_gpu('damien','boat','awaiting_selection')
        self.assertNotIn('release',self.agent('poll',ready=True,revision='a'*40,follow=True))
        self.store.release_gpu('boat')
        result=self.agent('poll',ready=True,revision='a'*40,follow=True)
        self.assertEqual(result,dict(task=None,release='b'*40))
        self.assertFalse(self.server.paired.workers[self.nid].ready)
