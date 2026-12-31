import os
import tempfile
import unittest
from pathlib import Path
from recovery_identity import Identity,digest

class IdentityTests(unittest.TestCase):
    def test_retry_persists_candidate_and_no_old_worker_token_transmitted(self):
        # Exercise Windows protected storage using a reversible test-only
        # transform, and the real POSIX file backend on Linux. Neither requires
        # the other platform's APIs or exposes the actual user's credential.
        def protected(raw,decrypt=False):
            return bytes(b ^ 0x5a for b in raw)
        with self.subTest(backend='protected'):
            self.retry(protected)
        if os.name=='posix':
            with self.subTest(backend='posix'):
                self.retry(None)

    def retry(self,protect):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            current=dict(id='pull-'+'1'*20,origin='https://host.lab.ts.net',token='a'*64)
            a=Identity(folder,protect=protect);a.bind(current)
            seen=[]
            def wait(origin,action,**fields):
                self.assertEqual(action,'recover')
                self.assertNotIn(current['token'],str(fields))
                seen.append(fields);return {'pending':True}
            self.assertIsNone(a.request(wait))
            b=Identity(folder,protect=protect);b.bind(current)
            self.assertIsNone(b.request(wait))
            self.assertEqual(seen[0],seen[1])
            def approved(origin,action,**fields):
                self.assertEqual(fields,seen[1])
                return dict(id='pull-'+'2'*20,scopes=['inventory'])
            replacement=b.request(approved)
            self.assertNotEqual(replacement['token'],current['token'])
            self.assertEqual(digest(replacement['token']),seen[1]['candidate'])
            # Crash after profile save, before reconnect identity commit: bind uses same proof.
            c=Identity(folder,protect=protect);c.bind(replacement)
            self.assertEqual(a.proof(),c.proof())
            self.assertIsNone(c.data['candidate'])
            c.forget()
            self.assertFalse(c.file.exists())
