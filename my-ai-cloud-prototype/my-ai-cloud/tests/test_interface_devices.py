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
                                                           role='interface',visualInterface=True,online=True)])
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
