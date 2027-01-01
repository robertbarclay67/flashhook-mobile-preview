"""Control/display clients never enter the worker directory or inherit auth."""
import json
import time
import unittest
from types import SimpleNamespace

import test_outbound
from common import Problem
from interface_devices import Interfaces

class InterfaceDeviceTests(unittest.TestCase):
    def setUp(self):
        self.f=f=test_outbound.OutboundTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.server.pin_mode=True
        def verify(pin):
            if pin!='1234':raise Problem(403,'Wrong PIN')
        f.server.control=SimpleNamespace(verify_desktop_pin=verify,info=lambda:{})
        f.server.interfaces=Interfaces(f.cloud)
        self.key='a'*64
        self.reg=dict(action='register',key=self.key,label='Phone',kind='phone',platform='android',pin='1234')
    def test_register_presence_persistence_and_forget(self):
        f=self.f
        node=f.ui('interface-device',**self.reg)['id']
        # Lost registration response can be retried idempotently.
        self.assertEqual(f.ui('interface-device',**self.reg)['id'],node)
        snap=f.ui('snapshot',interfaceKey=self.key)
        self.assertEqual(snap['interfaces']['current'],node)
        self.assertEqual(snap['interfaces']['devices'],[dict(id=node,label='Phone',kind='phone',platform='android',
                                                           role='interface',visualInterface=True,online=True,coordination='workspace-client',
                                                           hardwareShared=False,browserHardware=None,nativeAgent=False)])
        self.assertEqual(len(snap['nodes']),1)
        self.assertNotIn(node,snap['devices'])
        self.assertNotIn(self.key,json.dumps(snap))
        self.assertIsNone(f.ui('snapshot')['interfaces']['current'])
        f.server.interfaces.active[node]=time.monotonic()-46
        self.assertFalse(f.ui('snapshot')['interfaces']['devices'][0]['online'])
        self.assertTrue(f.ui('snapshot',interfaceKey=self.key)['interfaces']['devices'][0]['online'])
        f.server.interfaces=Interfaces(f.cloud)
        self.assertFalse(f.ui('snapshot')['interfaces']['devices'][0]['online'])
        f.ui('interface-device',action='rename',id=node,label='Bob phone',pin='1234')
        self.assertEqual(f.ui('snapshot')['interfaces']['devices'][0]['label'],'Bob phone')
        f.ui('interface-device',action='forget',id=node,pin='1234')
        self.assertEqual(f.ui('snapshot',interfaceKey=self.key)['interfaces'],dict(devices=[],current=None))
    def test_permission_and_schema_boundaries(self):
        f=self.f
        self.assertEqual(f.request('/api/cloud/interface-device',self.reg)[0],401)
        self.assertEqual(f.request('/api/cloud/interface-device',self.reg,dict(f.auth,Origin='https://other.test'))[0],403)
        f.ui('interface-device',403,**dict(self.reg,pin='2222'))
        f.ui('interface-device',400,**dict(self.reg,kind='worker'))
        f.ui('interface-device',400,**dict(self.reg,key='bad'))
        f.ui('interface-device',400,**dict(self.reg,command='anything'))
        f.ui('interface-device',409,**dict(self.reg,label='DAMIEN'))
        node=f.ui('interface-device',**self.reg)['id']
        f.ui('interface-device',409,**dict(self.reg,key='b'*64,label='phone'))
        f.ui('interface-device',403,action='forget',id=node,pin='2345')
        self.assertIsNone(f.ui('snapshot',interfaceKey='b'*64)['interfaces']['current'])
        # No pairing bearer or scheduler node is created.
        self.assertNotIn(node,f.server.paired.workers)
        self.assertNotIn(node,f.cloud.clients)
        f.ui('inventory-refresh',404,node=node)
        f.server.pin_mode=False
        f.ui('interface-device',403,**self.reg)

    def test_browser_hardware_requires_consent_and_never_grants_execution(self):
        f=self.f
        node=f.ui('interface-device',**self.reg)['id']
        report=dict(threads=8,memoryGiB=4,screenW=390,screenH=844,touchPoints=5,
                    features=dict(wasm=True,webgpu=False,shareSheet=True,remoteShell=True),
                    appList=['private app'],gpu='unverified')
        def send(key=self.key):
            return f.ui('snapshot',interfaceKey=key,interfaceReport=report)['interfaces']['devices'][0]
        self.assertIsNone(send()['browserHardware'])
        change=dict(action='sharing',id=node,key=self.key,hardware=True,pin='1234')
        f.ui('interface-device',403,**dict(change,key='b'*64))
        f.ui('interface-device',400,**dict(change,hardware='true'))
        f.ui('interface-device',**change)
        self.assertIsNone(send('b'*64)['browserHardware'])
        d=send()
        self.assertTrue(d['hardwareShared'])
        self.assertFalse(d['nativeAgent'])
        self.assertEqual(d['browserHardware'],dict(threads=8,memoryGiB=4,screenW=390,screenH=844,touchPoints=5,
                                                features=dict(wasm=True,webgpu=False,shareSheet=True)))
        self.assertNotIn(node,f.cloud.clients)
        f.server.interfaces.reports[node]=(time.monotonic()-46,d['browserHardware'])
        self.assertIsNone(f.ui('snapshot')['interfaces']['devices'][0]['browserHardware'])
        f.server.interfaces=Interfaces(f.cloud)
        self.assertTrue(send()['hardwareShared'])
        f.ui('interface-device',**dict(change,key='',hardware=False))
        self.assertFalse(send()['hardwareShared'])
        self.assertIsNone(send()['browserHardware'])

    def test_browser_hardware_bounds(self):
        from interface_devices import browser_report
        self.assertEqual(browser_report(dict(threads=True,memoryGiB=999,screenW=-2,screenH=844,
                                           touchPoints=100,features=dict(wasm=1,webgpu=True))),
                         dict(screenH=844,features=dict(webgpu=True)))
        self.assertIsNone(browser_report('not an object'))
