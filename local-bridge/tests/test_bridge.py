import copy
import http.client
import io
import json
import sys
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import BridgeServer, LocalTransport, Manager, Problem, strict_json
from schema import Invalid, compile_schema, discover, validate


def document():
    # Synthetic test fixture, never represented as the installed Shapecast API.
    return {'openapi': '3.0.3', 'info': {'title': 'Synthetic fixture', 'version': 'test'},
            'security': [{'Bearer': []}],
            'components': {'securitySchemes': {'Bearer': {'type': 'http', 'scheme': 'bearer'}},
                           'schemas': {'CreateJob': {'type': 'object', 'required': ['prompt'],
                               'additionalProperties': False,
                               'properties': {'prompt': {'type': 'string', 'minLength': 1, 'maxLength': 1000},
                                              'steps': {'type': 'integer', 'minimum': 1, 'maximum': 40}}}}},
            'paths': {'/v1/jobs': {'post': {'requestBody': {'required': True, 'content': {
                'application/json': {'schema': {'$ref': '#/components/schemas/CreateJob'}}}}}},
                      '/v1/jobs/{job_id}': {'get': {}}}}


class Engines:
    def __init__(self):
        self.doc = document()
        self.calls = []
        self.models = [{'name': 'qwen3:4b'}]
        self.offline = False
        self.job_failure = False

    def __call__(self, engine, path, token='', body=None, timeout=6):
        self.calls.append((engine, path, token, copy.deepcopy(body)))
        if self.offline:
            raise Problem(502, engine + ': unavailable')
        if path == '/api/tags':
            return {'models': self.models}
        if path == '/api/chat':
            return {'done': True, 'message': {'content': 'A copper lighthouse.'}}
        if path == '/v1/system':
            return {'version': 'synthetic', 'sensitive': token}
        if path == '/openapi.json':
            return copy.deepcopy(self.doc)
        if path == '/v1/jobs':
            if self.job_failure:
                raise Problem(502, 'shapecast: timeout')
            return {'id': 'job_123', 'secret': token, 'url': 'https://untrusted.invalid/asset'}
        if path == '/v1/jobs/job_123':
            return {'status': 'completed', 'secret': token, 'output': 'C:/private/output.glb'}
        raise AssertionError(path)

    def submissions(self):
        return [c for c in self.calls if c[1] == '/v1/jobs']


