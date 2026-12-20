import http.client
import json
import threading
import unittest
from unittest.mock import patch

import test_asset_recovery as fixtures
from bridge import BridgeServer
from server import CloudServer


class PinTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.AssetRecoveryTests('test_terminal_check_refreshes_failure_without_submitting')
        self.fixture.setUp()
        self.origin='https://pin-fixture.tailnet.ts.net'
        self.server=CloudServer(0,'0427',self.fixture.cloud,private_origin=self.origin)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
        self.fixture.tearDown()

    def request(self,method,path,body=None,cookie=None,csrf=None):
        headers={'Host':'pin-fixture.tailnet.ts.net','Origin':self.origin}
        if body is not None:headers['Content-Type']='application/json'
        if cookie:headers['Cookie']=cookie
        if csrf:headers['X-FlashHook-CSRF']=csrf
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        try:
            connection.request(method,path,json.dumps(body) if body is not None else None,headers)
            response=connection.getresponse();status=response.status;set_cookie=response.getheader('Set-Cookie')
            return status,json.loads(response.read()),set_cookie
        finally:connection.close()

    def unlock(self,pin):
        status,session,cookie=self.request('GET','/api/session')
        self.assertEqual(status,200)
        self.assertEqual(session['unlockMode'],'pin')
        self.assertIn('Secure',cookie);self.assertIn('HttpOnly',cookie)
        return self.request('POST','/api/unlock',{'passphrase':pin},cookie.split(';')[0],session['csrf'])

    def test_leading_zero_pin_unlocks_and_rotates_private_session(self):
        status,result,cookie=self.unlock('0427')
        self.assertEqual(status,200);self.assertTrue(result['authorized'])
        status,snapshot,_=self.request('POST','/api/cloud/snapshot',{},cookie.split(';')[0],result['csrf'])
        self.assertEqual(status,200);self.assertEqual(snapshot['workflows'],[])
        self.assertNotIn('passphrase',result)

    def test_pin_requires_exactly_four_ascii_digits(self):
        for value in ('123','abcd','١٢٣٤'):
            self.assertEqual(self.unlock(value)[0],400)
        self.assertEqual(self.unlock('0427')[0],200)
        with self.assertRaises(ValueError):BridgeServer(0,'0427')
        with self.assertRaises(ValueError):CloudServer(0,'abcd',self.fixture.cloud)

    def test_five_bad_pins_lock_all_sessions_for_ten_minutes(self):
        for _ in range(4):self.assertEqual(self.unlock('9999')[0],401)
        self.assertEqual(self.unlock('9999')[0],429)
        self.assertEqual(self.unlock('0427')[0],429,'A new session must not bypass the lockout')
        with patch('bridge.time.monotonic',return_value=self.server.pin_locked_until+1):
            self.assertEqual(self.unlock('0427')[0],200)


if __name__=='__main__':unittest.main()
