"""Run the agent without a desktop, Windows profile, network, or real pairing."""
import json
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import agent_boot
import agent_settings as settings
import laptop
import outbound
from common import Problem
from maintenance import write


class FakeRegistry:
    HKEY_CURRENT_USER, KEY_QUERY_VALUE, KEY_SET_VALUE, REG_SZ = 1,2,3,4
    value = None

    def OpenKey(self, system, path, reserved, access):
        assert system == self.HKEY_CURRENT_USER and path == settings.RUN
        return self
    CreateKeyEx = OpenKey

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def QueryValueEx(self, key, name):
        assert name == 'My AI Cloud Agent'
        if self.value is None:
            raise FileNotFoundError()
        return self.value, self.REG_SZ

    def SetValueEx(self, key, name, zero, kind, value):
        assert name == 'My AI Cloud Agent' and kind == self.REG_SZ
        self.value = value

    def DeleteValue(self, key, name):
        assert name == 'My AI Cloud Agent'
        self.value = None


class Agent(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)/'User with spaces'/'FlashHookQwen'
        self.home.mkdir(parents=True)
        self.pair = self.home/'pair.dpapi'
        self.pair.write_bytes(b'synthetic credential')
        self.reg = FakeRegistry()
        self.executable = self.home/'python.exe'
        self.executable.touch()
        self.entry = settings.LoginEntry(self.home,self.reg,self.executable)
        self.entry.python.touch()
        self.package = self.home/'releases'/'first'/'my-ai-cloud-prototype'
        self.install(self.package)

    def install(self,package):
        p = package/'my-ai-cloud'
        p.mkdir(parents=True)
        for filename in ('agent_boot.py','worker_launcher.py'):
            (p/filename).touch()
        write(self.home/'worker.json',dict(package=str(package),commit='4'*40))

    def test_local_activation_and_removal(self):
        self.assertFalse(self.entry.enabled())
        self.assertFalse(self.entry.entry.exists())
        self.entry.set(True)
        self.assertTrue(self.entry.enabled())
        self.assertEqual(self.reg.value,f'"{self.entry.python}" -I -B "{self.entry.entry}" --sign-in')
        self.assertEqual(self.entry.entry.read_bytes(),Path(agent_boot.__file__).read_bytes())
        self.entry.set(True)
        self.entry.set(False)
        self.assertFalse(self.entry.enabled())
        self.assertIsNone(self.reg.value)
        self.assertEqual(self.pair.read_bytes(),b'synthetic credential')
        self.assertFalse((self.home/'allow-studio').exists())

    def test_never_replace_an_unknown_startup_value_or_file(self):
        self.reg.value='different app'
        for value in (True,False):
            with self.assertRaises(ValueError):
                self.entry.set(value)
        self.assertEqual(self.reg.value,'different app')
        self.reg.value=None
        self.entry.entry.write_text('different owner')
        with self.assertRaises(ValueError):
            self.entry.set(True)
        self.assertIsNone(self.reg.value)
        self.entry.python=self.home/('a'*270)
        with self.assertRaises(ValueError):
            self.entry.command()

    def test_launch_follows_verified_managed_pointer_and_skips_rollback(self):
        with patch.object(subprocess,'CREATE_NO_WINDOW',0x08000000,create=True), \
             patch.object(subprocess,'Popen') as run:
            second = self.home/'releases'/'second'/'my-ai-cloud-prototype'
            self.install(second)
            app=second/'my-ai-cloud'
            agent_boot.launch(self.home,self.entry.python,login=True)
            cmd=run.call_args.args[0]
            self.assertEqual(cmd,[str(self.executable),'-E','-s','-B',str(app/'worker_launcher.py')])
            self.assertEqual(run.call_args.kwargs['env']['FLASHHOOK_SIGNIN'],'1')
            self.assertEqual(run.call_args.kwargs['cwd'],app)
            self.assertFalse(run.call_args.kwargs.get('shell'))
            (app/'agent_boot.py').unlink()
            agent_boot.launch(self.home,self.entry.python,login=True)
            self.assertEqual(run.call_count,1)
            (self.home/'worker.json').unlink()
            with self.assertRaises(ValueError):
                agent_boot.launch(self.home,self.entry.python,login=True)
            self.assertEqual(run.call_count,1)

    def test_new_pairing_never_inherits_auto_resume(self):
        pref=settings.Preferences(self.home)
        self.assertFalse(pref.should_connect(False))
        self.assertTrue(pref.should_connect(True))  # existing OTA session
        pref.save(resume=True)
        self.assertTrue(settings.Preferences(self.home).should_connect(False))
        self.assertNotIn('synthetic credential',pref.path.read_text())
        pref.save(paused=True)
        pref=settings.Preferences(self.home)
        self.assertTrue(pref.resume)
        self.assertFalse(pref.should_connect(False))
        self.assertFalse(pref.should_connect(True))
        pref.save(paused=False)
        self.assertTrue(settings.Preferences(self.home).should_connect(False))
        self.pair.write_bytes(b'new pairing')
        fresh=settings.Preferences(self.home)
        self.assertFalse(fresh.should_connect(False))
        self.assertFalse(fresh.should_connect(True))
        fresh.forget()
        self.assertFalse(fresh.path.exists())
        self.assertEqual(self.pair.read_bytes(),b'new pairing')

    def test_damaged_and_missing_pairing(self):
        settings.Preferences(self.home).save(resume=True)
        self.pair.unlink()
        self.assertFalse(settings.Preferences(self.home).should_connect(True))
        self.pair.write_bytes(b'synthetic credential')
        (self.home/'agent-settings.json').write_bytes(b'not json')
        self.assertFalse(settings.Preferences(self.home).should_connect(True))

    def test_sanitized_optional_report(self):
        agent=dict(startup=True,resume=True,tray=False,version='0.3.5')
        self.assertEqual(outbound.agent_status(dict(agent,unexpected='not a field',online=True)),agent)
        for bad in (None, [], dict(agent,resume='yes'),dict(agent,version='malformed')):
            self.assertIsNone(outbound.agent_status(bad))

    def test_recovers_after_offline_without_repair_or_credential_loss(self):
        stop=threading.Event()
        events=[]
        secret=dict(origin='https://demo.test.ts.net',id='node',token='private')
        flags=dict(startup=True,resume=True,tray=False,version='0.3.5')
        delays=[]
        def wait(delay):
            delays.append(delay)
            if len(delays)>=4:
                stop.set()
        stop.wait=wait
        with patch('laptop.protect',return_value=json.dumps(secret).encode()), \
             patch('laptop.Worker'),patch('laptop.sample',return_value={}), \
             patch('laptop.post',side_effect=[OSError(),Problem(503,'Restarting'),
                   ssl.SSLCertVerificationError('untrusted'),dict(task=None)]) as post:
            laptop.share(self.home,secret['origin'],'',stop,events.append,agent=flags.copy)
        self.assertEqual(delays,[6,6,15,3])
        self.assertEqual(post.call_count,4)
        for call in post.call_args_list:
            self.assertEqual(call.args,(secret['origin'],'poll',secret))
            self.assertEqual(call.kwargs['agent'],flags)
        self.assertEqual(self.pair.read_bytes(),b'synthetic credential')
        self.assertTrue(events[-1].startswith('Connected'))
        self.assertNotIn('private',str(events))

    def test_scan_pairing_enables_inventory_once_and_respects_later_opt_out(self):
        self.pair.unlink()
        stop=threading.Event();stop.set()
        perm=laptop.discovery.Permission(self.home)
        origin='https://demo.test.ts.net'
        reply=dict(id='node',token='private',scopes=['inventory','qwen','studio'],scanInventory=True)
        def protection(raw,unused=False):return raw
        with patch('laptop.protect',side_effect=protection),patch('laptop.Worker'), \
             patch('laptop.post',return_value=reply) as post:
            laptop.share(self.home,origin,'one-time-code',stop,Mock(),inventory=perm)
            self.assertTrue(perm.enabled())
            perm.set(False)
            laptop.share(self.home,origin,'',stop,Mock(),inventory=perm)
            self.assertFalse(perm.enabled())
            self.assertEqual(post.call_count,1)

    def test_windows_reconnect_keeps_old_token_revoked_and_replaces_profile(self):
        from recovery_identity import Identity
        old=dict(id='pull-'+'1'*20,origin='https://demo.test.ts.net',token='a'*64,scopes=['inventory','qwen','studio'])
        self.pair.write_bytes(json.dumps(old).encode())
        stop=threading.Event();stop.wait=lambda _delay:False
        events=[];claims=[]
        identity=Identity(self.home,protect=lambda raw,decrypt=False:raw)
        def post(origin,action,credentials=None,**kw):
            if action=='recover':
                self.assertIsNone(credentials)
                self.assertNotIn(old['token'],str(kw))
                claims.append(kw)
                if len(claims)==1:return {'pending':True}
                return dict(id='pull-'+'2'*20,scopes=['inventory','qwen','studio'])
            self.assertEqual(action,'poll')
            if credentials['id']==old['id']:
                raise Problem(403,'Revoked')
            self.assertNotEqual(credentials['token'],old['token'])
            stop.set()
            return dict(task=None)
        with patch('laptop.protect',side_effect=lambda raw,decrypt=False:raw),patch('laptop.Worker'), \
             patch('laptop.sample',return_value={}),patch('laptop.post',side_effect=post):
            laptop.share(self.home,old['origin'],'',stop,events.append,recovery=identity)
        saved=json.loads(self.pair.read_bytes())
        self.assertEqual(saved['id'],'pull-'+'2'*20)
        self.assertEqual(claims[0],claims[1])
        self.assertNotIn(old['token'],str(events))
        self.assertTrue(any('waiting for approval' in str(x) for x in events))

    def test_rejected_pairing_does_not_loop(self):
        secret=dict(origin='https://demo.test.ts.net',id='node',token='private')
        with patch('laptop.protect',return_value=json.dumps(secret).encode()), \
             patch('laptop.Worker'),patch('laptop.sample',return_value={}), \
             patch('laptop.post',side_effect=Problem(403,'Rejected')) as post:
            with self.assertRaises(Problem):
                laptop.share(self.home,secret['origin'],'',threading.Event(),Mock())
        self.assertEqual(post.call_count,1)
