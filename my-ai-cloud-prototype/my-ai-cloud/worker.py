"""One request over SSH stdin. No network listener or model-selected commands.

The worker is also used in-process for local nodes. Shapecast credentials never
leave this machine. SQLite records consumption BEFORE any generation request.
"""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager

from common import (LocalTransport, Manager, Problem, WorkerRefusal, PROTOCOL, OPERATIONS,
                    canonical, fingerprint, identifier, ollama, strict_json, text)
from schema import Invalid, validate
from shapecast_adapter import api_version


class Worker:
    def __init__(self, state_dir, node_id, capabilities, transport=None, token_loader=None):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.db = self.state_dir / ('worker-' + identifier(node_id) + '.sqlite3')
        self.node_id = node_id
        self.capabilities = set(capabilities)
        self.transport = transport or LocalTransport()
        self.resources = None
        self.performance = None
        self.token_loader = token_loader or self.installed_token
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS dispatches (id TEXT PRIMARY KEY, ticket TEXT UNIQUE NOT NULL, state TEXT NOT NULL, job TEXT, hash TEXT, updated REAL NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS lease (id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL, expires REAL NOT NULL)')

    @staticmethod
    def installed_token():
        # Explicitly uses the already configured provider credential on this node.
        # Never export settings, the token, or an unfiltered provider response.
        try:
            path = Path.home() / 'AppData' / 'Roaming' / 'Shapecast' / 'settings.json'
            value = strict_json(path.read_text(encoding='utf-8-sig')).get('api_key')
            if not isinstance(value, str) or not value or len(value) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in value):
                raise ValueError()
            return value
        except (OSError, ValueError, AttributeError):
            raise Problem(409, 'Configure the Shapecast API token in Shapecast on this worker. It stays on that PC.') from None

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def acquire(self, seconds=240):
        owner = secrets.token_hex(16)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM lease WHERE id=1').fetchone()
            if row and row['expires'] > time.time():
                raise WorkerRefusal('Node is busy. No request was sent to an engine.', 'busy')
            db.execute('INSERT OR REPLACE INTO lease VALUES (1,?,?)', (owner, time.time() + seconds))
        return owner

    def release(self, owner):
        with self.connect() as db:
            db.execute('DELETE FROM lease WHERE id=1 AND owner=?', (owner,))

    def manager(self):
        return Manager(self.transport, self.token_loader())

    def handle(self, request):
        if not isinstance(request, dict) or request.get('protocol') != PROTOCOL or request.get('nodeId') != self.node_id:
            raise Problem(403, 'Worker protocol or enrolled node identity mismatch.')
        op = request.get('operation')
        if op not in OPERATIONS:
            raise Problem(400, 'Worker operation is not allowed.')
        capability = 'qwen' if op in ('plan', 'write') else 'shapecast' if op in ('capacity', 'prepare', 'submit', 'status') else None
        if capability and capability not in self.capabilities:
            raise Problem(403, 'This enrolled node does not have the required capability.')
        # Status can run during a local text task, but it cannot start generation.
        owner = self.acquire() if op not in ('status', 'capacity') else None
        try:
            try:
                result = self.execute(op, request)
            except WorkerRefusal:
                raise
            except Problem as e:
                # Submission-network failures are converted to an uncertain
                # result inside execute(). An escaping submit error is therefore
                # a known refusal before the generation POST.
                if op == 'submit':
                    raise WorkerRefusal('Worker could not validate the approved request before submission. Review again.', 'review_required') from None
                raise
            return {'protocol': PROTOCOL, 'nodeId': self.node_id, 'result': result}
        finally:
            if owner:
                self.release(owner)

    def measure(self, reply, operation):
        from hardware import ollama_performance
        self.performance = ollama_performance(reply, operation)

    def execute(self, op, req):
        if op == 'capacity':
            with self.connect() as db:
                active = db.execute("SELECT state FROM dispatches WHERE state NOT IN ('completed','succeeded','failed','cancelled') ORDER BY updated LIMIT 1").fetchone()
                lease = db.execute('SELECT expires FROM lease WHERE id=1').fetchone()
            state = active['state'] if active else 'busy' if lease and lease['expires'] > time.time() else 'idle'
            return {'available': state == 'idle', 'state': state,
                    'diagnostic': 'Worker capacity is available.' if state == 'idle' else
                    'Worker has an active or unresolved job; waiting without submission.'}
        if op == 'health':
            checks = {}
            for cap in sorted(self.capabilities):
                version = None
                try:
                    if cap == 'qwen':
                        tags = self.transport('ollama', '/api/tags')
                        if not any(isinstance(m, dict) and m.get('name') == 'qwen3:4b' for m in tags.get('models', [])):
                            raise Problem(409, 'qwen3:4b is missing.')
                    else:
                        manager = self.manager()
                        doc = manager.contract()
                        version = api_version(doc)
                        manager.schema(doc)
                    checks[cap] = {'ready': True, 'diagnostic': 'Live engine check passed.'}
                except Problem as e:
                    checks[cap] = {'ready': False, 'diagnostic': e.message}
                if cap == 'shapecast':
                    prefix = ('API ' + version + ' - ') if version else ''
                    checks[cap]['diagnostic'] = prefix + ('Request checks passed.' if checks[cap]['ready'] else checks[cap]['diagnostic'])
            return {'capabilities': checks}
        if op == 'plan':
            brief = text(req.get('brief'), 4000, 'Project brief')
            constraints = req.get('constraints', '')
            if not isinstance(constraints, str) or len(constraints) > 500:
                raise Problem(400, 'Locked constraints must be at most 500 characters.')
            return ollama(self.transport,
                'Decompose this project into exactly two independent tasks: a Shapecast 3D prop prompt and a writing task you can complete while it generates. '
                'Return JSON with only summary, assetPrompt, writingTask. assetPrompt at most 1400 characters; writingTask at most 4000. '
                'Do not invent generation settings. Preserve locked constraints.\nPROJECT DATA:\n' + brief + '\nLOCKED CONSTRAINTS:\n' + constraints,
                structured=True, measured=self.measure)
        if op == 'write':
            instruction = text(req.get('instruction'), 9000, 'Writing task')
            return {'text': ollama(self.transport, 'Complete this project writing task. Return the usable text; do not claim a 3D asset is finished.\n' + instruction, measured=self.measure)}
        manager = self.manager()
        if op == 'prepare':
            schema, digest, doc = manager.schema()
            if manager.token in canonical(schema):
                raise Problem(502, 'Installed schema contains credential material and cannot be displayed.')
            payload = req.get('payload')
            if payload is None:
                return {'schema': schema, 'schemaHash': digest}
            try:
                if req.get('fromImage') is True:
                    import image_retry
                    image_retry.checked(self,manager,doc,payload)
                    digest=fingerprint(['from-image',digest])
                else:
                    validate(schema, payload)
            except Invalid:
                raise Problem(400, 'Request does not satisfy the installed Shapecast schema. Check the required fields and values.') from None
            if manager.token in canonical(payload):
                raise Problem(400, 'Generation content must not contain the provider credential.')
            ticket = {'nonce': secrets.token_hex(24), 'nodeId': self.node_id,
                      'schemaHash': digest, 'payloadHash': fingerprint(payload), 'expires': int(time.time()) + 300}
            ticket['signature'] = hmac.new(manager.token.encode(), canonical(ticket).encode(), hashlib.sha256).hexdigest()
            return {'schemaHash': digest, 'ticket': ticket, 'payload': payload, 'expiresIn': 300}
        if op == 'submit':
            dispatch_id = identifier(req.get('dispatchId'))
            ticket = req.get('ticket')
            payload = req.get('payload')
            if req.get('approved') is not True or not isinstance(ticket, dict) or set(ticket) != {'nonce', 'nodeId', 'schemaHash', 'payloadHash', 'expires', 'signature'}:
                raise WorkerRefusal('An explicitly approved worker ticket is required.', 'rejected', 403)
            unsigned = {k: v for k, v in ticket.items() if k != 'signature'}
            signature = hmac.new(manager.token.encode(), canonical(unsigned).encode(), hashlib.sha256).hexdigest()
            if (not isinstance(ticket['signature'], str) or not hmac.compare_digest(signature, ticket['signature']) or
                    ticket['nodeId'] != self.node_id or ticket['payloadHash'] != fingerprint(payload)):
                raise WorkerRefusal('Approval payload, worker identity or credentials changed. Review again.', 'review_required')
            if type(ticket['expires']) is not int or ticket['expires'] < time.time():
                raise WorkerRefusal('Worker approval expired. Review again.', 'review_required')
            schema, digest, doc = manager.schema()
            image=req.get('fromImage') is True
            if image:digest=fingerprint(['from-image',digest])
            if digest != ticket['schemaHash']:
                raise WorkerRefusal('Installed schema changed. Review again.', 'review_required')
            try:
                if image:
                    import image_retry
                    raw=image_retry.checked(self,manager,doc,payload)
                else:
                    validate(schema, payload)
            except Invalid:
                raise WorkerRefusal('Payload no longer satisfies the installed schema.', 'review_required') from None
            if self.resources:
                profile='image-geometry' if image and payload['fields']['geometry_only'] else 'image-standard' if image else 'standard'
                info=self.resources.check(profile,True)
                if not info['allowed']:raise WorkerRefusal(info['reason'],'busy')
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if ticket['expires'] < time.time():
                    raise WorkerRefusal('Worker approval expired during validation. Review again.', 'review_required')
                old = db.execute('SELECT * FROM dispatches WHERE id=? OR ticket=?', (dispatch_id, ticket['nonce'])).fetchone()
                if old:
                    if old['id'] != dispatch_id or old['hash'] != fingerprint(payload):
                        raise WorkerRefusal('Approval was already consumed by another request.', 'rejected')
                    return {'state': old['state'], 'jobId': old['job'], 'diagnostic': 'Existing dispatch record; no request was resubmitted.'}
                if db.execute("SELECT 1 FROM dispatches WHERE state NOT IN ('completed','succeeded','failed','cancelled')").fetchone():
                    raise WorkerRefusal('A Shapecast job is active or uncertain on this worker. Reconcile it before submitting another.', 'busy')
                db.execute('INSERT INTO dispatches VALUES (?,?,?,?,?,?)',
                           (dispatch_id, ticket['nonce'], 'uncertain', None, fingerprint(payload), time.time()))
            # Persist uncertainty first: a process/network failure must never retry this POST.
            try:
                reply = image_retry.submit(manager.token,payload,raw) if image else manager.call('shapecast', '/v1/jobs', payload, timeout=30)
                job_id = reply.get('job_id', reply.get('id'))
                import re
                if not isinstance(job_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', job_id) or manager.token in job_id:
                    raise Problem(502, 'Shapecast accepted the request without a supported job ID. Inspect it directly.')
                with self.connect() as db:
                    db.execute("UPDATE dispatches SET state='submitted', job=?, updated=? WHERE id=?", (job_id, time.time(), dispatch_id))
                return {'state':'submitted','jobId':job_id,**(dict(memory=info) if self.resources else {})}
            except Exception:
                # Return only local diagnostic text; no upstream response or credentials.
                return {'state': 'uncertain', 'jobId': None, 'diagnostic': 'Submission could not be confirmed. Inspect Shapecast; no retry was made.'}
        if op == 'status':
            dispatch_id = identifier(req.get('dispatchId'))
            with self.connect() as db:
                record = db.execute('SELECT * FROM dispatches WHERE id=?', (dispatch_id,)).fetchone()
            if not record:
                raise Problem(404, 'Worker has no record of this dispatch. No generation was retried.')
            if record['state'] in ('completed', 'succeeded', 'failed', 'cancelled'):
                return {'state': record['state'], 'jobId': record['job'], 'diagnostic': 'Terminal worker record retained.'}
            if not record['job']:
                return {'state': 'uncertain', 'jobId': None, 'diagnostic': 'Inspect Shapecast directly; the stored dispatch has no confirmed job ID.'}
            # Manager.job verifies the current contract and documented GET path.
            _, digest, _ = manager.schema()
            result = manager.job({'jobs': {record['job']: digest}}, record['job'])
            with self.connect() as db:
                db.execute("UPDATE dispatches SET state=?, updated=? WHERE id=? AND state NOT IN ('completed','succeeded','failed','cancelled')", (result['status'], time.time(), dispatch_id))
                current = db.execute('SELECT state FROM dispatches WHERE id=?', (dispatch_id,)).fetchone()['state']
            return {'state': current, 'jobId': record['job'], 'diagnostic': result['diagnostic'], 'errorCode':result.get('errorCode')}
        raise Problem(400, 'Unsupported operation.')


def main():
    parser = argparse.ArgumentParser(description='Private My AI Cloud node adapter (SSH stdin only)')
    parser.add_argument('--node-id', required=True)
    parser.add_argument('--capabilities', choices=('qwen', 'shapecast', 'qwen,shapecast'), required=True)
    parser.add_argument('--state-dir', type=Path, default=Path.home() / '.flashhook-my-ai-cloud')
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise Problem(413, 'Worker request is too large.')
        worker = Worker(args.state_dir, args.node_id, args.capabilities.split(','))
        result = worker.handle(strict_json(raw))
    except WorkerRefusal as e:
        result = {'error': e.message, 'status': e.status, 'refusal': e.code, 'notSubmitted': True,
                  'protocol': PROTOCOL, 'nodeId': args.node_id}
    except Problem as e:
        result = {'error': e.message, 'status': e.status}
    except Exception:
        result = {'error': 'Worker request failed. No automatic retry was made.', 'status': 502}
    sys.stdout.buffer.write(canonical(result).encode())


if __name__ == '__main__':
    main()
