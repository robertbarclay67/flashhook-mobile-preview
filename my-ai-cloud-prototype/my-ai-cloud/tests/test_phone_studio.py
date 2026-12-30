"""Phone source choice, three review copies and one paired Studio destination.

All geometry, Shapecast responses and Studio receipts are synthetic.
"""
import base64
import importlib.util
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import auto_asset
import studio_color
import test_batch
import test_print_exports
import test_shape_compat
import test_studio_color
from previews import Previews, validate_glb
from references import FILE, JOB
from slicing import digest

with_bands = unittest.skipUnless(importlib.util.find_spec('manifold3d') and importlib.util.find_spec('numpy'),
                                 'Install manufacturing-requirements.txt for horizontal cuts')


class PhoneStudioTests(unittest.TestCase):
    def setUp(self):
        # Use the full paired HTTP fixture, starting without a manual GLB upload.
        f = self.f = test_batch.TestBatch()
        self.addCleanup(f.doCleanups)
        with patch.object(Previews, 'attach'):
            f.setUp()
        self.before = f.store.get('boat')
        self.model = test_print_exports.fixture()
        self.selected = dict(id='opaque-final-id', file_kind='final_glb',
                             storage_key='private/dir/final.glb', job_id='retry',
                             content_type='model/gltf-binary', size_bytes=len(self.model),
                             sha256=digest(self.model))
        other = dict(self.selected, id='unavailable-id', file_kind='glb', sha256=None,
                     storage_key='private/dir/other.glb', size_bytes=len(self.model) * 10)
        job = dict(id='retry', kind='prop', status='complete', finished_at='2025-06-21T15:13:20Z',
                   error=None, error_code=None, files=[other, self.selected])
        doc = test_shape_compat.Compatibility().doc()
        doc['paths'].update({JOB: {'get': {}}, FILE: {'get': {}}})

        class Transport:
            def verify_generation_auth(_, token):
                return token == 'synthetic-test-only'

            def __call__(_, engine, path, token, body, timeout):
                self.assertEqual(engine, 'shapecast')
                self.assertIsNone(body)
                return {'/openapi.json': doc, '/v1/system': {}, '/v1/jobs/retry': job}[path]

        f.worker.transport = Transport()
        # Isolate just the provider file endpoint. The authenticated coordinator
        # HTTP client, worker polling, review and receipt requests remain real.
        self.http = Mock()
        self.response = self.http.return_value.getresponse.return_value
        self.response.getheader.side_effect = {'Content-Type': 'model/gltf-binary'}.get
        self.response.read.side_effect = lambda count: self.model[:count]
        self.http.return_value.request.side_effect = self.file_request
        provider = patch.object(auto_asset, 'http', SimpleNamespace(client=SimpleNamespace(HTTPConnection=self.http)))
        provider.start()
        self.addCleanup(provider.stop)
        self.lookup = dict(action='batch-sources', workflowId='boat', jobId='retry')

    def file_request(self, method, path, headers):
        self.assertEqual(method, 'GET')
        self.response.status = 200 if path == '/v1/files/opaque-final-id/download' else 404

    def choose_final(self):
        info = self.f.ui('slicing', **self.lookup)
        self.assertFalse(info['attached'])
        self.assertEqual(len(info['sources']), 2)
        for private in ('opaque-final-id', 'unavailable-id', 'private/dir', 'synthetic-test-only'):
            self.assertNotIn(private, json.dumps(info))
        final, = [source for source in info['sources'] if source['final']]
        self.assertEqual(final['sizeBytes'], len(self.model))
        self.assertRegex(final['key'], r'^[a-f0-9]{64}$')
        self.http.assert_not_called()
        return dict(self.f.start, autoSend=False, sourceKey=final['key'])

    def assert_preserved(self):
        self.assertEqual(self.f.store.get('boat'), self.before)
        with self.f.store.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM asset_previews').fetchone()[0], 0)
        self.assertEqual(self.f.engine.posts, 0)

    def prepare_reviews(self):
        f = self.f
        request = self.choose_final()
        request.pop('node')
        colors = ['#B73129', '#F4F1DC', '#272933']
        request.update(recipe=dict(method='bands', cuts=[45, 75], colors=colors), color=colors[0])
        result = f.ui('slicing', **request)
        f.ident = dict(workflowId='boat', id=result['id'])
        f.jobs.tick()
        batch = f.batch()
        self.assertEqual(batch['stage'], 'prepared', batch)
        self.assertFalse(batch['autoSend'])
        self.assertEqual((batch['printer'], batch['sizeMm']), ('x1c', 150))
        self.assertEqual(batch['modelSha256'], digest(self.model))
        self.assertEqual(self.http.return_value.request.call_count, 1)
        for mode in ('stl', 'ams', 'no-ams'):
            self.assertEqual(batch['variants'][mode]['stage'], 'ready')
            validate_glb(f.get_binary(mode, 'batch-model'))
            self.assertEqual(digest(f.get_binary(mode)), batch['variants'][mode]['sha256'])
        self.assertEqual(batch['variants']['ams']['colors'], colors)
        self.assertEqual(batch['variants']['no-ams']['colors'], colors)
        return batch

    @with_bands
    def test_choose_final_review_all_then_slice_only_no_ams(self):
        f = self.f
        batch = self.prepare_reviews()
        self.assertNotIn('slice', f.poll())

        # The two synthetic tetrahedra each yield three plate-ready solids.
        chosen = batch['variants']['no-ams']
        waiting = {plate['id'] for plate in chosen['plates']}
        self.assertEqual(len(waiting), 6)
        send = dict(f.ident, action='batch-send', mode='no-ams', node=f.nid, pin='1234')
        f.ui('slicing', 403, **dict(send, pin='0000'))
        f.ui('slicing', **send)
        f.ui('slicing', 409, **send)
        self.assertNotIn('slice', f.poll(studio=None))
        with patch('bambu_slice.detect', return_value=f.caps), \
             patch('studio_color.run', side_effect=f.run_fixture) as color, \
             patch('bambu_slice.run') as mono:
            for _ in chosen['plates']:
                task = f.poll()['slice']
                self.assertEqual(task['mode'], 'no-ams')
                waiting.remove(task['id'])
                self.assertNotIn('slice', f.poll())
                messages = []
                f.share.process(task, f.transfer, lambda: {}, messages.append, threading.Event())
                self.assertEqual(f.jobs.get('plate_' + task['id'])['stage'], 'review', messages)
        mono.assert_not_called()
        self.assertEqual(color.call_count, 6)
        self.assertFalse(waiting)
        after = f.batch()['variants']
        self.assertEqual(after['no-ams']['stage'], 'review')
        self.assertEqual({plate['node'] for plate in after['no-ams']['plates']}, {f.nid})
        for mode in ('stl', 'ams'):
            self.assertEqual(after[mode], batch['variants'][mode])
        poll = f.poll()
        self.assertFalse(poll['approved'])
        self.assertNotIn('slice', poll)
        self.assertNotIn('openPlate', poll)
        self.assertEqual(self.http.return_value.request.call_count, 1)
        self.assert_preserved()

    @with_bands
    def test_phone_enables_coordinator_and_slices_only_ams_without_laptop(self):
        f = self.f
        f.ui('pairing', action='revoke', id=f.nid)
        self.assertFalse(f.jobs.hub.workers)
        batch = self.prepare_reviews()
        send = dict(f.ident, action='batch-send', mode='ams', node='local-studio', pin='1234')
        f.ui('slicing', 409, **send)
        host = f.jobs.batches.host

        def studio(args, *, cwd, shell, **kwargs):
            # Run the real geometry, command, archive and receipt checks. Only
            # replace the executable with a synthetic offline slice result.
            self.assertFalse(shell)
            self.assertEqual(args[-8:], ['--slice', '0', '--debug', '1', '--export-3mf',
                                        studio_color.OUTPUT, '--load-assemble-list', 'assembly.json'])
            plate, = json.loads((cwd/'assembly.json').read_bytes())['plates']
            palette = args[args.index('--filament-colour')+1].split(';')
            parts = [(palette[o['filaments'][0]-1], (cwd/o['path']).read_bytes()) for o in plate['objects']]
            colors, slots, centers = studio_color._validate(
                dict(id=cwd.name, printer='x1c', sizeMm=150, mode='ams'), parts)
            faces = [(len(raw) - 84) // 50 for _, raw in parts]
            test_studio_color.fixture(cwd/studio_color.OUTPUT, colors, centers, faces, slots)
            return SimpleNamespace(returncode=0)

        profiles = dict(machine={}, process={}, filament={'filament_type': ['PLA']})
        with patch('host_studio.telemetry.sample', return_value={}), \
             patch('bambu_slice.detect', return_value=f.caps), \
             patch('bambu_slice._studio', return_value=f.root/'synthetic.exe'), \
             patch('bambu_slice._profiles', return_value=profiles), \
             patch('studio_color.shutil.disk_usage', return_value=SimpleNamespace(free=2**31)), \
             patch('subprocess.run', side_effect=studio) as cli, patch('subprocess.Popen') as launch:
            f.ui('slicing', action='studio-host', enabled=True, pin='1234')
            self.assertTrue(f.ui('snapshot')['slicing']['studioHost'])
            host.probe.join(3)
            self.assertTrue(f.ui('snapshot')['slicing']['localStudio']['ready'])
            f.ui('slicing', **send)
            # Host.tick intentionally yields to the scheduler if it owns the gate.
            # Mirror the periodic host loop without submitting a second request.
            from test_cloud import wait_for
            wait_for(lambda:(f.jobs.tick(),host.thread)[1],lambda t:t is not None,timeout=3)
            self.assertIsNotNone(host.thread)
            host.thread.join(5)
            self.assertFalse(host.thread.is_alive())
            f.jobs.tick()
            after = f.ui('snapshot')['slicing']['batches']['boat']['variants']
            plate, = after['ams']['plates']
            self.assertEqual((plate['node'], plate['stage']), ('local-studio', 'review'), plate)
            view = f.ui('slicing', **f.ident, action='batch-preview', mode='ams', plate=plate['id'])
            self.assertEqual(view['sha256'], plate['stats']['sha256'])
            self.assertTrue(base64.b64decode(view['png']).startswith(b'\x89PNG'))
            # The third filament first appears on layer 3 in the synthetic slice.
            self.assertEqual([sample['layer'] for sample in view['samples']], [2, 3, 6, 8])
            for mode in ('stl', 'no-ams'):
                self.assertEqual(after[mode], batch['variants'][mode])
            cli.assert_called_once()
            launch.assert_not_called()
        self.assert_preserved()

    def test_choice_requires_owner_session_correct_job_key_and_fresh_pin(self):
        f = self.f
        self.assertEqual(f.request(test_batch.ROUTE, self.lookup)[0], 401)
        request = self.choose_final()
        f.ui('slicing', 403, **dict(request, pin='0000'))
        f.ui('slicing', 409, **dict(request, sourceKey='0' * 64))
        f.ui('slicing', 409, **dict(request, jobId='try1'))
        f.ui('slicing', 409, **dict(request, autoSend=True))
        with patch('print_batch.time') as clock:
            clock.monotonic.return_value = float('inf')
            f.ui('slicing', 409, **request)
        self.selected['size_bytes'] += 10
        f.ui('slicing', 409, **request)
        self.selected['size_bytes'] -= 10
        self.assertEqual(f.request(test_batch.ROUTE, request, f.unlock())[0], 409)
        self.assertNotIn('boat', f.jobs.snapshot()['batches'])
        self.assertNotIn('slice', f.poll())
        self.http.assert_not_called()
        self.assert_preserved()

    def test_file_changed_before_preparation_cannot_fall_back_or_dispatch(self):
        f = self.f
        request = self.choose_final()
        f.ui('slicing', **request)
        self.selected['id'] = 'replaced-id'
        f.jobs.tick()
        self.assertEqual(f.batch()['stage'], 'blocked')
        self.assertFalse(f.batch()['variants'])
        self.http.assert_not_called()
        self.assertFalse(f.jobs.rows())
        self.assertNotIn('slice', f.poll())
        self.assert_preserved()
