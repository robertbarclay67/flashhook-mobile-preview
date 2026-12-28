"""Phone handoff tests. The Studio process, pairing and HTTP client are fakes."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import laptop
from slice_client import StudioShare


class TestPhoneOpen(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name).resolve()
        self.secret=dict(origin='https://demo.example.ts.net', id='laptop-1', token='test-only')
        self.studio=StudioShare(self.folder)
        self.studio.bind(self.secret)
        self.studio.toggle(True)
        self.stop=threading.Event()
        self.send=Mock()
        self.events=[]
        self.serial=0
        self.exe=self.folder/'Studio.exe'
        self.launch=self.enterContext(patch('subprocess.Popen'))
        self.install=self.enterContext(patch('bambu_slice._studio',return_value=self.exe))
        self.detect=self.enterContext(patch('bambu_slice.detect',return_value=dict(
            ready=True,message='Preview',printers=['x1c'])))
        archive=b'Synthetic local archive'
        self.item=dict(id='a'*32,sha256=hashlib.sha256(archive).hexdigest(),mode='ams',
                       batch='c'*32,plate=1,printer='x1c',sizeMm=150)
        self.offer=dict(id=self.item['id'],sha256=self.item['sha256'],request='d'*32)
        self.reply=dict(task=None,approved=[self.item],openPlate=self.offer)
        self.file=self.studio.root/self.item['id']/'plate.gcode.3mf'
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(archive)

    def request(self,reply=None,age=0,expected=False):
        self.send.reset_mock()
        data=self.reply if reply is None else reply
        self.studio.open_from_phone(data,self.studio.capability(),time.monotonic()-age,
                                    self.stop,self.send,self.events.append)
        if expected is None:
            self.send.assert_not_called()
        else:
            self.send.assert_called_once_with('slice-open-result',task=data['openPlate']['id'],
                request=data['openPlate']['request'],opened=expected)
        self.assertEqual('phone',self.events[-1][0])

    def test_both_permissions_scoped_and_cleared(self):
        self.assertFalse(self.studio.capability().get('phoneOpen'))
        self.request()
        self.launch.assert_not_called()
        self.studio.open_for_review(self.item)
        self.launch.assert_called_once()
        self.studio.toggle_phone(True)
        self.assertTrue(self.studio.capability()['phoneOpen'])
        self.studio.bind(dict(self.secret,id='other'))
        self.assertFalse(self.studio.phone.is_set())
        self.assertIsNone(self.studio.capability())
        self.assertRaises(ValueError,self.studio.toggle_phone,True)
        self.studio.bind(self.secret)
        self.assertTrue(self.studio.phone.is_set())
        self.studio.toggle(False)
        self.studio.toggle(True)
        self.assertFalse(self.studio.capability().get('phoneOpen'))
        self.studio.toggle_phone(True)
        self.studio.forget()
        self.assertFalse((self.folder/'allow-phone-open').exists())
        self.studio.bind(self.secret)
        self.assertIsNone(self.studio.capability())
        self.assertFalse(self.studio.phone.is_set())

    def test_once_after_restart_and_lost_ack(self):
        self.studio.toggle_phone(True)
        self.send.side_effect=OSError('synthetic disconnect')
        self.request(expected=True)
        self.assertIn('Could not confirm',self.events[-1][1])
        self.launch.assert_called_once_with([str(self.exe),str(self.file)],cwd=self.exe.parent,shell=False,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.studio=StudioShare(self.folder)
        self.studio.bind(self.secret)
        self.send.side_effect=None
        self.request()
        self.launch.assert_called_once()
        self.request(dict(self.reply,openPlate=dict(self.offer,request='e'*32)),expected=True)
        self.assertEqual(self.launch.call_count,2)

    def test_exact_current_receipt_healthy_idle_and_fresh(self):
        self.studio.toggle_phone(True)
        def check(**changes):
            self.serial+=1
            self.request(dict(self.reply,openPlate=dict(self.offer,request=f'{self.serial:032x}'),**changes))
        for bad in ([],[self.item,self.item],None,[dict(self.item,id='c'*32)],
                    [dict(self.item,sha256='b'*64)],[dict(self.item,mode='send')],
                    [dict(self.item,printer='a1-mini')],[dict(self.item,sizeMm=999)],
                    [{k:v for k,v in self.item.items() if k!='mode'}]):
            check(approved=bad)
        for key in ('task','slice','release'):
            check(**{key:'other work'})
        self.request(age=16)
        self.request()  # Replaying an expired request cannot revive it.
        self.request(dict(self.reply,openPlate=dict(self.offer,request='0'*32)),age=-2)
        self.stop.set()
        check()
        self.launch.assert_not_called()
        self.install.assert_not_called()

    def test_malformed_and_injected_data_not_forwarded(self):
        self.studio.toggle_phone(True)
        for bad in (None,123,{},dict(self.offer,request='../escape'),dict(self.offer,id='A'*32),
                    dict(self.offer,sha256='0'*63),dict(self.offer,url='https://example.invalid/'),
                    dict(self.offer,path='evil.exe'),dict(self.offer,printer='ignored')):
            self.request(dict(self.reply,openPlate=bad),expected=None)
        self.launch.assert_not_called()
        self.install.assert_not_called()

    def test_tamper_pause_or_optout_during_hash_prevents_launch(self):
        self.studio.toggle_phone(True)
        self.file.write_bytes(b'changed')
        self.request()
        self.install.assert_not_called()
        self.file.write_bytes(b'Synthetic local archive')
        for i,action in enumerate((self.stop.set,lambda:self.studio.toggle_phone(False))):
            self.stop.clear()
            self.install.side_effect=lambda:action() or self.exe
            self.request(dict(self.reply,openPlate=dict(self.offer,request=str(i)*32)))
        self.assertEqual(self.install.call_count,2)
        self.launch.assert_not_called()

    def test_recheck_after_digest_and_profile_probe(self):
        self.studio.toggle_phone(True)
        caps=self.studio.capability()
        with patch('slice_client.time.monotonic',side_effect=[102.,116.]):
            self.studio.open_from_phone(self.reply,caps,100.,self.stop,self.send,self.events.append)
        self.install.assert_called_once()
        self.launch.assert_not_called()
        self.assertFalse(self.send.call_args.kwargs['opened'])

    def test_failed_spawn_is_not_retried(self):
        self.studio.toggle_phone(True)
        self.launch.side_effect=OSError('do not echo paths')
        self.request()
        self.assertNotIn('echo paths',self.events[-1][1])
        self.request()
        self.launch.assert_called_once()

    def test_authenticated_poll_and_immediate_result(self):
        self.studio.toggle_phone(True)
        def post(origin,action,credentials=None,**data):
            self.assertEqual(origin,self.secret['origin'])
            if action=='pair':
                return self.secret
            self.assertEqual(credentials,self.secret)
            if action=='poll':
                self.assertTrue(data['studio']['phoneOpen'])
                return self.reply
            self.stop.set()
            self.assertEqual(action,'slice-open-result')
            self.assertEqual(data,dict(task=self.item['id'],request=self.offer['request'],opened=True))
            return {}
        # If a future change skips the acknowledgment, fail promptly instead
        # of waiting for another real polling interval.
        self.stop.wait=Mock(side_effect=lambda _:self.stop.set())
        with patch('laptop.Worker'),patch('laptop.sample',return_value={}), \
                patch('laptop.post',side_effect=post) as send,patch('laptop.protect',return_value=b'fake'):
            laptop.share(self.folder,self.secret['origin'],'one-time',self.stop,self.events.append,studio=self.studio)
        self.assertEqual(send.call_count,3)
        self.assertEqual(send.call_args.args,(self.secret['origin'],'slice-open-result',self.secret))
        self.assertEqual(send.call_args.kwargs,dict(task=self.item['id'],request=self.offer['request'],opened=True))
        self.launch.assert_called_once()
        self.assertTrue(any(isinstance(v,tuple) and v[0]=='phone' for v in self.events))
