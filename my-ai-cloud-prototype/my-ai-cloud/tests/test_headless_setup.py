"""Synthetic onboarding tests. No live SSH, Tailscale, sudo or installation."""
import base64
import hashlib
import io
import json
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile
import zlib

import headless_remote as remote
import headless_wizard as wizard
import linux_release
import test_enrollment

ORIGIN='https://demo.test.ts.net'


class HeadlessTests(unittest.TestCase):
    def test_ssh_fixed_target_and_no_credential_in_command(self):
        raw=(wizard.HERE/'headless_remote.py').read_bytes()
        args=wizard.ssh_args('ssh.exe','192.168.1.141','admin',ORIGIN,raw)
        self.assertEqual(args[-3:-1],['admin','192.168.1.141'])
        self.assertIn('StrictHostKeyChecking=ask',args)
        self.assertIn('ForwardAgent=no',args)
        self.assertIn('ClearAllForwardings=yes',args)
        words=shlex.split(args[-1])
        self.assertEqual(words[:4],['python3','-I','-B','-c'])
        self.assertEqual(words[-1],ORIGIN)
        import re
        encoded=re.search(r"b64decode\('([A-Za-z0-9+/=]+)'\)",words[4]).group(1)
        self.assertEqual(zlib.decompress(base64.b64decode(encoded)),raw)
        self.assertLess(len(subprocess_args(args)),28000)
        for bad in ('8.8.8.8','127.0.0.1','example.com','192.168.1.141;echo hi','-oProxyCommand=foo'):
            with self.assertRaises(ValueError):wizard.ssh_args('ssh.exe',bad,'admin',ORIGIN,raw)
        for user in ('root','admin;echo foo','-o','admin@elsewhere'):
            with self.assertRaises(ValueError):wizard.ssh_args('ssh.exe','100.68.217.76',user,ORIGIN,raw)
        with self.assertRaises(ValueError):wizard.ssh_args('ssh.exe','192.168.1.141','admin','https://example.org',raw)

    def test_zip_contains_only_reviewed_wizard_and_public_address(self):
        with zipfile.ZipFile(io.BytesIO(wizard.wizard_archive(ORIGIN))) as z:
            self.assertEqual(set(z.namelist()),{'headless_wizard.py','headless_remote.py','coordinator.json','Start-Headless-Setup.cmd','START-HERE.txt'})
            self.assertEqual(json.loads(z.read('coordinator.json')),{'origin':ORIGIN})
            self.assertEqual(z.read('headless_remote.py'),(wizard.HERE/'headless_remote.py').read_bytes())

    def test_connected_network_no_mutation_and_wrong_tailnet_refused(self):
        with patch.object(remote,'ts_status',return_value=('connected','test.ts.net')),patch.object(remote,'run') as run:
            remote.connect_network(ORIGIN);run.assert_not_called()
        with patch.object(remote,'ts_status',return_value=('connected','wrong.ts.net')),patch.object(remote,'run') as run:
            with self.assertRaises(ValueError):remote.connect_network(ORIGIN)
            run.assert_not_called()

    def test_ts_install_and_signin_requires_consent_and_uses_fixed_command(self):
        with patch.object(remote,'ts_status',return_value=('missing',None)),patch.object(remote,'install_tailscale') as install,patch('builtins.input',return_value='n'):
            with self.assertRaises(ValueError):remote.connect_network(ORIGIN)
            install.assert_not_called()
        with patch.object(remote,'ts_status',side_effect=[('missing',None),('login',None),('connected','test.ts.net')]),patch.object(remote,'install_tailscale') as install,patch.object(remote,'ts_executable',return_value='/usr/bin/tailscale'),patch.object(remote,'run') as run,patch('builtins.input',return_value='y'):
            remote.connect_network(ORIGIN)
            install.assert_called_once()
            run.assert_called_once_with(['sudo','/usr/bin/tailscale','up','--qr','--timeout=5m'],330)

    def test_preexisting_source_or_credentials_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);ota,state,unit=remote.fresh_paths(base)
            state.mkdir(parents=True)
            proof=state/'pairing.json';proof.write_text('existing')
            with self.assertRaises(ValueError):remote.fresh_paths(base)
            self.assertEqual(proof.read_text(),'existing')

    def test_extract_valid_archive_and_reject_path_traversal(self):
        files={n:b'# fixture\n' for n in linux_release.REQUIRED}
        files['my-ai-cloud/linux_agent.py']=b'VERSION="0.5.8"\n'
        commit='a'*40;raw=linux_release.make_archive(commit,files)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.assertEqual(remote.extract_checked(raw,commit,root),'0.5.8')
            self.assertEqual((root/'my-ai-cloud/linux_agent.py').read_bytes(),files['my-ai-cloud/linux_agent.py'])
            bad=io.BytesIO(raw)
            with zipfile.ZipFile(bad,'a') as z:z.writestr('../escape.py','bad')
            with self.assertRaises(ValueError):remote.extract_checked(bad.getvalue(),commit,root)
            self.assertFalse((root.parent/'escape.py').exists())


def subprocess_args(args):
    import subprocess
    return subprocess.list2cmdline(args)


class BootstrapEndpointTests(unittest.TestCase):
    def setUp(self):
        self.f=test_enrollment.EnrollmentTests()
        self.addCleanup(self.f.doCleanups);self.f.setUp();self.f.workspace_verifier()

    def test_bootstrap_pin_download_does_not_enroll_or_reveal_state(self):
        f=self.f.f
        data=dict(action='linux-bootstrap',version='qwen-pull/1',pin='1234')
        self.assertEqual(f.request('/api/worker',data)[0],409)
        raw=b'approved test release';commit='a'*40;sha=hashlib.sha256(raw).hexdigest()
        f.server.paired.release=commit
        f.server.paired.linux_bundle=dict(commit=commit,raw=raw,sha256=sha)
        self.assertEqual(f.request('/api/worker',dict(data,pin='9999'))[0],401)
        self.assertEqual(f.request('/api/worker',dict(data,extra=True))[0],400)
        self.assertEqual(f.request('/api/worker',data,{'Origin':'https://wrong.test'})[0],403)
        status,_,body=f.request('/api/worker',data)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body),dict(commit=commit,sha256=sha,size=len(raw),archive=base64.b64encode(raw).decode()))
        self.assertFalse(f.server.paired.workers)
        f.server.pin_mode=False
        self.assertEqual(f.request('/api/worker',data)[0],403)

    def test_wizard_download_requires_session_and_csrf(self):
        f=self.f.f
        self.assertEqual(f.request('/api/cloud/headless-wizard',{})[0],401)
        self.assertEqual(f.request('/api/cloud/headless-wizard',{},dict(f.auth,Origin='https://wrong.test'))[0],403)
        self.assertEqual(f.request('/api/cloud/headless-wizard',{},dict(f.auth,**{'X-FlashHook-CSRF':'bad'}))[0],403)
        status,h,raw=f.request('/api/cloud/headless-wizard',{},f.auth)
        self.assertEqual(status,200)
        self.assertEqual(h['Content-Type'],'application/zip')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:self.assertEqual(json.loads(z.read('coordinator.json')),{'origin':f.server.origin})
