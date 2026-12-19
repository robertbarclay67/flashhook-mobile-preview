import copy
import http.client
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_cloud import Engine, config, test_temp
from bridge import job_failure
from common import Problem
from coordinator import Coordinator, Store
from nodes import NodeClient
from server import CloudServer
from worker import Worker


class RecoveryEngine(Engine):
    def __init__(self):
        super().__init__()
        self.first_state = 'failed'
        self.failure = 'RuntimeError: engine exited with 3221225477; offline mode is enabled. Loading pipeline components...'

    def __call__(self, engine, path, token='', body=None, timeout=6):
        if path.startswith('/v1/jobs/'):
            self.calls.append((engine, path, copy.deepcopy(body)))
            if self.offline:
                raise Problem(502, 'Synthetic provider unavailable.')
            return {'status': self.first_state if path.endswith('/job_1') else 'complete', 'error': self.failure}
        result = super().__call__(engine, path, token, body, timeout)
        if path == '/v1/jobs':
            result['id'] = 'job_' + str(self.posts)
        return result


class AssetRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp()
        self.root = Path(self.tmp.name)
        self.engine = RecoveryEngine()
        self.cfg = config()
        self.store = Store(self.root / 'projects.sqlite3')
        self.clients = {n['id']: NodeClient(n, self.root, Worker(self.root / n['id'], n['id'], n['capabilities'],
                        self.engine, lambda: 'private-fixture-token')) for n in self.cfg['nodes']}
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=100)

    def tearDown(self):
        self.cloud.close()
        self.tmp.cleanup()

    def wait(self, get, predicate):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            value = get()
            if predicate(value):
                return value
            time.sleep(.01)
        self.fail('Timed out waiting for synthetic recovery state: ' + str(value))

    def failed_project(self):
        wid = self.cloud.create('Synthetic lighthouse and introduction.', '', 'gpu', 'director')['workflowId']
        self.wait(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_review')
        self.cloud.prepare(wid, {}, 'owner')
        reviewed = self.wait(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        self.cloud.start(wid, reviewed['review']['id'], True, 'owner')
        failed = self.wait(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'failed' and w['tasks']['writing']['state'] == 'completed')
        self.wait(lambda: wid in self.cloud._polling, lambda value: not value)
        return wid, failed

    def test_failure_classification_never_exposes_raw_provider_logs(self):
        raw = self.engine.failure + ' C:\\private\\credentials.txt Bearer secret-value'
        failure = job_failure(raw)
        self.assertEqual(failure['code'], 'engine_crash')
        self.assertEqual(failure['engineExitCode'], 3221225477)
        self.assertTrue(failure['offlineModeReported'])
        self.assertNotIn('secret-value', json.dumps(failure))
        self.assertNotIn('credentials.txt', json.dumps(failure))
        self.assertEqual(job_failure('engine exited with 1: CUDA out of memory')['code'], 'memory_exhausted')

    def test_terminal_check_refreshes_failure_without_submitting(self):
        wid, before = self.failed_project()
        self.engine.failure = 'CUDA out of memory'
        self.cloud.reconcile(wid)
        checked = self.wait(lambda: self.store.get(wid), lambda w: w['tasks']['asset'].get('failure', {}).get('code') == 'memory_exhausted')
        self.assertEqual(checked['tasks']['asset']['checkState'], 'checked')
        self.assertGreater(checked['tasks']['asset']['lastChecked'], 0)
        self.assertEqual(checked['tasks']['writing'], before['tasks']['writing'])
        self.assertEqual(self.engine.posts, 1)

    def test_retry_requires_fresh_approval_and_preserves_writing_and_old_dispatch(self):
        wid, before = self.failed_project()
        old_dispatch = before['dispatchId']
        writes = sum(path == '/api/chat' and 'text' in (body or {}).get('format', {}).get('properties', {}) for _, path, body in self.engine.calls)
        self.cloud.retry_asset(wid, 'owner')
        reviewed = self.wait(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        self.assertEqual(self.engine.posts, 1, 'Reviewing a retry must not submit it')
        self.assertEqual(reviewed['tasks']['writing'], before['tasks']['writing'])
        self.assertEqual(reviewed['assetAttempts'][0]['dispatchId'], old_dispatch)
        self.assertEqual(reviewed['assetAttempts'][0]['asset']['jobId'], 'job_1')
        with self.assertRaises(Problem):
            self.cloud.start(wid, reviewed['review']['id'], True, 'different-session')
        self.cloud.start(wid, reviewed['review']['id'], True, 'owner')
        completed = self.wait(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'completed')
        self.assertEqual(completed['tasks']['asset']['jobId'], 'job_2')
        self.assertNotEqual(completed['dispatchId'], old_dispatch)
        self.assertEqual(completed['tasks']['writing'], before['tasks']['writing'])
        self.assertEqual(self.engine.posts, 2)
        self.assertEqual(writes, sum(path == '/api/chat' and 'text' in (body or {}).get('format', {}).get('properties', {}) for _, path, body in self.engine.calls))
        self.assertEqual(self.clients['gpu'].call('status', dispatchId=old_dispatch)['state'], 'failed')

    def test_retry_refuses_uncertain_or_changed_provider_record(self):
        wid, before = self.failed_project()
        self.engine.first_state = 'running'
        with self.assertRaises(Problem):
            self.cloud.retry_asset(wid, 'owner')
        self.assertEqual(self.store.get(wid)['dispatchId'], before['dispatchId'])
        self.store.change(wid, lambda w: w['tasks']['asset'].update(state='uncertain'))
        with self.assertRaises(Problem):
            self.cloud.retry_asset(wid, 'owner')
        self.assertEqual(self.engine.posts, 1)

    def test_failed_check_preserves_original_failure_and_writing(self):
        wid, before = self.failed_project()
        self.engine.offline = True
        self.cloud.reconcile(wid)
        checked = self.wait(lambda: self.store.get(wid), lambda w: w['tasks']['asset'].get('checkState') == 'error')
        self.assertEqual(checked['tasks']['asset']['failure'], before['tasks']['asset']['failure'])
        self.assertEqual(checked['tasks']['asset']['diagnostic'], before['tasks']['asset']['diagnostic'])
        self.assertEqual(checked['tasks']['writing'], before['tasks']['writing'])
        self.assertTrue(checked['tasks']['asset']['retryBlocked'])
        self.assertEqual(self.engine.posts, 1)

    def test_stale_check_cannot_overwrite_a_different_attempt(self):
        wid, before = self.failed_project()
        self.store.change(wid, lambda w: w.update(dispatchId='different-dispatch'))
        current = self.store.get(wid)
        with patch.object(self.cloud, 'call', return_value={'state':'failed','jobId':'job_1','diagnostic':'Stale diagnostic'}):
            self.cloud._poll(wid, before)
        self.assertEqual(self.store.get(wid), current)

    def test_retry_http_route_requires_an_authorized_session(self):
        wid, _ = self.failed_project()
        server = CloudServer(0, 'private-test-session-phrase', self.cloud)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            connection.request('POST', '/api/cloud/retry-asset', json.dumps({'workflowId':wid}),
                               {'Origin':server.origin,'Content-Type':'application/json'})
            response = connection.getresponse()
            self.assertEqual(response.status, 401)
            response.read()
            connection.close()
            self.assertEqual(self.engine.posts, 1)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
