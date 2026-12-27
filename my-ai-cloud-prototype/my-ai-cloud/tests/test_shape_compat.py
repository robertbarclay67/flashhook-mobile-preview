import json
import unittest
from pathlib import Path
from unittest.mock import Mock
import common
from shapecast_adapter import discover_installed, digest, Invalid
from schema import validate

class Compatibility(unittest.TestCase):
    def doc(self, version='0.3.33'):
        raw = json.loads((Path(__file__).resolve().parents[2]/'local-bridge'/'shapecast-0.3.31-job-create.json').read_bytes())
        body={'required':True,'content':{'application/json':{'schema':{'$ref':'#/components/schemas/JobCreate'}}}}
        return dict(openapi='3.1.0', info=dict(title='Shapecast Core',version=version),
                    paths={'/v1/jobs':{'post':dict(requestBody=body)}},components=dict(schemas=dict(JobCreate=raw)))

    def test_pinned_versions(self):
        for version in ('0.3.31','0.3.33','0.3.37','0.3.39','0.3.40','1.5.0','2.0.0-rc.1'):
            doc=self.doc(version)
            before=digest(doc)
            verified=Mock(return_value=True)
            compiled,sha=discover_installed(doc,verified)
            verified.assert_called_once_with()
            self.assertEqual(sha,before)
            self.assertEqual(digest(doc),before)
            validate(compiled,{'prompt':'tugboat'})
            with self.assertRaises(Invalid):
                validate(compiled,{'kind':'invalid','prompt':'tugboat'})

    def test_no_unverified_auth(self):
        for fn in (None,lambda:False,lambda:1):
            with self.assertRaises(Invalid):
                discover_installed(self.doc(),fn)

    def test_contract_changes_fail_closed(self):
        for key in ('security','version','fields','body','parameters','reference'):
            doc=self.doc()
            op=doc['paths']['/v1/jobs']['post']
            if key=='security':op['security']=[]
            if key=='version':doc['info']['version']=''
            if key=='fields':doc['components']['schemas']['JobCreate']['required'].append('kind')
            if key=='body':op['requestBody']['required']=False
            if key=='parameters':op['parameters']=[{}]
            if key=='reference':op['$ref']='elsewhere'
            verify=Mock(return_value=True)
            with self.assertRaises(Invalid):
                discover_installed(doc,verify)
            verify.assert_not_called()

    def test_preflight_probes_without_submitting(self):
        from unittest.mock import patch
        import preview_upgrade as up
        calls=[]
        def request(engine,path,*args):
            calls.append((path,args[1]))
            return self.doc() if path=='/openapi.json' else {}
        transport=Mock(side_effect=request)
        transport.verify_generation_auth.return_value=True
        with patch.object(up,'LocalTransport',return_value=transport), patch.object(up.Worker,'installed_token',return_value='fixture-only'):
            up.probe()
        self.assertEqual(calls,[('/v1/system',None),('/openapi.json',None)])
        transport.verify_generation_auth.assert_called_once_with('fixture-only')

    def test_preflight_reservation_and_ledger(self):
        import preview_upgrade as up
        import tempfile
        from previews import Previews
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve()
            config={'nodes':[{'id':'local'}]}
            store=up.Store(folder/'projects.sqlite3')
            Previews(store)
            up.Worker(folder/'workers','local',['shapecast'])
            with store.connection() as db:
                db.execute('CREATE TABLE paired_qwen (id TEXT)')
                db.execute("INSERT INTO paired_qwen VALUES ('paired')")
                db.execute("INSERT INTO asset_previews VALUES ('id','job',?)",(b'fixture',))
                db.execute("INSERT INTO workflows VALUES ('id',?)",(json.dumps(dict(state='completed',tasks={})),))
            up.check_state(folder,config)
            store.reserve_gpu('local','id','review')
            with self.assertRaisesRegex(SystemExit,'reservation'):
                up.check_state(folder,config)
            self.assertTrue(store.reservations())

    def test_0333_requires_protected_endpoint(self):
        from unittest.mock import patch
        from common import LocalTransport
        for statuses, allowed in [([401,403,405],True),([200,200,200],False),([401,401,401],False)]:
            with patch('bridge.http.client.HTTPConnection') as connection:
                conn=connection.return_value
                conn.getresponse.side_effect=[Mock(status=s) for s in statuses]
                def check():
                    return LocalTransport().verify_generation_auth('synthetic-only')
                if allowed:
                    discover_installed(self.doc('0.3.33'),check)
                else:
                    with self.assertRaises(Invalid):
                        discover_installed(self.doc('0.3.33'),check)
                self.assertEqual([c.args for c in conn.request.call_args_list],[('OPTIONS','/v1/jobs')]*3)

    def test_future_release_declared_auth_preserved(self):
        doc=self.doc('1.0.0')
        doc['security']=[{'Bearer':[]}]
        doc['components']['securitySchemes']={'Bearer':{'type':'http','scheme':'bearer'}}
        verify=Mock(return_value=True)
        compiled,sha=discover_installed(doc,verify)
        validate(compiled,{'prompt':'tugboat'})
        self.assertEqual(sha,digest(doc))
        doc['paths']['/v1/jobs']['post']['security']=[]
        with self.assertRaises(Invalid):
            discover_installed(doc,verify)
        verify.assert_not_called()

    def test_update_between_review_and_start(self):
        import test_cloud as fx
        from worker import Worker
        engine=fx.Engine()
        engine.doc=self.doc('0.3.33')
        with fx.test_temp() as folder:
            worker=Worker(folder,'gpu',['shapecast'],engine,lambda:'synthetic-only')
            def run(op,**kwargs):
                return worker.handle(dict(protocol=common.PROTOCOL,nodeId='gpu',operation=op,**kwargs))['result']
            payload={'prompt':'tugboat'}
            old=run('prepare',payload=payload)
            engine.doc=self.doc('4.1.0')
            health=run('health')['capabilities']['shapecast']
            self.assertTrue(health['ready'])
            self.assertIn('4.1.0',health['diagnostic'])
            with self.assertRaises(common.WorkerRefusal):
                run('submit',payload=payload,approved=True,ticket=old['ticket'],dispatchId='original')
            self.assertEqual(engine.posts,0)
            new=run('prepare',payload=payload)
            self.assertNotEqual(old['schemaHash'],new['schemaHash'])
            run('submit',payload=payload,approved=True,ticket=new['ticket'],dispatchId='replacement')
            self.assertEqual(engine.posts,1)

    def test_changed_future_schema_reports_review(self):
        import test_cloud as fx
        from worker import Worker
        engine=fx.Engine()
        engine.doc=self.doc('9.0.0')
        engine.doc['components']['schemas']['JobCreate']['required'].append('new_field')
        with fx.test_temp() as folder:
            worker=Worker(folder,'gpu',['shapecast','qwen'],engine,lambda:'synthetic-only')
            checks=worker.execute('health',{})['capabilities']
            self.assertFalse(checks['shapecast']['ready'])
            self.assertIn('review required',checks['shapecast']['diagnostic'])
            self.assertTrue(checks['qwen']['ready'])
            self.assertEqual(engine.posts,0)
