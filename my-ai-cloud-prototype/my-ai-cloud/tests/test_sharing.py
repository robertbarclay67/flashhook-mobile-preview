import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from common import Problem
from sharing import DEFAULT, Sharing, decision, validate
import test_queue
from test_cloud import wait_for

class SharingTests(unittest.TestCase):
    def queue(self):
        f=test_queue.QueueTests()
        f.setUp()
        self.addCleanup(f.tearDown)
        return f

    def test_hours_wrap_and_exact_boundaries(self):
        for a,b,minute,allowed in [(0,0,50,True),(60,240,60,True),(60,240,240,False),
                                     (1320,120,0,True),(1320,120,120,False),(1320,120,1320,True)]:
            with self.subTest(a=a,b=b,minute=minute):
                self.assertEqual(not decision(dict(DEFAULT,start=a,end=b),'qwen',{},minute),allowed)

    def test_battery_cpu_ram_and_missing_readings(self):
        rule=dict(DEFAULT,minBattery=35,maxCpu=75,maxRam=90)
        sample=dict(cpu=75,memory=90,battery=35,ac=False)
        self.assertFalse(decision(rule,'qwen',sample,3))
        for change in [dict(cpu=76),dict(memory=91),dict(battery=34),dict(ac=None)]:
            self.assertTrue(decision(rule,'studio',dict(sample,**change),3))
        self.assertFalse(decision(rule,'qwen',dict(sample,battery=3,ac=True),3))
        self.assertTrue(decision(rule,'qwen',{},3))

    def test_vram_cannot_be_pooled_or_substituted(self):
        rule=dict(DEFAULT,minFreeMiB=6144)
        self.assertIn('512 MiB',decision(rule,'shapecast',{},0,dict(at=99,freeMiB=5632),100))
        self.assertFalse(decision(rule,'shapecast',{},0,dict(at=99,freeMiB=6144),100))
        for sample in [None,{},dict(at=0,freeMiB=9999),dict(at=101,freeMiB=9999)]:
            self.assertTrue(decision(rule,'shapecast',{},0,sample,100))
        self.assertFalse(decision(rule,'qwen',{},0))

    def test_only_typed_limits_accepted(self):
        for change in [dict(start=True),dict(end=1440),dict(minBattery=-1),dict(maxRam=101),
                       dict(paused=0),dict(minFreeMiB=1.5),dict(command='no')]:
            with self.assertRaises(Problem):validate(dict(DEFAULT,**change))

    def test_pin_and_pause_survive_readback_no_silent_fallback(self):
        f=self.queue()
        rules=f.cloud.sharing
        rules.save('director',dict(DEFAULT,paused=True))
        self.assertIn('paused',Sharing(f.cloud).reason('director','qwen'))
        self.assertIsNone(f.cloud.directory()['split'])
        wid=f.cloud.create('hold this project','','gpu','director')['workflowId']
        time.sleep(.1)
        self.assertEqual(f.store.get(wid)['state'],'planning')
        self.assertEqual(f.store.get(wid)['planner'],'director')
        rules.save('director',DEFAULT)
        wait_for(lambda:f.store.get(wid),lambda w:w['state']=='awaiting_review')
        rules.save('gpu',dict(DEFAULT,paused=True))
        f.queue([wid])
        time.sleep(.1)
        self.assertFalse(f.store.reservations())
        self.assertEqual(f.engine.posts,0)
        rules.save('gpu',DEFAULT)
        self.assertEqual(f.drain([wid]),[wid])
        self.assertEqual(f.engine.posts,1)

    def test_hold_does_not_interrupt_work_or_polling(self):
        f=self.queue()
        f.engine.duration=.5
        wid,=f.plans(1)
        f.queue([wid]); f.approve(wid)
        wait_for(lambda:f.engine.posts,lambda n:n==1)
        f.cloud.sharing.save('gpu',dict(DEFAULT,paused=True))
        wait_for(lambda:f.store.get(wid),lambda w:w['state']=='completed')
        self.assertFalse(f.store.reservations())
        self.assertEqual(f.engine.posts,1)

    def test_route_prefers_eligible_low_load_then_owner_choice(self):
        f=self.queue()
        rows=[dict(id=n,available=True,capabilities={c:dict(ready=True)}) for n,c in
              [('gpu','shapecast'),('director','qwen'),('spare','qwen')]]
        with patch.object(f.cloud,'nodes',return_value=rows),patch.object(f.cloud.sharing,'sample',
                side_effect=lambda n:dict(cpu=83 if n=='director' else 15,memory=50)):
            self.assertEqual(f.cloud.directory()['split']['textNode'],'spare')
            f.cloud.sharing.save('director',dict(DEFAULT,prefer=True))
            self.assertEqual(f.cloud.directory()['split']['textNode'],'director')
            f.cloud.sharing.save('director',dict(DEFAULT,prefer=True,maxCpu=75))
            self.assertEqual(f.cloud.directory()['split']['textNode'],'spare')
            rows[-1]['available']=False
            self.assertIsNone(f.cloud.directory()['split'])

    def test_stale_agent_measurements_do_not_admit(self):
        f=self.queue()
        f.cloud.clients['gpu']=SimpleNamespace(sampled=time.monotonic()-16,load=dict(cpu=0))
        f.cloud.sharing.save('gpu',dict(DEFAULT,maxCpu=80))
        self.assertIn('current',f.cloud.sharing.reason('gpu','studio'))

    def test_reject_missing_node_and_inapplicable_gpu_rules(self):
        f=self.queue()
        for name in ['director','missing']:
            with self.assertRaises(Problem):
                f.cloud.sharing.save(name,dict(DEFAULT,minFreeMiB=1))

    def test_offline_after_plan_offer_unclaimed_reconnect(self):
        import test_outbound
        from laptop import process
        f=test_outbound.OutboundTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        worker=f.pair()
        client=f.server.paired.workers[f.nid]
        wid=f.ui('create',brief='Harbor',assetNode=f.cloud.config['director'],textNode=f.nid)['workflowId']
        wait_for(lambda:client.pending,bool)
        f.cloud.sharing.save(f.nid,dict(DEFAULT,paused=True))
        self.assertIsNone(f.agent('poll',ready=True)['task'])
        wait_for(lambda:client.pending,lambda job:job is None)
        client.last-=16
        f.cloud.sharing.save(f.nid,DEFAULT)
        time.sleep(.25)
        self.assertIsNone(client.pending)
        self.assertEqual(f.store.get(wid)['state'],'planning')
        task=wait_for(lambda:f.agent('poll',ready=True)['task'],bool)
        self.assertIsNone(f.agent('poll',ready=True)['task'])
        f.agent('finish',task=task['id'],result=process(worker,task))
        wait_for(lambda:f.store.get(wid),lambda w:w['state']=='awaiting_review')
        self.assertEqual(f.store.get(wid)['planningTiming']['returnedBy'],f.nid)
        self.assertEqual(f.engine.posts,0)
