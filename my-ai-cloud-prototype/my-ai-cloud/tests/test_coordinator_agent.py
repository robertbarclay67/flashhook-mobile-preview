"""Synthetic boot registrations. Never inspect or modify the host scheduler."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import coordinator_agent as agent


class BootHealth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / 'Local profile'
        self.enterContext(patch.dict(agent.os.environ, LOCALAPPDATA=str(root), SystemRoot=str(root)))
        self.home = root / 'CloudRuntime027' / 'ota-management'
        self.pinned = self.home / 'releases' / 'older' / 'my-ai-cloud'
        self.pinned.mkdir(parents=True)
        (self.pinned / 'managed.py').touch()
        (self.pinned / 'maintenance.py').touch()
        self.task = dict(owner=True, limited=True, unattended=True, boot=True, taskEnabled=True,
                         triggerEnabled=True, executable=sys.executable, directory=str(self.pinned),
                         arguments=f'"{self.pinned / "managed.py"}" --home "{self.home}"')

    def probe(self, **change):
        raw = json.dumps(dict(self.task, **change)).encode()
        with patch.object(agent.subprocess, 'run') as run:
            run.return_value.stdout = base64.b64encode(raw) + b'\r\n'
            status = agent._probe(self.home)
            cmd = run.call_args.args[0]
            self.assertEqual(Path(cmd[0]).name, 'powershell.exe')
            self.assertNotIn(str(self.home), cmd[-1])
            self.assertIn('Get-ScheduledTask', cmd[-1])
            self.assertIn('-NonInteractive', cmd)
            self.assertFalse(run.call_args.kwargs.get('shell'))
            self.assertLessEqual(run.call_args.kwargs['timeout'], 15)
            return status

    def test_direct_registration_and_disabled_settings(self):
        self.assertEqual(self.probe(), 'registered')
        self.assertEqual(self.probe(taskEnabled=False), 'disabled')
        self.assertEqual(self.probe(triggerEnabled=False), 'disabled')
        self.assertEqual(self.probe(triggerEnabled='false'), 'unverified')
        (self.pinned / 'managed.py').unlink()
        self.assertEqual(self.probe(), 'unverified')

    def test_mismatches_never_claim_our_task(self):
        for field in ('owner','limited','unattended','boot'):
            self.assertEqual(self.probe(**{field:False}), 'unverified')
        self.assertEqual(self.probe(executable='other.exe'), 'unverified')
        self.assertEqual(self.probe(directory=str(self.home)), 'unverified')
        self.assertEqual(self.probe(arguments=self.task['arguments'] + ' --setup'), 'unverified')
        self.assertEqual(self.probe(arguments=self.task['arguments'].replace('ota-management','test')),
                         'unverified')

    def test_boot_wrapper_uses_original_anchor_across_upgrades(self):
        root = self.home.parent
        wrapper = root / 'MyAICloudStartup-v1.py'
        wrapper.touch()
        anchor = root / 'MyAICloudStartup-v1.launcher'
        self.task.update(arguments=f'-I -B -u "{wrapper}" --boot "{self.pinned}"',
                         directory=str(root))
        self.assertEqual(self.probe(), 'unverified')
        anchor.write_text(str(self.pinned), encoding='utf-8')
        self.assertEqual(self.probe(), 'registered')
        self.assertEqual(self.probe(arguments=self.task['arguments'].replace('older','other')),
                         'unverified')
        (self.pinned / 'maintenance.py').unlink()
        self.assertEqual(self.probe(), 'unverified')

    def test_unmanaged_and_non_windows_do_not_probe(self):
        with patch.object(agent, '_probe') as probe:
            for platform, home in [('win32', None), ('linux', self.home)]:
                with patch.object(agent, 'sys', SimpleNamespace(platform=platform)):
                    self.assertEqual(agent.CoordinatorAgent(home).snapshot(), dict(
                        version='0.5.2', managed=home is not None, startup='unverified'))
            probe.assert_not_called()

    def test_snapshot_nonblocking_cached_failure_after_success(self):
        health = agent.CoordinatorAgent(self.home)
        ready, finish = threading.Event(), threading.Event()
        probes = []

        def wait_for_finish(home):
            probes.append(threading.current_thread())
            ready.set()
            if not finish.wait(4):
                return 'unverified'
            return 'registered'

        with patch.object(agent, 'sys', SimpleNamespace(platform='win32')), \
             patch.object(agent, '_probe', side_effect=wait_for_finish) as probe:
            self.assertEqual(health.snapshot()['startup'], 'unverified')
            self.assertTrue(ready.wait(2))
            try:
                for _ in range(5):
                    self.assertEqual(health.snapshot()['startup'], 'unverified')
                self.assertEqual(len(probes), 1)
                self.assertIsNot(probes[0], threading.current_thread())
            finally:
                finish.set()
                probes[0].join(3)
            self.assertEqual(health.snapshot(), dict(version='0.5.2', managed=True, startup='registered'))
            probe.assert_called_once_with(self.home)
            self.assertGreater(health._next, agent.time.monotonic() + 270)
            probe.side_effect = subprocess.TimeoutExpired('fixture', 12)
            health._refresh()
            self.assertEqual(health.snapshot()['startup'], 'unverified')
            self.assertEqual(probe.call_count, 2)
