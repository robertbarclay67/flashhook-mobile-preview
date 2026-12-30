"""Owner-enrolled pull workers. Slice transfers require an extra, explicit opt-in."""
import hashlib
import hmac
import re
import secrets
import threading
import socket
import unicodedata
import time

from common import Problem, text, validate_plan

VERSION = 'qwen-pull/1'


def agent_status(value):
    # Display-only settings. Never accept commands, paths or policy from a poll.
    if (isinstance(value,dict) and isinstance(value.get('version'),str)
            and re.fullmatch(r'[0-9]{1,3}(?:[.][0-9]{1,3}){2,3}',value['version'])
            and all(type(value.get(k)) is bool for k in ('resume','startup','tray'))):
        return {k:value[k] for k in ('version','resume','startup','tray')}


def worker_memory(value):
    if not isinstance(value,dict):return None
    numbers=[value.get(k) for k in ('totalMiB','usedMiB','freeMiB')]
    if any(type(x) is not int for x in numbers):return None
    from vram import measurement
    reading=measurement(*numbers,'NVIDIA · worker')
    return dict(reading,at=time.time()) if reading else None


class PullClient:
    def __init__(self, hub, node, label, digest):
        self.hub = hub
        self.spec = dict(id=node, label=label, transport='outbound', capabilities=['qwen'])
        self.digest = digest
        self.last = None
        self.load = {}
        self.sampled = None
        self.vram = None
        self.ready = False
        self.slicing = False
        self.pending = None

    def status(self):
        age = None if self.last is None else int(time.monotonic() - self.last)
        if not self.digest:
            return 'Revoked'
        if self.slicing:
            return 'Slicing in Bambu Studio'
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
        self.release = None
        self.slicing = None
        self.workers = {}
        with cloud.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS device_names (id TEXT PRIMARY KEY, alias TEXT NOT NULL)')
            self.aliases = dict(db.execute('SELECT id,alias FROM device_names'))
            cloud.config['nodes'] = [self.display(n) for n in cloud.config['nodes']]
            db.execute('CREATE TABLE IF NOT EXISTS paired_qwen (id TEXT PRIMARY KEY, label TEXT, digest TEXT)')
            for row in db.execute('SELECT id,label,digest FROM paired_qwen'):
                self.attach(*row)

    def display(self, spec):
        original = spec['label']
        if spec['transport'] == 'local' and re.match(r'^this pc\b', original, re.I):
            original = socket.gethostname().upper()
        return dict(spec, label=self.aliases.get(spec['id'], original), original=original)

    def rename(self, data):
        nodes = self.cloud.config['nodes']
        node = data.get('id')
        current = next((n for n in nodes if n['id'] == node), None)
        if current is None:
            raise Problem(404, 'Device is no longer enrolled.')
        value = data.get('name')
        if not isinstance(value, str) or any(unicodedata.category(c).startswith('C') for c in value):
            raise Problem(400, 'Enter a single line of text.')
        value = ' '.join(unicodedata.normalize('NFKC', value).split())
        if len(value) > 40 or value.casefold() in ('this device','this pc'):
            raise Problem(400, 'Choose a specific device name up to 40 characters.')
        label = value or current['original']
        if any(n['id'] != node and label.casefold() in (n['label'].casefold(), n['original'].casefold()) for n in nodes):
            raise Problem(409, 'Another device already uses that name.')
        with self.cloud.store.connection() as db:
            if value:
                db.execute('INSERT OR REPLACE INTO device_names VALUES (?,?)', (node,value))
            else:
                db.execute('DELETE FROM device_names WHERE id=?', (node,))
        if value:
            self.aliases[node] = value
        else:
            self.aliases.pop(node, None)
        self.cloud.config['nodes'] = [dict(n,label=label) if n['id']==node else n for n in nodes]
        return dict(label=label)

    def attach(self, node, label, digest):
        if node in self.cloud.clients:
            raise ValueError('Duplicate paired worker identifier.')
        client = PullClient(self, node, label, digest)
        self.workers[node] = client
        self.cloud.clients[node] = client
        self.cloud.node_locks[node] = threading.Lock()
        self.cloud.config['nodes'] = self.cloud.config['nodes'] + [self.display(client.spec)]

    def manage(self, data):
        with self.cloud._gate, self.lock:
            action = data.get('action')
            if action == 'rename':
                return self.rename(data)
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
                    db.execute('DELETE FROM device_names WHERE id=?', (node,))
                self.aliases.pop(node,None)
                if self.slicing:self.slicing.revoke(node)
                client.digest = None
                if client.pending:
                    client.pending['done'].set()
                del self.workers[node]
                cfg = self.cloud.config
                cfg['nodes'] = [n for n in cfg['nodes'] if n['id'] != node]
                # Keep a rejecting client until shutdown for references already in flight.
            elif action != 'list':
                raise Problem(400, 'Unknown pairing action.')
            return dict(workers=[dict(id=node, label=self.aliases.get(node,c.spec['label']), status=c.status(), load=c.load if c.status() != 'Offline' else {})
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
            if any(name.casefold() in (n['original'].casefold(), n['label'].casefold()) for n in self.cloud.config['nodes']):
                raise Problem(409, 'Name already used. Check enrolled devices and display names.')
            node = 'pull-' + secrets.token_hex(10)
            secret = secrets.token_hex(32)
            digest = hashlib.sha256(secret.encode()).hexdigest()
            with self.cloud.store.connection() as db:
                db.execute('INSERT INTO paired_qwen VALUES (?,?,?)', (node,name,digest))
            self.code = None
            self.attach(node,name,digest)
            return dict(id=node, token=secret)

    def telemetry(self):
        with self.lock:
            now = time.monotonic()
            return {node: dict(status=c.status(),revision=getattr(c,'revision',None),
                               age=int(now-c.sampled) if c.sampled is not None else None,
                               load=c.load if c.sampled is not None and now-c.sampled < 15 else {},
                               vram=c.vram if c.sampled is not None and now-c.sampled < 15 else None,
                               picked='slice' if c.slicing else c.pending['operation'] if c.pending and c.pending['taken'] else None)
                    for node,c in self.workers.items()}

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
            if self.slicing and str(data.get('action','')).startswith('slice-'):
                return self.slicing.request(data['id'],client,data)
            job = client.pending
            if data.get('action') in ('poll','telemetry'):
                beat = data['action'] == 'telemetry'
                if beat and (not job or not job['taken'] or job['id'] != data.get('task') or job['done'].is_set()):
                    raise Problem(409, 'No matching active request.')
                client.vram=worker_memory(data.get('vram'))
                client.sampled = time.monotonic()
                client.last = time.monotonic()
                client.load = {k:data[k] for k in ('cpu','memory','gpu')
                               if type(data.get(k)) is int and 0 <= data[k] <= 100}
                if beat: return dict(received=True)
                client.agent = agent_status(data.get('agent'))
                revision=data.get('revision')
                client.revision=revision if isinstance(revision,str) and re.fullmatch('[a-f0-9]{40}',revision) else None
                client.ready = data.get('ready') is True
                if not job and not client.slicing and self.release and client.revision and self.release!=client.revision and data.get('follow') is True:
                    from maintenance import idle
                    if idle(self.cloud.store):
                        client.ready=False
                        return dict(task=None,release=self.release)
                if self.slicing:
                    extra=self.slicing.poll(data['id'],client,data.get('studio'),not job)
                    if not job:return dict(task=None,**extra)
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
