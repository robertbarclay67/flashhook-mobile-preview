"""Offline coordinator and worker ledgers, synthetic Shapecast file API."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_cloud
import test_shape_compat
import test_print_exports
from auto_asset import ensure_asset
from common import Problem
from coordinator import Store
from previews import Previews, MAX_PREVIEW
from references import FILE, JOB
from worker import Worker


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = test_cloud.test_temp()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.store = Store(folder / 'projects.sqlite3')
        self.previews = Previews(self.store)
        self.store.create(dict(
            id='boat', state='completed', dispatchId='retry-dispatch',
            tasks=dict(asset=dict(state='completed', jobId='retry-job', engine='shapecast',
                                  nodeId='gpu', acceptedBy='gpu'), writing=dict(state='completed')),
            retrySource=dict(job='failed-job', dispatch='failed-dispatch'),
            assetAttempts=[dict(jobId='failed-job', state='failed')]))
        self.doc = test_shape_compat.Compatibility().doc()
        self.doc['paths'].update({JOB: {'get': {}}, FILE: {'get': {}}})
        self.raw = test_print_exports.fixture()
        self.entry = dict(id='final-file', job_id='retry-job', file_kind='model',
                          content_type='model/gltf-binary', size_bytes=len(self.raw),
                          storage_key='not-a-download-route/output.glb',
                          sha256=hashlib.sha256(self.raw).hexdigest())
        self.job = dict(id='retry-job', kind='prop', status='completed', files=[
            dict(id='image', file_kind='reference', content_type='image/png'),
            self.entry])
        self.reads = []

        class Transport:
            def verify_generation_auth(_, token):
                return token == 'synthetic-key'

            def __call__(_, engine, path, token, body, timeout):
                self.assertEqual(engine, 'shapecast')
                self.assertIsNone(body)
                self.reads.append(path)
                return {'/openapi.json': self.doc, '/v1/system': {},
                        '/v1/jobs/retry-job': self.job}[path]

        self.worker = Worker(folder, 'gpu', ['shapecast'], Transport(), lambda: 'synthetic-key')
        with self.worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('failed-dispatch','first','failed','failed-job','hash',0)")
            db.execute("INSERT INTO dispatches VALUES ('retry-dispatch','second','succeeded','retry-job','hash',1)")
        self.client = SimpleNamespace(spec=dict(transport='local'), worker=self.worker)
        self.cloud = SimpleNamespace(store=self.store, clients=dict(gpu=self.client))
        stub = patch('auto_asset.http.client.HTTPConnection')
        self.http = stub.start()
        self.addCleanup(stub.stop)
        self.response = self.http.return_value.getresponse.return_value
        self.response.status = 200
        self.headers = {'Content-Type': 'application/octet-stream'}
        self.response.getheader.side_effect = self.headers.get
        self.response.read.side_effect = lambda count: self.raw[:count]

    def run_import(self, job='retry-job'):
        return ensure_asset(self.previews, 'boat', job, cloud=self.cloud)

    def test_retry_uses_exact_completed_dispatch_once_and_reuses_private_copy(self):
        self.assertEqual(self.run_import(), self.raw)
        self.http.assert_called_once_with('127.0.0.1', 47607, timeout=20)
        self.http.return_value.request.assert_called_once_with(
            'GET', '/v1/files/final-file/download', headers={'Authorization': 'Bearer synthetic-key'})
        self.assertEqual(self.reads.count('/v1/jobs/retry-job'), 2)
        self.assertEqual(self.previews.read('boat'), self.raw)
        self.reads.clear()
        self.assertEqual(self.run_import(), self.raw)
        self.assertEqual(self.reads, [])
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.store.get('boat')['retrySource']['job'], 'failed-job')

    def test_existing_immutable_job_binding(self):
        self.previews.attach('boat', self.raw)
        self.assertEqual(self.run_import(), self.raw)
        with self.assertRaises(Problem):
            self.run_import('failed-job')
        with self.store.connection() as db:
            db.execute("UPDATE asset_previews SET job='different'")
        with self.assertRaises(Problem):
            self.run_import()
        self.assertFalse(self.reads)
        self.http.assert_not_called()

    def test_worker_and_workflow_must_agree(self):
        self.cloud.demo = True
        with self.assertRaises(Problem):
            self.run_import()
        self.cloud.demo = False
        self.client.spec['transport'] = 'ssh'
        with self.assertRaises(Problem):
            self.run_import()
        self.client.spec['transport'] = 'local'
        for state, job in [('running', 'retry-job'), ('failed', 'retry-job'), ('completed', 'wrong')]:
            with self.worker.connect() as db:
                db.execute("UPDATE dispatches SET state=?,job=? WHERE id='retry-dispatch'", (state, job))
            with self.assertRaises(Problem):
                self.run_import()
        self.assertFalse(self.reads)
        self.http.assert_not_called()

    def test_unsupported_response_or_ambiguous_files(self):
        original = self.job
        for override in [
            dict(status='running'), dict(id='another'), dict(kind='rig'),
            dict(files=[]), dict(files=[self.entry, dict(self.entry, id='also-final')]),
            dict(files=[dict(self.entry, id='../../path')]),
            dict(files=[dict(self.entry, size_bytes=MAX_PREVIEW + 1)]),
            dict(files=[dict(self.entry, job_id='failed-job')]),
            dict(files=[dict(self.entry, file_kind='preview')]),
        ]:
            self.job = dict(original, **override)
            with self.assertRaises(Problem):
                self.run_import()
        self.job = original
        del self.doc['paths'][FILE]
        with self.assertRaises(Problem):
            self.run_import()
        self.http.assert_not_called()
        self.assertFalse(self.previews.info('boat')['attached'])

    def test_malformed_response_and_bad_geometry_leave_attachment_available(self):
        self.response.status = 302
        with self.assertRaises(Problem):
            self.run_import()
        self.response.read.assert_not_called()
        self.response.status = 200
        self.headers['Content-Type'] = 'text/html'
        with self.assertRaises(Problem):
            self.run_import()
        self.headers.clear()
        self.headers['Content-Type'] = 'model/gltf-binary'
        self.entry['sha256'] = '0' * 64
        with self.assertRaises(Problem):
            self.run_import()
        for raw in (b'x' * 90, test_print_exports.fixture(open_mesh=True)):
            self.raw = raw
            self.entry.update(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            with self.assertRaises(Problem):
                self.run_import()
        self.assertFalse(self.previews.info('boat')['attached'])
        # An owner may still attach a corrected copy.
        self.previews.attach('boat', test_print_exports.fixture())
        self.assertEqual(self.run_import(), test_print_exports.fixture())

    def test_job_changes_or_user_attaches_during_download(self):
        def change_job(size):
            self.store.change('boat', lambda w: w.update(dispatchId='failed-dispatch'))
            return self.raw
        self.response.read.side_effect = change_job
        with self.assertRaises(Problem):
            self.run_import()
        self.assertFalse(self.previews.info('boat')['attached'])
        self.store.change('boat', lambda w: w.update(dispatchId='retry-dispatch'))
        other = test_print_exports.fixture(texture=True)
        def manual_upload(size):
            self.previews.attach('boat', other)
            return self.raw
        self.response.read.side_effect = manual_upload
        with self.assertRaises(Problem):
            self.run_import()
        self.assertEqual(self.previews.read('boat'), other)
