"""Durable FIFO admission with GPU reservations and independent status capacity."""
from concurrent.futures import ThreadPoolExecutor
import copy
import secrets
import threading
import time

from common import Problem, WorkerRefusal, text, validate_plan, fingerprint
from previews import Previews, MAX_PREVIEW
import base64
import hashlib

TERMINAL = {'completed', 'failed', 'cancelled'}
SUCCESS = {'completed', 'succeeded'}


class Coordinator:
    QUEUE_VERSION = 1
    def __init__(self, config, clients, store, poll_interval=10, retry_limit=3, retry_delays=(20, 60)):
        if type(retry_limit) is not int or not 1 <= retry_limit <= 3:
            raise ValueError('Automatic asset attempts must be between one and three.')
        self.config, self.clients, self.store = config, clients, store
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix='cloud-engine')
        self.controls = ThreadPoolExecutor(max_workers=4, thread_name_prefix='cloud-status')
        self.model_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='cloud-model')
        self.previews = Previews(store)
        self._models = set()
        self.retry_limit, self.retry_delays = retry_limit, retry_delays
        self._retry_grants, self._retrying = {}, set()
        self.node_locks = {n['id']: threading.Lock() for n in config['nodes']}
        self.stop, self.wake = threading.Event(), threading.Event()
        self.poll_interval = poll_interval
        self.retry_delay = min(2, max(.1, poll_interval))
        self._gate = threading.RLock()
        self._busy, self._polling, self._last_poll = set(), set(), {}
        self._poll_again = set()
        self._closed = False
        self.scheduler_error = None
        # Clear only coordinator-side reservations; reconstruct all potentially
        # submitted jobs from durable workflow state before accepting new work.
        self.store.reset_reservations()
        for old in store.list():
            def recover(w):
                pending = w.get('prepareRequest')
                review = w.get('review') or w.get('approved')
                w.pop('review', None); w.pop('approved', None); w.pop('prepareRequest', None)
                asset, writing = w['tasks']['asset'], w['tasks']['writing']
                automatic = w.get('autoRetry')
                if automatic and automatic.get('phase') in ('waiting', 'preparing', 'running'):
                    automatic['phase'] = 'paused'
                    w['diagnostic'] = 'Automatic asset retries paused after restart. A fresh approval is required.'
                    if asset['state'] == 'failed': w['state'] = 'needs_attention'
                if writing['state'] in ('queued', 'running'):
                    writing.update(state='interrupted', diagnostic='Coordinator restarted; writing was not automatically rerun.')
                if w.get('dispatchId') and asset['state'] not in TERMINAL:
                    asset.update(state='reconciling', diagnostic='Recovering the existing worker record; never resubmitting.')
                    w['state'] = 'needs_attention'
                elif w['state'] not in TERMINAL and w.get('plan'):
                    if automatic and automatic.get('phase') == 'paused' and not w.get('dispatchId'):
                        asset.update(state='awaiting_review', diagnostic='Automatic retry paused after restart. Review the request again.')
                        w['state'] = 'awaiting_review'
                        return
                    if pending or review:
                        w['prepareRequest'] = {'id': secrets.token_hex(16), 'payload': w.get('requestSettings', pending.get('payload', {}) if pending else {}),
                            'owner': None, 'queuedAt': pending['queuedAt'] if pending else w.get('queueOrigin', w['created']),
                            'nextCheck': 0, 'requiresSession': True}
                    asset.update(state='awaiting_review', diagnostic='Pending work was retained. A fresh session approval is required after restart.')
                    w['state'] = 'awaiting_review'
                elif w['state'] == 'planning':
                    # Planning is read-only and can be resumed; no generation
                    # capability is recreated by this operation.
                    w['diagnostic'] = 'Queued planning resumed after restart.'
            store.change(old['id'], recover)
            w = store.get(old['id'])
            if w.get('dispatchId') and w['tasks']['asset']['state'] not in TERMINAL:
                if not store.reserve_gpu(w['tasks']['asset']['nodeId'], w['id'], 'reconciling'):
                    self.scheduler_error = 'Conflicting persisted GPU ownership. Resolve the state before dispatch.'
        self.monitor = threading.Thread(target=self._monitor, daemon=True)
        self.monitor.start(); self.wake.set()

    def call(self, node_id, operation, **request):
        if self.stop.is_set():
            raise Problem(409, 'Coordinator is stopping.')
        if operation == 'status':
            # Worker status is read-only and does not acquire an inference lease.
            # Separate control capacity prevents engine executor starvation.
            return self.clients[node_id].call(operation, **request)
        with self.node_locks[node_id]:
            return self.clients[node_id].call(operation, **request)

    def nodes(self):
        rows = []
        for spec in self.config['nodes']:
            try:
                health = self.call(spec['id'], 'health')
            except Problem as e:
                health = {'diagnostic': e.message, 'capabilities': {}}
            rows.append({'id': spec['id'], 'label': spec['label'], 'transport': spec['transport'],
                         'declaredCapabilities': spec['capabilities'], **health})
        return rows

    def create(self, brief, constraints, asset_node, text_node):
        brief = text(brief, 4000, 'Project brief')
        if not isinstance(constraints, str) or len(constraints) > 500:
            raise Problem(400, 'Locked constraints must be at most 500 characters.')
        for node_id, capability in ((asset_node, 'shapecast'), (text_node, 'qwen')):
            if not any(n['id'] == node_id and capability in n['capabilities'] for n in self.config['nodes']):
                raise Problem(400, 'Select an enrolled node with the required capability.')
        with self._gate:
            if sum(w['state'] not in TERMINAL for w in self.store.list()) >= 8:
                raise Problem(409, 'Eight workflows are already open. Complete or cancel one before adding more.')
            wid = secrets.token_hex(16)
            now = time.time()
            self.store.create({'id': wid, 'brief': brief, 'constraints': constraints, 'created': now,
                'updated': now, 'state': 'planning', 'plan': None, 'result': None,
                'tasks': {'asset': {'engine': 'shapecast', 'nodeId': asset_node, 'state': 'waiting_for_plan'},
                          'writing': {'engine': 'qwen', 'nodeId': text_node, 'state': 'waiting_for_plan'}}})
        self.wake.set()
        return {'workflowId': wid}

    def _launch(self, node, function, *args):
        # Called under _gate. Do not enqueue futures that wait on another engine
        # request for the same node; waiting work stays durable in SQLite.
        if self.stop.is_set() or node in self._busy or len(self._busy) >= 8:
            return False
        self._busy.add(node)
        def run():
            try:
                function(*args)
            finally:
                with self._gate:
                    self._busy.discard(node)
                self.wake.set()
        self.pool.submit(run)
        return True

    def _plan(self, wid):
        w = self.store.get(wid)
        try:
            plan = validate_plan(self.call(self.config['director'], 'plan', brief=w['brief'], constraints=w['constraints']))
            def finish(current):
                if current['state'] == 'planning':
                    current.update(plan=plan, state='awaiting_review')
                    for task in current['tasks'].values(): task['state'] = 'awaiting_review'
            self.store.change(wid, finish)
        except Exception:
            self._problem(wid, None, 'Qwen could not produce a valid two-task plan. No generation was submitted.')

    def prepare(self, wid, payload, owner, _automatic=False):
        if not isinstance(payload, dict):
            raise Problem(400, 'Shapecast request must be a JSON object.')
        with self._gate:
            def enqueue(w):
                if w.get('dispatchId') or w['state'] not in ('awaiting_review', 'awaiting_approval', 'queued_for_capacity'):
                    raise Problem(409, 'This workflow cannot be prepared in its current state.')
                old_request = w.get('prepareRequest', {})
                queued_at = (old_request['queuedAt'] if old_request.get('requiresSession') and old_request.get('payload') == payload else time.time())
                w.pop('review', None); w.pop('approved', None)
                w['requestSettings'] = copy.deepcopy(payload)
                w['queueOrigin'] = queued_at
                w['prepareRequest'] = {'id': secrets.token_hex(16), 'payload': copy.deepcopy(payload),
                                       'owner': owner, 'queuedAt': queued_at, 'nextCheck': 0}
                if _automatic:
                    w['prepareRequest']['automaticRetry'] = True
                w['state'] = 'queued_for_capacity'
                w['tasks']['asset'].update(state='queued', diagnostic='Waiting for a free GPU slot before creating an approval ticket.')
                w.pop('diagnostic', None)
            self.store.change(wid, enqueue)
            self.store.release_gpu(wid)
        self.wake.set()
        return {'queued': True, 'preparing': True}

    def _prepare(self, wid, request_id):
        w = self.store.get(wid)
        request = w.get('prepareRequest')
        if not request or request['id'] != request_id:
            return
        node = w['tasks']['asset']['nodeId']
        try:
            capacity = self.call(node, 'capacity')
            if not isinstance(capacity, dict) or type(capacity.get('available')) is not bool:
                raise Problem(400, 'Worker capacity protocol is unsupported. Upgrade the worker.')
            if not capacity['available']:
                self._wait(wid, request_id, 'Worker is busy or has an unresolved job. No request has been submitted.')
                return
            payload = copy.deepcopy(request['payload'])
            payload['prompt'] = w['plan']['assetPrompt'] + ('\nLocked constraints: ' + w['constraints'] if w['constraints'] else '')
            review = self.call(node, 'prepare', payload=payload)
            if not isinstance(review, dict) or review.get('payload') != payload or not isinstance(review.get('ticket'), dict):
                raise Problem(502, 'Worker did not return the exact reviewed payload.')
            expiry = min(time.time() + 290, review['ticket']['expires'])
            if expiry <= time.time():
                raise Problem(400, 'Worker returned an expired review.')
            with self._gate:
                def finish(current):
                    pending = current.get('prepareRequest')
                    if current['state'] != 'preparing' or not pending or pending['id'] != request_id:
                        return False
                    current['review'] = {'id': secrets.token_hex(24), 'owner': request['owner'], 'expires': expiry,
                        'payload': payload, 'ticket': review['ticket'], 'schemaHash': review['schemaHash']}
                    current.pop('prepareRequest', None)
                    current['state'] = 'awaiting_approval'
                    current['tasks']['asset'].update(state='awaiting_approval', diagnostic='GPU slot reserved. Review the exact request before the reservation expires.')
                    return True
                if self.store.change(wid, finish):
                    self.store.reserve_gpu(node, wid, 'review', expiry)
                    if request.get('automaticRetry'):
                        current = self.store.get(wid)
                        self.start(wid, current['review']['id'], True, request['owner'], _automatic=True)
        except WorkerRefusal as e:
            if e.code == 'busy': self._wait(wid, request_id, 'Worker is busy. Waiting without submission.')
            elif request.get('automaticRetry'):
                self._pause_automatic_prepare(wid, 'Automatic retry validation changed. Review the request again before continuing.')
            else: self._prepare_failed(wid, request_id)
        except Problem as e:
            if request.get('automaticRetry'):
                self._pause_automatic_prepare(wid, 'Automatic retry paused because worker validation was unavailable or the approved request changed. Review it again.')
            elif e.status == 502:
                self._wait(wid, request_id, 'Worker unavailable. The queued request is retained; no submission has occurred.')
            else:
                self._prepare_failed(wid, request_id)
        except Exception:
            if request.get('automaticRetry'):
                self._pause_automatic_prepare(wid, 'Automatic retry validation was interrupted. Review the request again.')
            else: self._prepare_failed(wid, request_id)

    def _pause_automatic_prepare(self, wid, diagnostic):
        with self._gate:
            def pause(current):
                if current.get('dispatchId'): return
                current.pop('prepareRequest', None); current.pop('review', None); current.pop('approved', None)
                current.update(state='awaiting_review', diagnostic=diagnostic)
                current['tasks']['asset'].update(state='awaiting_review', diagnostic=diagnostic)
                if current.get('autoRetry'): current['autoRetry']['phase'] = 'paused'
            self.store.change(wid, pause)
            self.store.release_gpu(wid)

    def _wait(self, wid, request_id, diagnostic):
        with self._gate:
            def waiting(w):
                pending = w.get('prepareRequest')
                if pending and pending['id'] == request_id and w['state'] != 'cancelled':
                    pending['nextCheck'] = time.time() + self.retry_delay
                    w['state'] = 'queued_for_capacity'
                    w['tasks']['asset'].update(state='waiting_for_worker', diagnostic=diagnostic)
            self.store.change(wid, waiting)
            self.store.release_gpu(wid)

    def _prepare_failed(self, wid, request_id):
        with self._gate:
            def failed(w):
                if w.get('prepareRequest', {}).get('id') == request_id and w['state'] != 'cancelled':
                    w.pop('prepareRequest', None)
                    w.update(state='awaiting_review', diagnostic='Worker rejected request validation or its protocol. Check its installed schema and upgrade both coordinator and worker together.')
                    w['tasks']['asset']['state'] = 'awaiting_review'
            self.store.change(wid, failed)
            self.store.release_gpu(wid)

    def schema(self, wid):
        w = self.store.get(wid)
        return self.call(w['tasks']['asset']['nodeId'], 'prepare', payload=None)

    def start(self, wid, review_id, approved, owner, _automatic=False):
        with self._gate:
            def approve(w):
                review = w.get('review')
                if w['state'] != 'awaiting_approval' or not review or approved is not True:
                    raise Problem(409, 'Review and explicitly approve the exact payload first.')
                if review['id'] != review_id or review['owner'] != owner or review['expires'] <= time.time():
                    raise Problem(409, 'Review expired or belongs to another session. Prepare a fresh review.')
                if not self.store.owns_gpu(w['tasks']['asset']['nodeId'], wid):
                    raise Problem(409, 'GPU reservation was lost. Prepare a fresh review.')
                if _automatic:
                    grant = self._retry_grants.get(wid)
                    budget = w.get('autoRetry', {})
                    if (not grant or grant['expires'] <= time.time() or budget.get('phase') != 'preparing' or
                            budget.get('attempt', 999) > budget.get('limit', 0) or
                            grant['node'] != w['tasks']['asset']['nodeId'] or
                            grant['payloadHash'] != fingerprint(review['payload']) or grant['schemaHash'] != review['schemaHash']):
                        raise Problem(409, 'Automatic retry approval no longer matches this request. Review it again.')
                    budget['phase'] = 'running'
                else:
                    self._retry_grants[wid] = {'owner':owner,'node':w['tasks']['asset']['nodeId'],
                        'payloadHash':fingerprint(review['payload']),'schemaHash':review['schemaHash'],'expires':time.time()+86400}
                    w['autoRetry'] = {'limit':self.retry_limit,'attempt':1,'phase':'running'}
                w['approved'] = review; w.pop('review')
                w['runRequested'] = True; w['state'] = 'queued'
                w['autoPreview'] = True
                w['preview'] = {'state': 'queued', 'attempts': 0, 'nextCheck': 0}
                w['tasks']['asset'].update(state='queued', queuedAt=time.time(), nextCheck=0,
                    diagnostic='Approved and queued for the reserved GPU worker.')
                if not w.get('assetOnlyRetry') and w['tasks']['writing']['state'] not in ('completed', 'running'):
                    w['tasks']['writing'].update(state='queued', queuedAt=time.time())
            self.store.change(wid, approve)
            self.store.reserve_gpu(self.store.get(wid)['tasks']['asset']['nodeId'], wid, 'approved')
        self.wake.set()
        return {'queued': True, 'started': True}

    def _asset(self, wid):
        with self._gate:
            def mark(w):
                if not w.get('approved') or w['tasks']['asset']['state'] not in ('queued', 'busy'):
                    return None
                if w['approved']['expires'] <= time.time():
                    self._review_again(w, 'Approval expired while queued. Review again.')
                    return None
                w['dispatchId'] = w.get('dispatchId') or secrets.token_hex(24)
                if w['approved']['payload'].get('concept_auto') is True and w['approved']['payload'].get('rig') is False:
                    w['referenceApproval'] = {'dispatchId':w['dispatchId'], 'payload':copy.deepcopy(w['approved']['payload']), 'tried':False}
                w['tasks']['asset'].update(state='dispatching', started=time.time())
                w['state'] = 'running'
                return copy.deepcopy(w)
            w = self.store.change(wid, mark)
            if not w:
                self.store.release_gpu(wid); return
            self.store.reserve_gpu(w['tasks']['asset']['nodeId'], wid, 'dispatching')
        try:
            approval = w['approved']
            result = self.call(w['tasks']['asset']['nodeId'], 'submit', dispatchId=w['dispatchId'],
                ticket=approval['ticket'], payload=approval['payload'], approved=True)
            self._asset_result(wid, result)
        except WorkerRefusal as e:
            # Only worker/2, authenticated, explicit notSubmitted refusals select
            # this branch. Generic transport errors never trigger a POST retry.
            with self._gate:
                def refused(current):
                    current.pop('dispatchId', None)
                    if e.code == 'busy' and current.get('approved', {}).get('expires', 0) > time.time():
                        current['tasks']['asset'].update(state='busy', nextCheck=time.time() + self.retry_delay,
                            diagnostic='Worker confirmed busy before submission. Approved work is still queued.')
                        current['state'] = 'queued'
                    else:
                        self._review_again(current, 'Worker rejected the request before submission. Prepare a new review.')
                self.store.change(wid, refused)
                if e.code != 'busy' or not self.store.get(wid).get('approved'):
                    self.store.release_gpu(wid)
        except Exception:
            self._problem(wid, 'asset', 'Submission was not confirmed. GPU capacity remains reserved until this dispatch is reconciled.', 'uncertain')

    @staticmethod
    def _review_again(w, diagnostic):
        w.pop('review', None); w.pop('approved', None)
        w['state'] = 'awaiting_review'
        w['tasks']['asset'].update(state='awaiting_review', diagnostic=diagnostic)
        if w.get('autoRetry'):
            w['autoRetry']['phase'] = 'paused'

    def _write(self, wid):
        with self._gate:
            def start(w):
                if w['state'] == 'cancelled' or w['tasks']['writing']['state'] != 'queued': return None
                w['tasks']['writing'].update(state='running', started=time.time())
                return copy.deepcopy(w)
            w = self.store.change(wid, start)
        if not w: return
        try:
            instruction = w['plan']['writingTask'] + '\nPROJECT:\n' + w['brief'] + '\nLOCKED CONSTRAINTS:\n' + w['constraints']
            result = self.call(w['tasks']['writing']['nodeId'], 'write', instruction=instruction)
            output = text(result.get('text'), 20000, 'Qwen result')
            def finish(current):
                current['tasks']['writing'].update(state='completed', finished=time.time(), output=output)
                self._join(current)
            self.store.change(wid, finish)
        except WorkerRefusal as e:
            if e.code == 'busy':
                def queued(current):
                    if current['state'] != 'cancelled':
                        current['tasks']['writing'].update(state='queued', nextCheck=time.time() + self.retry_delay,
                            diagnostic='Qwen worker is busy; task remains queued.')
                self.store.change(wid, queued)
            else: self._problem(wid, 'writing', 'Qwen worker rejected this writing task.', 'rejected')
        except Exception:
            self._problem(wid, 'writing', 'Qwen writing failed or was interrupted. The GPU task is tracked independently.', 'failed')

    @staticmethod
    def _join(w):
        if w['state'] == 'cancelled': return
        tasks = w['tasks']
        if all(t['state'] == 'completed' for t in tasks.values()):
            w['state'] = 'completed'
            w['result'] = {'writing': tasks['writing']['output'], 'asset': {
                'nodeId': tasks['asset']['nodeId'], 'jobId': tasks['asset'].get('jobId'),
                'diagnostic': 'Shapecast reports completion. Model preview preparation is tracked separately; rendering is not independent mesh quality certification.'}}
        elif w.get('autoRetry', {}).get('phase') == 'waiting': w['state'] = 'retrying'
        elif tasks['asset']['state'] == 'awaiting_review': w['state'] = 'awaiting_review'
        elif any(t['state'] in ('uncertain', 'interrupted', 'failed', 'unknown', 'cancelled', 'rejected') for t in tasks.values()): w['state'] = 'needs_attention'
        elif w.get('review'): w['state'] = 'awaiting_approval'
        elif w.get('runRequested'): w['state'] = 'running'

    def _asset_result(self, wid, result):
        if not isinstance(result, dict) or not isinstance(result.get('state'), str):
            raise Problem(502, 'Invalid worker status response.')
        status = result['state']
        allowed = {'submitted', 'pending', 'queued', 'running', 'processing', 'generating_image', 'awaiting_selection',
                   'completed', 'succeeded', 'failed', 'cancelled', 'uncertain', 'unknown'}
        if status not in allowed: status = 'unknown'
        with self._gate:
            def update(w):
                task = w['tasks']['asset']
                normalized = 'completed' if status in SUCCESS else status
                task.update(lastChecked=time.time(), checkState='checked',
                            checkDiagnostic='Existing job record refreshed.',
                            retryBlocked=result.get('statusVerified') is False)
                if task['state'] in TERMINAL:
                    if normalized != task['state'] or result.get('jobId') != task.get('jobId'):
                        task.update(retryBlocked=True, checkDiagnostic='The checked record differs from this saved terminal job. Reconciliation is required before any retry.')
                        return False
                    task['diagnostic'] = str(result.get('diagnostic', task.get('diagnostic', '')))[:500]
                    if result.get('failure'):
                        task['failure'] = copy.deepcopy(result['failure'])
                    return False
                w.pop('approved', None)
                task.update(state=normalized, jobId=result.get('jobId'),
                            diagnostic=str(result.get('diagnostic', ''))[:500])
                if result.get('failure'):
                    task['failure'] = copy.deepcopy(result['failure'])
                if status in SUCCESS | {'failed', 'cancelled'}: task['finished'] = time.time()
                self._join(w)
                budget, grant = w.get('autoRetry', {}), self._retry_grants.get(wid)
                if status == 'failed' and budget.get('phase') == 'running':
                    if (grant and grant['expires'] > time.time() and budget['attempt'] < budget['limit'] and
                            len(w.get('assetAttempts', [])) < 10):
                        delay = self.retry_delays[min(budget['attempt']-1, len(self.retry_delays)-1)]
                        budget.update(phase='waiting', nextCheck=time.time()+delay)
                        w['state'] = 'retrying'
                    else:
                        budget['phase'] = 'exhausted' if budget.get('attempt',0) >= budget.get('limit',0) else 'paused'
                elif status in SUCCESS:
                    if budget: budget['phase'] = 'completed'
                elif status in ('uncertain','unknown','cancelled'):
                    if budget: budget['phase'] = 'paused'
                return True
            changed = self.store.change(wid, update)
            if not changed: return
            if status in SUCCESS | {'failed', 'cancelled'}: self.store.release_gpu(wid)
            else: self.store.reserve_gpu(self.store.get(wid)['tasks']['asset']['nodeId'], wid, status)
        self.wake.set()

    def _problem(self, wid, task_id, diagnostic, state='failed'):
        with self._gate:
            def update(w):
                if w['state'] in ('cancelled', 'completed') or (task_id and w['tasks'][task_id]['state'] in TERMINAL): return False
                w.update(state='needs_attention', diagnostic=diagnostic)
                if task_id: w['tasks'][task_id].update(state=state, diagnostic=diagnostic)
                if task_id == 'asset': w.pop('approved', None)
                if task_id == 'asset' and w.get('autoRetry'):
                    w['autoRetry']['phase'] = 'paused'
                return True
            changed = self.store.change(wid, update)
            if changed and task_id == 'asset': self.store.reserve_gpu(self.store.get(wid)['tasks']['asset']['nodeId'], wid, state)
        self.wake.set()

    def reconcile(self, wid):
        with self._gate:
            w = self.store.get(wid)
            if not w.get('dispatchId'): raise Problem(409, 'No submitted or uncertain dispatch exists for this workflow.')
            if wid in self._polling: self._poll_again.add(wid)
            elif not self._queue_poll(wid, w):
                raise Problem(429, 'Job checks are busy. Try this check again shortly.')
            self.store.change(wid, lambda current: current['tasks']['asset'].update(
                checkState='checking', checkDiagnostic='Checking the existing provider job; no generation is being submitted.'))
        return {'checking': True}

    def retry_asset(self, wid, owner, _automatic=False):
        """Prepare a fresh approval after independently verifying exact failure."""
        previous = self.store.get(wid)
        asset = previous['tasks']['asset']
        budget, grant = previous.get('autoRetry', {}), self._retry_grants.get(wid)
        if _automatic:
            if (not grant or grant['expires'] <= time.time() or budget.get('phase') != 'waiting' or
                    budget.get('attempt',999) >= budget.get('limit',0)):
                raise Problem(409, 'No remaining automatic retry approval exists.')
        elif grant and budget.get('phase') in ('waiting','preparing'):
            raise Problem(409, 'Automatic asset retries are still in progress.')
        if (getattr(self, 'demo', False) or asset['state'] != 'failed' or
                not previous.get('dispatchId') or not asset.get('jobId')):
            raise Problem(409, 'Only a confirmed failed asset job can be reviewed for retry. Check its existing record first.')
        result = self.call(asset['nodeId'], 'status', dispatchId=previous['dispatchId'])
        if (result.get('state') != 'failed' or result.get('providerState') != 'failed' or
                result.get('statusVerified') is not True or result.get('jobId') != asset['jobId']):
            raise Problem(409, 'The provider has not confirmed failure of this exact job. No new generation was queued.')
        with self._gate:
            if wid in self._polling:
                raise Problem(409, 'The existing job check is still finishing. Wait for its result before reviewing a retry.')
            def reset(current):
                if (current.get('dispatchId') != previous['dispatchId'] or
                        current['tasks']['asset']['state'] != 'failed'):
                    raise Problem(409, 'The asset changed during verification. No new generation was queued.')
                history = current.setdefault('assetAttempts', [])
                if len(history) >= 10:
                    raise Problem(409, 'Asset attempt limit reached. Retain these records for review before continuing.')
                saved_asset = copy.deepcopy(current['tasks']['asset'])
                saved_asset.update(diagnostic=result.get('diagnostic', saved_asset.get('diagnostic', '')),
                                   lastChecked=time.time())
                if result.get('failure'):
                    saved_asset['failure'] = copy.deepcopy(result['failure'])
                history.append({'dispatchId': current['dispatchId'], 'asset': saved_asset,
                                'requestSettings': copy.deepcopy(current.get('requestSettings', {}))})
                for key in ('dispatchId', 'review', 'approved', 'prepareRequest', 'result', 'preview'):
                    current.pop(key, None)
                current['assetOnlyRetry'] = True
                if _automatic:
                    current['autoRetry'].update(attempt=current['autoRetry']['attempt']+1, phase='preparing')
                else:
                    current.pop('autoRetry', None)
                    self._retry_grants.pop(wid, None)
                current['state'] = 'awaiting_review'
                current['tasks']['asset'] = {'engine': 'shapecast', 'nodeId': asset['nodeId'], 'state': 'awaiting_review',
                    'diagnostic': 'Previous failure verified. A fresh exact-request approval is required for the 3D asset retry.'}
            self.store.change(wid, reset)
            self.store.release_gpu(wid)
            self._last_poll.pop(wid, None)
            return self.prepare(wid, previous.get('requestSettings', {}), owner, _automatic=_automatic)

    def _automatic_retry(self, wid):
        try:
            grant = self._retry_grants.get(wid)
            if not grant:
                raise Problem(409, 'Automatic retry approval is unavailable.')
            self.retry_asset(wid, grant['owner'], _automatic=True)
        except Exception:
            with self._gate:
                def pause(current):
                    if current.get('autoRetry'):
                        current['autoRetry']['phase'] = 'paused'
                    current['diagnostic'] = 'Automatic retries paused while verifying the failed job. Existing results were kept.'
                    if current['tasks']['asset']['state'] == 'failed':
                        current['state'] = 'needs_attention'
                        current['tasks']['asset'].update(retryBlocked=True,
                            checkDiagnostic='Automatic retry paused because the exact failed job could not be verified. Check the existing record before continuing.')
                self.store.change(wid, pause)
        finally:
            with self._gate:
                self._retrying.discard(wid)
            self.wake.set()

    def _queue_poll(self, wid, w):
        if not w.get('dispatchId') or wid in self._polling or len(self._polling) >= 4 or self.stop.is_set(): return False
        self._polling.add(wid); self._last_poll[wid] = time.time()
        self.controls.submit(self._poll, wid, w)
        return True

    def _poll(self, wid, w):
        try:
            result = self.call(w['tasks']['asset']['nodeId'], 'status', dispatchId=w['dispatchId'])
            policy = w.get('referenceApproval', {})
            if result.get('state') == 'awaiting_selection' and policy.get('dispatchId') == w['dispatchId'] and not policy.get('tried'):
                self._continue_reference(wid, w)
                result = self.call(w['tasks']['asset']['nodeId'], 'status', dispatchId=w['dispatchId'])
            with self._gate:
                if self.store.get(wid).get('dispatchId') == w['dispatchId']:
                    self._asset_result(wid, result)
        except Exception:
            def unavailable(current):
                if current.get('dispatchId') == w['dispatchId']:
                    current['tasks']['asset'].update(lastChecked=time.time(), checkState='error', retryBlocked=True,
                        checkDiagnostic='Could not read the provider record. Saved status and writing were retained; no generation was retried.')
            self.store.change(wid, unavailable)
        finally:
            with self._gate:
                self._polling.discard(wid)
                if wid in self._poll_again:
                    self._poll_again.discard(wid)
                    self._queue_poll(wid, self.store.get(wid))
            self.wake.set()

    def continue_asset(self, wid, approved):
        """Approve continuation of an existing reference; never submit another job."""
        with self._gate:
            w = self.store.get(wid)
            if approved is not True or not w.get('dispatchId') or w['tasks']['asset']['state'] != 'awaiting_selection':
                raise Problem(409, 'Approve the first reference only for an existing job awaiting selection.')
            payload = copy.deepcopy(w.get('requestSettings', {}))
            if payload.get('concept_auto') is not True or payload.get('rig') is not False:
                raise Problem(409, 'This request did not approve automatic reference selection for a static asset.')
            payload['prompt'] = w['plan']['assetPrompt'] + ('\nLocked constraints: ' + w['constraints'] if w['constraints'] else '')
            self.store.change(wid, lambda current: current.update(referenceApproval={'dispatchId':w['dispatchId'],'payload':payload,'tried':False}))
        self.reconcile(wid)
        return {'queued':True, 'jobId':w['tasks']['asset']['jobId']}

    def _continue_reference(self, wid, w):
        with self._gate:
            def mark(current):
                policy = current.get('referenceApproval', {})
                if current.get('dispatchId') != w['dispatchId'] or policy.get('dispatchId') != w['dispatchId'] or policy.get('tried'):
                    return None
                policy['tried'] = True
                return copy.deepcopy(policy['payload'])
            payload = self.store.change(wid, mark)
        if payload is None: return
        try:
            self.call(w['tasks']['asset']['nodeId'], 'advance', dispatchId=w['dispatchId'], payload=payload, approved=True)
        except Exception:
            self.store.change(wid, lambda current: current['tasks']['asset'].update(referenceError='Reference continuation could not be confirmed. Check the existing job; no selection was sent twice.'))

    def cancel(self, wid):
        with self._gate:
            def cancel(w):
                if w.get('dispatchId'): raise Problem(409, 'A potentially submitted job cannot be cancelled here. Inspect it in Shapecast.')
                w.pop('review', None); w.pop('approved', None); w.pop('prepareRequest', None)
                w['state'] = 'cancelled'; w['tasks']['asset']['state'] = 'cancelled'
                if w['tasks']['writing']['state'] != 'running': w['tasks']['writing']['state'] = 'cancelled'
            self.store.change(wid, cancel); self.store.release_gpu(wid)
        self.wake.set()
        return {'cancelled': True}

    def snapshot(self, owner):
        rows = self.store.list()
        queues = {}
        for w in sorted(rows, key=lambda w: (w.get('prepareRequest', {}).get('queuedAt', w['created']), w['id'])):
            if w.get('prepareRequest'):
                group = queues.setdefault(w['tasks']['asset']['nodeId'], [])
                group.append(w['id']); w['tasks']['asset']['queuePosition'] = len(group)
        for w in rows:
            review = w.pop('review', None)
            w.pop('approved', None); pending = w.pop('prepareRequest', None)
            if pending:
                w['queuedAt'] = pending['queuedAt']
                w['resumeRequired'] = pending.get('requiresSession', False)
            if review:
                if not (w.get('autoRetry', {}).get('phase') == 'preparing' and w['id'] in self._retry_grants):
                    w['review'] = {k: review[k] for k in ('id', 'payload', 'schemaHash', 'expires')} if review['owner'] == owner else {'otherSession': True}
        return {'workflows': rows, 'nodes': self.config['nodes'], 'director': self.config['director'],
                'reservations': self.store.reservations(), 'prototype': '0.2', 'demo': getattr(self, 'demo', False),
                'schedulerError': self.scheduler_error,
                'diagnostic': 'FIFO admission is integrated. Status has separate capacity. No automatic retry of uncertain generation.'}

    def request_preview(self, wid):
        w = self.store.get(wid)
        if not w.get('dispatchId') or w['tasks']['asset']['state'] != 'completed':
            raise Problem(409, 'A completed tracked asset job is required to prepare its preview.')
        if self.previews.info(wid)['attached']:
            return {'ready': True}
        with self._gate:
            if wid not in self._models:
                self.store.change(wid, lambda current: current.update(autoPreview=True, preview={'state':'queued','attempts':0,'nextCheck':0}))
        self.wake.set()
        return {'preparing': True}

    def _prepare_model(self, wid):
        try:
            w = self.store.get(wid); job = w['tasks']['asset']['jobId']
            if self.previews.info(wid)['attached']:
                self.store.change(wid, lambda current: current.update(preview={'state':'ready'}))
                return
            attempts = w.get('preview', {}).get('attempts', 0) + 1
            self.store.change(wid, lambda current: current.update(preview={'state':'preparing','attempts':attempts,'nextCheck':time.time()+15}))
            client = self.clients[w['tasks']['asset']['nodeId']]
            manifest = client.call('model_export', dispatchId=w['dispatchId'])
            if manifest.get('jobId') != job:
                raise Problem(409, 'Worker model identity does not match this project.')
            if manifest.get('state') != 'ready':
                raise Problem(409, 'Waiting for the existing export. No generation or export will be repeated.')
            size = manifest.get('bytes'); chunk_size = manifest.get('chunkBytes'); digest = manifest.get('sha256')
            if type(size) is not int or not 28 <= size <= MAX_PREVIEW or chunk_size != 256*1024 or not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise Problem(502, 'Worker returned invalid model transfer metadata.')
            raw = bytearray()
            for offset in range(0, size, chunk_size):
                if self.stop.is_set():
                    return
                part = client.call('model_chunk', dispatchId=w['dispatchId'], offset=offset)
                if any(part.get(key) != value for key, value in [('jobId',job),('bytes',size),('sha256',digest),('offset',offset)]):
                    raise Problem(409, 'Model changed during transfer. No attachment was saved.')
                data = base64.b64decode(part['data'], validate=True)
                if len(data) != min(chunk_size, size-offset):
                    raise Problem(502, 'Incomplete model chunk.')
                raw.extend(data)
            if hashlib.sha256(raw).hexdigest() != digest:
                raise Problem(502, 'Model transfer integrity check failed.')
            try:
                self.previews.attach(wid, bytes(raw), expected_job=job)
            except Problem:
                if not self.previews.info(wid)['attached']:
                    raise
            self.store.change(wid, lambda current: current.update(preview={'state':'ready'}))
        except Exception as error:
            if not self.stop.is_set():
                current = self.store.get(wid).get('preview', {})
                attempts = current.get('attempts', 1)
                message = error.message if isinstance(error, Problem) else 'Model transfer was interrupted. The completed job and existing export were retained.'
                self.store.change(wid, lambda w: w.update(preview={'state':'failed' if attempts>=5 else 'preparing','attempts':attempts,'nextCheck':time.time()+min(60,attempts*10),'diagnostic':message}))
        finally:
            with self._gate:
                self._models.discard(wid)
            self.wake.set()

    def _tick(self):
        with self._gate:
            if self.scheduler_error: return
            now = time.time()
            rows = self.store.list()
            for w in rows:
                retry = w.get('autoRetry', {})
                grant = self._retry_grants.get(w['id'])
                if retry.get('phase') == 'preparing' and (not grant or grant['expires'] <= now):
                    self._pause_automatic_prepare(w['id'], 'Automatic retry approval expired. Review the request again.')
                    continue
                if (retry.get('phase') == 'waiting' and retry.get('nextCheck',0) <= now and
                        w['id'] not in self._retrying and w['id'] not in self._polling and len(self._retrying)<2):
                    self._retrying.add(w['id'])
                    self.controls.submit(self._automatic_retry,w['id'])
            for w in rows:
                preview = w.get('preview', {})
                if (not getattr(self, 'demo', False) and w.get('autoPreview') and w.get('dispatchId') and
                    w['tasks']['asset']['state'] == 'completed' and preview.get('state') not in ('ready','failed') and
                    preview.get('nextCheck',0) <= now and w['id'] not in self._models and len(self._models)<2):
                    self._models.add(w['id']); self.model_pool.submit(self._prepare_model,w['id'])
            for w in rows:
                approval = w.get('review') or w.get('approved')
                if approval and approval['expires'] <= now and not w.get('dispatchId'):
                    self.store.change(w['id'], lambda current: self._review_again(current, 'Review expired; GPU slot released. Prepare a fresh review.'))
                    self.store.release_gpu(w['id'])
            rows = self.store.list()
            # Earliest queued request per GPU first. A busy GPU cannot block an
            # independent node's queue, and capacity is reserved in SQLite.
            seen = set()
            for w in sorted(rows, key=lambda w: (w.get('prepareRequest', {}).get('queuedAt', w['created']), w['id'])):
                pending = w.get('prepareRequest'); node = w['tasks']['asset']['nodeId']
                if not pending or pending.get('owner') is None or w['state'] != 'queued_for_capacity' or node in seen: continue
                seen.add(node)
                if pending.get('nextCheck', 0) > now or node in self._busy or len(self._busy) >= 8: continue
                if self.store.reserve_gpu(node, w['id'], 'validating'):
                    self.store.change(w['id'], lambda current: current.update(state='preparing'))
                    self._launch(node, self._prepare, w['id'], pending['id'])
            rows = self.store.list()
            for w in sorted(rows, key=lambda w: (w['tasks']['asset'].get('queuedAt', w['created']), w['id'])):
                task = w['tasks']['asset']
                if w.get('approved') and task['state'] in ('queued', 'busy') and task.get('nextCheck', 0) <= now:
                    if self.store.owns_gpu(task['nodeId'], w['id']): self._launch(task['nodeId'], self._asset, w['id'])
            for w in sorted(rows, key=lambda w: (w['tasks']['writing'].get('queuedAt', w['created']), w['id'])):
                task = w['tasks']['writing']
                if w['state'] != 'cancelled' and task['state'] == 'queued' and task.get('nextCheck', 0) <= now:
                    self._launch(task['nodeId'], self._write, w['id'])
            for w in sorted(rows, key=lambda w: (w['created'], w['id'])):
                if w['state'] == 'planning': self._launch(self.config['director'], self._plan, w['id'])
            # Polling has its own bounded executor and never shares the engine
            # queue. Rotate by last-poll time so more nodes do not starve one.
            for w in sorted(rows, key=lambda w: self._last_poll.get(w['id'], 0)):
                if (w.get('dispatchId') and w['tasks']['asset']['state'] not in TERMINAL | {'dispatching', 'uncertain'}
                        and now - self._last_poll.get(w['id'], 0) >= self.poll_interval):
                    self._queue_poll(w['id'], w)

    def _monitor(self):
        while not self.stop.is_set():
            self.wake.wait(min(.1, self.poll_interval)); self.wake.clear()
            if self.stop.is_set(): break
            try: self._tick()
            except Exception:
                self.scheduler_error = 'Scheduler paused after a state error. Inspect the coordinator before continuing.'

    def close(self):
        if self._closed: return
        self._closed = True; self.stop.set(); self.wake.set()
        self.monitor.join(timeout=2)
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.controls.shutdown(wait=True, cancel_futures=True)
        self.model_pool.shutdown(wait=True, cancel_futures=True)
