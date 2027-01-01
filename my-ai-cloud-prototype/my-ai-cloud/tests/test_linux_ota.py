"""Synthetic private worker, committed source archive and supervisor safety."""
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import linux_release as rel
import linux_agent as la
import linux_ota as ota
import test_linux_agent as fixture
from test_linux_agent import ORIGIN
from common import Problem


def archive(commit='b'*40, version=None):
    root=Path(__file__).resolve().parents[2]
    files={str(p.relative_to(root).as_posix()):p.read_bytes()
           for folder in ('my-ai-cloud','local-bridge') for p in (root/folder).glob('*.py')}
    files['my-ai-cloud/tests/test_linux_agent.py']=(root/'my-ai-cloud/tests/test_linux_agent.py').read_bytes()
    if version is not None:
        files['my-ai-cloud/linux_agent.py'] = files['my-ai-cloud/linux_agent.py'].replace(
            ('VERSION = '+repr(la.VERSION)).encode(), ('VERSION = '+repr(version)).encode(), 1)
    return rel.make_archive(commit,files)


class ArchiveTests(unittest.TestCase):
    def test_verified_archive_and_bounded_stage(self):
        raw=archive()
        m,files=rel.read_archive(raw,'b'*40,rel.digest(raw))
        self.assertEqual(m['version'],la.VERSION)
        self.assertIn('my-ai-cloud/linux_agent.py',files)
        self.assertTrue(all(rel.allowed(n) for n in files))
        for bad_commit,bad_sha in [('c'*40,rel.digest(raw)),('b'*40,'c'*64)]:
            with self.assertRaises(ValueError):rel.read_archive(raw,bad_commit,bad_sha)
        if os.name=='posix':
            with tempfile.TemporaryDirectory() as d:
                home=Path(d)
                stage=ota.verify_stage(home,raw,'b'*40,rel.digest(raw),test=False)
                self.assertEqual((stage/'my-ai-cloud/linux_agent.py').read_bytes(),files['my-ai-cloud/linux_agent.py'])
                self.assertEqual(ota.verify_stage(home,raw,'b'*40,rel.digest(raw),test=False),stage)
                (stage/'my-ai-cloud/linux_agent.py').write_text('tampered')
                with self.assertRaises(ValueError):ota.verify_stage(home,raw,'b'*40,rel.digest(raw),test=False)

    def test_disallows_traversal_duplicate_and_private_state(self):
        raw=archive()
        for name in ('../pairing.json','my-ai-cloud/pairing.json','my-ai-cloud/config.local.json'):
            out=io.BytesIO(raw)
            with zipfile.ZipFile(out,'a') as z:z.writestr(name,b'private')
            broken=out.getvalue()
            with self.assertRaises(ValueError):rel.read_archive(broken,'b'*40,rel.digest(broken))
        self.assertFalse(rel.allowed('my-ai-cloud/../../escape.py'))
        self.assertFalse(rel.allowed('my-ai-cloud\\escape.py'))

    def test_previous_pointer_restored_without_touching_profile(self):
        if os.name!='posix':return
        with tempfile.TemporaryDirectory() as d:
            h=Path(d);p=dict(current='b'*40,previous='a'*40,pending=True)
            result=ota.restore(h,p)
            self.assertEqual(result,dict(current='a'*40,previous=None,pending=False))
            self.assertEqual(json.loads((h/'current.json').read_text()),result)


class LinuxOfferTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixture.LinuxAgentTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.fx.approve()
        self.hub=self.fx.hub;self.client=self.fx.client
        self.raw=archive();self.sha=rel.digest(self.raw)
        self.hub.release='b'*40
        self.hub.linux_bundle=dict(commit='b'*40,sha256=self.sha,raw=self.raw)
        self.agent=dict(version='0.5.4',resume=True,startup=True,tray=False,platform='linux',mode='qwen',reason='ready')
        self.fields=dict(agent=self.agent,ready=True,revision='a'*40,linuxOta=True,follow=True,otaStatus='following')

    def post(self,action,**fields):
        return self.fx.http(ORIGIN,action,self.fx.credentials,**fields)

    def test_offer_only_idle_and_exact_one_use_download(self):
        with self.assertRaises(Problem):self.post('linux-release',commit='b'*40,sha256=self.sha)
        with patch('maintenance.idle',return_value=False):
            self.assertNotIn('release',self.post('poll',**self.fields))
        with patch('maintenance.idle',return_value=True):
            offer=self.post('poll',**self.fields)
        self.assertEqual(offer,dict(task=None,release='b'*40,releaseDigest=self.sha,releaseSize=len(self.raw)))
        self.assertFalse(self.client.ready)
        with self.assertRaises(Problem):self.post('linux-release',commit='c'*40,sha256=self.sha)
        self.assertEqual(self.post('linux-release',commit='b'*40,sha256=self.sha),self.raw)
        with self.assertRaises(Problem):self.post('linux-release',commit='b'*40,sha256=self.sha)
        self.assertTrue(self.hub.telemetry()[self.fx.credentials['id']]['linuxOta']['follow'])

    def test_offline_legacy_and_opt_out(self):
        with patch('maintenance.idle',return_value=True):
            self.assertNotIn('release',self.post('poll',**dict(self.fields,follow=False)))
            self.assertNotIn('release',self.post('poll',**dict(self.fields,linuxOta=False)))
            self.hub.linux_bundle=None
            self.assertNotIn('release',self.post('poll',**self.fields))
        self.assertTrue(self.client.ready)

    def test_update_candidate_declines_active_task_and_keeps_pairing(self):
        if os.name!='posix':return
        home=self.fx.home.parent/'ota';home.mkdir(mode=0o700);(home/'follow').touch()
        managed=la.ManagedUpdate(home,'a'*40)
        agent=self.fx.make(ota=managed)
        before=(self.fx.home/la.PROFILE).read_bytes()
        with patch('maintenance.idle',return_value=True):
            agent.step()
        self.assertTrue(agent.switch_requested)
        self.assertTrue((home/'ready').exists())
        self.assertEqual((home/'incoming.zip').read_bytes(),self.raw)
        self.assertEqual(json.loads((home/'requested.json').read_text())['commit'],'b'*40)
        self.assertEqual((self.fx.home/la.PROFILE).read_bytes(),before)
        self.assertEqual(self.fx.chats,0)

    def test_tampered_download_pauses_follow_without_switch(self):
        if os.name!='posix':return
        home=self.fx.home.parent/'ota';home.mkdir(mode=0o700);(home/'follow').touch()
        managed=la.ManagedUpdate(home,'a'*40)
        offer=dict(release='b'*40,releaseDigest=self.sha,releaseSize=len(self.raw))
        self.assertFalse(managed.offer(offer,self.fx.credentials,lambda *a,**kw:b'wrong'))
        self.assertFalse((home/'follow').exists())
        self.assertEqual((home/'status').read_text(),'failed')
        self.assertFalse((home/'requested.json').exists())

