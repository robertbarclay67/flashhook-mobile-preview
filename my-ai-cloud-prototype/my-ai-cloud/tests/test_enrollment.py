"""Synthetic owner session and worker connection over the existing loopback test transport."""
from concurrent.futures import ThreadPoolExecutor
import unittest
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
import discovery
import test_outbound
from common import Problem


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.f=f=test_outbound.OutboundTests()
        self.addCleanup(f.doCleanups);f.setUp()
        self.enable()

    def enable(self):
        f=self.f
        def verify(value):
            if value!='1234':raise Problem(403,'Invalid code')
        f.server.pin_mode=True
        f.server.control=SimpleNamespace(verify_desktop_pin=verify,info=lambda:{})
        f.server.link_status=lambda:dict(transport='tailscale',state='connected')
        self.invite=dict(action='invite',pin='1234',name='Laptop',scopes=['inventory'])

    def issue(self,scopes):
        result=self.f.ui('enrollment',**dict(self.invite,scopes=scopes))
        self.assertEqual(result['expiresIn'],300)
        return result['code']

    def pair(self,scopes):
        f=self.f
        code=self.issue(scopes)
        result=f.agent('pair',name='LAPTOP',code=code)
        self.assertEqual(result['scopes'],sorted(scopes))
        f.nid,f.token=result['id'],result['token']
        return code

    def workspace_request(self,name='PIN-HOST',pin='1234',headers=None,expected=200,**extra):
        status,_,raw=self.f.request('/api/worker',dict(action='pair-workspace-pin',
            version='qwen-pull/1',name=name,pin=pin,**extra),headers)
        self.assertEqual(status,expected,raw)
        return json.loads(raw)

    def workspace_verifier(self):
        import hashlib
        server=self.f.server
        server.passhash=hashlib.scrypt(b'1234',salt=server.salt,n=16384,r=8,p=1)
        server.attempts=[]

    def test_workspace_pin_pairs_multiple_devices_without_invitation(self):
        self.workspace_verifier()
        f=self.f
        self.assertIsNone(f.server.paired.code)
        first=self.workspace_request('PIN-PI')
        second=self.workspace_request('PIN-BC250')
        self.assertTrue(first['scanInventory'])
        self.assertEqual(first['scopes'],['inventory','qwen','studio'])
        self.assertRegex(first['token'],'^[a-f0-9]{64}$')
        self.assertNotEqual(first['token'],second['token'])
        self.assertNotEqual(first['id'],second['id'])
        self.assertIsNone(f.server.paired.code)
        self.workspace_request('pin-pi',expected=409)
        f.nid,f.token=first['id'],first['token']
        f.agent('poll',ready=False)
        self.assertNotEqual(f.ui('snapshot')['devices'][first['id']]['status'],'Ready')
        with f.store.connection() as db:
            rows=db.execute('SELECT digest FROM private_agents').fetchall()
        import hashlib
        self.assertIn((hashlib.sha256(first['token'].encode()).hexdigest(),),rows)
        self.assertNotIn((first['token'],),rows)

    def test_workspace_pin_shares_unlock_attempt_budget(self):
        self.workspace_verifier()
        f=self.f
        for _ in range(4):
            self.workspace_request(pin='9999',expected=401)
        _,h,raw=f.request('/api/session')
        auth={'Cookie':h['Set-Cookie'].split(';')[0],'X-FlashHook-CSRF':json.loads(raw)['csrf']}
        self.assertEqual(f.request('/api/unlock',{'passphrase':'9999'},auth)[0],401)
        self.workspace_request(expected=429)
        self.assertEqual(f.request('/api/unlock',{'passphrase':'1234'},auth)[0],429)
        self.assertFalse(f.server.paired.workers)
        f.server.attempts=[t-901 for t in f.server.attempts]
        self.workspace_request()
        self.assertEqual(f.server.attempts,[])

    def test_workspace_pin_boundary_and_exact_schema(self):
        self.workspace_verifier()
        f=self.f
        self.workspace_request(headers={'Origin':'https://wrong.test'},expected=403)
        self.workspace_request(headers=f.auth,expected=403)
        self.workspace_request(headers={'Authorization':'Bearer '+'a'*64},expected=400)
        self.workspace_request(pin='123456',expected=400)
        self.workspace_request(name='bad/name',expected=400)
        self.workspace_request(scopes=['admin'],expected=400)
        f.server.pin_mode=False
        self.workspace_request(expected=403)
        f.server.pin_mode=True
        control=f.server.control;f.server.control=None
        self.workspace_request(expected=403)
        f.server.control=control
        self.assertFalse(f.server.paired.workers)

    def test_windows_agent_uses_workspace_pin_and_stores_only_credential(self):
        import laptop
        from pathlib import Path
        from threading import Event
        from tempfile import TemporaryDirectory
        self.workspace_verifier()
        f=self.f
        stop=Event();stop.set()
        with TemporaryDirectory() as folder:
            root=Path(folder)
            def pair_post(origin,action,**data):
                self.assertEqual(action,'pair-workspace-pin')
                self.assertEqual(data['pin'],'1234')
                return self.workspace_request(data['name'],data['pin'])
            # Synthetic DPAPI stand-in; verify the input without Windows calls.
            with patch.object(laptop,'post',side_effect=pair_post) as sent, \
                 patch.object(laptop,'protect',side_effect=lambda data,*args:data), \
                 patch.object(laptop.socket,'gethostname',return_value='Windows-PIN-Test'), \
                 patch.object(laptop,'Worker'):
                laptop.share(root,'https://demo.test.ts.net','1234',stop,Mock())
                profile=json.loads((root/'pair.dpapi').read_bytes())
                self.assertEqual(set(profile),{'id','token','origin','scopes'})
                self.assertRegex(profile['token'],'^[a-f0-9]{64}$')
                self.assertEqual(sent.call_count,1)

    def test_scan_invitation_uses_reported_hostname_and_rename(self):
        f=self.f
        f.ui('enrollment',403,action='invite-scan',pin='2222')
        f.ui('enrollment',400,action='invite-scan',pin='1234',name='LAPTOP')
        invite=f.ui('enrollment',action='invite-scan',pin='1234')
        self.assertEqual(invite['expiresIn'],300)
        result=f.agent('pair',name='DESKTOP-NEW123',code=invite['code'])
        self.assertTrue(result['scanInventory'])
        self.assertEqual(result['scopes'],['inventory','qwen','studio'])
        f.nid,f.token=result['id'],result['token']
        f.agent('pair',403,name='Unrelated',code=invite['code'])
        self.assertEqual(f.ui('snapshot')['network']['members'][0]['hostname'],'DESKTOP-NEW123')
        f.ui('pairing',action='rename',id=f.nid,name='LAPTOP')
        member=f.ui('snapshot')['network']['members'][0]
        self.assertEqual((member['hostname'],member['label']),('DESKTOP-NEW123','LAPTOP'))
        f.agent('poll',ready=False,inventory=discovery.fixture('laptop'))
        self.assertEqual(f.ui('inventory-refresh',node=f.nid),{'queued':True})
        self.assertTrue(f.agent('poll',ready=False).get('rescan'))
        self.assertNotIn('rescan',f.agent('poll',ready=False))
        # Discovery alone must not mark Qwen ready.
        self.assertNotEqual(f.ui('snapshot')['devices'][f.nid]['status'],'Ready')

    def test_rescan_respects_inventory_grants_and_private_session(self):
        f=self.f;self.pair(['qwen'])
        f.agent('poll',ready=True)
        f.ui('inventory-refresh',403,node=f.nid)
        f.ui('inventory-refresh',400,node=f.nid,command='anything')
        self.assertEqual(f.request('/api/cloud/inventory-refresh',{'node':f.nid})[0],401)
        self.assertNotIn('rescan',f.agent('poll',ready=True))

    def test_one_use_usb_ticket(self):
        f=self.f
        f.ui('enrollment',403,action='invite-usb',pin='9999')
        invite=f.ui('enrollment',action='invite-usb',pin='1234')
        self.assertRegex(invite['ticket'],'^[A-F0-9]{64}$')
        self.assertNotIn('code',invite)
        self.assertEqual(invite['expiresIn'],1800)
        r=f.agent('pair',name='USB-PI',code=invite['ticket'])
        self.assertTrue(r['scanInventory'])
        f.agent('pair',403,name='Other',code=invite['ticket'])
        self.assertNotIn(invite['ticket'],json.dumps(f.ui('snapshot')['network']))

    def test_short_pin_and_approved_reconnect(self):
        from reenroll import digest
        f=self.f
        invite=f.ui('enrollment',action='invite-pin',pin='1234')
        self.assertRegex(invite['code'],r'^\d{6}$')
        pair=f.agent('pair',name='MAC-HOST',code=invite['code'])
        f.nid,f.token=pair['id'],pair['token']
        old_id,old_token=f.nid,f.token
        key='a'*64;new='b'*64
        f.agent('poll',ready=True,recoveryId=digest(key))
        f.ui('pairing',action='rename',id=old_id,name='My laptop')
        f.ui('enrollment',action='revoke',id=old_id,pin='1234')
        f.agent('poll',403,ready=True)
        def claim(key=key,candidate=digest(new),expected=200):
            status,_,raw=f.request('/api/worker',dict(version='qwen-pull/1',action='recover',key=key,candidate=candidate))
            self.assertEqual(status,expected,raw)
            return json.loads(raw)
        claim(key='c'*64,expected=403)
        self.assertEqual(claim(),{'pending':True})
        pending=f.ui('snapshot')['network']['pending'][0]
        self.assertEqual(pending['label'],'My laptop')
        self.assertNotIn(key,json.dumps(pending))
        self.assertNotIn(digest(new),json.dumps(pending))
        f.ui('enrollment',403,action='approve-reconnect',request=pending['request'],reuseName=True,pin='9999')
        self.assertEqual(claim(),{'pending':True})
        approved=f.ui('enrollment',action='approve-reconnect',request=pending['request'],reuseName=True,pin='1234')
        self.assertNotEqual(approved['id'],old_id)
        self.assertEqual(claim()['id'],approved['id'])
        # Lost response/restart: same claim returns same new identity.
        f.close();f.launch();f.auth=f.unlock();self.enable()
        self.assertEqual(claim()['id'],approved['id'])
        f.agent('poll',403,ready=True)
        f.nid,f.token=approved['id'],new
        f.agent('poll',ready=False,recoveryId=digest(key))
        self.assertEqual(f.ui('snapshot')['network']['members'][0]['label'],'My laptop')
        claim(expected=403)
        f.ui('enrollment',action='forget',id=f.nid,pin='1234')
        claim(expected=403)
        f.agent('poll',403,ready=True)

    def test_reconnect_scope_and_block(self):
        from reenroll import digest
        f=self.f;self.pair(['inventory'])
        key='d'*64;replacement='e'*64
        f.agent('poll',recoveryId=digest(key))
        f.ui('enrollment',action='revoke',id=f.nid,pin='1234')
        def claim(expected=200):
            status,_,raw=f.request('/api/worker',dict(version='qwen-pull/1',action='recover',key=key,candidate=digest(replacement)))
            self.assertEqual(status,expected,raw)
        claim()
        pending=f.ui('snapshot')['network']['pending'][0]
        self.assertEqual(pending['scopes'],['inventory'])
        f.ui('enrollment',action='block-reconnect',request=pending['request'],pin='1234')
        claim(403)

    def test_requires_owner_csrf_private_and_pin(self):
        f=self.f
        self.assertEqual(f.request('/api/cloud/enrollment',self.invite)[0],401)
        self.assertEqual(f.request('/api/cloud/enrollment',self.invite,dict(f.auth, Origin='https://wrong.test'))[0],403)
        self.assertEqual(f.request('/api/cloud/enrollment',self.invite,{'Cookie':f.auth['Cookie']})[0],403)
        f.ui('enrollment',403,**dict(self.invite,pin='2222'))
        f.server.pin_mode=False
        f.ui('enrollment',403,**self.invite)
        self.assertIsNone(f.server.paired.code)

    def test_rejected_requests_never_create_a_code(self):
        f=self.f
        for bad in [dict(scopes=['admin']),dict(scopes='qwen'),dict(scopes=['studio','studio']),
                    dict(scopes=[{}]),dict(name='Laptop\n'),dict(extra='ignored')]:
            f.ui('enrollment',400,**dict(self.invite,**bad))
            self.assertIsNone(f.server.paired.code)

    def test_bound_single_use_expiry_cancel_and_legacy_collision(self):
        f=self.f
        code=self.issue([])
        f.ui('pairing',409,action='issue')
        f.agent('pair',403,name='Other',code=code)
        f.server.paired.deadline=0
        f.agent('pair',403,name='Laptop',code=code)
        code=self.issue([])
        f.ui('enrollment',action='cancel',pin='1234')
        f.agent('pair',403,name='Laptop',code=code)
        code=self.pair([])
        f.agent('pair',403,name='Laptop',code=code)
        f.ui('enrollment',409,**self.invite)

    def test_parallel_invite_has_one_winner(self):
        f=self.f
        code=self.issue(['qwen'])
        def redeem(i):
            try:return f.server.paired.pair(dict(code=code,name='Laptop'))['id']
            except Problem:return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(bool(x) for x in pool.map(redeem,range(16))),1)
        self.assertEqual(len(f.server.paired.workers),1)

    def test_report_does_not_authorize_tasks_or_disclose_secret(self):
        f=self.f;code=self.pair(['inventory'])
        f.agent('poll',ready=True,inventory=discovery.fixture('laptop'),studio={'ready':True})
        network=f.ui('snapshot')['network']
        self.assertNotIn(code,json.dumps(network))
        self.assertNotIn(f.token,json.dumps(network))
        self.assertEqual(network['members'][0]['scopes'],['inventory'])
        self.assertFalse(f.ui('snapshot')['devices'][f.nid]['inventory']['tools']['qwen']['shared'])
        self.assertIsNone(f.ui('nodes')['split'])
        f.server.paired.slicing=Mock()
        f.agent('poll',ready=True,studio={'ready':True})
        f.server.paired.slicing.poll.assert_not_called()
        f.agent('slice-download',403)
        f.server.paired.slicing.request.assert_not_called()

    def test_reconnect_and_revoke_persistent_restricted_without_legacy_route(self):
        f=self.f;self.pair(['qwen'])
        with f.store.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM paired_qwen').fetchone()[0],0)
        f.close();f.launch();f.auth=f.unlock();self.enable()
        f.agent('poll',ready=True,inventory=discovery.fixture('laptop'))
        self.assertEqual(f.ui('nodes')['split']['textNode'],f.nid)
        self.assertIsNone(f.ui('snapshot')['devices'][f.nid]['inventory'])
        f.ui('pairing',403,id=f.nid,action='revoke')
        f.ui('enrollment',403,id=f.nid,action='revoke',pin='2222')
        f.ui('enrollment',id=f.nid,action='revoke',pin='1234')
        f.agent('poll',403,ready=True)
        self.assertEqual(f.ui('snapshot')['network']['members'],[])
        f.close();f.launch()
        f.agent('poll',403,ready=True)

    def test_network_status_never_guarantees_an_agent_heartbeat(self):
        f=self.f;self.pair(['qwen'])
        snap=f.ui('snapshot')
        self.assertEqual(snap['devices'][f.nid]['status'],'Offline')
        self.assertEqual(snap['network']['state'],'connected')
        f.server.link_status=lambda:dict(transport='tailscale',state='unknown')
        f.agent('poll',ready=True)
        self.assertEqual(f.ui('snapshot')['devices'][f.nid]['status'],'Ready')

    def test_legacy_reconnect_after_new_enrollment(self):
        f=self.f;f.pair()
        self.assertTrue(f.ui('snapshot')['network']['members'][0]['legacy'])
        f.ui('enrollment',id=f.nid,action='revoke',pin='1234')
        f.agent('poll',403,ready=True)

    def test_tailscale_discovery_separate_owner_pin_no_enrollment(self):
        f=self.f
        result=dict(state='connected',peers=[dict(name='Tablet',platform='android',address='100.64.0.5',online=True)],truncated=False)
        with patch('private_link.discover',return_value=result) as lookup:
            self.assertEqual(f.request('/api/cloud/tailscale-discovery',{'pin':'1234'})[0],401)
            f.ui('tailscale-discovery',403,pin='2222')
            f.ui('tailscale-discovery',400,pin='1234',command='anything')
            lookup.assert_not_called()
            self.assertEqual(f.ui('tailscale-discovery',pin='1234'),result)
            lookup.assert_called_once_with()
            snapshot=f.ui('snapshot')
            self.assertNotIn('100.64.0.5',json.dumps(snapshot))
            self.assertFalse(snapshot['network']['members'])
            self.assertEqual(len(snapshot['nodes']),1)
            f.server.pin_mode=False
            f.ui('tailscale-discovery',403,pin='1234')
