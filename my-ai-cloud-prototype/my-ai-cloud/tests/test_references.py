import copy
from pathlib import Path
import unittest
from common import PROTOCOL, Problem, fingerprint
from references import REVIEWED, check_contract
from worker import Worker
from test_cloud import Engine, test_temp

JOB='11111111-1111-4111-8111-111111111111'
FILE='22222222-2222-4222-8222-222222222222'
PAYLOAD={'prompt':'A lighthouse','concept_auto':True,'rig':False}

class ReferenceAPI:
    def __init__(self):
        self.doc={'info':copy.deepcopy(REVIEWED['info']),'paths':copy.deepcopy(REVIEWED['paths']),'components':{'schemas':copy.deepcopy(REVIEWED['schemas'])}}
        self.state='awaiting_selection';self.posts=0;self.lost=False;self.wrong=False
    def __call__(self,path,token,body=None,binary=False):
        if path=='/openapi.json':return copy.deepcopy(self.doc)
        if path=='/v1/jobs/'+JOB:
            return {'id':FILE if self.wrong else JOB,'status':self.state,'files':[{'id':FILE,'file_kind':'ref_variant','content_type':'image/png'}]}
        if path=='/v1/jobs/'+JOB+'/select-variant':
            assert body=={'file_id':FILE,'review_views':False}
            self.posts+=1
            if self.lost:raise Problem(502,'Lost response')
            self.state='generating_mesh'
            return {'id':JOB,'status':self.state}
        raise AssertionError(path)

class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=test_temp();self.api=ReferenceAPI()
        self.worker=Worker(Path(self.tmp.name),'gpu',['shapecast'],Engine(),lambda:'fixture',self.api)
        with self.worker.connect() as db:db.execute('INSERT INTO dispatches VALUES (?,?,?,?,?,?)',('dispatch','ticket','awaiting_selection',JOB,fingerprint(PAYLOAD),0))
    def tearDown(self):self.tmp.cleanup()
    def call(self,**kwargs):
        data=dict(protocol=PROTOCOL,nodeId='gpu',operation='advance',dispatchId='dispatch',payload=PAYLOAD,approved=True)
        data.update(kwargs)
        return self.worker.handle(data)['result']
    def test_exact_approved_reference_continues_existing_job_once(self):
        self.assertTrue(self.call()['continued'])
        self.assertFalse(self.call()['continued'])
        self.assertEqual(self.api.posts,1)
    def test_lost_response_never_sends_selection_again(self):
        self.api.lost=True
        with self.assertRaises(Problem):self.call()
        with self.assertRaises(Problem):self.call()
        self.assertEqual(self.api.posts,1)
    def test_unapproved_changed_payload_wrong_job_and_terminal_record_refused(self):
        for change in ({'approved':False},{'payload':dict(PAYLOAD,prompt='Different')},{'payload':dict(PAYLOAD,concept_auto=False)}):
            with self.assertRaises(Problem):self.call(**change)
        self.api.wrong=True
        with self.assertRaises(Problem):self.call()
        self.api.wrong=False
        with self.worker.connect() as db:db.execute("UPDATE dispatches SET state='failed'")
        with self.assertRaises(Problem):self.call()
        self.assertEqual(self.api.posts,0)
    def test_changed_contract_refused_before_selection(self):
        self.api.doc['paths']['/v1/jobs/{job_id}/select-variant']['post']['servers']=[{'url':'https://example.test'}]
        with self.assertRaises(Problem):self.call()
        self.assertEqual(self.api.posts,0)

if __name__=='__main__':unittest.main()
