"""Real coordinator, worker ledger, PIN and loopback HTTP with simulated apps and engines."""
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import Mock, patch

import test_cloud as fx
from common import Problem
from coordinator import Coordinator, Store
from gpu_apps import GPUApps, PROMPT_SECONDS
from maintenance import Control, derive, idle, write
from nodes import NodeClient
from server import CloudServer
from vram import Monitor
from worker import Worker

PIN = '0075'
SALT = bytes(32)
SECRET = dict(salt=SALT.hex(), verifier=derive(PIN, SALT).hex())
SCAN = dict(action='scan', node='gpu')


def app(pid, used, key='bambu', reason=''):
    return dict(pid=pid, name='Bambu Studio' if key else 'Desktop compositor',
                app=key, usedMiB=used, identity='host-only-'+str(pid), reason=reason)


def approval(scan, *pids):
    return dict(action='close', node='gpu', workflowId=scan['workflowId'],
                ticket=scan['ticket'], saved=True, pin=PIN,
                selected=[next(row['id'] for row in scan['apps'] if row['pid']==pid) for pid in pids])


class Desktop:
    def __init__(self):
        self.apps = [app(101,769), app(102,435), app(103,12714,None,'Protected'),
                     app(104,300,reason='Save preferences'), app(105,0)]
        self.scan = Mock(side_effect=lambda: [r.copy() for r in self.apps])
        self.close = Mock(return_value='closed')
        self.alive = Mock(return_value=True)
        self.reopen = Mock(return_value='reopened')


class AppFixture(unittest.TestCase):
    def setUp(self):
        folder = fx.test_temp()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = Store(self.root/'projects.sqlite3')
        self.engine = fx.Engine()
        self.spec = dict(id='gpu', label='GPU host', transport='local', capabilities=['qwen','shapecast'])
        self.worker = Worker(self.root/'workers','gpu',self.spec['capabilities'],self.engine,lambda:'synthetic-secret')
        self.desktop = Desktop()
        write(self.root/'current.json',dict(commit='a'*40))
        self.control = Control(self.root,SECRET)
        self.launch()
        self.cloud.set_priority('gpu',True)

    def launch(self):
        self.session = {}
        client = NodeClient(self.spec,self.root,self.worker)
        self.cloud = Coordinator(dict(nodes=[self.spec],director='gpu'),dict(gpu=client),self.store,.05)
        self.addCleanup(self.cloud.close)
        # Only the measurements are simulated. Use the real policy and history.
        self.gate = object.__new__(Monitor)
        self.gate.nid, self.gate.cloud = 'gpu', self.cloud
        self.gate.read = Mock(side_effect=lambda *args: dict(self.gate.current,at=time.time()))
        self.cloud.resources['gpu'] = self.worker.resources = self.gate
        self.free(5695)
        self.apps = GPUApps(self.cloud,self.desktop)
        self.addCleanup(self.apps.shutdown)

    def restart(self):
        self.apps.shutdown()
        self.cloud.close()
        self.launch()

    def free(self,mib):
        self.gate.current = dict(totalMiB=8192,freeMiB=mib,usedMiB=8192-mib,at=time.time(),ollamaMiB=0)

    def wait(self,state):
        return fx.wait_for(lambda:self.store.get(self.wid),lambda w:w['state']==state)

    def queue(self, owner='phone'):
        self.wid = self.cloud.create('Workboat','','gpu','gpu')['workflowId']
        self.wait('awaiting_review')
        self.cloud.prepare(self.wid,{},owner)
        fx.wait_for(lambda:self.store.get(self.wid),lambda w:w['tasks']['asset']['state']=='waiting_for_worker')
        return self.wid

    def call(self,data,owner='phone'):
        return self.apps.handle(data,self.session,owner,self.control)

    def reject(self,status,data,owner='phone'):
        with self.assertRaises(Problem) as err:
            self.call(data,owner)
        self.assertEqual(err.exception.status,status)

    def status(self):
        return {i['pid']:i['status'] for i in self.apps.snapshot('phone')['items']}

    def tick_until(self,expected):
        def poll():
            self.apps.tick()
            return self.status()
        fx.wait_for(poll,lambda states:states==expected)

    def age(self):
        with self.store.connection() as db:
            db.execute('UPDATE gpu_app_actions SET updated=?',(time.time()-PROMPT_SECONDS-1,))


