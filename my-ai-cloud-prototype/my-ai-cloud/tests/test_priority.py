import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import test_cloud as fx
from common import Problem
from coordinator import Coordinator, Store
from nodes import NodeClient
from worker import Worker


class PriorityTests(unittest.TestCase):
    def setUp(self):
        tmp=fx.test_temp()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.store=Store(root/'projects.sqlite3')
        self.engine=fx.Engine()
        self.node=dict(id='gpu',label='DAMIEN',capabilities=['qwen','shapecast'],transport='local')
        self.client=NodeClient(self.node,root,Worker(root,'gpu',self.node['capabilities'],self.engine,lambda:'synthetic-token'))
        self.launch()
        self.addCleanup(lambda:self.cloud.close())
        self.cloud.set_priority('gpu',True)

    def launch(self):
        self.cloud=Coordinator(dict(nodes=[self.node],director='gpu'),dict(gpu=self.client),self.store,.04)
        self.gate=Mock()
        self.gate.check.return_value=dict(allowed=True)
        self.cloud.resources['gpu']=self.gate

    def plan(self):
        return self.cloud.create('Tugboat','','gpu','gpu')['workflowId']

    def until(self,wid,state):
        return fx.wait_for(lambda:self.store.get(wid),lambda row:row['state']==state)

    def test_memory_wait_cancel_resume(self):
        a=self.plan()
        self.until(a,'awaiting_review')
        self.gate.check.return_value=dict(allowed=False,reason='GPU pressure')
        self.cloud.prepare(a,{},'owner')
        fx.wait_for(lambda:self.store.get(a),lambda row:row['tasks']['asset']['state']=='waiting_for_worker')
        b=self.plan()
        self.cloud._tick()
        self.assertNotIn('planningTiming',self.store.get(b))
        info=self.cloud.snapshot('owner')['priority']['gpu']
        self.assertTrue(info['active'])
        self.assertEqual(info['waiting'],1)
        with self.assertRaises(Problem):self.cloud.begin_print()
        self.cloud.cancel(a)
        self.until(b,'awaiting_review')
        self.assertFalse(self.cloud.snapshot('owner')['priority']['gpu']['active'])

    def test_hold_through_selection_and_release_on_completion(self):
        a=self.plan()
        self.until(a,'awaiting_review')
        self.engine.state='awaiting_selection'
        self.cloud.prepare(a,{},'owner')
        r=self.until(a,'awaiting_approval')['review']
        self.cloud.start(a,r['id'],True,'owner')
        fx.wait_for(lambda:self.store.get(a),lambda row:row['tasks']['asset']['state']=='awaiting_selection')
        self.assertFalse(self.engine.write_seen.is_set())
        self.engine.state='completed'
        self.cloud.reconcile(a)
        self.until(a,'completed')
        self.assertTrue(self.engine.write_seen.is_set())
        self.assertEqual(self.engine.posts,1)

    def test_persistent_and_restricted(self):
        self.cloud.close()
        self.launch()
        self.assertIn('gpu',self.cloud.priority)
        with self.assertRaises(Problem):self.cloud.set_priority('other',True)
        with self.assertRaises(Problem):self.cloud.set_priority('gpu','yes')
        self.cloud.set_priority('gpu',False)
        self.assertNotIn('gpu',self.cloud.priority)

    def test_inflight_print_finishes_before_validation(self):
        a=self.plan()
        self.until(a,'awaiting_review')
        self.cloud.begin_print()
        self.cloud.prepare(a,{},'owner')
        self.cloud._tick()
        self.assertTrue(self.cloud.snapshot('owner')['priority']['gpu']['draining'])
        self.assertEqual(self.store.get(a)['state'],'queued_for_capacity')
        self.cloud.end_print()
        self.until(a,'awaiting_approval')
