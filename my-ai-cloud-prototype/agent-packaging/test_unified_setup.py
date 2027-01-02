import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import unified_setup as u

ORIGIN='https://damien.tailnet.ts.net'
KEY='tskey-auth-'+'a'*35

class UnifiedSetupTests(unittest.TestCase):
    def test_ticket_requires_exact_schema_expiry_and_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'setup.json'
            good=dict(schema=1,origin=ORIGIN,authKey=KEY,expiresAt=200)
            p.write_text(json.dumps(good))
            self.assertEqual(u.ticket_read(p,100),good)
            for changes in ({'expiresAt':100},{'expiresAt':3801},{'origin':'http://damien.tailnet.ts.net'},
                            {'authKey':'invalid'},{'pin':'1234'}):
                p.write_text(json.dumps(dict(good,**changes)))
                with self.assertRaises(u.SetupError):u.ticket_read(p,100)

    def test_peer_discovery_scope(self):
        d={'Peer':{str(i):{'DNSName':host,'Online':online} for i,(host,online) in enumerate([
            ('damien.tailnet.ts.net.',True),('other.untrusted.ts.net.',True),
            ('offline.tailnet.ts.net.',False),('laptop.tailnet.ts.net.',True)])}}
        with patch.object(u,'probe',side_effect=lambda o:o==ORIGIN) as probe:
            self.assertEqual(u.discover(d,'tailnet.ts.net'),[ORIGIN])
            self.assertEqual({c.args[0] for c in probe.call_args_list},
                {ORIGIN,'https://laptop.tailnet.ts.net'})

    def test_oauth_key_scoped_single_use(self):
        with patch.object(u,'api_json',side_effect=[{'access_token':'access'},{'key':KEY}]) as api:
            self.assertEqual(u.one_time_key('client','secret','tag:agent',False),KEY)
            args=api.call_args_list[1].args
            self.assertEqual(args[0],'https://api.tailscale.com/api/v2/tailnet/-/keys')
            data=json.loads(args[1]);self.assertEqual(data['expirySeconds'],3600)
            self.assertEqual(data['capabilities']['devices']['create'],
                {'reusable':False,'ephemeral':False,'preauthorized':False,'tags':['tag:agent']})
            self.assertEqual(args[2]['Authorization'],'Bearer access')

    def test_existing_wrong_tailnet_not_changed(self):
        with patch.object(u,'ensure_tailscale'),patch.object(u,'status',return_value=({},'other.ts.net')),patch.object(u,'command') as call:
            with self.assertRaises(u.SetupError):u.connect({'origin':ORIGIN,'authKey':KEY})
            call.assert_not_called()

    def test_ticket_key_not_on_argv(self):
        with patch.object(u,'ensure_tailscale'),patch.object(u,'status',side_effect=[
                ({'BackendState':'NeedsLogin'},None),({},'tailnet.ts.net')]),patch.object(u,'tailscale_executable',return_value='tailscale'),patch.object(u,'WIN',True),patch.object(u,'command') as run:
            def check(args,timeout):
                self.assertNotIn(KEY,' '.join(map(str,args)))
                keyfile=Path(args[2].split('file:',1)[1])
                self.assertEqual(keyfile.read_text(),KEY)
                self.keyfile=keyfile
            run.side_effect=check
            self.assertEqual(u.connect({'origin':ORIGIN,'authKey':KEY}),'tailnet.ts.net')
            self.assertFalse(self.keyfile.exists())

    def test_fresh_windows_preserves_state(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(u.os.environ,{'LOCALAPPDATA':d}):
            path=Path(d)/'FlashHookQwen'; path.mkdir(); (path/'existing').write_text('preserve')
            with self.assertRaises(u.SetupError):u.fresh_windows()
            self.assertEqual((path/'existing').read_text(),'preserve')

if __name__=='__main__':unittest.main()