class Reviews(AppFixture):
    def test_snapshot_scan_redaction_and_non_actionable_desktop(self):
        self.assertIsNone(self.apps.snapshot('phone')['workflowId'])
        self.desktop.scan.assert_not_called()
        listing = self.call(SCAN)
        self.assertIsNone(listing['workflowId'])
        self.assertNotIn('host-only',json.dumps(listing))
        self.assertEqual([r['pid'] for r in listing['apps'] if r['eligible']],[101,102])
        self.assertEqual(listing['apps'][0]['usedMiB'],12714)
        self.reject(409,approval(listing,101))
        self.reject(429,SCAN)
        self.queue()
        snap = self.apps.snapshot('phone')
        self.assertEqual((snap['requiredMiB'],snap['gapMiB']),(6144,449))
        self.assertIsNone(self.apps.snapshot('second-phone')['workflowId'])
        self.cloud.set_priority('gpu',False)
        self.assertIsNone(self.apps.snapshot('phone')['workflowId'])
        self.desktop.close.assert_not_called()

    def test_protected_and_tampered_selections_are_atomic(self):
        self.queue()
        listing = self.call(SCAN)
        request = approval(listing,101)
        for pids in ((),(101,101),(101,103),(101,104),(105,)):
            self.reject(400,approval(listing,*pids))
        for change in (dict(pid=101),dict(path='bambu-studio.exe'),dict(node='other'),dict(saved=1),
                       dict(saved=False),dict(selected=[101]),dict(selected=['unknown']),
                       dict(selected=[{}]),dict(selected=['key']*5)):
            self.reject(400,dict(request,**change))
        for change in (dict(workflowId='other'),dict(ticket='unknown')):
            self.reject(409,dict(request,**change))
        self.reject(409,request,'other')
        self.session['gpuAppScan']['expires'] = time.monotonic()-1
        self.reject(409,request)
        self.desktop.close.assert_not_called()
        self.assertFalse(self.status())

    def test_pin_limit_shared_with_maintenance(self):
        self.queue()
        request = approval(self.call(SCAN),101)
        self.reject(403,dict(request,pin='0000'))
        for _ in range(4):
            with self.assertRaises(Problem) as err:
                self.control.handle(None,dict(action='restart',password='0000'))
            self.assertEqual(err.exception.status,403)
        self.reject(429,request)
        self.desktop.close.assert_not_called()
        self.control.errors = [t-901 for t in self.control.errors]
        self.call(request)
        self.assertEqual(self.control.errors,[])
        self.desktop.close.assert_called_once()

    def test_rescan_rejects_pid_reuse_before_either_close(self):
        self.queue()
        request = approval(self.call(SCAN),101,102)
        self.desktop.apps[1]['identity'] = 'same-pid-new-process'
        self.reject(409,request)
        self.reject(409,request)
        self.desktop.close.assert_not_called()

    def test_requeue_same_workflow_invalidates_approval(self):
        self.queue()
        request = approval(self.call(SCAN),101)
        self.cloud.prepare(self.wid,{},'phone')
        self.reject(409,request)
        self.desktop.close.assert_not_called()

    def test_single_use_and_cancellation_during_first_close(self):
        self.queue()
        request = approval(self.call(SCAN),101,102)
        def close(row):
            self.assertEqual(self.status(),{101:'closing'})
            self.reject(409,request)
            self.cloud.cancel(self.wid)
            return 'closed'
        self.desktop.close.side_effect = close
        self.call(request)
        self.assertEqual(self.status(),{101:'closed'})
        self.reject(409,request)
        self.desktop.close.assert_called_once()
        self.tick_until({101:'reopened'})
        self.assertEqual(self.engine.posts,0)

    def test_no_windows_counter_no_process_change(self):
        self.desktop.scan.side_effect = OSError('private-file-path')
        with self.assertRaises(Problem) as err:
            self.call(SCAN)
        self.assertEqual(err.exception.status,503)
        self.assertNotIn('private-file-path',err.exception.message)
        self.desktop.close.assert_not_called()


