import copy
import http.client
import io
import json
from pathlib import Path
import sys
import tempfile
import secrets
import shutil
import threading
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import PROTOCOL, Problem, canonical, validate_plan
from coordinator import Coordinator, Store
from nodes import NodeClient, load_config
from server import CloudServer, InstanceLock
from worker import Worker

TEST_TEMP = Path(__file__).resolve().parents[1] / '.test-temp'
TEST_TEMP.mkdir(exist_ok=True)


def test_temp():
    # Windows Python's mode-0700 TemporaryDirectory ACL excludes the restricted
    # execution token here. Ordinary inherited workspace permissions are enough
    # for disposable fixtures; no real credentials are placed in these folders.
    class Directory:
        def __init__(self):
            self.path = TEST_TEMP / ('fixture-' + secrets.token_hex(12))
            self.path.mkdir()
            self.name = str(self.path)
        def cleanup(self):
            target = self.path.resolve()
            target.relative_to(TEST_TEMP.resolve())
            if target.name.startswith('fixture-') and target.exists():
                shutil.rmtree(target)
        def __enter__(self): return self.name
        def __exit__(self, *_): self.cleanup()
    return Directory()

PLAN = {'summary': 'Make a lighthouse and its scene introduction.', 'assetPrompt': 'A stylized copper-roofed lighthouse.',
        'writingTask': 'Write a short seaside scene introduction.'}
PAYLOAD = {'prompt': PLAN['assetPrompt']}


def contract():
    return {'openapi': '3.0.3', 'security': [{'Bearer': []}], 'components': {
        'securitySchemes': {'Bearer': {'type': 'http', 'scheme': 'bearer'}}},
        'paths': {'/v1/jobs': {'post': {'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object', 'required': ['prompt'], 'properties': {'prompt': {'type': 'string', 'minLength': 1, 'maxLength': 2000}}}}}}}},
            '/v1/jobs/{job_id}': {'get': {}}}}


class Engine:
    def __init__(self):
        self.doc = contract()
        self.posts = 0
        self.state = 'running'
        self.calls = []
        self.offline = False
        self.uncertain = False
        self.overlap = False
        self.submit_seen = threading.Event()
        self.write_seen = threading.Event()
        self.plan_override = None

    def verify_generation_auth(self, token):
        return bool(token)

    def __call__(self, engine, path, token='', body=None, timeout=6):
        self.calls.append((engine, path, copy.deepcopy(body)))
        if self.offline:
            raise Problem(502, 'Synthetic engine offline.')
        if path == '/api/tags': return {'models': [{'name': 'qwen3:4b'}]}
        if path == '/api/chat':
            if 'summary' in body.get('format', {}).get('properties', {}):
                return {'done': True, 'message': {'content': canonical(self.plan_override or PLAN)}}
            self.write_seen.set()
            if self.overlap and not self.submit_seen.wait(3):
                raise AssertionError('Writing did not overlap GPU dispatch.')
            return {'done': True, 'message': {'content': canonical({'text': 'The lighthouse welcomed the evening tide.'})}}
        if path == '/v1/system': return {'version': 'synthetic'}
        if path == '/openapi.json': return copy.deepcopy(self.doc)
        if path == '/v1/jobs':
            self.posts += 1; self.submit_seen.set()
            if self.overlap and not self.write_seen.wait(3):
                raise AssertionError('GPU dispatch waited for writing.')
            if self.uncertain: raise Problem(502, 'Synthetic timeout after accepting a job.')
            return {'id': 'job_1', 'secret': token, 'output': 'C:/private/asset.glb'}
        if path == '/v1/jobs/job_1': return {'status': self.state, 'secret': token, 'output': 'C:/private/asset.glb'}
        raise AssertionError(path)


