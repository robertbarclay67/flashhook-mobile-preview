"""Durable two-task coordinator. Engine work never holds the web request open."""
from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from common import Problem, canonical, identifier, strict_json, text, validate_plan

TERMINAL = {'completed', 'failed', 'cancelled'}
SUCCESS = {'completed', 'succeeded'}


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS workflows (id TEXT PRIMARY KEY, data TEXT NOT NULL)')

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, workflow_id):
        identifier(workflow_id)
        with self.connection() as db:
            row = db.execute('SELECT data FROM workflows WHERE id=?', (workflow_id,)).fetchone()
        if not row:
            raise Problem(404, 'Workflow was not found.')
        return strict_json(row[0])

    def list(self):
        with self.connection() as db:
            return [strict_json(r[0]) for r in db.execute('SELECT data FROM workflows ORDER BY rowid DESC LIMIT 100')]

    def create(self, workflow):
        with self.connection() as db:
            if db.execute('SELECT COUNT(*) FROM workflows').fetchone()[0] >= 100:
                raise Problem(409, 'Prototype workflow limit reached. Archive this state folder before starting a new one.')
            db.execute('INSERT INTO workflows VALUES (?,?)', (workflow['id'], canonical(workflow)))

    def change(self, workflow_id, action):
        with self.lock, self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT data FROM workflows WHERE id=?', (identifier(workflow_id),)).fetchone()
            if not row:
                raise Problem(404, 'Workflow was not found.')
            workflow = strict_json(row[0])
            result = action(workflow)
            workflow['updated'] = time.time()
            db.execute('UPDATE workflows SET data=? WHERE id=?', (canonical(workflow), workflow_id))
            return result