class Lifecycle(AppFixture):
    def test_holds_through_wait_selection_and_completion(self):
        self.queue()
        request = approval(self.call(SCAN),101,102)
        self.call(request)
        self.assertEqual(self.status(),{101:'closed',102:'closed'})
        self.assertNotIn('host-only',json.dumps(self.apps.snapshot('phone')))
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        self.engine.state='awaiting_selection'
        self.free(7200)
        review = self.wait('awaiting_approval')['review']
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        self.assertEqual(self.engine.posts,0)
        self.cloud.start(self.wid,review['id'],True,'phone')
        fx.wait_for(lambda:self.store.get(self.wid),lambda w:w['tasks']['asset']['state']=='awaiting_selection')
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        self.engine.state='completed'
        self.cloud.reconcile(self.wid)
        self.wait('completed')
        self.tick_until({101:'reopened',102:'reopened'})
        self.apps.tick()
        self.assertEqual([(c.args[0]['pid'],c.kwargs['allowed']) for c in self.desktop.reopen.call_args_list],
                         [(101,0),(102,1)])
        self.assertEqual(self.engine.posts,1)

    def test_cancel_wait_for_all_requests_and_worker_ledger(self):
        self.queue()
        self.call(approval(self.call(SCAN),101))
        first = self.wid
        # A second workflow already has a plan, so queue it without waiting on
        # this GPU's intentionally paused Qwen lane.
        row = self.store.get(first)
        row['id'] = 'another'
        row.pop('prepareRequest')
        row['state'] = 'awaiting_review'
        self.store.create(row)
        self.cloud.prepare('another',{},'phone')
        self.cloud.cancel(first)
        self.cloud.set_priority('gpu',False)
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        self.cloud.cancel('another')
        self.assertFalse(idle(self.store))
        with self.worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('other','ticket','uncertain',NULL,'hash',0)")
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        with self.worker.connect() as db:
            db.execute("UPDATE dispatches SET state='completed' WHERE id='other'")
        self.tick_until({101:'reopened'})
        self.assertTrue(idle(self.store))

    def test_new_queue_during_restore_holds_remaining_apps(self):
        self.queue()
        self.call(approval(self.call(SCAN),101,102))
        row = self.store.get(self.wid)
        row.update(id='next',state='awaiting_review')
        row.pop('prepareRequest')
        self.store.create(row)
        self.cloud.cancel(self.wid)
        self.cloud.set_priority('gpu',False)
        def reopen(app,allowed):
            if app['pid']==101:
                self.cloud.prepare('next',{},'phone')
            return 'reopened'
        self.desktop.reopen.side_effect=reopen
        self.tick_until({101:'reopened',102:'closed'})
        self.desktop.reopen.assert_called_once()
        self.cloud.cancel('next')
        self.tick_until({101:'reopened',102:'reopened'})

    def test_review_timeout_releases_apps_without_submission(self):
        self.queue()
        self.call(approval(self.call(SCAN),101))
        self.free(7200)
        self.wait('awaiting_approval')
        self.store.change(self.wid,lambda row:row['review'].update(expires=0))
        self.wait('awaiting_review')
        self.tick_until({101:'reopened'})
        self.assertEqual(self.engine.posts,0)

    def test_confirmed_job_on_restart_waits_until_failure(self):
        self.queue()
        self.free(7300)
        self.engine.state='generating_shape'
        self.cloud.start(self.wid,self.wait('awaiting_approval')['review']['id'],True,'phone')
        fx.wait_for(lambda:self.store.get(self.wid),lambda w:w['tasks']['asset']['state']=='generating_shape')
        self.call(approval(self.call(SCAN),101))
        self.restart()
        self.apps.tick()
        self.desktop.reopen.assert_not_called()
        self.engine.state='failed'
        self.cloud.reconcile(self.wid)
        fx.wait_for(lambda:self.store.get(self.wid),lambda w:w['tasks']['asset']['state']=='failed')
        self.tick_until({101:'reopened'})
        self.assertEqual(self.engine.posts,1)

    def test_unknown_dispatch_never_releases_or_resubmits(self):
        self.queue()
        self.call(approval(self.call(SCAN),101))
        self.engine.uncertain=True
        self.free(7300)
        self.cloud.start(self.wid,self.wait('awaiting_approval')['review']['id'],True,'phone')
        self.wait('needs_attention')
        self.restart()
        self.apps.tick()
        self.assertTrue(self.store.reservations())
        self.assertIsNone(self.apps.snapshot('phone')['workflowId'])
        self.desktop.reopen.assert_not_called()
        self.assertEqual(self.engine.posts,1)

    def test_pending_and_late_save_dialog(self):
        self.queue()
        self.desktop.close.side_effect=['pending','pending']
        self.call(approval(self.call(SCAN),101,102))
        self.cloud.cancel(self.wid)
        self.apps.tick()
        self.assertEqual(self.status(),{101:'pending',102:'pending'})
        self.desktop.alive.side_effect=lambda row:row['pid']==102
        self.apps.tick()
        self.assertEqual(self.status(),{101:'closed',102:'pending'})
        self.age()
        self.tick_until({101:'reopened',102:'open'})
        self.desktop.alive.side_effect=None
        self.desktop.alive.return_value=False
        self.apps.tick()
        self.desktop.reopen.assert_called_once()
        self.assertEqual(self.desktop.close.call_count,2)

    def test_interrupted_actions_are_not_replayed(self):
        self.queue()
        for pid,status in enumerate(('closing','pending','restoring','closed'),1):
            seq = self.apps._record(self.wid,'cycle',app(pid,20))
            self.apps._mark(seq,status)
        self.restart()
        self.assertEqual(self.wait('awaiting_review')['prepareRequest']['owner'],None)
        self.tick_until({1:'manual',2:'manual',3:'manual',4:'reopened'})
        self.desktop.close.assert_not_called()
        self.desktop.reopen.assert_called_once()

    def test_failed_os_actions_do_not_retry_or_leak_details(self):
        self.queue()
        self.desktop.close.side_effect=['skipped',OSError('private-file-path')]
        result = self.call(approval(self.call(SCAN),101,102))
        self.assertNotIn('private-file-path',json.dumps(result))
        self.cloud.cancel(self.wid)
        self.apps.tick()
        self.assertEqual(self.status(),{101:'skipped',102:'manual'})
        self.desktop.reopen.assert_not_called()

    def test_reopen_timeout_never_issues_second_launch(self):
        self.queue()
        self.call(approval(self.call(SCAN),101))
        self.cloud.cancel(self.wid)
        self.desktop.reopen.side_effect=TimeoutError('unknown launch result')
        self.tick_until({101:'manual'})
        self.apps.tick()
        self.restart()
        self.apps.tick()
        self.desktop.reopen.assert_called_once()


