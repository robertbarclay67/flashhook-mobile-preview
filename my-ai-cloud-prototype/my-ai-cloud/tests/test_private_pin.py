import json
import threading
import unittest
from server import CloudServer
from bridge import BridgeServer
import test_cloud

PRIVATE='https://test.example.ts.net'


class PrivatePIN(unittest.TestCase):
    request=test_cloud.HTTPTests.request
    tearDown=test_cloud.HTTPTests.tearDown

    def setUp(self):
        test_cloud.HTTPTests.setUp(self)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.server=CloudServer(0,'0123',self.cloud,private_origin=PRIVATE)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def session(self):
        _,headers,body=self.request('/api/session')
        return {'Cookie':headers['Set-Cookie'].split(';')[0],'X-FlashHook-CSRF':json.loads(body)['csrf']}

    def test_mobile_unlock(self):
        html=self.request('/')[2]
        self.assertIn(b'inputmode="numeric"',html)
        self.assertIn(b'maxlength="4"',html)
        self.assertNotIn(b'0123',html)
        h=self.session()
        data={'passphrase':'0123'}
        self.assertEqual(self.request('/api/unlock',data,dict(h,Origin='https://other.example.ts.net'))[0],403)
        self.assertEqual(self.request('/api/unlock',data,dict(h,**{'X-FlashHook-CSRF':'wrong'}))[0],403)
        self.assertEqual(self.request('/api/unlock',{'passphrase':'123'},h)[0],401)
        status,headers,_=self.request('/api/unlock',data,h)
        self.assertEqual(status,200)
        self.assertIn('Secure',headers['Set-Cookie'])
        self.assertEqual(self.server.attempts,[])

    def test_limit_across_sessions(self):
        for _ in range(5):
            self.assertEqual(self.request('/api/unlock',{'passphrase':'9999'},self.session())[0],401)
        self.server.attempts=[t-120 for t in self.server.attempts]
        h=self.session()
        self.assertEqual(self.request('/api/unlock',{'passphrase':'0123'},h)[0],429)
        self.server.attempts=[t-901 for t in self.server.attempts]
        self.assertEqual(self.request('/api/unlock',{'passphrase':'0123'},h)[0],200)

    def test_private_only(self):
        for phrase,origin in [('1234',None),('1234','https://example.com'),('12ab',PRIVATE),('12345',PRIVATE),('１２３４',PRIVATE)]:
            with self.assertRaises(ValueError):CloudServer(0,phrase,self.cloud,origin)
        with self.assertRaises(ValueError):BridgeServer(0,'1234',private_origin=PRIVATE)
        with CloudServer(0,'long-private-test',self.cloud,PRIVATE) as server:
            self.assertFalse(server.pin_mode)
