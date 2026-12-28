"""Local-only Studio, synthetic paired server and simulated checked Studio archives."""
import threading
import time
import unittest
from unittest.mock import patch

import test_batch
import test_slicing
from common import Problem, canonical
from host_studio import HOST, HostStudio
from maintenance import idle


class TestHostStudio(unittest.TestCase):
    setup_fixture = test_slicing.TestHandoff.setUp
    launch = test_slicing.TestHandoff.launch
    close = test_slicing.TestHandoff.close
    unlock = test_slicing.TestHandoff.unlock
    request = test_slicing.TestHandoff.request
    ui = test_slicing.TestHandoff.ui
    agent = test_slicing.TestHandoff.agent
    pair = test_slicing.TestHandoff.pair
    info = test_slicing.TestHandoff.info
    verify_desktop_pin = test_slicing.TestHandoff.verify_desktop_pin
    poll = test_slicing.TestHandoff.poll
    run_fixture = test_batch.TestBatch.run_fixture
    prepare = test_batch.TestBatch.prepare
    batch = test_batch.TestBatch.batch
    preview = test_batch.TestBatch.preview
    decision = test_batch.TestBatch.decision

    def setUp(self):
        self.setup_fixture()
        self.start = dict(self.enroll,action='generate-all',recipe={'method':'native'},
                          color='#C00000',previousId=None,autoSend=False)
        self.local_node=next(n for n in self.cloud.config['nodes'] if n['transport']=='local')
        self.host = getattr(self.jobs.batches, 'host', None) or HostStudio(self.jobs)
        self.addCleanup(self.host.shutdown)
        self.host.share.folder = self.folder  # Keep simulated archives below the Windows legacy path limit.
        self.detect = self.enterContext(patch('bambu_slice.detect', return_value=self.caps))
        self.load = self.enterContext(patch('host_studio.telemetry.sample', return_value={}))
        self.mono = self.enterContext(patch('bambu_slice.run', side_effect=self.run_fixture))
        self.color = self.enterContext(patch('studio_color.run', side_effect=self.run_fixture))
        self.enable(True)
        self.host.capability()
        self.host.probe.join(2)
        self.assertTrue(self.host.capability()['ready'])
        self.assertEqual(self.host.capability()['label'], self.local_node['label'])
        self.assertEqual(self.detect.call_count, 1)
        self.variants = self.prepare()

    def enable(self, value):
        with self.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS studio_settings(id INTEGER PRIMARY KEY, enabled INTEGER)')
            db.execute('INSERT OR REPLACE INTO studio_settings VALUES(1,?)',(int(value),))

    def queue(self, mode):
        self.ui('slicing', **self.ident, action='batch-send', mode=mode, node=HOST, pin='1234')

    def test_auto_route_to_idle_host_keeps_set_together(self):
        self.ui('slicing', **self.ident, action='batch-send',mode='no-ams',node='any-studio',pin='1234')
        self.start_job()
        self.host.thread.join(4)
        plates=self.batch()['variants']['no-ams']['plates']
        self.assertTrue(all(r['node']==HOST for r in plates))
        self.assertEqual(plates[0]['stage'],'review')
        self.assertNotIn('slice',self.poll())

    def start_job(self):
        # Another scheduler thread may own its gate for this tick.
        old = self.host.thread
        until = time.monotonic() + 2
        while self.host.thread is old and time.monotonic() < until:
            self.host.tick()
            time.sleep(.01)
        self.assertIsNot(self.host.thread, old)

    def test_hold_during_other_work_and_ota_then_slice_once(self):
        self.queue('stl')
        self.enable(False)
        self.host.tick()
        self.assertIsNone(self.host.thread)
        self.enable(True)
        self.store.reserve_gpu(self.local_node['id'], 'boat', 'generating_shape')
        self.host.tick()
        self.assertIsNone(self.host.thread)
        self.store.release_gpu('boat')
        self.load.return_value = {'gpu':92}
        self.host.tick()
        self.assertIsNone(self.host.thread)
        self.load.return_value = {}
        lease = self.worker.acquire()
        self.host.tick()
        self.assertIsNone(self.host.thread)
        self.worker.release(lease)
        self.server.draining = True
        self.host.tick()
        self.assertIsNone(self.host.thread)
        self.server.draining = False
        entered, resume = threading.Event(), threading.Event()
        def wait(*args):
            entered.set()
            if not resume.wait(4):
                raise ValueError()
            return self.run_fixture(*args)
        self.mono.side_effect = wait
        self.start_job()
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(idle(self.store))
            self.assertTrue(self.cloud.print_active)
            self.assertIn(self.local_node['id'], self.cloud._busy)
            self.host.tick()
            self.assertEqual(self.batch()['variants']['stl']['stage'], 'slicing')
        finally:
            resume.set()
            self.host.shutdown()
        self.assertEqual(self.mono.call_count, 1)
        self.assertTrue(idle(self.store))
        self.assertNotIn(self.local_node['id'], self.cloud._busy)
        self.assertFalse(self.cloud.print_active)
        self.assertEqual(self.batch()['variants']['stl']['stage'], 'review')
        self.assertEqual(self.engine.posts, 0)

    def test_ams_digest_approval_and_manual_review(self):
        self.queue('ams')
        self.start_job()
        self.host.thread.join(4)
        plate, = self.batch()['variants']['ams']['plates']
        self.assertEqual(plate['stage'], 'review', plate)
        self.assertEqual(self.color.call_count, 1)
        self.preview('ams', plate)
        ident, sha = plate['id'], plate['stats']['sha256']
        self.assertRaises(Problem, self.host.open_approved, ident, sha)
        self.assertRaises(Problem, self.host.relative_path, '../other')
        with self.store.connection() as db:
            plate.update(stage='approved')
            db.execute('UPDATE batch_plates SET data=? WHERE wid=?',(canonical(plate),plate['storageId']))
        self.assertRaises(Problem, self.host.open_approved, ident, 'f'*64)
        with patch('host_studio._interactive', return_value=False), patch('subprocess.Popen') as launch:
            receipt = self.host.open_approved(ident, sha)
            self.assertFalse(receipt['opened'])
            launch.assert_not_called()
        file = self.folder / receipt['path']
        self.assertEqual(file.name, 'plate.gcode.3mf')
        with patch('host_studio._interactive', return_value=True), \
             patch('bambu_slice._studio', return_value=self.folder/'Studio.exe'), \
             patch('subprocess.Popen') as launch:
            self.assertTrue(self.host.open_approved(ident,sha)['opened'])
            self.assertEqual(launch.call_args.args[0],[str(self.folder/'Studio.exe'),str(file.resolve())])
            self.assertFalse(launch.call_args.kwargs['shell'])
            file.write_bytes(b'changed')
            self.assertRaises(Problem,self.host.open_approved,ident,sha)
            self.assertEqual(launch.call_count,1)
        self.assertFalse(self.poll()['approved'])
        self.assertEqual(self.engine.posts, 0)

    def test_stale_or_changed_plate_is_not_sliced(self):
        self.queue('stl')
        with self.store.connection() as db:
            db.execute("UPDATE batch_plates SET model=? WHERE wid=?", (b'changed',self.variants['stl']['plates'][0]['storageId']))
        self.start_job()
        self.host.thread.join(4)
        self.host.tick()
        self.assertEqual(self.batch()['variants']['stl']['stage'],'blocked')
        self.mono.assert_not_called()
        self.assertFalse(self.cloud.print_active)
        self.assertTrue(idle(self.store))
        self.assertFalse(self.jobs.active)

    def test_no_ams_claims_only_one_plate_per_tick(self):
        self.queue('no-ams')
        self.start_job()
        self.host.thread.join(4)
        stages = [p['stage'] for p in self.batch()['variants']['no-ams']['plates']]
        self.assertEqual(stages, ['review','queued'])
        self.assertNotIn('slice', self.poll())
        self.start_job()
        self.host.thread.join(4)
        self.assertEqual(self.batch()['variants']['no-ams']['stage'], 'review')
        self.assertEqual(self.color.call_count, 2)
        self.mono.assert_not_called()
        self.assertFalse(self.jobs.active)
        self.assertEqual(self.engine.posts, 0)
