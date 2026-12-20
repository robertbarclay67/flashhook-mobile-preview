"""FlashHook Local Bridge v0.2.1. Python 3.11+, standard library only."""
import argparse
import copy
import getpass
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import secrets
import socket
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from schema import Invalid, discover
from schema import validate as validate_payload
from shapecast_adapter import discover_installed

MODEL = 'qwen3:4b'
MAX_BODY = 65536
MAX_UPSTREAM = 2 * 1024 * 1024
WEB = Path(__file__).with_name('web')


class Problem(Exception):
    def __init__(self, status, message, upstream_status=None):
        self.status, self.message = status, message
        self.upstream_status = upstream_status


def job_failure(error):
    """Classify provider failures without forwarding logs, paths, or credentials."""
    raw = error[:12000] if isinstance(error, str) else ''
    lower = raw.lower()
    failure = {'code': 'provider_failed', 'reference': hashlib.sha256(raw.encode()).hexdigest()[:16],
               'summary': 'Shapecast reports that this job failed without a recognized failure reason.'}
    exit_code = re.search(r'engine exited with\s+(-?\d{1,10})', lower)
    if 'out of memory' in lower or 'cannot allocate memory' in lower:
        failure.update(code='memory_exhausted', summary='The worker ran out of memory. Free worker memory or reduce asset settings before reviewing a retry.')
    elif exit_code:
        failure.update(code='engine_crash', engineExitCode=int(exit_code.group(1)),
            summary='The Shapecast engine crashed while loading or running the model. Check worker model readiness before reviewing a retry.')
        if 'loading pipeline components' in lower:
            failure['summary'] = 'The reference-image engine crashed while loading the model. Check local model readiness before reviewing a retry.'
        if 'offline mode is enabled' in lower:
            failure['offlineModeReported'] = True
    elif any(value in lower for value in ('no such host', 'name resolution', 'getaddrinfo', 'name or service not known')):
        failure.update(code='dns_unavailable', summary='The worker could not resolve a required service. Restore its DNS connection before reviewing a retry.')
    elif 'offline' in lower and any(value in lower for value in ('not found', 'not in the cache', 'localentrynotfound', 'cannot find')):
        failure.update(code='local_model_missing', summary='Offline mode could not find a required local model. Repair its local model installation before reviewing a retry.')
    elif any(value in lower for value in ('connection refused', 'connection timed out', 'cannot reach', 'download failed')):
        failure.update(code='model_service_unavailable', summary='The worker could not reach a required model service. Check its connection and local model availability before reviewing a retry.')
    return failure


def strict_json(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError('Duplicate JSON key')
            out[k] = v
        return out
    def constant(_):
        raise ValueError('Non-finite JSON value')
    result = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    # Overflow such as 1e999 also becomes infinity in Python.
    json.dumps(result, allow_nan=False)
    return result


class LocalTransport:
    """No proxy environment, redirects, DNS, URL input or remote target support."""
    def verify_generation_auth(self, token):
        if not token:
            return False
        statuses = []
        for credential in ('', 'flashhook-invalid-' + secrets.token_hex(24), token):
            conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=6)
            try:
                headers = {'Authorization': 'Bearer ' + credential} if credential else {}
                conn.request('OPTIONS', '/v1/jobs', headers=headers)
                response = conn.getresponse()
                statuses.append(response.status)
            except (OSError, http.client.HTTPException):
                return False
            finally:
                conn.close()
        return (statuses[0] in (401, 403) and statuses[1] in (401, 403)
                and statuses[2] in (200, 204, 405))

    def __call__(self, engine, path, token='', body=None, timeout=6):
        allowed = (engine == 'ollama' and path in ('/api/tags', '/api/chat')) or (
            engine == 'shapecast' and (path in ('/v1/system', '/openapi.json', '/v1/jobs') or
                                      re.fullmatch(r'/v1/jobs/[A-Za-z0-9_-]{1,128}', path)))
        if not allowed:
            raise Problem(400, 'Upstream route is not allowed.')
        port = 11434 if engine == 'ollama' else 47607
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
        headers = {'Accept': 'application/json'}
        if engine == 'shapecast' and token:
            headers['Authorization'] = 'Bearer ' + token
        data = None
        if body is not None:
            data = json.dumps(body, allow_nan=False).encode()
            headers['Content-Type'] = 'application/json'
        try:
            conn.request('POST' if body is not None else 'GET', path, data, headers)
            response = conn.getresponse()
            if response.status in (401, 403):
                raise Problem(502, engine + ': authentication rejected; re-enter the session token.', response.status)
            if not 200 <= response.status < 300:
                raise Problem(502, engine + f': HTTP {response.status}; no redirect or retry was followed.')
            if response.getheader('Content-Type', '').split(';')[0].strip().lower() != 'application/json':
                raise Problem(502, engine + ': expected a JSON response.')
            raw = response.read(MAX_UPSTREAM + 1)
            if len(raw) > MAX_UPSTREAM:
                raise Problem(502, engine + ': response exceeds the bridge limit.')
            result = strict_json(raw)
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except Problem:
            raise
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise Problem(502, engine + ': unavailable, timed out, or returned invalid JSON. Check the local service.') from None
        finally:
            conn.close()


