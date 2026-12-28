"""Phone to paired Studio workflow with a synthetic asset. No real device actions."""
import base64
import importlib.util
import io
import json
import threading
import unittest
import xml.etree.ElementTree as ET
import zipfile
from unittest.mock import patch

import bambu_slice
import plate_codec
import studio_color
import test_bambu_slice
import test_print_exports
import test_slicing
import test_studio_color
from maintenance import idle
from previews import validate_glb
from print_exports import CORE
from slicing import Handoffs, digest

ROUTE = '/api/cloud/slicing'


class TestBatch(unittest.TestCase):
    # Reuse the private, paired HTTP server without inheriting other tests.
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
    transfer = test_slicing.TestHandoff.transfer
    arm = test_slicing.TestHandoff.arm

    def setUp(self):
        self.setup_fixture()
        self.share.toggle(True)
        self.start = dict(self.enroll, action='generate-all', recipe={'method': 'native'},
                          color='#C00000', previousId=None, autoSend=True)

    def batch(self):
        return self.jobs.snapshot()['batches']['boat']

    def prepare(self):
        result = self.ui('slicing', **self.start)
        self.assertEqual(result['stage'], 'waiting')
        self.ident = dict(workflowId='boat', id=result['id'])
        self.jobs.tick()
        batch = self.batch()
        self.assertEqual(batch['id'], result['id'])
        self.assertEqual(batch['stage'], 'prepared', batch)
        self.assertEqual({k: len(v['plates']) for k, v in batch['variants'].items()},
                         {'stl': 1, 'ams': 1, 'no-ams': 2})
        return batch['variants']

    def run_fixture(self, root, task, geometry):
        # Exercise the real STL checks and the client's archive hash guard.
        work = root / task['id']
        work.mkdir(parents=True)
        file = work / 'plate.gcode.3mf'
        if 'mode' in task:
            colors, slots, centers = studio_color._validate(task, geometry)
            self.assertEqual(len(colors), 2 if task['mode'] == 'ams' else 1)
            faces = [(len(raw) - 84) // 50 for _, raw in geometry]
            test_studio_color.fixture(file, colors, centers, faces, slots)
            return studio_color._inspect(file, 'x1c', colors, slots, centers, faces)
        bambu_slice._validate(task, geometry)
        with zipfile.ZipFile(file, 'w') as z:
            z.comment = task['id'].encode('ascii')  # Each receipt must identify one exact plate.
            z.writestr('Metadata/plate_1.gcode', test_bambu_slice.GCODE.replace(
                b'G1 X90 Y90 E.1', b'; layer num/total_layer_count: 2/2\nG1 X90 Y90 E.1\nG1 X80 Y90 E.1\nG1 X80 Y80 E.1'))
            z.writestr('Metadata/project_settings.config', json.dumps(dict(
                curr_bed_type='Textured PEI Plate', printer_settings_id='Bambu Lab X1 Carbon 0.4 nozzle',
                print_settings_id='0.20mm Standard @BBL X1C', filament_settings_id=['Generic PLA'],
                filament_type=['PLA'], nozzle_diameter=['0.4'], layer_height='0.2')))
        return bambu_slice._inspect(file, 'x1c')

    def slice_all(self):
        variants = self.prepare()
        queued = {p['id']: k for k, v in variants.items() for p in v['plates']}
        with patch('bambu_slice.detect', return_value=self.caps), \
             patch('studio_color.run', side_effect=self.run_fixture) as color, \
             patch('bambu_slice.run', side_effect=self.run_fixture) as mono:
            for _ in range(4):
                task = self.poll()['slice']
                self.assertEqual(queued.pop(task['id']), task.get('mode', 'stl'))
                self.assertNotIn('slice', self.poll())
                self.assertFalse(idle(self.store))
                messages = []
                self.share.process(task, self.transfer, lambda: {}, messages.append, threading.Event())
                self.assertTrue(idle(self.store), messages)
                self.assertEqual(self.jobs.get('plate_' + task['id'])['stage'], 'review', messages)
        self.assertEqual((mono.call_count, color.call_count), (1, 3))
        self.assertFalse(queued)
        self.assertNotIn('slice', self.poll())
        self.assertFalse(self.poll()['approved'])
        snap = self.ui('snapshot')['slicing']
        self.assertEqual(snap['jobs'], {})
        self.assertNotIn('"png"', json.dumps(snap))
        variants = snap['batches']['boat']['variants']
        self.assertTrue(all(v['stage'] == 'review' for v in variants.values()))
        return variants

    def preview(self, mode, plate):
        view = self.ui('slicing', **self.ident, action='batch-preview', mode=mode, plate=plate['id'])
        self.assertEqual(view['sha256'], plate['stats']['sha256'])
        self.assertTrue(base64.b64decode(view['png']).startswith(b'\x89PNG'))
        self.assertEqual([item['layer'] for item in view['samples']], [2] if mode == 'stl' else [2,4,6,8])

    def decision(self, mode, plates):
        return dict(self.ident, action='batch-approve', mode=mode, pin='1234',
                    checked=True, hashes=[p['stats']['sha256'] for p in plates])

    def test_all_plates_one_at_a_time_independent_approval_and_rejection(self):
        variants = self.slice_all()
        stl, = variants['stl']['plates']
        ams, = variants['ams']['plates']
        first, second = variants['no-ams']['plates']
        review = self.decision('no-ams', [first, second])
        self.ui('slicing', 409, **review)
        self.preview('no-ams', first)
        self.ui('slicing', 409, **review)
        self.ui('slicing', 409, action='approve', workflowId='plate_' + first['id'], id=first['id'],
                sha256=first['stats']['sha256'], pin='1234')
        self.preview('no-ams', second)
        self.ui('slicing', 403, **dict(review, pin='0000'))
        self.ui('slicing', 409, **dict(review, id='stale'))
        self.ui('slicing', 409, **dict(review, hashes=review['hashes'][::-1]))
        self.ui('slicing', 409, **dict(review, checked=False))
        self.assertEqual(self.request(ROUTE, review, self.unlock())[0], 409)
        self.ui('slicing', **review)
        self.ui('slicing', 409, **review)
        records = self.poll()['approved']
        self.assertEqual({r['id'] for r in records}, {first['id'], second['id']})
        for r in records:
            self.assertEqual(r['mode'], 'no-ams')
            self.assertTrue(self.share.verified_path(r).is_file())
        self.preview('ams', ams)
        self.ui('slicing', **dict(self.decision('ams', [ams]), action='batch-reject'))
        self.assertEqual(self.batch()['variants']['stl']['stage'], 'review')
        self.preview('stl', stl)
        self.ui('slicing', **self.decision('stl', [stl]))
        self.assertEqual({r['id'] for r in self.poll()['approved']}, {first['id'], second['id'], stl['id']})
        self.assertEqual(self.batch()['variants']['ams']['stage'], 'rejected')
        self.assertEqual(self.store.get('boat')['tasks']['writing']['output'], 'Previously saved.')
        self.assertEqual(self.server.previews.read('boat'), test_print_exports.fixture())
        self.assertEqual(self.engine.posts, 0)
        self.store.change('boat', lambda w: w['tasks']['asset'].update(jobId='changed'))
        self.assertFalse(self.poll()['approved'])

    def test_auth_bad_recipe_legacy_collision_and_cancel_before_dispatch(self):
        self.assertEqual(self.request(ROUTE, self.start)[0], 401)
        self.assertEqual(self.request(ROUTE, self.start, dict(self.auth, Origin='https://wrong.test'))[0], 403)
        self.ui('slicing', 403, **dict(self.start, pin='wrong'))
        self.ui('slicing', 409, **dict(self.start, jobId='try1'))
        self.ui('slicing', 400, **dict(self.start, recipe={'method': 'unknown'}))
        self.ui('slicing', 400, **dict(self.start, color='#NOPE'))
        self.prepare()
        self.ui('slicing', 409, **self.start)
        self.arm(409)
        self.assertNotIn('slice', self.poll(studio=None))
        self.assertNotIn('slice', self.poll(studio=dict(self.caps, ready=False)))
        self.assertNotIn('slice', self.poll(revision='b'*40))
        cancel = dict(self.ident, action='batch-cancel', pin='1234')
        self.ui('slicing', 409, **dict(cancel, id='stale'))
        self.ui('slicing', **cancel)
        self.jobs.tick()
        self.assertNotIn('slice', self.poll())
        self.assertTrue(all(v['stage']=='cancelled' for v in self.batch()['variants'].values()))
        self.assertEqual(self.engine.posts, 0)

    def get_binary(self, mode, action='batch-download'):
        data = dict(self.ident, mode=mode, action=action)
        self.assertEqual(self.request(ROUTE, data)[0], 401)
        self.assertEqual(self.request(ROUTE, dict(data, id='stale'), self.auth)[0], 409)
        status, headers, raw = self.request(ROUTE, data, self.auth)
        self.assertEqual(status, 200, raw[:200])
        self.assertEqual(headers['Cache-Control'], 'no-store')
        return raw

    def test_geometry_download_is_private_and_contains_no_toolpaths(self):
        variants = self.prepare()
        files = {mode: self.get_binary(mode) for mode in ('stl', 'ams', 'no-ams')}
        self.assertTrue(files['stl'].startswith(b'FlashHook geometry candidate'))
        for mode, data in files.items():
            self.assertEqual(digest(data), variants[mode]['sha256'])
        for mode, objects in (('ams', 1), ('no-ams', 2)):
            with zipfile.ZipFile(io.BytesIO(files[mode])) as z:
                root = ET.fromstring(z.read('3D/3dmodel.model'))
                self.assertEqual(len(list(root.iter('{'+CORE+'}item'))), objects)
                self.assertFalse(any('gcode' in name.lower() for name in z.namelist()))
        with zipfile.ZipFile(io.BytesIO(self.get_binary('parts'))) as z:
            self.assertEqual(z.read('assembled-reference.3mf'), files['ams'])
            self.assertEqual(len([n for n in z.namelist() if n.startswith('part-')]), 2)
        with zipfile.ZipFile(io.BytesIO(self.get_binary('all'))) as z:
            self.assertEqual(len(z.namelist()), 3)
            self.assertEqual(z.read('Single.stl'), files['stl'])
            self.assertEqual(z.read('AMS.3mf'), files['ams'])
            self.assertEqual(z.read('No-AMS.3mf'), files['no-ams'])
        self.assertEqual(self.engine.posts, 0)

    def test_files_only_per_version_handoff_requires_pin_and_paired_laptop(self):
        self.start.update(autoSend=False)
        self.start.pop('node')
        ready = self.prepare()
        self.assertTrue(all(v['stage'] == 'ready' for v in ready.values()))
        self.assertFalse(self.batch().get('node'))
        self.assertNotIn('slice', self.poll())
        self.assertTrue(idle(self.store))
        send = dict(self.ident, action='batch-send', mode='no-ams', node=self.nid, pin='1234')
        self.ui('slicing', 403, **dict(send, pin='0000'))
        self.ui('slicing', 409, **dict(send, node='unknown'))
        self.ui('slicing', 409, **dict(send, id='stale'))
        self.assertNotIn('slice', self.poll())
        self.assertEqual(self.ui('slicing', **send)['stage'], 'queued')
        self.ui('slicing', 409, **send)
        self.jobs.tick()
        sent = self.batch()['variants']
        self.assertEqual(sent['no-ams']['stage'], 'queued')
        self.assertTrue(all(p['node'] == self.nid for p in sent['no-ams']['plates']))
        for mode in ('stl', 'ams'):
            self.assertEqual(sent[mode]['stage'], 'ready')
            self.assertTrue(all(not p.get('node') for p in sent[mode]['plates']))
        self.assertEqual(self.poll()['slice']['mode'], 'no-ams')
        self.assertEqual(self.engine.posts, 0)

    def test_phone_can_review_all_models_without_slicer_or_generation(self):
        self.start.update(autoSend=False)
        self.start.pop('node')
        ready = self.prepare()
        for mode in ('stl', 'ams', 'no-ams'):
            raw = self.get_binary(mode, 'batch-model')
            self.assertEqual(raw[:4], b'glTF')
            validate_glb(raw)
            self.assertEqual(self.batch()['variants'], ready)
            self.assertNotIn('slice', self.poll())
        self.assertTrue(idle(self.store))
        self.assertEqual(self.engine.posts, 0)
        self.assertEqual(self.server.previews.read('boat'), test_print_exports.fixture())

    @unittest.skipUnless(importlib.util.find_spec('manifold3d') and importlib.util.find_spec('numpy'),
                         'Install manufacturing-requirements.txt for horizontal cuts')
    def test_horizontal_bands_keep_each_shell_and_share_three_ams_colors(self):
        # The attached fixture has two closed shells. Each cut crosses both.
        colors = ['#B82918', '#1F1E25', '#F3EAD3']
        self.start.update(autoSend=False, recipe=dict(method='bands', cuts=[45,75], colors=colors))
        self.start.pop('node')
        response = self.ui('slicing', **self.start)
        self.ident = dict(workflowId='boat', id=response['id'])
        self.jobs.tick()
        variants = self.batch()['variants']
        self.assertEqual(variants['ams']['colors'], colors)
        self.assertEqual(variants['no-ams']['colors'], colors)
        self.assertEqual(len(variants['no-ams']['plates']), 6)
        self.assertEqual(variants['stl']['dimensions'], variants['ams']['dimensions'])
        self.assertNotIn('slice', self.poll())
        self.ui('slicing', **self.ident, action='batch-send', mode='ams', node=self.nid, pin='1234')
        task = self.poll()['slice']
        self.assertEqual(task['mode'], 'ams')
        raw = self.transfer('slice-input', task=task['id'])
        self.assertEqual(digest(raw), task['sha256'])
        parts = plate_codec.decode(raw, 'ams')
        self.assertEqual(len(parts), 6)
        palette, slots, _ = studio_color._validate(task, parts)
        self.assertEqual(palette, colors)
        self.assertEqual(slots, [1,1,2,2,3,3])
        self.assertEqual(self.engine.posts, 0)

    def test_no_replay_of_claimed_plate_after_coordinator_restart(self):
        self.prepare()
        claimed = self.poll()['slice']
        self.ui('slicing', 409, **self.ident, action='batch-cancel', pin='1234')
        self.jobs = self.server.slicing = Handoffs(self.server)
        self.assertEqual(self.jobs.get('plate_' + claimed['id'])['stage'], 'blocked')
        self.assertNotEqual(self.poll().get('slice', {}).get('id'), claimed['id'])
        self.assertFalse(self.poll()['approved'])

    def test_wait_for_exact_job_then_keep_stl_when_texture_has_no_solids(self):
        with self.cloud._gate:
            self.store.change('boat', lambda w: w['tasks']['asset'].update(state='generating_shape'))
            request = self.ui('slicing', **self.start)
            self.jobs.tick()
            self.assertEqual(self.batch()['stage'], 'waiting')
            self.assertNotIn('slice', self.poll())
            self.store.change('boat', lambda w: w['tasks']['asset'].update(state='completed'))
        with patch('auto_asset.ensure_asset', return_value=test_print_exports.fixture(texture=True)):
            self.jobs.tick()
        variants = self.batch()['variants']
        self.assertEqual(variants['stl']['stage'], 'queued')
        for mode in ('ams', 'no-ams'):
            self.assertEqual(variants[mode]['stage'], 'blocked')
            self.assertFalse(variants[mode]['plates'])
            self.ui('slicing', 409, action='batch-download', workflowId='boat', id=request['id'], mode=mode)
        self.assertNotIn('mode', self.poll()['slice'])
        self.assertEqual(self.engine.posts, 0)

    def test_batch_replacement_is_explicit_and_discards_superseded_review(self):
        self.prepare()
        old = self.ident['id']
        self.ui('slicing', **self.ident, action='batch-cancel', pin='1234')
        self.ui('slicing', 409, **dict(self.start, previousId=old))
        new = self.ui('slicing', **dict(self.start, previousId=old, replace=True))
        self.assertNotEqual(new['id'], old)
        self.ui('slicing', 409, **self.ident, action='batch-download', mode='stl')
        self.assertFalse(self.jobs.rows())
        self.assertEqual(self.server.previews.read('boat'), test_print_exports.fixture())

    def test_any_device_and_one_shot_phone_open(self):
        self.start['node']='any-studio'
        variants=self.slice_all()
        plates=variants['no-ams']['plates']
        self.assertEqual({p['node'] for p in plates},{self.nid})
        first=plates[0]
        request=dict(self.ident, action='batch-open',mode='no-ams', pin='1234',plate=first['id'],sha256=first['stats']['sha256'])
        self.ui('slicing',409,**request)
        for plate in plates:
            self.preview('no-ams',plate)
        self.ui('slicing',**self.decision('no-ams',plates))
        self.ui('slicing',409,**request) # phone opening was not separately enabled
        self.caps['phoneOpen']=True
        self.assertNotIn('openPlate',self.poll())
        self.ui('slicing',409,**dict(request,sha256='e'*64))
        self.ui('slicing',**request)
        self.ui('slicing',409,**request)
        result=self.poll()
        self.assertNotIn('slice',result)
        self.assertEqual(result['openPlate']['id'],first['id'])
        self.assertNotIn('openPlate',self.poll())
        ack=dict(task=first['id'],request=result['openPlate']['request'],opened=True)
        self.assertTrue(self.transfer('slice-open-result',**ack)['received'])
        self.assertIn('Studio launch',self.batch()['variants']['no-ams']['plates'][0]['openStatus'])
        self.assertEqual(self.engine.posts,0)

    def test_local_opt_in_and_unknown_device(self):
        self.assertFalse(self.jobs.snapshot()['studioHost'])
        self.ui('slicing',403,action='studio-host',enabled=True,pin='wrong')
        self.ui('slicing',409,**dict(self.start,node='local-studio'))
        self.ui('slicing',409,**dict(self.start,node='other-device'))
        self.ui('slicing',action='studio-host',enabled=True,pin='1234')
        with patch('bambu_slice.detect',return_value=self.caps):
            self.assertTrue(self.jobs.snapshot()['studioHost'])
            self.jobs.batches.host.probe.join(3)
            self.assertTrue(self.jobs.snapshot()['localStudio']['ready'])
        self.ui('slicing',action='studio-host',enabled=False,pin='1234')
        self.assertIsNone(self.jobs.snapshot()['localStudio'])

    def test_compare_all_queues_one_set_once_and_rejects_mixed_state(self):
        self.start.update(autoSend=False)
        self.prepare()
        request=dict(self.ident,action='batch-send',mode='all',node='any-studio',pin='1234')
        self.ui('slicing',**request)
        self.ui('slicing',409,**request)
        self.assertEqual(len([r for r in self.jobs.rows() if r['stage']=='queued']),4)
        self.assertNotIn('slice',self.poll(studio=None))
        self.assertIn('slice',self.poll())
        self.ui('slicing',409,**request)