def config():
    # Physical nodes are synthetic independent adapters, not fake hardware claims.
    return {'director': 'director', 'nodes': [
        {'id': 'director', 'label': 'Synthetic Qwen director', 'capabilities': ['qwen'], 'transport': 'local'},
        {'id': 'gpu', 'label': 'Synthetic GPU worker', 'capabilities': ['shapecast'], 'transport': 'ssh',
         'sshAlias': 'test-gpu', 'python': r'C:\Python\python.exe', 'root': r'C:\FlashHook'}]}


def wait_for(getter, predicate, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = getter()
        if predicate(value): return value
        time.sleep(.01)
    raise AssertionError('Expected state was not reached: ' + str(getter()))


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp()
        self.engine = Engine()
        self.token = 'fixture-secret-long-123'
        self.worker = Worker(self.tmp.name, 'gpu', ['shapecast'], self.engine, lambda: self.token)

    def tearDown(self): self.tmp.cleanup()

    def call(self, operation, **data):
        return self.worker.handle(dict(data, protocol=PROTOCOL, nodeId='gpu', operation=operation))['result']

    def reviewed(self): return self.call('prepare', payload=PAYLOAD)

    def submit(self, review, dispatch='dispatch_1', **overrides):
        args = dict(dispatchId=dispatch, payload=PAYLOAD, ticket=review['ticket'], approved=True)
        args.update(overrides)
        return self.call('submit', **args)

    def test_health_schema_and_review_never_generate(self):
        self.assertTrue(self.call('health')['capabilities']['shapecast']['ready'])
        self.assertIn('schema', self.call('prepare', payload=None))
        self.assertEqual(self.reviewed()['payload'], PAYLOAD)
        self.assertEqual(self.engine.posts, 0)

    def test_qwen_writing_returns_only_validated_final_text(self):
        worker = Worker(self.tmp.name, 'qwen', ['qwen'], self.engine)
        result = worker.handle(dict(protocol=PROTOCOL, nodeId='qwen', operation='write', instruction='Write one sentence.'))['result']
        self.assertEqual(result, {'text': 'The lighthouse welcomed the evening tide.'})
        request = next(body for _, path, body in self.engine.calls if path == '/api/chat')
        self.assertEqual(request['format']['required'], ['text'])
        self.assertFalse(request['format']['additionalProperties'])
        self.assertEqual(self.engine.posts, 0)

    def test_qwen_writing_rejects_bad_shapes_and_truncated_drafts(self):
        for content, reason in (({'analysis': 'not a draft'}, 'stop'),
                                ({'text': None}, 'stop'), ({'text': ' '}, 'stop'),
                                ({'text': 'draft', 'extra': 'unrequested'}, 'stop'),
                                ({'text': 'truncated draft'}, 'length')):
            def engine(kind, path, token='', body=None, timeout=6):
                if path == '/api/chat':
                    return {'done': True, 'done_reason': reason, 'message': {'content': canonical(content)}}
                return self.engine(kind, path, token, body, timeout)
            worker = Worker(self.tmp.name, 'qwen', ['qwen'], engine)
            with self.subTest(content=content, reason=reason), self.assertRaises(Problem):
                worker.handle(dict(protocol=PROTOCOL, nodeId='qwen', operation='write', instruction='Write one sentence.'))
        self.assertEqual(self.engine.posts, 0)

    def test_valid_ticket_submits_once_and_survives_worker_restart(self):
        review = self.reviewed()
        self.assertEqual(self.submit(review)['state'], 'submitted')
        self.worker = Worker(self.tmp.name, 'gpu', ['shapecast'], self.engine, lambda: self.token)
        self.assertEqual(self.submit(review)['jobId'], 'job_1')
        self.assertEqual(self.engine.posts, 1)

    def test_ticket_cannot_be_reused_for_different_dispatch(self):
        review = self.reviewed(); self.submit(review)
        with self.assertRaises(Problem): self.submit(review, 'dispatch_2')
        self.assertEqual(self.engine.posts, 1)

    def test_missing_approval_or_tampered_payload_signature_identity(self):
        for kind in ('approval', 'payload', 'signature', 'node'):
            review = self.reviewed()
            overrides = {}
            if kind == 'approval': overrides['approved'] = False
            if kind == 'payload': overrides['payload'] = {'prompt': 'changed'}
            if kind == 'signature': review['ticket']['signature'] = 'wrong'
            if kind == 'node': review['ticket']['nodeId'] = 'other'
            with self.subTest(kind=kind), self.assertRaises(Problem): self.submit(review, **overrides)
        self.assertEqual(self.engine.posts, 0)

    def test_expired_ticket_changed_token_and_schema_block(self):
        review = self.reviewed()
        with patch('worker.time.time', return_value=time.time() + 400), self.assertRaises(Problem): self.submit(review)
        self.token = 'different-secret'
        with self.assertRaises(Problem): self.submit(review)
        review = self.reviewed(); self.engine.doc['info'] = {'version': 'changed'}
        with self.assertRaises(Problem): self.submit(review)
        self.assertEqual(self.engine.posts, 0)

    def test_timeout_is_durable_uncertainty_and_blocks_next_generation(self):
        self.engine.uncertain = True
        review = self.reviewed()
        self.assertEqual(self.submit(review)['state'], 'uncertain')
        self.assertEqual(self.submit(review)['state'], 'uncertain')
        self.assertEqual(self.call('status', dispatchId='dispatch_1')['state'], 'uncertain')
        with self.assertRaises(Problem): self.submit(self.reviewed(), 'dispatch_2')
        self.assertEqual(self.engine.posts, 1)

    def test_status_releases_capacity_after_terminal_job_only(self):
        self.submit(self.reviewed())
        with self.assertRaises(Problem): self.submit(self.reviewed(), 'dispatch_2')
        self.engine.state = 'completed'
        result = self.call('status', dispatchId='dispatch_1')
        self.assertEqual(result['state'], 'completed')
        self.assertNotIn('output', result); self.assertNotIn('secret', result)
        self.submit(self.reviewed(), 'dispatch_2'); self.assertEqual(self.engine.posts, 2)

    def test_unknown_dispatch_or_capability_and_protocol_rejected(self):
        with self.assertRaises(Problem): self.call('status', dispatchId='nonexistent')
        with self.assertRaises(Problem): self.call('write', instruction='text')
        for req in ({}, {'protocol': PROTOCOL, 'nodeId': 'evil', 'operation': 'health'},
                    {'protocol': PROTOCOL, 'nodeId': 'gpu', 'operation': 'shell'}):
            with self.assertRaises(Problem): self.worker.handle(req)

    def test_busy_worker_rejects_without_submission(self):
        owner = self.worker.acquire()
        try:
            with self.assertRaises(Problem): self.reviewed()
        finally: self.worker.release(owner)

    def test_bad_schema_bad_payload_and_secret_in_prompt_rejected(self):
        with self.assertRaises(Problem): self.call('prepare', payload={'prompt': self.token})
        with self.assertRaises(Problem): self.call('prepare', payload={'prompt': 'x', 'url': 'http://evil'})
        self.engine.doc['paths'] = {}
        with self.assertRaises(Problem): self.reviewed()
        self.assertEqual(self.engine.posts, 0)

    def test_reviewed_installed_0331_adapter_is_used_by_worker(self):
        raw = json.loads((Path(__file__).resolve().parents[2] / 'local-bridge' / 'shapecast-0.3.31-job-create.json').read_text())
        self.engine.doc = {'openapi': '3.1.0', 'info': {'title': 'Shapecast Core', 'version': '0.3.31'},
            'components': {'schemas': {'JobCreate': raw}}, 'paths': {'/v1/jobs': {'post': {'requestBody': {
                'required': True, 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/JobCreate'}}}}}}}}
        review = self.reviewed()
        self.assertEqual(review['payload'], PAYLOAD)
        self.assertEqual(self.submit(review)['state'], 'submitted')


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp()
        self.engine = Engine()
        self.store = Store(Path(self.tmp.name) / 'projects.sqlite3')
        self.cfg = config()
        self.clients = {}
        for spec in self.cfg['nodes']:
            worker = Worker(Path(self.tmp.name) / spec['id'], spec['id'], spec['capabilities'], self.engine, lambda: 'fixture-secret-long-123')
            self.clients[spec['id']] = NodeClient(spec, self.tmp.name, worker)
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=100)

    def tearDown(self): self.cloud.close(); self.tmp.cleanup()

    def plan(self):
        wid = self.cloud.create('Create a lighthouse and a short introduction.', 'Copper roof.', 'gpu', 'director')['workflowId']
        wait_for(lambda: self.store.get(wid), lambda w: w['state'] != 'planning')
        return wid

    def review(self, wid):
        self.cloud.prepare(wid, {}, 'session_one')
        wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        return self.store.get(wid)['review']['id']

    def start(self, wid):
        return self.cloud.start(wid, self.review(wid), True, 'session_one')

    def test_qwen_plans_bounded_tasks_without_generation(self):
        wid = self.plan(); w = self.store.get(wid)
        self.assertEqual(w['plan'], PLAN)
        self.assertEqual(set(w['tasks']), {'asset', 'writing'})
        self.assertEqual(self.engine.posts, 0)

    def test_parallel_overlap_and_dependency_join(self):
        self.engine.overlap = True
        wid = self.plan(); self.start(wid)
        w = wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['writing']['state'] == 'completed' and w['tasks']['asset'].get('jobId'))
        self.assertTrue(self.engine.submit_seen.is_set() and self.engine.write_seen.is_set())
        self.assertNotEqual(w['state'], 'completed')
        self.assertIsNone(w['result'])
        self.engine.state = 'completed'; self.cloud.reconcile(wid)
        w = wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'completed')
        self.assertEqual(w['result']['asset']['jobId'], 'job_1')
        self.assertIn('evening tide', w['result']['writing'])
        self.assertEqual(self.engine.posts, 1)

    def test_locked_constraints_are_added_by_software(self):
        wid = self.plan(); self.review(wid)
        payload = self.store.get(wid)['review']['payload']
        self.assertIn('Locked constraints: Copper roof.', payload['prompt'])

    def test_cross_session_replay_and_expiry_rejected(self):
        wid = self.plan(); rid = self.review(wid)
        with self.assertRaises(Problem): self.cloud.start(wid, rid, True, 'other_session')
        with self.assertRaises(Problem): self.cloud.start(wid, rid, 'true', 'session_one')
        self.store.change(wid, lambda w: w['review'].update(expires=0))
        with self.assertRaises(Problem): self.cloud.start(wid, rid, True, 'session_one')
        self.assertEqual(self.engine.posts, 0)

    def test_start_is_atomic_and_single_use(self):
        wid = self.plan(); rid = self.review(wid)
        self.cloud.start(wid, rid, True, 'session_one')
        with self.assertRaises(Problem): self.cloud.start(wid, rid, True, 'session_one')
        wait_for(lambda: self.engine.posts, lambda n: n == 1)

    def test_bad_plan_with_commands_is_never_dispatched(self):
        self.engine.plan_override = dict(PLAN, shell='delete files', node='evil')
        wid = self.plan()
        self.assertEqual(self.store.get(wid)['state'], 'needs_attention')
        self.assertEqual(self.engine.posts, 0)

    def test_unsupported_node_and_payload_fail_closed(self):
        with self.assertRaises(Problem): self.cloud.create('brief', '', 'director', 'gpu')
        wid = self.plan()
        with self.assertRaises(Problem): self.cloud.prepare(wid, [], 'session_one')
        self.cloud.prepare(wid, {'arbitrary_url': 'http://evil'}, 'session_one')
        w = wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_review' and bool(w.get('diagnostic')))
        self.assertEqual(w['state'], 'awaiting_review')
        self.assertEqual(self.engine.posts, 0)

    def test_restarting_does_not_resume_generation_or_approvals(self):
        wid = self.plan(); self.start(wid)
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['asset'].get('jobId') is not None)
        self.cloud.close()
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=100)
        self.assertEqual(self.engine.posts, 1)
        self.cloud.reconcile(wid)
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'running')
        self.assertEqual(self.engine.posts, 1)

    def test_approval_does_not_survive_restart(self):
        wid = self.plan(); self.review(wid)
        self.cloud.close(); self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=100)
        self.assertNotIn('review', self.store.get(wid))
        self.assertEqual(self.engine.posts, 0)

    def test_disconnected_worker_does_not_erase_completed_writing(self):
        wid = self.plan(); self.start(wid)
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['writing']['state'] == 'completed' and w['tasks']['asset'].get('jobId'))
        self.engine.offline = True; self.cloud.reconcile(wid)
        w = wait_for(lambda: self.store.get(wid), lambda w: 'unavailable' in w['tasks']['asset'].get('diagnostic', ''))
        self.assertEqual(w['tasks']['writing']['state'], 'completed')
        self.assertEqual(w['tasks']['asset']['jobId'], 'job_1')
        self.assertEqual(self.engine.posts, 1)

    def test_cancel_before_dispatch_and_refuse_after(self):
        wid = self.plan(); self.cloud.cancel(wid)
        self.assertEqual(self.store.get(wid)['state'], 'cancelled')
        with self.assertRaises(Problem): self.review(wid)
        wid = self.plan(); self.start(wid)
        wait_for(lambda: self.store.get(wid), lambda w: bool(w.get('dispatchId')))
        with self.assertRaises(Problem): self.cloud.cancel(wid)

    def test_snapshot_never_exports_worker_ticket(self):
        wid = self.plan(); self.review(wid)
        visible = self.cloud.snapshot('session_one')['workflows'][0]['review']
        self.assertNotIn('ticket', visible)
        other = self.cloud.snapshot('other')['workflows'][0]['review']
        self.assertEqual(other, {'otherSession': True})

    def test_interrupted_writing_is_not_rerun_on_restart(self):
        wid = self.plan(); self.start(wid)
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['writing']['state'] == 'completed' and w['tasks']['asset'].get('jobId'))
        self.cloud.close()
        self.store.change(wid, lambda w: w['tasks']['writing'].update(state='running', output=''))
        writes_before = sum(path == '/api/chat' and 'text' in (body or {}).get('format', {}).get('properties', {}) for _, path, body in self.engine.calls)
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=100)
        self.assertEqual(self.store.get(wid)['tasks']['writing']['state'], 'interrupted')
        self.assertEqual(sum(path == '/api/chat' and 'text' in (body or {}).get('format', {}).get('properties', {}) for _, path, body in self.engine.calls), writes_before)