def text(value, maximum, name):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise Problem(400, f'{name} must contain 1–{maximum} characters.')
    return value.strip()


class Manager:
    def __init__(self, transport=None, token=''):
        self.transport = transport or LocalTransport()
        self.token = token
        self.revision = 0
        self.busy = threading.Lock()

    def call(self, engine, path, body=None, timeout=6):
        return self.transport(engine, path, self.token if engine == 'shapecast' else '', body, timeout)

    def set_token(self, value):
        if value:
            # Prove the new credential works before replacing the current one.
            # A request-contract incompatibility must not reject a valid token.
            try:
                self.transport('shapecast', '/v1/system', value)
            except Problem:
                raise Problem(502, 'New Shapecast token could not be verified. The existing session token was not changed.') from None
        self.token = value
        self.revision += 1

    def contract(self):
        if not self.token:
            raise Problem(409, 'Shapecast token is missing. Enter it for this bridge session.')
        self.call('shapecast', '/v1/system')
        doc = self.call('shapecast', '/openapi.json')
        return doc

    def schema(self, doc=None):
        if doc is None:
            doc = self.contract()
        try:
            verifier = getattr(self.transport, 'verify_generation_auth', None)
            compiled, digest = discover_installed(doc, (lambda: verifier(self.token)) if verifier else None)
        except Invalid as e:
            raise Problem(409, 'Shapecast submission disabled: ' + str(e)[:250] + ' See supported-schema.md.') from None
        except (TypeError, ValueError, RecursionError, AttributeError, KeyError):
            # The schema diagnostic is useful, but never return upstream values or secrets.
            raise Problem(409, 'Shapecast is reachable, but POST /v1/jobs schema/authentication is unsupported or invalid. Submission is disabled; see supported-schema.md.') from None
        return compiled, digest, doc

    def contract_diagnostic(self):
        doc = self.contract()
        info = doc.get('info', {})
        components = doc.get('components', {})
        result = {'documentHash': hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest(),
                  'openapi': doc.get('openapi'),
                  'info': {k: info.get(k) for k in ('title', 'version')},
                  'security': doc.get('security'),
                  'securitySchemes': components.get('securitySchemes', {}),
                  'jobPath': doc.get('paths', {}).get('/v1/jobs', {}),
                  'schemas': components.get('schemas', {})}
        if self.token and self.token in json.dumps(result, allow_nan=False):
            raise Problem(502, 'The diagnostic contains credential material and cannot be displayed.')
        return result

    def health(self):
        out = {'bridge': '0.2.1', 'model': MODEL, 'ollama': {'ready': False},
               'shapecast': {'ready': False, 'authenticated': False, 'expectedVersion': '0.3.31'},
               'generationEnabled': False,
               'assetDiagnostic': 'Asset retrieval is disabled until an installed API-specific adapter is validated. No filesystem paths or URLs are opened.'}
        try:
            models = self.call('ollama', '/api/tags').get('models', [])
            ready = isinstance(models, list) and any(isinstance(m, dict) and m.get('name') == MODEL for m in models)
            out['ollama'] = {'ready': ready, 'diagnostic': 'Model installed; drafting will load it on demand.' if ready else 'Ollama connected, but qwen3:4b is missing. Run ollama pull qwen3:4b yourself.'}
        except Problem as e:
            out['ollama']['diagnostic'] = e.message
        try:
            doc = self.contract()
            out['shapecast']['authenticated'] = True
            schema, digest, _ = self.schema(doc)
            out['shapecast'].update(ready=True, diagnostic='System and generation schema validated.', schema=schema, schemaHash=digest)
            out['generationEnabled'] = True
        except Problem as e:
            out['shapecast']['diagnostic'] = ('Authentication accepted. ' if out['shapecast']['authenticated'] else '') + e.message
        return out

    def draft(self, brief):
        models = self.call('ollama', '/api/tags').get('models', [])
        if not isinstance(models, list) or not any(isinstance(m, dict) and m.get('name') == MODEL for m in models):
            raise Problem(409, 'qwen3:4b is not installed in Ollama. No other model or cloud provider will be used.')
        reply = self.call('ollama', '/api/chat', {
            'model': MODEL, 'stream': False, 'think': False,
            'keep_alive': '0', 'options': {'num_predict': 768},
            'messages': [
                {'role': 'system', 'content': 'Draft a concise 3D asset prompt for Shapecast. Describe shape, materials, proportions and style. Return only the creative prompt. Never claim generation has occurred. Do not invent API fields, URLs, file paths or commands.'},
                {'role': 'user', 'content': brief}]}, timeout=120)
        if reply.get('done') is not True or reply.get('done_reason') == 'length':
            raise Problem(502, 'Qwen did not complete its draft. Shorten the brief and try again.')
        result = reply.get('message', {}).get('content')
        if not isinstance(result, str) or not result.strip() or len(result) > 16000:
            raise Problem(502, 'Qwen returned an empty or oversized draft.')
        return {'draft': result.strip(), 'model': MODEL}

    def prepare(self, session, payload):
        schema, digest, _ = self.schema()
        if self.token and self.token in json.dumps(payload, allow_nan=False):
            raise Problem(400, 'Do not include the Shapecast credential in generation content.')
        try:
            validate_payload(schema, payload)
        except Invalid as e:
            # Paths may be upstream schema field names; redact token in final handler.
            raise Problem(400, str(e)[:300]) from None
        review = {'id': secrets.token_urlsafe(32), 'payload': copy.deepcopy(payload),
                  'schemaHash': digest, 'revision': self.revision,
                  'expires': time.monotonic() + 300}
        session['review'] = review
        return {'reviewId': review['id'], 'payload': review['payload'],
                'schemaHash': digest, 'expiresIn': 300, 'destination': 'Shapecast · POST /v1/jobs · 127.0.0.1:47607'}

    def generate(self, session, review_id, approved):
        review = session.pop('review', None)  # Consume even if failed; no ambiguous retries.
        if approved is not True or not review or not isinstance(review_id, str) or not hmac.compare_digest(review['id'], review_id):
            raise Problem(409, 'Review and explicitly approve the exact request first.')
        if review['expires'] < time.monotonic() or review['revision'] != self.revision:
            raise Problem(409, 'Review expired or credentials changed. Prepare a new review.')
        schema, digest, doc = self.schema()
        if digest != review['schemaHash']:
            raise Problem(409, 'Shapecast schema changed. Prepare and approve a fresh review.')
        validate_payload(schema, review['payload'])
        # No automatic retries: a timeout could mean the job was accepted.
        result = self.call('shapecast', '/v1/jobs', review['payload'], timeout=30)
        job_id = result.get('job_id', result.get('id'))
        if not isinstance(job_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', job_id) or job_id == self.token:
            return {'submitted': True, 'diagnostic': 'Request accepted, but response has no supported job ID. Inspect Shapecast directly; do not automatically resubmit.'}
        session['jobs'][job_id] = digest
        # Bound session memory; this is not a persistent queue.
        if len(session['jobs']) > 100:
            del session['jobs'][next(iter(session['jobs']))]
        monitor = isinstance(doc.get('paths', {}).get('/v1/jobs/{job_id}', {}).get('get'), dict)
        return {'submitted': True, 'jobId': job_id, 'monitorAvailable': monitor}

    def job(self, session, job_id):
        if not isinstance(job_id, str) or job_id not in session['jobs']:
            raise Problem(404, 'This session did not submit that job.')
        _, digest, doc = self.schema()
        if digest != session['jobs'][job_id]:
            raise Problem(409, 'Schema changed; inspect this job in Shapecast.')
        op = doc.get('paths', {}).get('/v1/jobs/{job_id}', {}).get('get')
        if not isinstance(op, dict):
            raise Problem(409, 'Installed schema does not document job monitoring. Inspect Shapecast directly.')
        result = self.call('shapecast', '/v1/jobs/' + job_id)
        state = result.get('status')
        if state == 'complete':
            state = 'completed'
        if state in {'generating_mesh', 'generating_shape', 'meshing', 'texturing', 'retopologizing', 'exporting', 'optimizing'}:
            state = 'processing'
        allowed = {'pending', 'queued', 'running', 'processing', 'completed', 'succeeded', 'failed', 'cancelled',
                   'generating_image', 'awaiting_selection'}
        diagnostic = ('Reference image ready. Review and approve it in Shapecast to begin the 3D mesh.'
                      if state == 'awaiting_selection' else
                      'Creating the reference image; the 3D mesh is not complete.'
                      if state == 'generating_image' else
                      'Only recognized status is shown. Open Shapecast for outputs and detailed errors.')
        reply = {'jobId': job_id, 'status': state if isinstance(state, str) and state in allowed else 'unknown',
                 'diagnostic': diagnostic}
        if state == 'failed':
            reply['failure'] = job_failure(result.get('error'))
            reply['diagnostic'] = reply['failure']['summary']
        elif state in ('completed', 'succeeded'):
            reply['diagnostic'] = 'Shapecast reports that this job completed.'
        elif state == 'cancelled':
            reply['diagnostic'] = 'Shapecast reports that this job was cancelled.'
        return reply


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 8

    def server_bind(self):
        # Windows does not have Unix's default exclusive port ownership.
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port, passphrase, manager=None, private_origin=None, allow_pin=False):
        self.unlock_mode = 'pin' if allow_pin and re.fullmatch(r'[0-9]{4}', passphrase) else 'passphrase'
        self.allow_pin = allow_pin
        self.pin_failures = 0
        self.pin_locked_until = 0
        if self.unlock_mode != 'pin' and len(passphrase) < 12:
            raise ValueError('Session passphrase must have at least 12 characters.')
        if private_origin is not None:
            parsed = urlsplit(private_origin)
            if (not re.fullmatch(r'https://[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.ts\.net', private_origin)
                    or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
                raise ValueError('Private origin must be one exact HTTPS Tailscale device URL, without a path or port.')
        self.salt = secrets.token_bytes(32)
        self.passhash = hashlib.scrypt(passphrase.encode(), salt=self.salt, n=16384, r=8, p=1)
        self.manager = manager or Manager()
        self.sessions = {}
        self.guard = threading.RLock()
        self.attempts = []
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(('127.0.0.1', port), Handler)
        self.authority = f'127.0.0.1:{self.server_port}'
        self.origin = private_origin or 'http://' + self.authority
        self.allowed_authorities = {self.authority}
        if private_origin:
            self.allowed_authorities.add(urlsplit(private_origin).netloc)
        self.secure_browser = private_origin is not None

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Never dump request bodies, credentials, prompts, or exceptions.


class Handler(BaseHTTPRequestHandler):
    server_version = 'FlashHook/0.1'

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_):
        pass

    def send(self, status, value, mime='application/json; charset=utf-8', cookie=None):
        # Redact JSON strings before encoding; byte replacement can corrupt JSON
        # booleans/numbers or static JavaScript when a credential is very short.
        token = self.server.manager.token
        def clean(item):
            if isinstance(item, str):
                return item.replace(token, '[redacted]') if token else item
            if isinstance(item, list):
                return [clean(x) for x in item]
            if isinstance(item, dict):
                return {clean(k): clean(v) for k, v in item.items()}
            return item
        raw = value if isinstance(value, bytes) else json.dumps(clean(value), allow_nan=False).encode()
        self.send_response(status)
        for key, val in {
            'Content-Type': mime, 'Content-Length': str(len(raw)), 'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
            'Referrer-Policy': 'no-referrer', 'Cross-Origin-Resource-Policy': 'same-origin',
            'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
            'Permissions-Policy': 'camera=(), microphone=(), geolocation=()'}.items():
            self.send_header(key, val)
        if cookie:
            if self.server.secure_browser:
                cookie += '; Secure'
            self.send_header('Set-Cookie', cookie)
        if self.server.secure_browser:
            self.send_header('Strict-Transport-Security', 'max-age=86400')
        self.end_headers()
        self.wfile.write(raw)

    def boundary(self, mutation=False):
        if self.client_address[0] != '127.0.0.1':
            raise Problem(403, 'Loopback clients only.')
        hosts = self.headers.get_all('Host', [])
        if len(hosts) != 1 or hosts[0] not in self.server.allowed_authorities:
            raise Problem(403, 'Use the configured bridge address.')
        origins = self.headers.get_all('Origin', [])
        if (origins and origins != [self.server.origin]) or (mutation and origins != [self.server.origin]):
            raise Problem(403, 'Same-origin requests only.')
        public_navigation = (not mutation and self.path == '/' and not origins and
                             self.headers.get('Sec-Fetch-Mode') == 'navigate' and
                             self.headers.get('Sec-Fetch-Dest') == 'document')
        if self.headers.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin') and not public_navigation:
            raise Problem(403, 'Cross-site requests are disabled.')
        if '?' in self.path or '#' in self.path or '%' in self.path:
            raise Problem(400, 'Query strings and encoded routes are disabled.')
        if self.headers.get('Transfer-Encoding'):
            raise Problem(400, 'Transfer encoding is unsupported.')

    def session(self, authorized=True):
        try:
            cookies = SimpleCookie(self.headers.get('Cookie', ''))
            sid = cookies['fh_session'].value
        except (KeyError, ValueError):
            raise Problem(401, 'Unlock a new bridge session.') from None
        with self.server.guard:
            session = self.server.sessions.get(sid)
            if not session or session['expires'] < time.monotonic():
                self.server.sessions.pop(sid, None)
                raise Problem(401, 'Session expired. Unlock again.')
            if authorized and not session['authorized']:
                raise Problem(401, 'Enter your bridge session passphrase.')
            return sid, session

    def csrf(self, session):
        values = self.headers.get_all('X-FlashHook-CSRF', [])
        if len(values) != 1 or not hmac.compare_digest(values[0], session['csrf']):
            raise Problem(403, 'CSRF check failed. Reload the manager.')

    def body(self):
        if self.headers.get_all('Content-Type') != ['application/json']:
            raise Problem(415, 'Content-Type must be application/json.')
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not re.fullmatch(r'[0-9]+', lengths[0]):
            raise Problem(400, 'A single Content-Length is required.')
        size = int(lengths[0])
        if not 1 <= size <= MAX_BODY:
            raise Problem(413, 'Request exceeds the bridge size limit.')
        try:
            data = strict_json(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (ValueError, RecursionError):
            raise Problem(400, 'Expected a valid JSON object.') from None

    def do_GET(self):
        self.run(False)

    def do_POST(self):
        self.run(True)

    def do_OPTIONS(self):
        self.send(403, {'error': 'CORS is disabled.'})

    def run(self, mutation):
        try:
            self.boundary(mutation)
            if not mutation:
                return self.get()
            # Read bounded, well-framed local JSON before rejecting a session.
            # Closing with an unread POST body can reset the socket on Windows
            # and hide the useful 401 response from the browser.
            data = self.body()
            sid, session = self.session(authorized=self.path != '/api/unlock')
            self.csrf(session)
            if self.path == '/api/unlock':
                return self.unlock(sid, session, data)
            if self.path == '/api/lock':
                with self.server.guard:
                    del self.server.sessions[sid]
                return self.send(200, {'locked': True}, cookie='fh_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
            manager = self.server.manager
            if not manager.busy.acquire(blocking=False):
                raise Problem(409, 'Another local AI operation is in progress. Wait for it to finish.')
            try:
                if self.path == '/api/credentials':
                    value = data.get('token', '')
                    if not isinstance(value, str) or len(value) > 4096 or (value and not re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', value)):
                        raise Problem(400, 'Token must be a valid bearer token, with no spaces or control characters.')
                    manager.set_token(value)
                    return self.send(200, {'configured': bool(value)})
                if self.path == '/api/health':
                    result = manager.health()
                elif self.path == '/api/contract':
                    result = manager.contract_diagnostic()
                elif self.path == '/api/draft':
                    session.pop('review', None)
                    result = manager.draft(text(data.get('brief'), 8000, 'Brief'))
                elif self.path == '/api/prepare':
                    session.pop('review', None)
                    result = manager.prepare(session, data.get('payload'))
                elif self.path == '/api/generate':
                    result = manager.generate(session, data.get('reviewId'), data.get('approved'))
                elif self.path == '/api/job':
                    result = manager.job(session, data.get('jobId'))
                else:
                    raise Problem(404, 'Unknown bridge route.')
                return self.send(200, result)
            finally:
                manager.busy.release()
        except Problem as e:
            self.send(e.status, {'error': e.message})
        except (OSError, TimeoutError):
            self.close_connection = True
        except Exception:
            self.send(500, {'error': 'Bridge could not complete this request. No automatic retry was made. Inspect Shapecast before resubmitting a generation.'})

    def get(self):
        files = {'/': ('index.html', 'text/html; charset=utf-8'),
                 '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if self.path in files:
            filename, mime = files[self.path]
            return self.send(200, (WEB / filename).read_bytes(), mime)
        if self.path == '/api/session':
            with self.server.guard:
                now = time.monotonic()
                self.server.sessions = {k: v for k, v in self.server.sessions.items() if v['expires'] > now}
                try:
                    _, current = self.session(authorized=False)
                    info = {'csrf': current['csrf'], 'authorized': current['authorized']}
                    if self.server.allow_pin: info['unlockMode'] = self.server.unlock_mode
                    return self.send(200, info)
                except Problem:
                    pass
                if len(self.server.sessions) >= 16:
                    raise Problem(429, 'Too many sessions. Restart the bridge to clear them.')
                sid = secrets.token_urlsafe(32)
                session = {'csrf': secrets.token_urlsafe(32), 'authorized': False,
                           'expires': now + 8 * 3600, 'jobs': {}}
                self.server.sessions[sid] = session
            info = {'csrf': session['csrf'], 'authorized': False}
            if self.server.allow_pin: info['unlockMode'] = self.server.unlock_mode
            return self.send(200, info,
                             cookie=f'fh_session={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
        raise Problem(404, 'Unknown bridge route.')

    def unlock(self, sid, session, data):
        with self.server.guard:
            now = time.monotonic()
            pin = self.server.unlock_mode == 'pin'
            if pin:
                if now < self.server.pin_locked_until:
                    raise Problem(429, 'Too many incorrect PINs. Try again in ten minutes.')
            else:
                self.server.attempts = [x for x in self.server.attempts if now - x < 60]
                if len(self.server.attempts) >= 5:
                    raise Problem(429, 'Too many unlock attempts. Wait one minute.')
                self.server.attempts.append(now)
            phrase = data.get('passphrase')
            if pin and (not isinstance(phrase, str) or not re.fullmatch(r'[0-9]{4}', phrase)):
                self.reject_pin(400, 'Enter your four-digit PIN.')
            if not isinstance(phrase, str) or len(phrase) > 256:
                raise Problem(400, 'Enter the bridge session passphrase.')
            check = hashlib.scrypt(phrase.encode(), salt=self.server.salt, n=16384, r=8, p=1)
            if not hmac.compare_digest(check, self.server.passhash):
                if pin: self.reject_pin(401, 'Incorrect PIN.')
                raise Problem(401, 'Incorrect session passphrase.')
            if pin: self.server.pin_failures = 0
            # Rotate both session ID and CSRF value after authentication.
            del self.server.sessions[sid]
            new_sid = secrets.token_urlsafe(32)
            session.update(authorized=True, csrf=secrets.token_urlsafe(32))
            self.server.sessions[new_sid] = session
        self.send(200, {'authorized': True, 'csrf': session['csrf']},
                  cookie=f'fh_session={new_sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')

    def reject_pin(self, status, message):
        self.server.pin_failures += 1
        if self.server.pin_failures >= 5:
            self.server.pin_failures = 0
            self.server.pin_locked_until = time.monotonic() + 600
            raise Problem(429, 'Too many incorrect PINs. Try again in ten minutes.')
        raise Problem(status, message)


def main():
    parser = argparse.ArgumentParser(description='FlashHook Local Bridge v0.1')
    parser.add_argument('--port', type=int, default=47831)
    parser.add_argument('--private-origin', help='Exact private HTTPS Tailscale device URL; requires a separate loopback HTTPS proxy.')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be between 1024 and 65535.')
    print('FlashHook Local Bridge v0.1 — local only. Credentials remain in process memory.')
    if not __import__('sys').stdin.isatty():
        parser.error('Launch in an interactive terminal for hidden credential entry.')
    phrase = getpass.getpass('Create a session passphrase (12–256 characters): ')
    if not 12 <= len(phrase) <= 256 or phrase != getpass.getpass('Confirm session passphrase: '):
        parser.error('Passphrase length or confirmation did not match.')
    try:
        server = BridgeServer(args.port, phrase, private_origin=args.private_origin)
    except OSError:
        parser.error('Bridge port unavailable. Close another bridge instance or choose --port.')
    del phrase
    print(f'Open {server.origin} and unlock with your passphrase. Press Ctrl+C to stop.')
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.manager.token = ''
        server.sessions.clear()
        server.server_close()


if __name__ == '__main__':
    main()
