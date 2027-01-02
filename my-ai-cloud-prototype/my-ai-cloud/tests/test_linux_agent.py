"""Loop-free fake HTTPS transport into the real Directory. Never contact a device."""
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import coordinator
import linux_agent as la
import outbound

ORIGIN = 'https://host.lab.ts.net'
GOOD_RAM = lambda: (14336, 8192)


def model():
    return dict(name=la.MODEL, digest='a'*64, size=2600000000, size_vram=2600000000)


def running():
    return dict(models=[model()])


class LinuxAgentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'private'
        self.cloud = SimpleNamespace(config={'nodes': []}, _gate=threading.Lock(),
                                     store=coordinator.Store(Path(folder.name) / 'db.sqlite3'),
                                     clients={}, node_locks={}, stop=threading.Event())
        self.hub = outbound.Directory(self.cloud)
        self.sent = []
        self.chats = 0
        self.code = self.hub.manage(dict(action='issue'))['code']
        la.enroll(self.home, ORIGIN, 'Boatyard', self.code, post=self.http)
        self.credentials = la.load(self.home)
        self.client = self.hub.workers[self.credentials['id']]

    def http(self, origin, action, credentials=None, **kw):
        self.assertEqual(origin, ORIGIN)
        auth = ''
        if credentials:
            auth = 'Bearer ' + credentials['token']
            kw['id'] = credentials['id']
            self.sent.append((action, kw))
        return self.hub.request(dict(kw, action=action, version=outbound.VERSION), auth)

    def backend(self, service, path, **kw):
        self.assertEqual(service, 'ollama')
        if path == '/api/tags':
            return running()
        self.assertEqual(path, '/api/chat')
        self.assertEqual(kw['body']['model'], la.MODEL)
        self.chats += 1
        if 'summary' in kw['body']['format']['properties']:
            content = dict(summary='boat', assetPrompt='Tug', writingTask='Write')
        else:
            content = dict(text='A tugboat.')
        return dict(done=True, message=dict(content=la.canonical(content)))

    def make(self, **overrides):
        options = dict(post=self.http, arch='x86_64', ram=GOOD_RAM, models=running,
                       registered=lambda: True, sample=lambda: dict(memory=46, cpu=20),
                       transport=self.backend)
        options.update(overrides)
        return la.Agent(self.home, **options)

    def approve(self):
        la.change(self.home, 'allow-qwen', arch='x86_64', ram=GOOD_RAM, models=running)
        la.change(self.home, 'resume')

    def offer(self, operation='write', key='b'):
        data = dict(brief='Boat', constraints='Red') if operation == 'plan' else dict(instruction='Describe')
        self.client.pending = dict(id=key*32, operation=operation, data=data, taken=False,
                                   done=threading.Event(), result=None)

    def test_workspace_pin_only_sent_on_enrollment(self):
        new_home=self.home.parent/'pin'
        response=dict(id='pull-'+'1'*20, token='b'*64,scopes=['inventory','qwen','studio'],scanInventory=True)
        post=Mock(return_value=response)
        la.enroll(new_home,ORIGIN,'NewPi','1234',post=post)
        post.assert_called_once_with(ORIGIN,'pair-workspace-pin',name='NewPi',pin='1234')
        profile=la.load(new_home)
        self.assertEqual(profile['token'],'b'*64)
        self.assertTrue(profile['inventory'])
        self.assertTrue(profile['paused'])
        self.assertNotIn('pin',profile)
        self.assertNotIn('code',profile)
        self.assertIsNone(profile['digest'])

    def test_new_scan_enrollment_enables_inventory_not_model_execution(self):
        new_home=self.home.parent/'new'
        code=self.hub.manage(dict(action='issue'))['code']
        self.hub.invitation=(None,['inventory','qwen','studio'])
        la.enroll(new_home, ORIGIN, 'Pi-Host', code, post=self.http)
        data=la.load(new_home)
        self.assertTrue(data['inventory'])
        self.assertTrue(data['paused'])
        self.assertIsNone(data['digest'])
        la.change(new_home,'hide-inventory')
        self.assertFalse(la.load(new_home)['inventory'])

    def test_reconnect_approved_on_phone_uses_new_token_and_clears_model_approval(self):
        from recovery_identity import Identity
        self.approve()
        # This is a Linux-agent protocol fixture, not a Linux installation.
        # On Windows, use mock protected storage rather than POSIX file modes.
        protect=None if os.name=='posix' else (lambda raw,decrypt=False: bytes(b ^ 0x5a for b in raw))
        agent=self.make(recovery=Identity(self.home,protect=protect))
        agent.step()
        self.hub.manage(dict(action='revoke',id=self.credentials['id']))
        self.assertEqual(agent.tick(),10)
        req=self.hub.history.pending()[0]['request']
        self.hub.history.decide(req,True)
        self.assertEqual(agent.tick(),3)
        fresh=la.load(self.home)
        self.assertNotEqual(fresh['token'],self.credentials['token'])
        self.assertIsNone(fresh['digest'])
        self.assertTrue(fresh['inventory'])
        agent.step()
        self.assertFalse(self.hub.workers[fresh['id']].ready)

    def test_setup_ticket_format(self):
        import json
        path=self.home/'setup.json'
        data=dict(schema=1,origin=ORIGIN,ticket='A'*64,expiresAt=12345)
        path.write_text(json.dumps(data))
        self.assertEqual(la.setup_ticket(path),(ORIGIN,'A'*64))
        path.write_text(json.dumps(dict(data,origin='http://wrong')))
        with self.assertRaises(ValueError):la.setup_ticket(path)

    def test_private_pairing_and_duplicate_rejection(self):
        self.assertTrue(self.credentials['paused'])
        self.assertFalse(self.credentials['inventory'])
        self.assertIsNone(self.credentials['digest'])
        with self.assertRaises(ValueError):
            la.enroll(self.home, ORIGIN, 'Another', self.code, post=self.http)
        with self.assertRaises(ValueError):
            la.enroll(self.home / 'extra', 'http://host.lab.ts.net', 'Another', self.code, post=self.http)
        if os.name == 'posix':
            path = self.home / la.PROFILE
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(self.home).st_mode & 0o777, 0o700)
            os.chmod(path, 0o644)
            with self.assertRaises(ValueError):
                la.load(self.home)
            os.chmod(path, 0o600)
            with la.exclusive(self.home, 'agent'), self.assertRaises(BlockingIOError):
                with la.exclusive(self.home, 'agent'):
                    self.fail()

    def test_pi_telemetry_no_engine_or_inventory_probe(self):
        models, inventory = Mock(side_effect=AssertionError), Mock(side_effect=AssertionError)
        pi = self.make(arch='aarch64', ram=lambda: (1820, 1340), models=models, inventory=inventory)
        pi.step()
        self.assertEqual(self.sent, [])
        la.change(self.home, 'resume')
        pi.step()
        self.assertEqual(self.client.status(), 'Telemetry only')
        self.assertFalse(self.client.ready)
        self.assertEqual(self.client.load, {'cpu': 20, 'memory': 46})
        self.assertEqual(self.client.agent['reason'], 'arm64')
        self.assertNotIn('inventory', self.sent[-1][1])
        with self.assertRaises(ValueError):
            la.change(self.home, 'allow-qwen', arch='aarch64', models=models, ram=GOOD_RAM)
        with self.assertRaises(la.Problem):
            self.client.call('write', instruction='Unavailable')
        models.assert_not_called()
        inventory.assert_not_called()

    def test_opt_in_inventory_and_persistent_pause(self):
        inv = Mock(return_value={'platform': 'linux'})
        agent = self.make(inventory=inv)
        la.change(self.home, 'share-inventory')
        la.change(self.home, 'resume')
        agent.step()
        self.assertEqual(self.sent[-1][1]['inventory'], {'platform': 'linux'})
        self.assertEqual(self.client.agent['reason'], 'owner')
        la.change(self.home, 'hide-inventory')
        agent.step()
        self.assertNotIn('inventory', self.sent[-1][1])
        la.change(self.home, 'pause')
        self.make().step()
        self.assertEqual(len(self.sent), 2)
        inv.assert_called_once()

    def test_bc250_rejects_partial_acceleration_memory_shortfall_and_replacement(self):
        partial = lambda: dict(models=[dict(model(), size_vram=1024)])
        with self.assertRaises(ValueError):
            la.change(self.home, 'allow-qwen', arch='x86_64', ram=GOOD_RAM, models=partial)
        self.approve()
        for override, reason in [
            (dict(ram=lambda: (1850, 1640)), 'memory'),
            (dict(ram=lambda: (14336, 1000)), 'memory'),
            (dict(models=partial), 'backend'),
            (dict(models=lambda: {'models': []}), 'model'),
            (dict(models=lambda: dict(models=[dict(model(), digest='d'*64)])), 'model')]:
            self.make(**override).step()
            self.assertEqual(self.client.agent['reason'], reason)
            self.assertFalse(self.client.ready)
        la.change(self.home, 'deny-qwen')
        self.make().step()
        self.assertFalse(self.client.ready)

    def test_bc250_plan_and_write_but_no_slicing_or_remote_control(self):
        self.approve()
        agent = self.make()
        agent.step()
        self.assertEqual(self.client.status(), 'Ready')
        self.assertEqual(self.client.agent['mode'], 'qwen')
        self.assertNotIn('studio', self.sent[-1][1])
        self.offer('plan', 'a')
        agent.step()
        self.assertTrue(self.client.pending['done'].is_set())
        self.assertEqual(self.client.pending['result']['summary'], 'boat')
        self.offer()
        agent.step()
        self.assertEqual(self.client.pending['result'], {'text': 'A tugboat.'})
        self.offer('submit', 'c')
        agent.step()
        self.assertIsNone(self.client.pending['result'])
        self.assertEqual(self.chats, 2)

    def test_ambiguous_finish_cannot_replay_after_restart(self):
        self.approve()
        self.offer()

        def dropped(origin, action, *args, **kw):
            if action == 'finish':
                raise ConnectionError
            return self.http(origin, action, *args, **kw)

        self.assertEqual(self.make(post=dropped).tick(), 3)
        self.assertEqual(self.chats, 1)
        self.offer()
        self.make().step()
        self.assertIsNone(self.client.pending['result'])
        self.assertEqual(self.chats, 1)

    def test_reconnect_backoff_and_revocation(self):
        la.change(self.home, 'resume')
        agent = self.make(post=Mock(side_effect=TimeoutError))
        self.assertEqual([agent.tick() for _ in range(7)], [3, 6, 12, 24, 48, 60, 60])
        agent.post = self.http
        self.assertEqual(agent.tick(), 3)
        self.assertEqual(agent.failures, 0)
        self.hub.manage(dict(action='revoke', id=self.credentials['id']))
        with self.assertRaises(la.Problem):
            agent.tick()

    def test_recheck_after_dispatch(self):
        self.approve()
        self.offer()

        def revoked(*args, **kwargs):
            reply = self.http(*args, **kwargs)
            la.change(self.home, 'pause')
            return reply

        self.make(post=revoked).step()
        self.assertEqual(self.chats, 0)
        self.assertIsNone(self.client.pending['result'])

    def test_invalid_linux_report_cannot_claim_work(self):
        self.offer()
        agent = dict(version='0.3.7', startup=True, resume=True, tray=False,
                     platform='linux', mode='qwen', reason='backend')
        self.http(ORIGIN, 'poll', self.credentials, ready=True, agent=agent)
        self.assertFalse(self.client.ready)
        self.assertFalse(self.client.pending['taken'])

    def test_local_probe_bounded_and_does_not_redirect(self):
        with patch('linux_agent.http.client.HTTPConnection') as http:
            response = http.return_value.getresponse.return_value
            response.status = 302
            with self.assertRaises(ValueError):
                la.resident()
            http.assert_called_once_with('127.0.0.1', 11434, timeout=2)
            http.return_value.request.assert_called_once_with('GET', '/api/ps')
            response.status = 200
            response.getheader.return_value = 'application/json'
            response.read.return_value = b' ' * 65537
            with self.assertRaises(ValueError):
                la.resident()
