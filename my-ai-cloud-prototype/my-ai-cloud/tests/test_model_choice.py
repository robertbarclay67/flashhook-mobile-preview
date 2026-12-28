"""Synthetic, owner-selected GLBs from an existing completed local retry."""
import hashlib
import json
import unittest

import test_auto_asset
import test_print_exports
from auto_asset import read_choice, source_choices
from common import Problem
from previews import MAX_PREVIEW
from references import FILE


class ModelChoices(unittest.TestCase):
    def setUp(self):
        self.ctx = c = test_auto_asset.ImportTests()
        self.addCleanup(c.doCleanups)
        c.setUp()
        c.job.update(status='complete', finished_at='2025-01-02T12:34:56Z', error=None, error_code=None)
        c.entry.update(file_kind='final_glb', storage_key='local/private-owner/finished.glb')
        self.large = dict(c.entry, id='unreadable-other', file_kind='glb', storage_key='local/other.glb',
                          size_bytes=len(c.raw)*3, sha256=None)
        c.job['files'].insert(0, self.large)
        self.args = (c.previews, 'boat', 'retry-job')

    def choices(self):
        return source_choices(*self.args, cloud=self.ctx.cloud)

    def read(self, key):
        return read_choice(*self.args, key, cloud=self.ctx.cloud)

    def test_final_first_and_selective_download_never_attaches(self):
        c = self.ctx
        before = c.store.get('boat')
        options = self.choices()
        self.assertEqual([(x['name'],x['final'],x['sizeBytes']) for x in options],
                         [('Final GLB', True, len(c.raw)), ('GLB', False, len(c.raw)*3)])
        self.assertEqual(len({x['key'] for x in options}), 2)
        for opt in options:
            self.assertEqual(set(opt), {'name','final','key','sizeBytes'})
            self.assertRegex(opt['key'], r'^[0-9a-f]{64}$')
        for secret in ('private-owner','synthetic-key','final-file','unreadable-other','finished.glb'):
            self.assertNotIn(secret, json.dumps(options))
        c.http.assert_not_called()
        c.job['files'].reverse()
        self.assertEqual(self.choices(), options)
        self.assertEqual(self.read(options[0]['key']), c.raw)
        c.http.assert_called_once_with('127.0.0.1', 47607, timeout=20)
        c.http.return_value.request.assert_called_once_with(
            'GET', '/v1/files/final-file/download', headers={'Authorization':'Bearer synthetic-key'})
        self.assertEqual(c.previews.info('boat'), dict(attached=False,bytes=0))
        self.assertEqual(c.store.get('boat'), before)
        self.assertNotIn('/v1/jobs/failed-job', c.reads)

    def test_safe_role_hints_and_exclusions(self):
        c = self.ctx
        for kind, path in [('glb_final','x.glb'), ('model','assets/Final.glb'),
                           ('binary', r'store\sealed-final.GLB')]:
            c.entry.update(file_kind=kind, storage_key=path)
            self.assertTrue(self.choices()[0]['final'])
        self.large.update(file_kind='glb', storage_key='final/path/surface.glb')
        self.assertFalse(self.choices()[1]['final'])
        other = dict(c.entry, id='other', storage_key='secret/Final.glb')
        c.job['files'].append(other)
        self.assertEqual([x['name'] for x in self.choices()], ['Final GLB 1','Final GLB 2','GLB'])
        for role in ('input','reference','source','preview','thumbnail','draft','LOD','lod0','LOD2','intermediate'):
            other.update(file_kind='glb', storage_key=f'{role}_final.glb')
            self.assertEqual(len(self.choices()), 2)
            other.update(file_kind=role+'_glb', storage_key='Final.glb')
            self.assertEqual(len(self.choices()), 2)
        for field in [dict(size_bytes=MAX_PREVIEW+1), dict(size_bytes=True), dict(content_type='text/html'),
                      dict(sha256='not-a-digest')]:
            c.job['files'][-1] = dict(c.entry, id='other', **field)
            self.assertEqual(len(self.choices()), 2)
        c.http.assert_not_called()

    def test_unreadable_alternative_does_not_hide_final(self):
        c = self.ctx
        final, other = self.choices()
        c.response.status = 404
        with self.assertRaises(Problem) as caught:
            self.read(other['key'])
        self.assertIn('HTTP 404', caught.exception.message)
        c.response.read.assert_not_called()
        c.response.status = 200
        self.assertEqual(self.read(final['key']), c.raw)
        self.assertEqual(c.http.call_count, 2)
        with self.assertRaises(Problem):
            c.run_import()
        self.assertEqual(c.http.call_count, 2)

    def test_invalid_or_stale_key_cannot_select_or_substitute(self):
        c = self.ctx
        key = self.choices()[0]['key']
        for invalid in ('final-file','../../file','0'*64,None,False,{},key.upper()):
            with self.assertRaises(Problem):
                self.read(invalid)
        original = dict(c.entry)
        for delta in (dict(id='replacement'),dict(size_bytes=400),dict(storage_key='changed.glb'),
                      dict(file_kind='preview'),dict(sha256='f'*64)):
            c.entry.update(delta)
            with self.assertRaises(Problem):
                self.read(key)
            c.entry.update(original)
        c.job['files'].remove(c.entry)
        with self.assertRaises(Problem):
            self.read(key)
        c.http.assert_not_called()

    def test_ledger_and_dispatch_identity_must_remain_bound(self):
        c = self.ctx
        key = self.choices()[0]['key']
        with c.worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('new-dispatch','third','succeeded','retry-job','other',2)")
        c.store.change('boat', lambda w: w.update(dispatchId='new-dispatch'))
        with self.assertRaises(Problem):
            self.read(key)
        other = self.choices()[0]['key']
        self.assertNotEqual(other,key)
        with c.worker.connect() as db:
            db.execute("UPDATE dispatches SET state='running' WHERE id='new-dispatch'")
        with self.assertRaises(Problem):
            self.choices()
        with self.assertRaises(Problem):
            self.read(other)
        c.http.assert_not_called()

    def test_inconsistent_record_or_schema_never_reaches_file(self):
        c = self.ctx
        original = c.job
        for delta in (dict(job_id='wrong'),dict(status='processing'),dict(error='reason'),dict(finished_at=None),
                      dict(files=[c.entry,c.entry]),dict(files=[dict(c.entry, job_id='old')]),
                      dict(files=[dict(c.entry,id='../file')]),dict(files=[dict(c.entry,size_bytes=1)])):
            c.job = dict(original, **delta)
            with self.assertRaises(Problem):
                self.choices()
        c.job = original
        del c.doc['paths'][FILE]
        with self.assertRaises(Problem):
            self.choices()
        c.http.assert_not_called()

    def test_download_errors_are_specific_and_do_not_echo_private_information(self):
        c = self.ctx
        key = self.choices()[0]['key']
        private = 'private-owner/synthetic-key'
        for headers, reason in [({'Content-Type':'text/html; secret='+private},'content type'),
                                ({'Content-Length':'12'},'length'),({'Content-Encoding':'gzip'},'encoding'),
                                ({'Transfer-Encoding':'chunked','Content-Length':str(len(c.raw))},'transfer metadata')]:
            c.headers.clear()
            c.headers.update({'Content-Type':'model/gltf-binary',**headers})
            with self.assertRaises(Problem) as caught:
                self.read(key)
            self.assertIn(reason, caught.exception.message)
            self.assertNotIn(private, caught.exception.message)
        c.response.read.assert_not_called()
        c.headers.clear()
        c.headers.update({'Content-Type':'application/octet-stream'})
        for answer, reason in [(lambda _:c.raw[:-1],'expected'),(lambda _:b'x'*len(c.raw),'checksum'),
                               (TimeoutError(private),'timed out'),(OSError(private),'interrupted')]:
            c.response.read.side_effect = answer
            with self.assertRaises(Problem) as caught:
                self.read(key)
            self.assertIn(reason, caught.exception.message)
            self.assertNotIn(private, caught.exception.message)
        self.assertFalse(c.previews.info('boat')['attached'])

    def test_invalid_glb_and_open_geometry_do_not_consume_attachment(self):
        c = self.ctx
        for raw in (b'x'*90,test_print_exports.fixture(open_mesh=True)):
            c.raw = raw
            c.entry.update(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            with self.assertRaises(Problem):
                self.read(self.choices()[0]['key'])
        self.assertFalse(c.previews.info('boat')['attached'])

    def test_changed_during_download_is_refused(self):
        c = self.ctx
        key = self.choices()[0]['key']
        def change(_):
            c.entry.update(storage_key='replaced.glb')
            return c.raw
        c.response.read.side_effect = change
        with self.assertRaises(Problem):
            self.read(key)
        self.assertFalse(c.previews.info('boat')['attached'])

    def test_attachment_race_and_existing_attachment(self):
        c = self.ctx
        key = self.choices()[0]['key']
        other = test_print_exports.fixture(texture=True)
        def attach(_):
            c.previews.attach('boat', other)
            return c.raw
        c.response.read.side_effect = attach
        with self.assertRaises(Problem):
            self.read(key)
        c.reads.clear()
        self.assertEqual(self.choices(), [])
        with self.assertRaises(Problem):
            self.read(key)
        self.assertEqual(c.previews.read('boat'), other)
        with c.store.connection() as db:
            db.execute("UPDATE asset_previews SET job='other'")
        with self.assertRaises(Problem):
            self.choices()
        self.assertEqual(c.reads, [])
        self.assertEqual(c.http.call_count,1)