class SchemaTests(unittest.TestCase):
    def test_discover_local_ref_and_validate(self):
        schema, digest = discover(document())
        self.assertEqual(len(digest), 64)
        validate(schema, {'prompt': 'lighthouse', 'steps': 12})

    def test_payload_constraints(self):
        schema, _ = discover(document())
        for payload in ({}, {'prompt': ''}, {'prompt': 1}, {'prompt': 'x', 'steps': True},
                        {'prompt': 'x', 'steps': 41}, {'prompt': 'x', 'url': 'http://example.org'}):
            with self.subTest(payload=payload), self.assertRaises(Invalid):
                validate(schema, payload)

    def test_unsupported_keyword_fails_discovery(self):
        for keyword, value in [('pattern', '^x'), ('format', 'uri'), ('readOnly', True),
                               ('not', {'type': 'string'}), ('x-custom', True)]:
            doc = document()
            doc['components']['schemas']['CreateJob']['properties']['prompt'][keyword] = value
            with self.subTest(keyword=keyword), self.assertRaises(Invalid):
                discover(doc)

    def test_external_recursive_and_missing_refs_fail(self):
        for ref in ('https://example.org/schema', '#/components/schemas/Absent', '#/components/schemas/CreateJob'):
            doc = document()
            doc['components']['schemas']['CreateJob'] = {'$ref': ref}
            with self.subTest(ref=ref), self.assertRaises(Invalid):
                discover(doc)

    def test_unknown_or_optional_security_fails(self):
        for security in ([], [{}], [{'Bearer': []}, {}], [{'Basic': []}], [{'Bearer': ['scope']}]):
            doc = document(); doc['security'] = security
            with self.subTest(security=security), self.assertRaises(Invalid):
                discover(doc)

    def test_missing_endpoint_and_non_json_fail(self):
        for doc in ({}, {'openapi': '2.0'}, {'openapi': '3.1.0', 'paths': {}}):
            with self.assertRaises(Invalid):
                discover(doc)

    def test_union_array_enum_and_nullable(self):
        schema = compile_schema({}, {'type': 'array', 'minItems': 1, 'maxItems': 2, 'items': {
            'oneOf': [{'type': 'integer', 'minimum': 1}, {'type': 'string', 'enum': ['yes']}]}})
        validate(schema, [2, 'yes'])
        for value in ([], [False], [0], ['no'], [1, 2, 3]):
            with self.assertRaises(Invalid): validate(schema, value)
        nullable = compile_schema({}, {'type': 'string', 'nullable': True, 'enum': ['x']})
        with self.assertRaises(Invalid): validate(nullable, None)

    def test_incompatible_and_malformed_constraints_fail(self):
        for schema in ({'type': 'string', 'required': ['x']}, {'type': 'number', 'minLength': 1},
                       {'type': 'number', 'exclusiveMinimum': True}, {'type': 'object', 'required': 'x'},
                       {'type': 'array'}, {'type': 'object', 'additionalProperties': {'type': 'string'}},
                       {'type': 'string', 'maxLength': -1}, {'type': ['string', 'null']}):
            with self.subTest(schema=schema), self.assertRaises(Invalid): compile_schema({}, schema)

    def test_strict_json(self):
        for raw in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":1e999}', '{broken}'):
            with self.assertRaises(ValueError): strict_json(raw)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.engines = Engines()
        self.manager = Manager(self.engines, 'test-secret-token')
        self.session = {'jobs': {}}

    def test_health_does_not_generate_or_reveal_system(self):
        result = self.manager.health()
        self.assertTrue(result['generationEnabled'])
        self.assertNotIn('test-secret-token', json.dumps(result))
        self.assertEqual(self.engines.submissions(), [])

    def test_missing_token_and_offline_disable(self):
        self.manager.token = ''
        self.assertFalse(self.manager.health()['generationEnabled'])
        self.engines.offline = True
        self.assertFalse(self.manager.health()['ollama']['ready'])

    def test_schema_failure_disables_submission(self):
        self.engines.doc['paths'] = {}
        self.assertFalse(self.manager.health()['generationEnabled'])
        with self.assertRaises(Problem): self.manager.prepare(self.session, {'prompt': 'x'})
        self.assertEqual(self.engines.submissions(), [])

    def test_draft_uses_only_fixed_model_and_never_generates(self):
        result = self.manager.draft('A lighthouse')
        self.assertEqual(result['model'], 'qwen3:4b')
        call = [c for c in self.engines.calls if c[1] == '/api/chat'][0]
        self.assertEqual(call[2], '')
        self.assertFalse(call[3]['stream'])
        self.assertEqual(self.engines.submissions(), [])

    def test_missing_model_no_fallback(self):
        self.engines.models = [{'name': 'other:model'}]
        with self.assertRaises(Problem): self.manager.draft('x')
        self.assertFalse(any(c[1] == '/api/chat' for c in self.engines.calls))

    def test_exact_review_single_use(self):
        payload = {'prompt': 'Original'}
        review = self.manager.prepare(self.session, payload)
        payload['prompt'] = 'Altered'
        self.assertEqual(self.engines.submissions(), [])
        result = self.manager.generate(self.session, review['reviewId'], True)
        self.assertEqual(result['jobId'], 'job_123')
        self.assertEqual(self.engines.submissions()[0][3], {'prompt': 'Original'})
        with self.assertRaises(Problem): self.manager.generate(self.session, review['reviewId'], True)
        self.assertEqual(len(self.engines.submissions()), 1)

    def test_expiry_revision_and_schema_change_block(self):
        for change in ('expiry', 'revision', 'schema'):
            with self.subTest(change=change):
                self.setUp()
                review = self.manager.prepare(self.session, {'prompt': 'x'})
                if change == 'expiry': self.session['review']['expires'] = 0
                if change == 'revision': self.manager.revision += 1
                if change == 'schema': self.engines.doc['info']['version'] = 'changed'
                with self.assertRaises(Problem): self.manager.generate(self.session, review['reviewId'], True)
                self.assertEqual(self.engines.submissions(), [])

    def test_no_approval_wrong_id_and_other_session(self):
        for approved, review_id in ((False, None), ('true', None), (True, 'wrong')):
            review = self.manager.prepare(self.session, {'prompt': 'x'})
            with self.assertRaises(Problem): self.manager.generate(self.session, review_id or review['reviewId'], approved)
        review = self.manager.prepare(self.session, {'prompt': 'x'})
        with self.assertRaises(Problem): self.manager.generate({'jobs': {}}, review['reviewId'], True)
        self.assertEqual(self.engines.submissions(), [])

    def test_timeout_consumes_approval_without_retry(self):
        self.engines.job_failure = True
        review = self.manager.prepare(self.session, {'prompt': 'x'})
        with self.assertRaises(Problem): self.manager.generate(self.session, review['reviewId'], True)
        with self.assertRaises(Problem): self.manager.generate(self.session, review['reviewId'], True)
        self.assertEqual(len(self.engines.submissions()), 1)

    def test_job_is_owned_and_output_not_forwarded(self):
        with self.assertRaises(Problem): self.manager.job(self.session, '../private')
        review = self.manager.prepare(self.session, {'prompt': 'x'})
        self.manager.generate(self.session, review['reviewId'], True)
        result = self.manager.job(self.session, 'job_123')
        self.assertEqual(result['status'], 'completed')
        self.assertNotIn('secret', result)
        self.assertNotIn('output', result)

    def test_provider_credential_cannot_be_generation_content(self):
        with self.assertRaises(Problem):
            self.manager.prepare(self.session, {'prompt': 'echo test-secret-token'})
        self.assertEqual(self.engines.submissions(), [])


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engines = Engines()
        cls.server = BridgeServer(0, 'test-passphrase-123', Manager(cls.engines))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def request(self, path, data=None, headers=None, method=None, raw=False):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        h = {'Host': self.server.authority}
        if data is not None:
            h.update({'Origin': self.server.origin, 'Content-Type': 'application/json'})
        h.update(headers or {})
        body = data if raw else json.dumps(data) if data is not None else None
        connection.request(method or ('POST' if data is not None else 'GET'), path, body, h)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def bootstrap(self):
        with self.server.guard: self.server.sessions.clear(); self.server.attempts.clear()
        status, headers, body = self.request('/api/session')
        self.assertEqual(status, 200)
        return {'Cookie': headers['Set-Cookie'].split(';')[0], 'X-FlashHook-CSRF': json.loads(body)['csrf']}

    def unlock(self):
        headers = self.bootstrap()
        status, response_headers, body = self.request('/api/unlock', {'passphrase': 'test-passphrase-123'}, headers)
        self.assertEqual(status, 200)
        return {'Cookie': response_headers['Set-Cookie'].split(';')[0], 'X-FlashHook-CSRF': json.loads(body)['csrf']}

    def test_loopback_binding_and_static_security_headers(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        for path in ('/', '/app.js', '/style.css'):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn("connect-src 'self'", headers['Content-Security-Policy'])
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertNotIn('Access-Control-Allow-Origin', headers)
            self.assertTrue(body)

    def test_host_origin_and_fetch_metadata_rejected(self):
        for headers in ({'Host': 'evil.test'}, {'Host': 'localhost:' + str(self.server.server_port)},
                        {'Origin': 'null'}, {'Origin': 'https://evil.test'}, {'Sec-Fetch-Site': 'cross-site'},
                        {'Sec-Fetch-Site': 'same-site'}):
            with self.subTest(headers=headers): self.assertEqual(self.request('/', headers=headers)[0], 403)

    def test_external_link_can_open_public_shell_but_not_api(self):
        headers = {'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document'}
        self.assertEqual(self.request('/', headers=headers)[0], 200)
        self.assertEqual(self.request('/api/session', headers=headers)[0], 403)

    def test_short_token_redaction_preserves_static_and_json_types(self):
        headers = self.unlock()
        try:
            self.assertEqual(self.request('/api/credentials', {'token': 'true'}, headers)[0], 200)
            self.assertIn(b"'use strict'", self.request('/app.js')[2])
            status, _, body = self.request('/api/health', {}, headers)
            self.assertEqual(status, 200)
            self.assertIs(json.loads(body)['generationEnabled'], True)
        finally:
            self.server.manager.token = ''

    def test_api_requires_unlock_and_csrf(self):
        self.assertEqual(self.request('/api/health', {})[0], 401)
        headers = self.bootstrap()
        self.assertEqual(self.request('/api/health', {}, headers)[0], 401)
        headers = self.unlock(); headers['X-FlashHook-CSRF'] = 'wrong'
        self.assertEqual(self.request('/api/health', {}, headers)[0], 403)

    def test_post_requires_exact_origin(self):
        headers = self.unlock(); headers['Origin'] = ''
        self.assertEqual(self.request('/api/health', {}, headers)[0], 403)

    def test_session_rotation_cookie_and_lock(self):
        old = self.bootstrap()
        status, headers, body = self.request('/api/unlock', {'passphrase': 'test-passphrase-123'}, old)
        self.assertEqual(status, 200)
        self.assertIn('HttpOnly', headers['Set-Cookie']); self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        self.assertNotEqual(json.loads(body)['csrf'], old['X-FlashHook-CSRF'])
        self.assertEqual(self.request('/api/health', {}, old)[0], 401)
        new = {'Cookie': headers['Set-Cookie'].split(';')[0], 'X-FlashHook-CSRF': json.loads(body)['csrf']}
        self.assertEqual(self.request('/api/lock', {}, new)[0], 200)
        self.assertEqual(self.request('/api/health', {}, new)[0], 401)

    def test_wrong_passphrase_and_rate_limit(self):
        headers = self.bootstrap()
        for _ in range(5): self.assertEqual(self.request('/api/unlock', {'passphrase': 'incorrect'}, headers)[0], 401)
        self.assertEqual(self.request('/api/unlock', {'passphrase': 'test-passphrase-123'}, headers)[0], 429)

    def test_expired_session_rejected(self):
        headers = self.unlock()
        next(iter(self.server.sessions.values()))['expires'] = 0
        self.assertEqual(self.request('/api/health', {}, headers)[0], 401)

    def test_payload_limits_and_strict_json(self):
        headers = self.unlock()
        for raw, expected in (('{"x":1,"x":2}', 400), ('{"x":NaN}', 400), ('x' * 65537, 413)):
            self.assertEqual(self.request('/api/health', raw, headers, raw=True)[0], expected)
        headers['Content-Type'] = 'text/plain'
        self.assertEqual(self.request('/api/health', {}, headers)[0], 415)

    def test_no_proxy_route_traversal_or_cors(self):
        for path in ('/../bridge.py', '/bridge.py', '/api/proxy?url=http://example.com', '/%2e%2e/bridge.py'):
            self.assertIn(self.request(path)[0], (400, 404))
        self.assertEqual(self.request('/api/health', method='OPTIONS')[0], 403)

    def test_busy_operation_rejected(self):
        headers = self.unlock()
        self.server.manager.busy.acquire()
        try: self.assertEqual(self.request('/api/health', {}, headers)[0], 409)
        finally: self.server.manager.busy.release()

    def test_end_to_end_mock_generation_and_no_secret_logging(self):
        headers = self.unlock()
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status, _, body = self.request('/api/credentials', {'token': 'super-secret-fixture'}, headers)
            self.assertEqual(status, 200)
            status, _, body = self.request('/api/health', {}, headers)
            self.assertEqual(status, 200); self.assertTrue(json.loads(body)['generationEnabled'])
            self.assertNotIn(b'super-secret-fixture', body)
            status, _, body = self.request('/api/draft', {'brief': 'A lighthouse'}, headers)
            self.assertEqual(status, 200)
            status, _, body = self.request('/api/prepare', {'payload': {'prompt': json.loads(body)['draft']}}, headers)
            self.assertEqual(status, 200); review = json.loads(body)
            status, _, body = self.request('/api/generate', {'reviewId': review['reviewId'], 'approved': True}, headers)
            self.assertEqual(status, 200); self.assertEqual(json.loads(body)['jobId'], 'job_123')
            self.assertNotIn(b'super-secret-fixture', body)
            self.assertEqual(self.request('/api/generate', {'reviewId': review['reviewId'], 'approved': True}, headers)[0], 409)
        self.assertEqual(output.getvalue(), '')

    def test_credential_header_injection_rejected(self):
        headers = self.unlock()
        for token in ('bad\r\nHeader: value', 'bad token', 'x' * 4097):
            self.assertEqual(self.request('/api/credentials', {'token': token}, headers)[0], 400)


class TransportTests(unittest.TestCase):
    def test_no_arbitrary_target(self):
        transport = LocalTransport()
        for engine, path in (('cloud', '/api/chat'), ('ollama', 'http://evil.test'),
                             ('shapecast', '/v1/jobs/../../secret'), ('shapecast', '/private')):
            with self.assertRaises(Problem): transport(engine, path)

    def test_fixed_loopback_and_bearer_only_for_shapecast(self):
        with patch('bridge.http.client.HTTPConnection') as cls:
            conn = cls.return_value
            response = conn.getresponse.return_value
            response.status = 200; response.getheader.return_value = 'application/json'; response.read.return_value = b'{}'
            LocalTransport()('shapecast', '/v1/system', 'secret')
            cls.assert_called_with('127.0.0.1', 47607, timeout=6)
            self.assertEqual(conn.request.call_args.args[3]['Authorization'], 'Bearer secret')
            LocalTransport()('ollama', '/api/tags')
            cls.assert_called_with('127.0.0.1', 11434, timeout=6)
            self.assertNotIn('Authorization', conn.request.call_args.args[3])

    def test_redirect_auth_errors_invalid_and_oversize_never_echo(self):
        with patch('bridge.http.client.HTTPConnection') as cls:
            response = cls.return_value.getresponse.return_value
            for status, content_type, raw in ((302, 'application/json', b'{}'), (401, 'application/json', b'secret'),
                    (200, 'text/html', b'secret'), (200, 'application/json', b'secret'),
                    (200, 'application/json', b'x' * (2 * 1024 * 1024 + 1))):
                response.status = status; response.getheader.return_value = content_type; response.read.return_value = raw
                with self.subTest(status=status), self.assertRaises(Problem) as context:
                    LocalTransport()('shapecast', '/v1/system', 'secret')
                self.assertNotIn('secret', context.exception.message)


if __name__ == '__main__':
    unittest.main(verbosity=2)
