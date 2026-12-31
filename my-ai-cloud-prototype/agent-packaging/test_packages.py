"""Tests run against a committed source tree, without accessing real device state."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import onboard
import package_agents


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.temp.name)
        cls.repo=Path(__file__).resolve().parents[2]
        cls.idx=package_agents.build(cls.repo,'HEAD',cls.base/'one')
        cls.pkg={}
        for entry in cls.idx['packages']:
            path=cls.base/'one'/entry['filename']
            with ZipFile(path) as z:
                assert z.testzip() is None
                z.extractall(cls.base/'extracted')
            cls.pkg[entry['platform'],entry['arch']]=cls.base/'extracted'/path.stem

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_reproducible_archives(self):
        other=package_agents.build(self.repo,'HEAD',self.base/'two')
        self.assertEqual(other,self.idx)
        for entry in self.idx['packages']:
            p=self.base/'one'/entry['filename']
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),entry['sha256'])

    def test_all_variants_verified_and_no_private_state(self):
        self.assertEqual(len(self.pkg),3)
        for (osname,arch),root in self.pkg.items():
            m=onboard.verified(root)
            self.assertEqual((m['platform'],m['arch']),(osname,arch))
            self.assertEqual(m['sourceCommit'],self.idx['sourceCommit'])
            self.assertIn('my-ai-cloud/linux_agent.py',m['files'])
            self.assertIn('my-ai-cloud/laptop.py',m['files'])
            self.assertNotIn('my-ai-cloud/config.local.json',m['files'])
            self.assertFalse(any(p.endswith(('.sqlite3','.dpapi','.pyc')) or 'pairing.json' in p for p in m['files']))

    def test_tampered_file_or_unexpected_file_rejected(self):
        root=self.pkg['linux','x86_64']
        p=root/'START-HERE.md';raw=p.read_bytes()
        try:
            p.write_bytes(raw+b'changed')
            with self.assertRaises(ValueError):onboard.verified(root)
        finally:p.write_bytes(raw)
        extra=root/'credential.txt'
        try:
            extra.write_text('fixture')
            with self.assertRaises(ValueError):onboard.verified(root)
        finally:extra.unlink()

    def test_install_and_no_overwrite(self):
        root=self.pkg['linux','x86_64'];m=onboard.verified(root)
        dest=self.base/'fake-install';state=self.base/'fake-state'
        onboard.install(root,m,dest,state)
        self.assertEqual(onboard.verified(dest),m)
        with self.assertRaises(ValueError):onboard.install(root,m,dest,state)
        state.mkdir();(state/'pairing.json').write_text('preserve')
        with self.assertRaises(ValueError):onboard.install(root,m,self.base/'new-dest',state)
        self.assertEqual((state/'pairing.json').read_text(),'preserve')

    def test_windows_managed_pointer_uses_commit_without_credentials(self):
        root=self.pkg['win32','x86_64'];m=onboard.verified(root)
        dest=self.base/'windows-install';state=self.base/'windows-state'
        onboard.install(root,m,dest,state)
        pointer=json.loads((state/'worker.json').read_text())
        self.assertEqual(pointer,dict(package=str(dest.resolve()),commit=m['sourceCommit']))
        self.assertFalse((state/'pair.dpapi').exists())

    def test_wrong_platform_cannot_install(self):
        m=onboard.verified(self.pkg['linux','aarch64'])
        with patch('onboard.platform.machine',return_value='x86_64'),patch('onboard.sys.platform','linux'),patch('onboard.os.getuid',return_value=1000,create=True):
            status=onboard.diagnostic(m)
        self.assertFalse(status['matchingPackage'])
        self.assertFalse(status['readyToInstall'])

    def test_mac_hints_opt_in_physical_only(self):
        root=self.base/'net'
        for name,addr,physical in [('eth0','dc:a6:32:01:02:03',True),('eth1','02:01:02:03:04:05',True),
                                  ('lo','00:00:00:00:00:00',False),('vpn','02:00:00:00:00:99',False),
                                  ('bad','ff:ff:ff:ff:ff:ff',True)]:
            d=root/name;d.mkdir(parents=True)
            (d/'address').write_text(addr)
            if physical:(d/'device').mkdir()
        with patch('onboard.sys.platform','linux'):
            result=onboard.identity_hints(root)
        self.assertEqual(result,[{'mac':'dc:a6:32:01:02:03','locallyAdministered':False},
                                 {'mac':'02:01:02:03:04:05','locallyAdministered':True}])

    def test_readonly_cli(self):
        root=self.pkg['linux','x86_64']
        p=subprocess.run(['python','-I','-B',str(root/'onboard.py'),'--check'],capture_output=True,text=True)
        self.assertIn(p.returncode,(0,2))
        self.assertEqual(json.loads(p.stdout)['networkAuthorized'],'not checked')
        self.assertNotIn('physicalMacHints',json.loads(p.stdout))


if __name__=='__main__':
    unittest.main()