class ConfigTransportTests(unittest.TestCase):
    def config_file(self, data):
        tmp = test_temp(); self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'config.json'; path.write_text(canonical(data), encoding='utf-8'); return path

    def test_valid_cluster_config(self):
        self.assertEqual(load_config(self.config_file(config()))['director'], 'director')

    def test_injection_duplicate_host_and_unknown_capability_rejected(self):
        for kind in ('alias', 'path', 'capability', 'duplicate'):
            c = config()
            if kind == 'alias': c['nodes'][1]['sshAlias'] = 'host;rm'
            if kind == 'path': c['nodes'][1]['root'] = "C:\\x'; evil"
            if kind == 'capability': c['nodes'][1]['capabilities'] = ['shell']
            if kind == 'duplicate': c['nodes'].append(dict(c['nodes'][0], id='second_local'))
            with self.subTest(kind=kind), self.assertRaises((ValueError, Problem)): load_config(self.config_file(c))

    def test_ssh_pins_host_and_sends_content_on_stdin_only(self):
        with patch('nodes.subprocess.run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = canonical({'protocol': PROTOCOL, 'nodeId': 'gpu', 'result': {'capabilities': {}}}).encode()
            client = NodeClient(config()['nodes'][1], '.')
            client.call('health', arbitrary='a project string with "quotes" and $commands')
            args = run.call_args.args[0]
            self.assertIn('StrictHostKeyChecking=yes', args); self.assertIn('BatchMode=yes', args)
            self.assertNotIn('a project string', ' '.join(args))
            self.assertIn(b'project string', run.call_args.kwargs['input'])

    def test_response_identity_is_verified(self):
        with patch('nodes.subprocess.run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = canonical({'protocol': PROTOCOL, 'nodeId': 'wrong', 'result': {}}).encode()
            with self.assertRaises(Problem): NodeClient(config()['nodes'][1], '.').call('health')

    def test_single_owner_state_lock(self):
        with test_temp() as folder:
            first = InstanceLock(folder)
            try:
                with self.assertRaises(Problem): InstanceLock(folder)
            finally: first.close()
            second = InstanceLock(folder); second.close()


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp(); self.engine = Engine(); cfg = config()
        clients = {n['id']: NodeClient(n, self.tmp.name, Worker(Path(self.tmp.name) / n['id'], n['id'], n['capabilities'], self.engine, lambda: 'fixture-secret-long-123')) for n in cfg['nodes']}
        self.cloud = Coordinator(cfg, clients, Store(Path(self.tmp.name) / 'projects.sqlite3'), poll_interval=100)
        self.server = CloudServer(0, 'test-cloud-passphrase', self.cloud)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.cloud.close(); self.tmp.cleanup()

    def request(self, path, data=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        h = {'Host': self.server.authority, **(headers or {})}
        if data is not None: h = {'Origin': self.server.origin, 'Content-Type': 'application/json', **h}
        conn.request('POST' if data is not None else 'GET', path, canonical(data) if data is not None else None, h)
        r = conn.getresponse(); out = r.status, dict(r.getheaders()), r.read(); conn.close(); return out

    def unlock(self):
        _, h, body = self.request('/api/session')
        headers = {'Cookie': h['Set-Cookie'].split(';')[0], 'X-FlashHook-CSRF': json.loads(body)['csrf']}
        status, h, body = self.request('/api/unlock', {'passphrase': 'test-cloud-passphrase'}, headers)
        self.assertEqual(status, 200)
        return {'Cookie': h['Set-Cookie'].split(';')[0], 'X-FlashHook-CSRF': json.loads(body)['csrf']}

    def test_authenticated_web_workflow_and_no_logging(self):
        headers = self.unlock(); output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status, _, body = self.request('/api/cloud/create', {'brief': 'Lighthouse scene', 'assetNode': 'gpu', 'textNode': 'director'}, headers)
            self.assertEqual(status, 200); self.assertIn('workflowId', json.loads(body))
            self.assertEqual(self.request('/api/cloud/snapshot', {}, headers)[0], 200)
        self.assertEqual(output.getvalue(), '')

    def test_origin_host_csrf_auth_and_legacy_generation_boundaries(self):
        self.assertEqual(self.request('/api/cloud/snapshot', {})[0], 401)
        h = self.unlock()
        self.assertEqual(self.request('/api/cloud/snapshot', {}, dict(h, Origin='https://evil.test'))[0], 403)
        self.assertEqual(self.request('/api/cloud/snapshot', {}, dict(h, Host='evil.test'))[0], 403)
        self.assertEqual(self.request('/api/cloud/snapshot', {}, dict(h, **{'X-FlashHook-CSRF': 'wrong'}))[0], 403)
        self.assertEqual(self.request('/api/generate', {}, h)[0], 404)
        self.assertEqual(self.engine.posts, 0)

    def test_static_csp_and_loopback(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        for path in ('/', '/app.js', '/style.css'):
            status, h, body = self.request(path)
            self.assertEqual(status, 200); self.assertTrue(body)
            self.assertIn("connect-src 'self'", h['Content-Security-Policy'])
            self.assertEqual(h['Cache-Control'], 'no-store')


if __name__ == '__main__': unittest.main(verbosity=2)
