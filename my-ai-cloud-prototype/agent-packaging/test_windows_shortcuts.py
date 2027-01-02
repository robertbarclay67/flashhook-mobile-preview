import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

import windows_open as opening
import windows_shortcuts as shortcuts
import unified_setup as setup

class WindowsLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.home=self.base/'FlashHookQwen'
        self.home.mkdir()
        self.app=self.base/'old-current-release'/'my-ai-cloud'
        self.app.mkdir(parents=True)
        for n in ('worker_launcher.py','laptop.py'):
            (self.app/n).touch()
        self.pointer=self.home/'worker.json'
        self.pointer.write_text(json.dumps({'package':str(self.app.parent),'commit':'a'*40}))
        (self.home/'pair.dpapi').write_bytes(b'fixture-pair-credential')
        (self.home/'agent-settings.json').write_bytes(b'fixture-settings')
        (self.home/'MyAICloudAgent.pyw').write_bytes(b'fixture-startup-entry')
        self.python=self.base/'Python312'/'python.exe'
        self.python.parent.mkdir()
        self.python.touch()
        self.pythonw=self.python.with_name('pythonw.exe')
        self.pythonw.touch()

    def snapshot(self):
        return {p.name:p.read_bytes() for p in self.home.iterdir() if p.name!='MyAICloudOpen.pyw'}

    def test_repair_preserves_existing_pairing_and_current_revision(self):
        before=self.snapshot()
        with patch.object(shortcuts,'shortcut_links') as links,patch.object(shortcuts.subprocess,'Popen') as start:
            self.assertTrue(shortcuts.repair_and_launch(self.home,self.python))
            links.assert_called_once()
            launcher=self.home/'MyAICloudOpen.pyw'
            self.assertEqual(launcher.read_bytes(),shortcuts.SOURCE.read_bytes())
            self.assertEqual(start.call_args.args[0],[str(self.pythonw),'-I','-B',str(launcher)])
            self.assertEqual(start.call_args.kwargs['creationflags'],getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.assertEqual(self.snapshot(),before)

    def test_launcher_uses_current_pointer_instead_of_repair_release(self):
        with patch.object(opening.subprocess,'Popen') as start:
            opening.launch(self.home,self.pythonw)
            self.assertEqual(start.call_args.args[0],
                [str(self.python),'-E','-s','-B',str(self.app/'worker_launcher.py')])
            self.assertEqual(start.call_args.kwargs['env']['FLASHHOOK_SIGNIN'],'0')
        another=self.base/'updated-release'/'my-ai-cloud'
        another.mkdir(parents=True)
        for n in ('worker_launcher.py','laptop.py'):(another/n).touch()
        self.pointer.write_text(json.dumps({'package':str(another.parent),'commit':'b'*40}))
        self.assertEqual(opening.active_app(self.home),another)

    def test_link_generation_uses_fixed_script_and_known_folders(self):
        launcher=shortcuts.install_launcher(self.home)
        with patch.dict(os.environ,{'SystemRoot':'C:/Windows'}),patch.object(shortcuts.subprocess,'run') as run:
            shortcuts.shortcut_links(self.home,launcher,self.python)
        args=run.call_args.args[0]
        kw=run.call_args.kwargs
        self.assertEqual(args[-1],shortcuts.LINK_SCRIPT)
        self.assertNotIn(str(launcher),args[-1])
        self.assertEqual(kw['env']['FH_SHORTCUT_TARGET'],str(self.pythonw))
        self.assertIn(str(launcher),kw['env']['FH_SHORTCUT_ARGS'])
        self.assertIn("GetFolderPath('DesktopDirectory')",args[-1])
        self.assertIn("GetFolderPath('Programs')",args[-1])
        self.assertIn('My AI Cloud Agent.lnk',args[-1])

    def test_missing_managed_source_never_created_or_overwritten(self):
        (self.app/'worker_launcher.py').unlink()
        before=self.snapshot()
        with self.assertRaises(ValueError):shortcuts.install_launcher(self.home)
        self.assertFalse((self.home/'MyAICloudOpen.pyw').exists())
        self.assertEqual(self.snapshot(),before)

    def test_unknown_launcher_not_overwritten(self):
        launcher=self.home/'MyAICloudOpen.pyw'
        launcher.write_bytes(b'foreign file')
        with self.assertRaises(ValueError):shortcuts.install_launcher(self.home)
        self.assertEqual(launcher.read_bytes(),b'foreign file')

    def test_links_failure_still_requests_hidden_launch(self):
        with patch.object(shortcuts,'shortcut_links',side_effect=OSError),patch.object(shortcuts.subprocess,'Popen') as start:
            self.assertFalse(shortcuts.repair_and_launch(self.home,self.python))
            start.assert_called_once()

    def test_repair_menu_skips_network_and_join(self):
        with patch.object(setup,'WIN',True),patch('builtins.input',return_value='4'),patch.object(setup,'repair_windows_agent') as fix,patch.object(setup,'connect') as net,patch.object(setup,'fresh_windows') as fresh:
            setup.main('a'*40)
            fix.assert_called_once()
            net.assert_not_called()
            fresh.assert_not_called()

if __name__=='__main__':unittest.main()
