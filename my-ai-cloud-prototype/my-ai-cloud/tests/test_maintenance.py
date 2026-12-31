import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace
from coordinator import Store
from common import Problem
from maintenance import Control,derive,write,read,switch,stage,idle
from test_previews import workflow


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.home=root/'managed'
        self.home.mkdir()
        self.store=Store(root/'state'/'projects.sqlite3')
        self.store.create(workflow())
        self.server=SimpleNamespace(activity=threading.Lock(),writers=0,draining=False,shutdown=Mock(),
            coordinator=SimpleNamespace(store=self.store))
        self.password='0075'
        self.control=Control(self.home,dict(salt='00'*32,verifier=derive(self.password,bytes(32)).hex()))
        (root/'app').mkdir()
        (root/'app'/'code').write_bytes(b'original')
        (root/'config').write_bytes(b'custom')
        self.state=dict(package=str(root/'app'),config=str(root/'config'),state=str(root/'state'),commit='a'*40)
        write(self.home/'current.json',self.state)

    def call(self,action,**kwargs):
        data=dict(action=action,password=self.password,confirm=action.upper())
        data.update(kwargs)
        return self.control.handle(self.server,data)

    def test_retry_and_persistence(self):
        from maintenance import enroll,credentials
        with patch('maintenance.sys.stdin.isatty',return_value=True),patch('maintenance.protect',side_effect=lambda raw,*args:raw),patch('maintenance.getpass.getpass',side_effect=['12','abcd','1234','1235','0075','0075']) as prompt:
            enroll(self.home)
            self.assertEqual(prompt.call_count,6)
            secret=credentials(self.home)
            self.assertEqual(secret.pop('pin'),'0075')
            self.control=Control(self.home,secret)
            with self.assertRaises(Problem):self.call('restart',password='0076')
            self.assertTrue(self.call('restart')['accepted'])

    def test_cancel_retains_previous_pin_and_old_record(self):
        from maintenance import enroll,credentials
        path=self.home/'access.dpapi'
        write(path,dict(pin='0075',salt='00',verifier='00'))
        old=path.read_bytes()
        with patch('maintenance.sys.stdin.isatty',return_value=True),patch('maintenance.protect',side_effect=lambda raw,*args:raw),patch('maintenance.getpass.getpass',side_effect=['1234','1235',KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):enroll(self.home)
            secret=credentials(self.home)
            self.assertEqual(path.read_bytes(),old)
            self.assertEqual(secret['pin'],'0075')
            self.control=Control(self.home,secret)
            self.assertTrue(self.call('restart')['accepted'])

    def test_maintenance_limit(self):
        for i in range(5):
            with self.assertRaises(Problem):self.call('restart',password='1111')
        with self.assertRaises(Problem) as err:self.call('restart')
        self.assertEqual(err.exception.status,429)

    def test_auth_and_reboot(self):
        for data in [dict(password='0123'),dict(confirm='')]:
            with self.assertRaises(Problem):self.call('restart',**data)
        with self.assertRaises(Problem):self.call('reboot')
        with self.assertRaises(Problem):self.call('shell')
        self.assertFalse(self.server.draining)

    def test_active_work(self):
        self.server.writers=1
        with self.assertRaises(Problem):self.call('restart')
        self.server.writers=0
        self.store.change('fixture',lambda w:w['tasks']['asset'].update(state='running'))
        with self.assertRaises(Problem):self.call('restart')
        self.assertFalse(self.server.draining)

    def test_check_and_install(self):
        with patch('maintenance.available',return_value='b'*40):self.call('check')
        with self.assertRaises(Problem):self.call('install',commit='c'*40)
        self.assertTrue(self.call('install',commit='b'*40)['accepted'])
        self.assertEqual(read(self.home/'request.json')['commit'],'b'*40)
        self.assertTrue(self.server.draining)

    def test_latest_and_failed_checks_clear_previous_offer(self):
        with patch('maintenance.available',return_value='b'*40):
            status=self.call('check')
        self.assertEqual(status['offer'],'b'*40)
        self.assertEqual(status['installed'],'a'*40)
        self.assertTrue(status['checked'])
        with patch('maintenance.available',return_value=None):
            status=self.call('check')
        self.assertEqual(status['commit'],status['installed'])
        self.assertIsNone(status['offer'])
        self.assertEqual(status['note'],'')
        with self.assertRaises(Problem):self.call('install',commit='b'*40)
        with patch('maintenance.available',return_value='b'*40):self.call('check')
        with patch('maintenance.available',side_effect=Problem(503,'Offline')):
            with self.assertRaises(Problem):self.call('check')
        status=self.call('status')
        self.assertIsNone(status['offer'])
        self.assertEqual(status['note'],'Offline')
        self.assertFalse(status['checking'])
        with self.assertRaises(Problem):self.call('install',commit='b'*40)
        with patch('maintenance.available',return_value='b'*40):self.call('check')
        with patch('maintenance.available',side_effect=OSError('fixture')):self.control.check()
        self.assertIsNone(self.call('status')['offer'])
        self.assertIn('GitHub check failed',self.call('status')['note'])
        self.assertFalse(self.server.draining)

    def test_install_held_while_check_is_running(self):
        with patch('maintenance.available',return_value='b'*40):self.call('check')
        self.control.checking=True
        with self.assertRaises(Problem):self.call('check')
        with self.assertRaises(Problem):self.call('install',commit='b'*40)
        self.assertFalse(self.server.draining)

    def test_backup_and_rollback(self):
        root=self.home.parent
        (root/'new').mkdir()
        (root/'state'/'ledger').write_bytes(b'saved')
        with patch('maintenance.stage',return_value=str(root/'new')):
            state=switch(self.home,self.state,dict(action='install',commit='b'*40))
        backup=next((self.home/'backups').iterdir())
        self.assertEqual((backup/'state'/'ledger').read_bytes(),b'saved')
        self.assertEqual((backup/'config.json').read_bytes(),b'custom')
        self.assertEqual((backup/'package'/'code').read_bytes(),b'original')
        restored=switch(self.home,state,dict(action='rollback'))
        self.assertEqual(restored['package'],self.state['package'])
        self.assertEqual(self.store.get('fixture')['id'],'fixture')

    def test_fail_closed(self):
        with patch('maintenance.stage',side_effect=ValueError):
            with self.assertRaises(ValueError):switch(self.home,self.state,dict(action='install',commit='b'*40))
        self.assertEqual(read(self.home/'current.json'),self.state)
        with self.assertRaises(ValueError):stage(self.home,'../x','a'*40)

    def test_automatic_persists_until_idle(self):
        self.call('enable')
        with patch('maintenance.available',return_value='b'*40):
            self.control.tick(self.server)
        self.assertEqual(self.call('status')['pending']['commit'],'b'*40)
        self.control=Control(self.home,dict(salt='00'*32,verifier=derive(self.password,bytes(32)).hex()))
        for state in ('awaiting_selection','generating_shape','uncertain','unknown','queued'):
            self.store.change('fixture',lambda w:w['tasks']['asset'].update(state=state))
            self.control.tick(self.server)
            self.assertFalse(self.server.draining)
        self.store.change('fixture',lambda w:w['tasks']['asset'].update(state='completed'))
        self.store.reserve_gpu('gpu','fixture','running')
        self.control.tick(self.server)
        self.assertFalse(self.server.draining)
        self.store.release_gpu('fixture')
        self.control.tick(self.server)
        self.assertTrue(self.server.draining)
        self.assertEqual(read(self.home/'request.json')['commit'],'b'*40)

    def test_queued_rollback_cancels_auto(self):
        write(self.home/'current.json',dict(self.state,previous='old',previousCommit='c'*40))
        self.call('enable')
        self.server.writers=1
        self.assertTrue(self.call('rollback')['queued'])
        self.assertFalse(self.call('status')['auto'])
        self.call('cancel')
        self.assertIsNone(self.call('status')['pending'])
        self.assertFalse(self.server.draining)

    def test_notify_only_and_ledger_hold(self):
        from worker import Worker
        with patch('maintenance.available',return_value='c'*40):
            self.control.tick(self.server)
        self.assertIsNone(self.call('status')['pending'])
        w=Worker(self.store.path.parent/'workers','gpu',['shapecast'])
        with w.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('one','ticket','uncertain',NULL,'hash',0)")
        self.assertTrue(self.call('install',commit='c'*40)['queued'])
        self.assertFalse(self.server.draining)

    def test_start_failure_pauses_and_restores(self):
        import managed
        write(self.home/'current.json',dict(self.state,origin='https://demo.test.ts.net',port=47844))
        attempts=[]
        def launch(cmd,cwd):
            attempts.append(cwd)
            if len(attempts)==1:
                (self.home/'ready').touch()
                write(self.home/'request.json',dict(action='install',commit='b'*40))
                return SimpleNamespace(returncode=73)
            return SimpleNamespace(returncode=1 if len(attempts)==2 else 0)
        with patch('managed.subprocess.run',side_effect=launch),patch('maintenance.stage',return_value='new'):
            self.assertEqual(managed.run(self.home),0)
        self.assertEqual(attempts[0],attempts[2])
        self.assertFalse(read(self.home/'updates.json')['auto'])
        self.assertEqual(read(self.home/'current.json')['commit'],self.state['commit'])