class Coordinator:
    def __init__(self, config, clients, store, poll_interval=10):
        self.config, self.clients, self.store = config, clients, store
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix='my-ai-cloud')
        self.node_locks = {n['id']: threading.Lock() for n in config['nodes']}
        self.stop = threading.Event()
        self.poll_interval = poll_interval
        self.polling = set()
        self.poll_lock = threading.Lock()
        # Never resume an interrupted POST or silently restore an approval.
        for workflow in store.list():
            def recover(w):
                w.pop('review', None)
                for task in w['tasks'].values():
                    if task['state'] in ('dispatching', 'running', 'queued', 'preparing'):
                        task['state'] = 'reconciling' if task['engine'] == 'shapecast' and w.get('dispatchId') else 'interrupted'
                        task['diagnostic'] = 'Coordinator restarted. Generation is never resubmitted automatically.'
                if w['state'] not in TERMINAL:
                    if not w.get('dispatchId') and w.get('plan'):
                        w['state'] = 'awaiting_review'
                        for task in w['tasks'].values():
                            task['state'] = 'awaiting_review'
                    else:
                        w['state'] = 'needs_attention'
            store.change(workflow['id'], recover)
        self.monitor = threading.Thread(target=self._monitor, daemon=True)
        self.monitor.start()

    def call(self, node_id, operation, **request):
        # One request at a time per node. Different nodes execute concurrently.
        with self.node_locks[node_id]:
            if self.stop.is_set():
                raise Problem(409, 'Coordinator is stopping.')
            return self.clients[node_id].call(operation, **request)

    def nodes(self):
        result = []
        for spec in self.config['nodes']:
            try:
                health = self.call(spec['id'], 'health')
            except Problem as e:
                health = {'diagnostic': e.message, 'capabilities': {}}
            result.append({'id': spec['id'], 'label': spec['label'], 'transport': spec['transport'],
                           'declaredCapabilities': spec['capabilities'], **health})
        return result

    def create(self, brief, constraints, asset_node, text_node):
        brief = text(brief, 4000, 'Project brief')
        if not isinstance(constraints, str) or len(constraints) > 500:
            raise Problem(400, 'Locked constraints must be at most 500 characters.')
        for node_id, cap in ((asset_node, 'shapecast'), (text_node, 'qwen')):
            spec = next((n for n in self.config['nodes'] if n['id'] == node_id), None)
            if not spec or cap not in spec['capabilities']:
                raise Problem(400, 'Select an enrolled node with the required capability.')
        if sum(w['state'] not in TERMINAL for w in self.store.list()) >= 8:
            raise Problem(409, 'Eight workflows are already open. Complete or cancel one before adding more.')
        workflow_id = secrets.token_hex(16)
        workflow = {'id': workflow_id, 'brief': brief, 'constraints': constraints, 'created': time.time(),
            'updated': time.time(), 'state': 'planning', 'plan': None, 'result': None,
            'tasks': {'asset': {'engine': 'shapecast', 'nodeId': asset_node, 'state': 'waiting_for_plan'},
                      'writing': {'engine': 'qwen', 'nodeId': text_node, 'state': 'waiting_for_plan'}}}
        self.store.create(workflow)
        self.pool.submit(self._plan, workflow_id)
        return {'workflowId': workflow_id}

    def _plan(self, wid):
        w = self.store.get(wid)
        try:
            plan = validate_plan(self.call(self.config['director'], 'plan', brief=w['brief'], constraints=w['constraints']))
            def finish(current):
                if current['state'] != 'planning':
                    return
                current.update(plan=plan, state='awaiting_review')
                for task in current['tasks'].values():
                    task['state'] = 'awaiting_review'
            self.store.change(wid, finish)
        except Exception:
            self._problem(wid, None, 'Qwen could not produce a valid two-task plan. Check the director node; no generation was submitted.')

    def prepare(self, wid, payload, owner):
        if not isinstance(payload, dict):
            raise Problem(400, 'Shapecast request must be a JSON object.')
        payload = copy.deepcopy(payload)
        def reserve(w):
            if w['state'] not in ('awaiting_review', 'awaiting_approval'):
                raise Problem(409, 'This workflow cannot be prepared in its current state.')
            w.pop('review', None)
            w['state'] = 'preparing'
            return copy.deepcopy(w)
        w = self.store.change(wid, reserve)
        self.pool.submit(self._prepare, wid, w, payload, owner)
        return {'preparing': True}

    def _prepare(self, wid, w, payload, owner):
        try:
            # Model content only fills the declared creative prompt. Users supply
            # other settings; the actual worker validates every request field.
            prompt = w['plan']['assetPrompt']
            if w['constraints']:
                prompt += '\nLocked constraints: ' + w['constraints']
            payload['prompt'] = prompt
            node_id = w['tasks']['asset']['nodeId']
            review = self.call(node_id, 'prepare', payload=payload)
            if not isinstance(review, dict) or review.get('payload') != payload or not isinstance(review.get('ticket'), dict):
                raise Problem(502, 'Worker did not return the exact reviewed payload.')
            def finish(current):
                if current['state'] != 'preparing':
                    return
                current['review'] = {'id': secrets.token_hex(24), 'owner': owner, 'expires': time.time() + 290,
                                     'payload': payload, 'ticket': review['ticket'], 'schemaHash': review['schemaHash']}
                current['state'] = 'awaiting_approval'
            self.store.change(wid, finish)
        except Exception:
            def failed(current):
                if current['state'] == 'preparing':
                    current.update(state='awaiting_review', diagnostic='Could not validate this request on the selected worker. Check node health and its installed schema. No task was started.')
            self.store.change(wid, failed)

    def schema(self, wid):
        w = self.store.get(wid)
        return self.call(w['tasks']['asset']['nodeId'], 'prepare', payload=None)

    def start(self, wid, review_id, approved, owner):
        def commit(w):
            review = w.get('review')
            if w['state'] != 'awaiting_approval' or not review or approved is not True:
                raise Problem(409, 'Review and explicitly approve the exact payload first.')
            if review['id'] != review_id or review['owner'] != owner or review['expires'] <= time.time():
                raise Problem(409, 'Review expired or belongs to another session. Prepare a fresh review.')
            w['dispatchId'] = secrets.token_hex(24)
            w['state'] = 'running'
            w['tasks']['asset'].update(state='dispatching', started=time.time())
            w['tasks']['writing'].update(state='queued')
            w.pop('review')
            return copy.deepcopy(w), review
        w, review = self.store.change(wid, commit)
        # Both futures are submitted independently; no sequential wait on GPU
        # completion. Locks only serialize calls sharing a physical node.
        self.pool.submit(self._asset, wid, w, review)
        self.pool.submit(self._write, wid, w)
        return {'started': True, 'dispatchId': w['dispatchId']}

    def _asset(self, wid, w, review):
        try:
            result = self.call(w['tasks']['asset']['nodeId'], 'submit', dispatchId=w['dispatchId'],
                               ticket=review['ticket'], payload=review['payload'], approved=True)
            self._asset_result(wid, result)
        except Exception:
            self._problem(wid, 'asset', 'Worker submission was not confirmed. Reconcile its dispatch record; do not resubmit.', 'uncertain')

    def _write(self, wid, w):
        self.store.change(wid, lambda current: current['tasks']['writing'].update(state='running', started=time.time()))
        try:
            instruction = w['plan']['writingTask'] + '\nPROJECT:\n' + w['brief'] + '\nLOCKED CONSTRAINTS:\n' + w['constraints']
            result = self.call(w['tasks']['writing']['nodeId'], 'write', instruction=instruction)
            output = text(result.get('text'), 20000, 'Qwen result')
            def finish(current):
                current['tasks']['writing'].update(state='completed', finished=time.time(), output=output)
                self._join(current)
            self.store.change(wid, finish)
        except Exception:
            self._problem(wid, 'writing', 'Qwen writing task failed or was interrupted. The Shapecast task is tracked independently.', 'failed')

    @staticmethod
    def _join(w):
        tasks = w['tasks']
        if all(t['state'] == 'completed' for t in tasks.values()):
            w['state'] = 'completed'
            w['result'] = {'writing': tasks['writing']['output'], 'asset': {
                'nodeId': tasks['asset']['nodeId'], 'jobId': tasks['asset'].get('jobId'),
                'diagnostic': 'Shapecast reports completion. View/export the asset on that worker; no asset file was downloaded or verified by this prototype.'}}
        elif any(t['state'] in ('uncertain', 'interrupted', 'failed', 'unknown', 'cancelled') for t in tasks.values()):
            w['state'] = 'needs_attention'
        elif w.get('dispatchId'):
            w['state'] = 'running'

    def _asset_result(self, wid, result):
        if not isinstance(result, dict) or not isinstance(result.get('state'), str):
            raise Problem(502, 'Invalid worker status response.')
        status = result['state']
        allowed = {'submitted', 'pending', 'queued', 'running', 'processing', 'generating_image', 'awaiting_selection',
                   'completed', 'succeeded', 'failed', 'cancelled', 'uncertain', 'unknown'}
        if status not in allowed:
            status = 'unknown'
        def update(w):
            task = w['tasks']['asset']
            task.update(state='completed' if status in SUCCESS else status,
                        jobId=result.get('jobId'), diagnostic=str(result.get('diagnostic', ''))[:500])
            if status in SUCCESS | {'failed', 'cancelled'}:
                task['finished'] = time.time()
            self._join(w)
        self.store.change(wid, update)

    def _problem(self, wid, task_id, diagnostic, state='failed'):
        def update(w):
            if w['state'] == 'cancelled':
                return
            w['diagnostic'] = diagnostic
            w['state'] = 'needs_attention'
            if task_id:
                w['tasks'][task_id].update(state=state, diagnostic=diagnostic)
        self.store.change(wid, update)

    def reconcile(self, wid):
        w = self.store.get(wid)
        if not w.get('dispatchId'):
            raise Problem(409, 'No dispatch exists for this workflow.')
        with self.poll_lock:
            if wid in self.polling:
                return {'checking': True}
            self.polling.add(wid)
        self.pool.submit(self._poll, wid, w)
        return {'checking': True}

    def _poll(self, wid, w):
        try:
            result = self.call(w['tasks']['asset']['nodeId'], 'status', dispatchId=w['dispatchId'])
            self._asset_result(wid, result)
        except Exception:
            def offline(current):
                current['tasks']['asset']['diagnostic'] = 'Status unavailable. Last known state retained; no generation was retried.'
            self.store.change(wid, offline)
        finally:
            with self.poll_lock:
                self.polling.discard(wid)

    def cancel(self, wid):
        def cancel(w):
            if w.get('dispatchId'):
                raise Problem(409, 'A dispatched workflow cannot be cancelled here. Inspect or cancel the real job in Shapecast.')
            w.pop('review', None)
            w['state'] = 'cancelled'
            for task in w['tasks'].values():
                task['state'] = 'cancelled'
        self.store.change(wid, cancel)
        return {'cancelled': True}

    def snapshot(self, owner):
        workflows = []
        for w in self.store.list():
            review = w.pop('review', None)
            if review:
                w['review'] = {k: review[k] for k in ('id', 'payload', 'schemaHash', 'expires')} if review['owner'] == owner else {'otherSession': True}
            workflows.append(w)
        return {'workflows': workflows, 'nodes': self.config['nodes'], 'director': self.config['director'],
                'prototype': '0.1', 'demo': getattr(self, 'demo', False),
                'diagnostic': 'Only qwen and shapecast adapters are enabled. Completion joins text with a job reference, not a downloaded asset.'}

    def _monitor(self):
        while not self.stop.wait(self.poll_interval):
            for w in self.store.list():
                if w.get('dispatchId') and w['tasks']['asset']['state'] not in TERMINAL | {'uncertain', 'unknown'}:
                    self.reconcile(w['id'])

    def close(self):
        self.stop.set()
        self.monitor.join(timeout=2)
        self.pool.shutdown(wait=True, cancel_futures=True)
