"""Synthetic Shapecast terminal status and handoff checks. No live engines."""
from pathlib import Path
import unittest

import test_cloud
from auto_asset import _model
from common import Manager, Problem
from coordinator import Coordinator, Store
from nodes import NodeClient
from worker import Worker


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.file = dict(id='mesh', job_id='sample', file_kind='model',
                         content_type='model/gltf-binary', size_bytes=400)
        self.job = dict(id='sample', status='complete', kind='prop',
                        finished_at='2025-01-02T12:34:56.123456Z', files=[self.file])
        self.manager = Manager(self.transport, 'fixture-key')
        _, digest, _ = self.manager.schema()
        self.session = {'jobs': {'sample': digest}}

    def transport(self, engine, path, token, body, timeout):
        self.assertEqual(engine, 'shapecast')
        self.assertIsNone(body)
        return {'/openapi.json': test_cloud.contract(), '/v1/system': {},
                '/v1/jobs/sample': self.job}[path]

    def status(self):
        return self.manager.job(self.session, 'sample')['status']

    def test_complete_is_canonical_for_monitor_and_handoff(self):
        for fields in ({}, dict(finished_at='2025-01-02T12:34:56-07:00',
                                error='', error_code=None)):
            self.job.update(fields)
            self.assertEqual(self.status(), 'completed')
            self.assertEqual(_model(self.manager, 'sample'), self.file)
            self.assertEqual(self.job['status'], 'complete')

    def test_conflicting_or_incomplete_evidence_never_unlocks(self):
        original = self.job
        for fields in (dict(id='other'), dict(id=None), dict(job_id='other'),
                       dict(error='interrupted'), dict(error_code='out_of_vram'),
                       dict(error=False), dict(error_code=0), dict(finished_at=None),
                       dict(finished_at='2025-02-30T01:02:03Z'),
                       dict(finished_at='2025-01-02T12:34:56'),
                       dict(finished_at='2025-01-02T12:34:56+99:00'),
                       dict(status='COMPLETE'), dict(status='complete '), dict(status='done')):
            with self.subTest(fields=fields):
                self.job = dict(original, **fields)
                self.assertEqual(self.status(), 'unknown')
                with self.assertRaises(Problem):
                    _model(self.manager, 'sample')

    def test_existing_status_vocabulary_is_preserved(self):
        for status in ('completed', 'succeeded', 'running', 'failed', 'cancelled'):
            self.job = {'status': status}
            self.assertEqual(self.status(), status)

    def test_completion_is_independent_of_model_availability(self):
        original = self.job
        for fields in (dict(files=[]), dict(kind='rig'),
                       dict(files=[dict(self.file, job_id='other')]),
                       dict(files=[self.file, dict(self.file, id='second')])):
            with self.subTest(fields=fields):
                self.job = dict(original, **fields)
                self.assertEqual(self.status(), 'completed')
                with self.assertRaises(Problem):
                    _model(self.manager, 'sample')

    def test_existing_unknown_dispatch_reconciles_without_submission(self):
        temp = test_cloud.test_temp()
        self.addCleanup(temp.cleanup)
        store = Store(Path(temp.name) / 'projects.sqlite3')
        store.create(dict(id='project', state='needs_attention', created=1, dispatchId='attempt',
                          tasks=dict(asset=dict(state='unknown', nodeId='gpu', jobId='sample'),
                                     writing=dict(state='completed', output='Original text'))))
        spec = dict(id='gpu', transport='local', capabilities=['shapecast', 'qwen'])
        worker = Worker(temp.name, 'gpu', spec['capabilities'], self.transport, lambda: 'fixture-key')
        with worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('attempt','ticket','unknown','sample','hash',1)")
        self.job.update(error='ambiguous')
        cloud = Coordinator(dict(director='gpu', nodes=[spec]),
                            {'gpu': NodeClient(spec, temp.name, worker)}, store, poll_interval=100)
        self.addCleanup(cloud.close)
        test_cloud.wait_for(lambda: store.get('project'), lambda w: w['tasks']['asset']['state']=='unknown')
        self.assertTrue(store.owns_gpu('gpu', 'project'))
        self.job.update(error=None)
        cloud.reconcile('project')
        result = test_cloud.wait_for(lambda: store.get('project'), lambda w: w['state']=='completed')
        self.assertEqual(result['result']['writing'], 'Original text')
        self.assertEqual(result['result']['asset']['jobId'], 'sample')
        self.assertEqual(store.reservations(), [])
        with worker.connect() as db:
            rows = db.execute('SELECT id, state, job FROM dispatches').fetchall()
        self.assertEqual(list(map(tuple, rows)), [('attempt', 'completed', 'sample')])
