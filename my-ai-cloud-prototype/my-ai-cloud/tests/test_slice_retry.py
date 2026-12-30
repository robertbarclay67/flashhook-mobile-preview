"""Retry only cancelled, unclaimed plates through the paired HTTP test server."""
import json
import threading
import unittest
from unittest.mock import patch

import plate_codec
import studio_color
import test_batch
import test_phone_studio
from common import canonical
from slicing import Handoffs, digest


def retry(f, mode):
    plates = f.batch()['variants'][mode]['plates']
    return dict(f.ident, action='batch-retry', pin='1234', mode=mode, node=f.nid,
                plateIds=[p['id'] for p in plates])


def payloads(f, mode):
    with f.store.connection() as db:
        return [db.execute('SELECT model FROM batch_plates WHERE wid=?', (p['storageId'],)).fetchone()[0]
                for p in f.batch()['variants'][mode]['plates']]


def cancel_legacy(f):
    # v0.3.4.1 cleared the binary transfer on cancel. Exercise those saved rows
    # even if newer releases keep a copy. Restart the handoff service as on OTA.
    f.ui('slicing', **f.ident, action='batch-cancel', pin='1234')
    with f.store.connection() as db:
        db.execute('UPDATE batch_plates SET model=NULL')
    f.jobs = f.server.slicing = Handoffs(f.server)


class RetryTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_batch.TestBatch()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.start['node'] = 'any-studio'
        self.original = f.store.get('boat')
        self.inputs = {mode: payloads(f, mode) for mode in f.prepare()}
        cancel_legacy(f)
        self.cancelled = f.batch()['variants']
        # All retries must work without the original generator or a provider read.
        for operation in ('auto_asset.ensure_asset', 'auto_asset.read_choice', 'print_batch._candidates',
                          'color_solids.build'):
            guard = patch(operation, side_effect=AssertionError(operation))
            mocked = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(mocked.assert_not_called)

    def test_cancelled_ams_to_paired_laptop_requires_review_and_preserves_files(self):
        f = self.f
        files = {mode: f.get_binary(mode) for mode in self.cancelled}
        request = retry(f, 'ams')
        self.assertTrue(self.cancelled['ams']['retryable'])
        self.assertEqual(f.ui('slicing', **request)['stage'], 'queued')
        f.ui('slicing', 409, **request)
        self.assertEqual(payloads(f, 'ams'), self.inputs['ams'])
        self.assertNotIn('slice', f.poll(studio=None))
        self.assertNotIn('slice', f.poll(revision='b'*40))
        task = f.poll()['slice']
        self.assertEqual(task['mode'], 'ams')
        self.assertNotIn(task['id'], request['plateIds'])
        self.assertEqual(task['sha256'], digest(self.inputs['ams'][0]))
        self.assertNotIn('slice', f.poll())
        f.ui('slicing', 409, **retry(f, 'ams'))
        f.agent('slice-input', 409, task=request['plateIds'][0])
        messages = []
        with patch('bambu_slice.detect', return_value=f.caps), \
             patch('studio_color.run', side_effect=f.run_fixture) as studio:
            f.share.process(task, f.transfer, lambda: {}, messages.append, threading.Event())
            studio.assert_called_once()
        plate, = f.batch()['variants']['ams']['plates']
        self.assertEqual((plate['stage'], plate['node']), ('review', f.nid), messages)
        self.assertFalse(f.poll()['approved'])
        decision = f.decision('ams', [plate])
        f.ui('slicing', 409, **decision)
        f.preview('ams', plate)
        f.ui('slicing', 409, **dict(decision, hashes=['0'*64]))
        f.ui('slicing', **decision)
        f.ui('slicing', 409, **retry(f, 'ams'))
        reply = f.poll()
        self.assertNotIn('slice', reply)
        self.assertNotIn('openPlate', reply)
        receipt, = reply['approved']
        self.assertTrue(f.share.verified_path(receipt).is_file())
        self.assertEqual(receipt['id'], task['id'])
        for mode in ('stl', 'no-ams'):
            self.assertEqual(f.batch()['variants'][mode], self.cancelled[mode])
        for mode, file in files.items():
            self.assertEqual(f.get_binary(mode), file)
        self.assertEqual(f.store.get('boat'), self.original)
        self.assertEqual(f.engine.posts, 0)

    def test_requires_current_authorized_selection_and_completed_job(self):
        f = self.f
        request = retry(f, 'ams')
        self.assertEqual(f.request(test_batch.ROUTE, request)[0], 401)
        self.assertEqual(f.request(test_batch.ROUTE, request, dict(f.auth, Origin='https://wrong.test'))[0], 403)
        f.ui('slicing', 403, **dict(request, pin='0000'))
        for fields in (dict(id='stale'), dict(node='unpaired'), dict(node='local-studio'),
                       dict(plateIds=retry(f, 'stl')['plateIds']), dict(mode='all')):
            with self.subTest(fields=fields):
                self.assertIn(f.request(test_batch.ROUTE, dict(request, **fields), f.auth)[0], (400, 409))
        self.assertEqual(f.batch()['variants'], self.cancelled)
        f.store.change('boat', lambda w: w['tasks']['asset'].update(jobId='different'))
        f.ui('slicing', 409, **request)
        self.assertNotIn('slice', f.poll())

    def test_stale_phone_request_after_recancellation_and_restart(self):
        f = self.f
        old = retry(f, 'stl')
        f.ui('slicing', **old)
        self.assertEqual(payloads(f, 'stl'), self.inputs['stl'])
        f.ui('slicing', **f.ident, action='batch-cancel', pin='1234')
        f.jobs = f.server.slicing = Handoffs(f.server)
        f.ui('slicing', 409, **old)
        self.assertNotIn('slice', f.poll())
        f.ui('slicing', **retry(f, 'stl'))
        task = f.poll()['slice']
        self.assertEqual(f.transfer('slice-input', task=task['id']), self.inputs['stl'][0])
        f.jobs = f.server.slicing = Handoffs(f.server)
        self.assertEqual(f.batch()['variants']['stl']['stage'], 'blocked')
        f.ui('slicing', 409, **retry(f, 'stl'))
        self.assertNotIn('slice', f.poll())

    def test_no_ams_retries_all_plates_on_one_device_or_none(self):
        f = self.f
        req = dict(retry(f, 'no-ams'), node='any-studio')
        f.ui('slicing', 409, **dict(req, plateIds=req['plateIds'][::-1]))
        second = self.cancelled['no-ams']['plates'][1]
        with f.store.connection() as db:
            original = db.execute('SELECT data FROM batch_plates WHERE wid=?', (second['storageId'],)).fetchone()[0]
        for fields in (dict(inputSha256='0'*64), dict(stage='review')):
            with f.store.connection() as db:
                db.execute('UPDATE batch_plates SET data=? WHERE wid=?',
                           (canonical(dict(json.loads(original), **fields)), second['storageId']))
            f.ui('slicing', 409, **req)
            self.assertEqual(payloads(f, 'no-ams'), [None, None])
            self.assertNotIn('slice', f.poll())
        with f.store.connection() as db:
            db.execute('UPDATE batch_plates SET data=? WHERE wid=?', (original, second['storageId']))
        f.ui('slicing', **req)
        self.assertEqual(payloads(f, 'no-ams'), self.inputs['no-ams'])
        self.assertEqual(f.poll()['slice']['mode'], 'no-ams')
        rows = f.batch()['variants']['no-ams']['plates']
        self.assertEqual({r['node'] for r in rows}, {f.nid})
        self.assertFalse(set(req['plateIds']) & {r['id'] for r in rows})

    def test_mismatched_profile_and_corrupt_download_leave_queue_empty(self):
        f = self.f
        request = retry(f, 'ams')
        batches = f.jobs.batches
        original = batches._get('boat')
        with f.store.connection() as db:
            batches._save(db, dict(original, profile='old-profile'))
        f.ui('slicing', 409, **request)
        with f.store.connection() as db:
            batches._save(db, original)
            db.execute("UPDATE print_candidates SET raw=? WHERE mode='ams'", (b'changed',))
        f.ui('slicing', 409, **request)
        self.assertEqual(payloads(f, 'ams'), [None])
        self.assertNotIn('slice', f.poll())


