import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import maintenance as m
import worker_launcher as launcher


class ReleaseChecks(unittest.TestCase):
    def test_local_channel_requires_forward_pinned_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            repo=base/'repository'
            def git(*args):return m.git(*args,cwd=repo)
            repo.mkdir()
            git('init','-q','-b','releases/my-ai-cloud-managed')
            git('config','user.name','fixture')
            git('config','user.email','fixture@example.invalid')
            app=repo/'my-ai-cloud-prototype'/'my-ai-cloud'
            app.mkdir(parents=True)
            for path in ['laptop.py','maintenance.py','worker_launcher.py']:
                (app/path).write_text('# fixture')
            git('add','.')
            git('commit','-qm','old')
            old=git('rev-parse','HEAD')
            git('config','uploadpack.allowFilter','true')
            (app/'laptop.py').write_text('# new revision')
            git('commit','-am','new','-q')
            new=git('rev-parse','HEAD')
            with patch.object(m,'REPO',str(repo)):
                self.assertIsNone(m.available(base,new))
                self.assertEqual(m.available(base,old),new)
                with self.assertRaises(ValueError):m.stage(base,'0'*40,old,worker=True)
                actual=subprocess.run
                def simulate(cmd,**kw):
                    if cmd[0]=='git':
                        if cmd[1]=='fetch':
                            self.assertFalse(any(x.startswith('--filter') for x in cmd))
                        if cmd[1]=='restore':
                            import os
                            kw['env']=dict(kw['env'],GIT_NO_LAZY_FETCH='1')
                        return actual(cmd,**kw)
                    self.assertEqual((kw['cwd']/'laptop.py').read_text(),'# new revision')
                    return subprocess.CompletedProcess(cmd,0,stderr=b'Ran 1 test\nOK')
                with patch.object(m.subprocess,'run',side_effect=simulate):
                    self.assertTrue(Path(m.stage(base,new,old,worker=True)).exists())
                git('reset','--soft',old)
                with self.assertRaises(m.Problem):m.available(base,new)

    def test_worker_failure_restores_previous_without_losing_pairing(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'pair.dpapi').write_bytes(b'fixture')
            (home/'follow-releases').touch()
            m.write(home/'worker.json',dict(package='worker1',commit='a'*40))
            calls=[]
            def launch(cmd,cwd,env):
                calls.append(env['FLASHHOOK_WORKER_REVISION'])
                if len(calls)==1:
                    (home/'worker-ready').touch()
                    (home/'requested.txt').write_text('b'*40)
                    return SimpleNamespace(returncode=73)
                return SimpleNamespace(returncode=1 if len(calls)==2 else 0)
            with patch.object(launcher,'stage',return_value='worker2'),patch.object(launcher.subprocess,'run',side_effect=launch):
                self.assertEqual(launcher.run(home),0)
            self.assertEqual(calls,['a'*40,'b'*40,'a'*40])
            self.assertEqual((home/'pair.dpapi').read_bytes(),b'fixture')
            self.assertFalse((home/'follow-releases').exists())