class Browser(AppFixture):
    request = fx.HTTPTests.request
    path = '/api/cloud/gpu-apps'

    def setUp(self):
        super().setUp()
        self.server = CloudServer(0,PIN,self.cloud,private_origin='https://test.example.ts.net')
        self.server.control = self.control
        self.server.gpu_apps = self.apps
        thread = threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def login(self):
        def headers(reply):
            status,h,body = reply
            self.assertEqual(status,200)
            return {'Cookie':h['Set-Cookie'].split(';')[0],'X-FlashHook-CSRF':json.loads(body)['csrf']}
        return headers(self.request('/api/unlock',{'passphrase':PIN},headers(self.request('/api/session'))))

    def test_boundaries_and_session_approval(self):
        h = self.login()
        self.assertEqual(self.request(self.path,SCAN)[0],401)
        self.assertEqual(self.request(self.path,SCAN,dict(h,Origin='https://wrong.test'))[0],403)
        self.assertEqual(self.request(self.path,SCAN,dict(h,**{'X-FlashHook-CSRF':'wrong'}))[0],403)
        self.assertEqual(self.request(self.path,None,h)[0],405)
        with patch.object(self.server,'control',None):
            self.assertEqual(self.request(self.path,SCAN,h)[0],403)
        with patch.object(self.cloud,'demo',True,create=True):
            self.assertEqual(self.request(self.path,SCAN,h)[0],403)
        self.desktop.scan.assert_not_called()
        self.wid=self.cloud.create('Workboat','','gpu','gpu')['workflowId']
        self.wait('awaiting_review')
        self.assertEqual(self.request('/api/cloud/prepare',dict(workflowId=self.wid,payload={}),h)[0],200)
        with patch('telemetry.sample',return_value={}):
            state = json.loads(self.request('/api/cloud/snapshot',{},h)[2])
        self.assertEqual(state['deviceApps']['workflowId'],self.wid)
        self.assertEqual(state['deviceApps']['gapMiB'],449)
        code,headers,raw=self.request(self.path,SCAN,h)
        self.assertEqual((code,headers['Cache-Control']),(200,'no-store'))
        self.assertNotIn(b'host-only',raw)
        request=approval(json.loads(raw),101)
        self.assertEqual(self.request(self.path,request,self.login())[0],409)
        self.assertEqual(self.request(self.path,dict(request,pin='0000'),h)[0],403)
        self.assertEqual(self.request(self.path,request,h)[0],200)
        self.assertEqual(self.request(self.path,request,h)[0],409)
        self.desktop.close.assert_called_once()
        self.assertEqual(self.engine.posts,0)
