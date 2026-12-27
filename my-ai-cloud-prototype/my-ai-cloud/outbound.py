"""Owner-enrolled pull workers. Only Qwen tasks leave the coordinator."""
import hashlib
import hmac
import re
import secrets
import threading
import time

from common import Problem, text, validate_plan

VERSION = 'qwen-pull/1'


class PullClient:
    def __init__(self, hub, node, label, digest):
        self.hub = hub
        self.spec = dict(id=node, label=label, transport='outbound', capabilities=['qwen'])
        self.digest = digest
        self.last = None
        self.load = {}
        self.ready = False
        self.pending = None

    def status(self):
        age = None if self.last is None else int(time.monotonic() - self.last)
        if not self.digest:
            return 'Revoked'
        if self.pending:
            return 'Working' if self.pending['taken'] else 'Waiting for pickup'
        if age is None or age >= 15:
            return 'Offline'
        return 'Ready' if self.ready else 'Ollama or qwen3:4b unavailable'

    def call(self, operation, **data):
        with self.hub.lock:
            status = self.status()
            if operation == 'health':
                return {'capabilities': {'qwen': dict(ready=status == 'Ready', diagnostic=status)}}
            fields = {'plan': {'brief','constraints'}, 'write': {'instruction'}}
            if operation not in fields or set(data) != fields[operation]:
                raise Problem(403, 'Outbound workers only support Qwen planning and writing.')
            if status != 'Ready':
                raise Problem(409, 'Paired worker unavailable. No fallback.')
            job = dict(id=secrets.token_hex(16), operation=operation, data=data, taken=False,
                       done=threading.Event(), result=None)
            self.pending = job
        try:
            for _ in range(205):
                if job['done'].wait(1):
                    break
                if self.hub.cloud.stop.is_set():
                    break
                with self.hub.lock:
                    if not job['taken'] and time.monotonic() - self.last > 15:
                        break
            with self.hub.lock:
                if not self.digest or job['result'] is None:
                    self.ready = False
                    raise Problem(502, 'Qwen worker disconnected, timed out or failed. No retry.')
                return job['result']
        finally:
            with self.hub.lock:
                self.pending = None


class Directory:
    def __init__(self, cloud):
        self.cloud = cloud
        self.lock = threading.RLock()
        self.code = None
        self.workers = {}
        with cloud.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS paired_qwen (id TEXT PRIMARY KEY, label TEXT, digest TEXT)')
            for row in db.execute('SELECT id,label,digest FROM paired_qwen'):
                self.attach(*row)

    def attach(self, node, label, digest):
        if node in self.cloud.clients:
            raise ValueError('Duplicate paired worker identifier.')
        client = PullClient(self, node, label, digest)
        self.workers[node] = client
        self.cloud.clients[node] = client
        self.cloud.node_locks[node] = threading.Lock()
        self.cloud.config['nodes'] = self.cloud.config['nodes'] + [client.spec]

    def manage(self, data):
        with self.cloud._gate, self.lock:
            action = data.get('action')
            if action == 'issue':
                self.code = secrets.token_hex(6).upper()
                self.deadline = time.monotonic() + 300
                self.tries = 6
                return dict(code=self.code)
            if action == 'cancel':
                self.code = None
            elif action == 'revoke':
                node = data.get('id')
                if node not in self.workers:
                    raise Problem(404, 'Unknown paired worker.')
                client = self.workers[node]
                with self.cloud.store.connection() as db:
                    db.execute('DELETE FROM paired_qwen WHERE id=?', (node,))
                client.digest = None
                if client.pending:
                    client.pending['done'].set()
                del self.workers[node]
                cfg = self.cloud.config
                cfg['nodes'] = [n for n in cfg['nodes'] if n['id'] != node]
                # Keep a rejecting client until shutdown for references already in flight.
            elif action != 'list':
                raise Problem(400, 'Unknown pairing action.')
            return dict(workers=[dict(id=node, label=c.spec['label'], status=c.status(), load=c.load if c.status() != 'Offline' else {})
                                 for node,c in self.workers.items()],
                        active=bool(self.code and time.monotonic() < self.deadline))

    def pair(self, data):
        with self.cloud._gate, self.lock:
            if not self.code or time.monotonic() >= self.deadline or self.tries <= 0:
                raise Problem(403, 'Request a new pairing code.')
            self.tries -= 1
            code = data.get('code')
            if not isinstance(code,str) or not code.isascii() or not hmac.compare_digest(code,self.code):
                if not self.tries:
                    self.code = None
                raise Problem(403, 'Invalid pairing code.')
            name = data.get('name')
            if not isinstance(name,str) or not re.fullmatch('[a-zA-Z0-9_.-]{1,63}', name):
                raise Problem(400, 'Invalid device name.')
            if len(self.cloud.config['nodes']) >= 16:
                raise Problem(409, 'Directory full.')
            if any(c.spec['label'].lower()==name.lower() for c in self.workers.values()):
                raise Problem(409, 'Device already enrolled. Revoke its previous pairing first.')
            node = 'pull-' + secrets.token_hex(10)
            secret = secrets.token_hex(32)
            digest = hashlib.sha256(secret.encode()).hexdigest()
            with self.cloud.store.connection() as db:
                db.execute('INSERT INTO paired_qwen VALUES (?,?,?)', (node,name,digest))
            self.code = None
            self.attach(node,name,digest)
            return dict(id=node, token=secret)

    def request(self, data, auth):
        if data.get('version') != VERSION:
            raise Problem(400, 'Unsupported worker version.')
        if data.get('action') == 'pair':
            return self.pair(data)
        with self.lock:
            client = self.workers.get(data.get('id'))
            if (not client or not re.fullmatch('Bearer [a-f0-9]{64}',auth) or
                    not hmac.compare_digest(client.digest, hashlib.sha256(auth[7:].encode()).hexdigest())):
                raise Problem(403, 'Worker pairing rejected.')
            job = client.pending
            if data.get('action') == 'poll':
                client.last = time.monotonic()
                client.load = {k:data[k] for k in ('cpu','memory')
                               if type(data.get(k)) is int and 0 <= data[k] <= 100}
                client.ready = data.get('ready') is True
                if job and client.ready and not job['taken']:
                    job['taken'] = True
                    return dict(task={k:job[k] for k in ('id','operation','data')})
                return dict(task=None)
            if (data.get('action') != 'finish' or not job or not job['taken'] or
                    job['id'] != data.get('task') or job['done'].is_set()):
                raise Problem(409, 'No matching active request.')
            try:
                result = data.get('result')
                if isinstance(result,dict):
                    job['result'] = (validate_plan(result) if job['operation']=='plan'
                                     else dict(text=text(result.get('text'),20000,'Qwen result')))
            finally:
                client.last = time.monotonic()
                job['done'].set()
            return dict(received=True)
