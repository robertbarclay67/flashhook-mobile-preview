"""Loopback-only OTA handoff using the saved phone queue and a simulated slicer."""
import threading
import unittest
from unittest.mock import patch

import test_batch
import test_slice_retry
from slice_client import StudioShare
from slicing import Handoffs


class QueuedAgentTest(unittest.TestCase):
    def test_ams_survives_host_restart_and_waits_for_updated_opted_in_agent(self):
        f = test_batch.TestBatch()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.prepare()
        f.ui('slicing', **f.ident, action='batch-cancel', pin='1234')
        f.ui('slicing', **test_slice_retry.retry(f, 'ams'))
        queued = f.batch()['variants']
        plate, = queued['ams']['plates']
        self.assertEqual((plate['stage'], plate['node']), ('queued', f.nid))
        old, current = f.server.paired.release, 'b' * 40
        f.share.toggle(False)

        # Rebuild both the paired directory and the queue from the same DB.
        f.jobs.shutdown()
        f.close()
        f.launch()
        f.server.paired.release = current
        f.server.pin_mode = True
        f.server.control = f
        f.jobs = f.server.slicing = Handoffs(f.server)
        self.addCleanup(f.jobs.shutdown)
        f.auth = f.unlock()
        self.assertEqual(f.batch()['variants'], queued)
        self.assertEqual(set(f.server.paired.workers), {f.nid})
        self.assertNotIn('slice', f.poll(revision=old, follow=False))
        update = f.poll(revision=old, follow=True)
        self.assertEqual(update['release'], current)
        self.assertNotIn('slice', update)

        # The same pairing reconnects. Auto-resume never grants Studio access.
        share = StudioShare(f.folder)
        share.bind(f.creds)
        agent = dict(version='0.3.5', startup=True, resume=True, tray=True)
        def poll():
            return f.poll(revision=current, follow=True, agent=agent, studio=share.capability())

        self.assertIsNone(share.capability())
        self.assertNotIn('slice', poll())
        worker, = f.ui('snapshot')['slicing']['workers']
        self.assertEqual(worker['agent'], dict(agent, online=True))
        self.assertFalse(worker['ready'])
        self.assertEqual(f.batch()['variants'], queued)
        share.toggle(True)
        with patch('bambu_slice.detect', return_value=f.caps), \
             patch('studio_color.run', side_effect=f.run_fixture) as studio, \
             patch('subprocess.Popen') as launch:
            from sharing import DEFAULT
            f.ui('sharing',node=f.nid,rule=dict(DEFAULT,paused=True),pin='1234')
            self.assertNotIn('slice',poll())
            self.assertEqual(f.batch()['variants'],queued)
            self.assertIn('paused',f.ui('snapshot')['sharing'][f.nid]['holds']['studio'])
            f.ui('sharing',node=f.nid,rule=DEFAULT,pin='1234')
            task = poll()['slice']
            self.assertEqual((task['mode'], task['id'], task['sha256']),
                             ('ams', plate['id'], plate['inputSha256']))
            self.assertNotIn('slice', poll())
            messages = []
            share.process(task, f.transfer, lambda: {}, messages.append, threading.Event())
            studio.assert_called_once()
            reply = poll()
            self.assertNotIn('slice', reply)
            self.assertNotIn('openPlate', reply)
            self.assertFalse(reply['approved'])
            launch.assert_not_called()
        after = f.batch()['variants']
        self.assertEqual(after['ams']['stage'], 'review', messages)
        for mode in ('stl', 'no-ams'):
            self.assertEqual(after[mode], queued[mode])
        self.assertEqual(f.engine.posts, 0)