class SupervisorTests(unittest.TestCase):
    def test_candidate_commit_or_rollback(self):
        if os.name!='posix':return
        from types import SimpleNamespace
        raw=archive();sha=rel.digest(raw)
        for fails in (False,True):
            with self.subTest(fails=fails),tempfile.TemporaryDirectory() as d:
                h=Path(d)
                def fake_release(commit):
                    p=h/'releases'/commit/'my-ai-cloud';p.mkdir(parents=True,exist_ok=True)
                    (p/'linux_agent.py').write_text("VERSION = '0.5.4'\n")
                    return p.parent
                fake_release('a'*40);ota.save(h/'current.json',dict(current='a'*40,previous=None,pending=False))
                (h/'follow').touch();calls=[]
                def start(args,**kw):
                    revision=kw['env']['MYAICLOUD_REVISION'];calls.append(revision)
                    if len(calls)==1:
                        (h/'ready').touch();(h/'incoming.zip').write_bytes(raw)
                        ota.save(h/'requested.json',dict(commit='b'*40,sha256=sha))
                        code=73
                    elif revision=='b'*40 and fails:code=64
                    else:(h/'ready').touch();code=0
                    return SimpleNamespace(poll=lambda:code,wait=lambda:code)
                with patch('linux_ota.signal.signal'),patch('linux_ota.subprocess.Popen',side_effect=start),patch('linux_ota.verify_stage',side_effect=lambda home,data,commit,digest:fake_release(commit)):
                    self.assertEqual(ota.run(h),0)
                p=json.loads((h/'current.json').read_text())
                self.assertEqual(p['current'],'a'*40 if fails else 'b'*40)
                self.assertFalse(p['pending'])
                self.assertEqual(calls,['a'*40,'b'*40,'a'*40] if fails else ['a'*40,'b'*40])
                self.assertEqual((h/'follow').exists(),not fails)

class BootstrapTests(unittest.TestCase):
    def test_bootstrap_dropin_and_restore_keep_pairing(self):
        if os.name!='posix':return
        import bootstrap_linux_ota as b
        import shutil
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);kit=root/'kit';kit.mkdir();legacy=root/'old/linux_agent.py';legacy.parent.mkdir()
            legacy.write_text("VERSION = '0.5.2'\n")
            profile=root/'state/pairing.json';profile.parent.mkdir();profile.write_bytes(b'fixture-private-pairing');profile.chmod(0o600)
            home=root/'ota';drop=root/'unit.d/70-managed-ota.conf'
            raw=archive(version='0.5.4')
            for name in ('linux_ota.py','linux_release.py'):shutil.copyfile(Path(b.__file__).with_name(name),kit/name)
            (kit/'release.zip').write_bytes(raw)
            (kit/'bootstrap.json').write_text(json.dumps(dict(commit='b'*40,sha256=rel.digest(raw),
                launcher={n:rel.digest((kit/n).read_bytes()) for n in ('linux_ota.py','linux_release.py')})))
            calls=[]
            def ctl(*args):
                calls.append(args)
                if args[0]=='is-enabled':return 'enabled'
                if args[0]=='is-active':return 'active'
                if args[0]=='show':return str(legacy)+' run'
                if args[0]=='start' and drop.exists():(home/'ready').touch()
                return ''
            with patch.multiple(b,HERE=kit,LEGACY=legacy,STATE=profile.parent,HOME=home,DROP=drop),patch.object(b,'systemctl',side_effect=ctl),patch('builtins.input',return_value='IDLE'),patch.object(b,'verify_stage',side_effect=lambda h,r,c,s:ota.verify_stage(h,r,c,s,test=False)):
                b.install()
                self.assertEqual(drop.read_bytes(),b.CONTENT)
                self.assertEqual(profile.read_bytes(),b'fixture-private-pairing')
                self.assertEqual(legacy.read_text(),"VERSION = '0.5.2'\n")
                self.assertTrue((home/'follow').exists())
                b.restore_legacy()
                self.assertFalse(drop.exists())
                self.assertEqual(profile.read_bytes(),b'fixture-private-pairing')
