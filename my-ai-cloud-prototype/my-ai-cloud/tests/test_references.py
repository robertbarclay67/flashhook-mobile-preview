import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import test_cloud
from references import References, JOB, FILE
from common import Problem, Manager
from worker import Worker
from coordinator import Store

class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp=test_cloud.test_temp()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.engine=e=test_cloud.Engine()
        e.state='awaiting_selection'
        self.schema=dict(required=['file_id'],properties=dict(file_id=dict(type='string'),review_views=dict(type='boolean')))
        paths=e.doc['paths']
        paths[JOB+'/select-variant']=dict(post=dict(requestBody=dict(content={'application/json':dict(schema=self.schema)})))
        paths[JOB+'/variants']=paths[FILE]=dict(get={})
        self.worker=worker=Worker(root,'gpu',['shapecast'],e,lambda:'dummy')
        with worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('dispatch','ticket','awaiting_selection','job_1','hash',0)")
        self.store=store=Store(root/'projects.sqlite3')
        store.create(dict(id='boat',dispatchId='dispatch',tasks=dict(asset=dict(nodeId='gpu',state=e.state,jobId='job_1'))))
        self.cloud=SimpleNamespace(store=store,clients=dict(gpu=SimpleNamespace(spec=dict(transport='local'),worker=worker)),reconcile=Mock())
        self.review=References(self.cloud)
        self.session={}
        self.posts=[]
        self.raw=b'\x89PNG\r\n\x1a\n'
        self.fail=False
        def fetch(token,path,body=None):
            if path.endswith('/variants'):return b'[{"id":"first"},{"id":"second"}]'
            if body is not None:
                self.posts.append((path,body))
                if self.fail:raise TimeoutError
                return
            return self.raw+path.encode()
        f=patch('references.fetch',fetch)
        f.start()
        self.addCleanup(f.stop)

    def load(self):
        r=self.review.handle(self.session,dict(workflowId='boat',action='list'))
        self.assertEqual(len(r['images']),2)
        self.assertFalse(self.posts)
        return dict(action='select',workflowId='boat',index=1,approved=True,ticket=r['ticket'])

    def test_exact_choice_and_replay(self):
        req=self.load()
        for data in (dict(req,approved=False),dict(req,index=-1),dict(req,index=True)):
            with self.assertRaises(Problem):self.review.handle(self.session,data)
        with self.assertRaises(Problem):self.review.handle({},req)
        self.review.handle(self.session,req)
        with self.assertRaises(Problem):self.review.handle(self.session,req)
        self.assertEqual(self.posts,[('/v1/jobs/job_1/select-variant',{'file_id':'second'})])
        self.assertEqual(self.store.get('boat')['referenceDecision']['status'],'accepted')

    def test_ambiguous_no_replay(self):
        req=self.load()
        self.fail=True
        for _ in range(2):
            with self.assertRaises(Problem):References(self.cloud).handle(self.session,req)
        self.assertEqual(len(self.posts),1)
        self.assertEqual(self.store.get('boat')['referenceDecision']['status'],'unconfirmed')

    def test_changed_image_status_schema(self):
        req=self.load()
        self.raw+=b'changed'
        with self.assertRaises(Problem):self.review.handle(self.session,req)
        self.engine.state='generating_shape'
        with self.assertRaises(Problem):self.load()
        self.engine.state='awaiting_selection'
        self.schema['required'].append('review_views')
        with self.assertRaises(Problem):self.load()
        self.assertFalse(self.posts)

    def test_progress(self):
        m=Manager(self.engine,'dummy')
        _,digest,_=m.schema()
        for state in ['generating_shape','texturing','completed','unexpected']:
            self.engine.state=state
            self.assertEqual(m.job({'jobs':{'job_1':digest}},'job_1')['status'],state if state!='unexpected' else 'unknown')