class BandRetryTests(unittest.TestCase):
    @test_phone_studio.with_bands
    def test_selected_final_glb_retry_from_saved_three_color_ams(self):
        scenario = test_phone_studio.PhoneStudioTests()
        self.addCleanup(scenario.doCleanups)
        scenario.setUp()
        # Select the completed job's Final GLB, no manual attachment. Use the
        # X1C, 150 mm, and red / ivory / charcoal bands at 45% and 75%.
        batch = scenario.prepare_reviews()
        f = scenario.f
        original, = payloads(f, 'ams')
        f.ui('slicing', **f.ident, action='batch-send', mode='all', node='any-studio', pin='1234')
        cancel_legacy(f)
        with patch('auto_asset.read_choice') as read, patch('color_solids.build') as build:
            f.ui('slicing', **retry(f, 'ams'))
            f.jobs.tick()
            read.assert_not_called()
            build.assert_not_called()
        task = f.poll()['slice']
        raw = f.transfer('slice-input', task=task['id'])
        self.assertEqual(raw, original)
        colors, slots, _ = studio_color._validate(task, plate_codec.decode(raw, 'ams'))
        self.assertEqual(colors, batch['recipe']['colors'])
        self.assertEqual(slots, [1, 1, 2, 2, 3, 3])
        self.assertEqual(scenario.http.return_value.request.call_count, 1)
        scenario.assert_preserved()
