"""Synthetic owner session and worker connection over the existing loopback test transport."""
from concurrent.futures import ThreadPoolExecutor
import unittest
import json
from types import SimpleNamespace
from unittest.mock import Mock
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
