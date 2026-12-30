"""Durable FIFO admission with GPU reservations and independent status capacity."""
from concurrent.futures import ThreadPoolExecutor
import copy
import secrets
import threading
import time

from common import LocalTransport, Problem, WorkerRefusal, text, validate_plan

TERMINAL = {'completed', 'failed', 'cancelled'}
SUCCESS = {'completed', 'succeeded'}


class Coordinator:
    QUEUE_VERSION = 1
    def __init__(self, config, clients, store, poll_interval=10):
        self.config, self.clients, self.store = dict(config), dict(clients), store
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix='cloud-engine')
        self.controls = ThreadPoolExecutor(max_workers=4, thread_name_prefix='cloud-status')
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
                if writing['state'] in ('queued', 'running'):
                    writing.update(state='interrupted', diagnostic='Coordinator restarted; writing was not automatically rerun.')
                if w.get('dispatchId') and asset['state'] not in TERMINAL:
                    asset.update(state='reconciling', diagnostic='Recovering the existing worker record; never resubmitting.')
                    w['state'] = 'needs_attention'
                elif not w.get('dispatchId') and w['state'] not in TERMINAL and w.get('plan'):
                    if pending or review:
                        w['prepareRequest'] = {'id': secrets.token_hex(16), 'payload': w.get('requestSettings', pending.get('payload', {}) if pending else {}),
                            'owner': None, 'queuedAt': pending['queuedAt'] if pending else w.get('queueOrigin', w['created']),
                            'nextCheck': 0, 'requiresSession': True}
                    asset.update(state='awaiting_review', diagnostic='Pending work was retained. A fresh session approval is required after restart.')
                    w['state'] = 'awaiting_review'
                    if w.get('retrySource') and str(w.get('diagnostic','')).startswith('Worker rejected request validation or its protocol.'):
                        w['diagnostic']='Previous validation stopped before submission. Select Queue for validation and review to recheck the saved image.'
                elif w['state'] == 'planning' and w.get('planner','').startswith('pull-'):
                    w.update(state='needs_attention', diagnostic='Laptop planning was interrupted. Reconnect and create a new plan.')
                elif w['state'] == 'planning':
                    # Planning is read-only and can be resumed; no generation
                    # capability is recreated by this operation.
                    w['diagnostic'] = 'Queued planning resumed after restart.'
            store.change(old['id'], recover)
            w = store.get(old['id'])
            if w.get('dispatchId') and w['tasks']['asset']['state'] not in TERMINAL:
                if not store.reserve_gpu(w['tasks']['asset']['nodeId'], w['id'], 'reconciling'):
                    self.scheduler_error = 'Conflicting persisted GPU ownership. Resolve the state before dispatch.'
        self.resources={}
        from sharing import Sharing
        self.sharing=Sharing(self)
        self.print_active=False
        self.text_running={}
        with store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS gpu_priority (node TEXT PRIMARY KEY, enabled INTEGER NOT NULL)')
            self.priority={r[0] for r in db.execute('SELECT node FROM gpu_priority WHERE enabled=1')}
        for spec in config['nodes']:
            worker=getattr(clients.get(spec['id']),'worker',None)
            if spec.get('transport')=='local' and 'shapecast' in spec['capabilities'] and isinstance(getattr(worker,'transport',None),LocalTransport):
                from vram import Monitor
                self.resources[spec['id']]=worker.resources=Monitor(self,spec['id'])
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
        # Inspect only enrolled adapters. A health check must never outrank queued work.
        def inspect(spec):
            nid = spec['id']
            row = dict(id=nid, label=spec['label'], transport=spec['transport'],
                       declaredCapabilities=spec['capabilities'], capabilities={}, available=False)
            with self._gate:
                slot = next((r for r in self.store.reservations() if r['nodeId'] == nid), None)
                if slot:
                    return dict(row, diagnostic='GPU reserved · '+slot['phase'].replace('_',' ')+' · See Live activity')
                if nid in self._busy:
                    return dict(row, diagnostic='Handling a request · Discovery paused')
            lock = self.node_locks[nid]
            if not lock.acquire(blocking=False):
                return dict(row, diagnostic='Adapter in use')
            try:
                if self.stop.is_set():
                    return dict(row, diagnostic='Stopping')
                client = self.clients[nid]
                health = client.call('health')
                for cap in spec['capabilities']:
                    check = health['capabilities'][cap]
                    row['capabilities'][cap] = dict(ready=check['ready'] is True,
                        diagnostic=str(check.get('diagnostic', 'Unavailable'))[:240])
                if 'shapecast' in spec['capabilities'] and client.call('capacity')['available'] is not True:
                    return dict(row, diagnostic='Worker has a pending job or lease')
                row['available'] = any(c['ready'] for c in row['capabilities'].values())
                return row
            except Problem as e:
                return dict(row, diagnostic=e.message)
            except (KeyError, TypeError, AttributeError, ValueError):
                return dict(row, diagnostic='Invalid worker health response')
            finally:
                lock.release()
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(inspect, self.config['nodes']))

    def directory(self):
        rows = self.nodes()
        def ready(cap):
            candidates=[]
            for r in rows:
                if not (r['available'] and r['capabilities'].get(cap, {}).get('ready')):continue
                reason=self.sharing.reason(r['id'],cap)
                if reason:r.setdefault('holds',{})[cap]=reason
                else:candidates.append(r['id'])
            return sorted(candidates,key=lambda node:self.sharing.rank(node,cap))
        assets,writers=ready('shapecast'),ready('qwen')
        pairs = [(a,t) for a in assets for t in writers if a != t]
        return dict(nodes=rows, split=dict(assetNode=pairs[0][0], textNode=pairs[0][1]) if pairs else None)

    def create(self, brief, constraints, asset_node, text_node, split=False):
        if any(n['id']==text_node and n['transport']=='outbound' for n in self.config['nodes']):
            split = True
        if split:
            if asset_node == text_node:
                raise Problem(409, 'Split mode needs two enrolled hosts.')
            rows = self.nodes()
            for nid, cap in ((asset_node, 'shapecast'), (text_node, 'qwen')):
                if not any(r['id']==nid and r['available'] and r['capabilities'].get(cap, {}).get('ready') for r in rows):
                    row = next((r for r in rows if r['id']==nid), {})
                    engine = 'Shapecast' if cap == 'shapecast' else 'Qwen'
                    reason = row.get('diagnostic') or row.get('capabilities',{}).get(cap,{}).get('diagnostic') or 'Select an enrolled worker.'
                    raise Problem(409, f"{row.get('label', 'Missing device')} · {engine} unavailable. {reason} No fallback.")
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
                'planner': text_node if split else self.config['director'], 'split': bool(split),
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
        if function in (self._plan,self._write):self.text_running[node]=args[0]
        def run():
            try:
                function(*args)
            finally:
                with self._gate:
                    self._busy.discard(node)
                    self.text_running.pop(node,None)
                self.wake.set()
        self.pool.submit(run)
        return True

    def _plan(self, wid):
        w = self.store.get(wid)
        try:
            self.store.change(wid, lambda row: row.update(planningTiming=dict(started=time.time())))
            plan = validate_plan(self.call(w.get('planner',self.config['director']), 'plan', brief=w['brief'], constraints=w['constraints']))
            def finish(current):
                if current['state'] == 'planning':
                    current['planningTiming'].update(finished=time.time(), returnedBy=w.get('planner',self.config['director']))
                    current.update(plan=plan, state='awaiting_review')
                    for task in current['tasks'].values(): task['state'] = 'awaiting_review'
            self.store.change(wid, finish)
        except WorkerRefusal as e:
            if e.code=='busy':
                self.store.change(wid,lambda current:current.update(planCheck=time.time()+self.retry_delay))
            else:self._problem(wid,None,'Qwen plan was refused.')
        except Exception:
            self._problem(wid, None, 'Qwen could not produce a valid two-task plan. No generation was submitted.')

    def prepare(self, wid, payload, owner):
        if not isinstance(payload, dict):
            raise Problem(400, 'Shapecast request must be a JSON object.')
        with self._gate:
            def enqueue(w):
                if w.get('dispatchId') or w['state'] not in ('awaiting_review', 'awaiting_approval', 'queued_for_capacity'):
                    raise Problem(409, 'This workflow cannot be prepared in its current state.')
                if w.get('retrySource') and payload:raise Problem(400,'Image retry uses the reviewed profile.')
                old_request = w.get('prepareRequest', {})
                queued_at = (old_request['queuedAt'] if old_request.get('requiresSession') and old_request.get('payload') == payload else time.time())
                w.pop('review', None); w.pop('approved', None)
                w['requestSettings'] = copy.deepcopy(payload)
                w['queueOrigin'] = queued_at
                w['prepareRequest'] = {'id': secrets.token_hex(16), 'payload': copy.deepcopy(payload),
                                       'owner': owner, 'queuedAt': queued_at, 'nextCheck': 0}
                w['state'] = 'queued_for_capacity'
                w['tasks']['asset'].update(state='queued', diagnostic='Waiting for a free GPU slot before creating an approval ticket.')
                w.pop('diagnostic', None)
            self.store.change(wid, enqueue)
            self.store.release_gpu(wid)
        self.wake.set()
        return {'queued': True, 'preparing': True}

    def _release_qwen(self,node,wid,request_id):
        # The validation lane owns the reservation. Consume the one-shot permission
        # before contacting Ollama. Never repeat a timed-out unload on the next tick.
        from vram import unload_local_qwen
        with self._gate:
            if (node not in self.priority or node in self.text_running or self.print_active
                    or self.stop.is_set() or not self.store.owns_gpu(node,wid)):
                return
            def consume(row):
                pending=row.get('prepareRequest',{})
                if (row.get('state')=='preparing' and pending.get('owner') and
                        pending.get('id')==request_id and pending.pop('releaseQwen',False) is True):
                    row['tasks']['asset']['releaseStatus']='Checking local Qwen memory'
                    return True
            if not self.store.change(wid,consume):return
        note=unload_local_qwen()
        with self._gate:
            def finish(row):
                if row.get('prepareRequest',{}).get('id')==request_id:
                    row['tasks']['asset']['releaseStatus']=note
            self.store.change(wid,finish)

    def _prepare(self, wid, request_id):
        w = self.store.get(wid)
        request = w.get('prepareRequest')
        if not request or request['id'] != request_id:
            return
        node = w['tasks']['asset']['nodeId']
        stage = 'Worker capacity check'
        try:
            capacity = self.call(node, 'capacity')
            if not isinstance(capacity, dict) or type(capacity.get('available')) is not bool:
                raise Problem(400, 'Worker capacity protocol is unsupported. Upgrade the worker.')
            if not capacity['available']:
                self._wait(wid, request_id, 'Worker is busy or has an unresolved job. No request has been submitted.')
                return
            if node in self.resources:
                stage = 'GPU memory check'
                profile=w['tasks']['asset'].get('profile','standard')
                info=self.resources[node].check(profile)
                if (w.get('retrySource') and request.get('releaseQwen') is True and
                        info.get('ollamaMiB',0)>0 and info.get('totalMiB')):
                    self._release_qwen(node,wid,request_id)
                    info=self.resources[node].check(profile,True)
                if not info['allowed']:
                    self._wait(wid,request_id,info['reason'])
                    return
            stage = 'Shapecast request validation'
            payload = copy.deepcopy(request['payload'])
            if w.get('retrySource'):
                stage = 'Saved image and Shapecast validation'
                from image_retry import payload as image_payload
                payload=image_payload(w['retrySource'],w['retryMode'])
                review=self.call(node,'prepare',payload=payload,fromImage=True)
            else:
                payload['prompt'] = w['plan']['assetPrompt'] + ('\nLocked constraints: ' + w['constraints'] if w['constraints'] else '')
                review = self.call(node, 'prepare', payload=payload)
            stage = 'Worker review check'
            if not isinstance(review, dict) or review.get('payload') != payload or not isinstance(review.get('ticket'), dict):
                raise Problem(502, 'Worker did not return the exact reviewed payload.')
            expiry = min(time.time() + 290, review['ticket']['expires'])
            if expiry <= time.time():
                raise Problem(400, 'Worker returned an expired review.')
            stage = 'Saving the approval request'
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
        except WorkerRefusal as e:
            if e.code == 'busy': self._wait(wid, request_id, 'Worker is busy. Waiting without submission.')
            else: self._prepare_failed(wid, request_id, stage)
        except Problem as e:
            if e.status == 502:
                self._wait(wid, request_id, 'Worker unavailable. The queued request is retained; no submission has occurred.')
            else:
                self._prepare_failed(wid, request_id, stage)
        except Exception:
            self._prepare_failed(wid, request_id, stage)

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

    def _prepare_failed(self, wid, request_id, stage):
        with self._gate:
            def failed(w):
                if w.get('prepareRequest', {}).get('id') == request_id and w['state'] != 'cancelled':
                    w.pop('prepareRequest', None)
                    # Stage names are local constants. Exceptions can contain private data.
                    message = stage + ' failed. No generation was submitted.'
                    w.update(state='awaiting_review', diagnostic=message)
                    w['tasks']['asset'].update(state='awaiting_review', diagnostic=message)
            self.store.change(wid, failed)
            self.store.release_gpu(wid)

    def schema(self, wid):
        w = self.store.get(wid)
        return self.call(w['tasks']['asset']['nodeId'], 'prepare', payload=None)

    def start(self, wid, review_id, approved, owner):
        with self._gate:
            def approve(w):
                review = w.get('review')
                if w['state'] != 'awaiting_approval' or not review or approved is not True:
                    raise Problem(409, 'Review and explicitly approve the exact payload first.')
                if review['id'] != review_id or review['owner'] != owner or review['expires'] <= time.time():
                    raise Problem(409, 'Review expired or belongs to another session. Prepare a fresh review.')
                if not self.store.owns_gpu(w['tasks']['asset']['nodeId'], wid):
                    raise Problem(409, 'GPU reservation was lost. Prepare a fresh review.')
                writer = w['tasks']['writing']['nodeId']
                if not w.get('retrySource') and writer.startswith('pull-') and writer not in self.clients:
                    raise Problem(409,'Paired worker is missing.')
                if not w.get('retrySource') and hasattr(self.clients.get(writer), 'hub'):
                    if not self.clients[writer].call('health')['capabilities']['qwen']['ready']:
                        raise Problem(409,'Reconnect the paired Qwen worker before approval.')
                w['approved'] = review; w.pop('review')
                w['runRequested'] = True; w['state'] = 'queued'
                w['tasks']['asset'].update(state='queued', queuedAt=time.time(), nextCheck=0,
                    diagnostic='Approved and queued for the reserved GPU worker.')
                if w['tasks']['writing']['state'] not in ('completed', 'running'):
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
                ticket=approval['ticket'], payload=approval['payload'], approved=True, **({'fromImage':True} if w.get('retrySource') else {}))
            self._asset_result(wid, result)
        except WorkerRefusal as e:
            # Only worker/2, authenticated, explicit notSubmitted refusals select
            # this branch. Generic transport errors never trigger a POST retry.
            with self._gate:
                def refused(current):
                    current.pop('dispatchId', None)
                    if e.code == 'busy' and current.get('approved', {}).get('expires', 0) > time.time():
                        current['tasks']['asset'].update(state='busy', nextCheck=time.time() + self.retry_delay,
                            diagnostic=e.message if e.message.startswith(('Waiting for ','Ollama is using')) else 'Worker confirmed busy before submission. Approved work is still queued.')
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
                current['tasks']['writing'].update(state='completed', finished=time.time(), returnedBy=w['tasks']['writing']['nodeId'], output=output)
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
                'diagnostic': 'Shapecast reports completion. Inspect/export the asset on its worker; no file was downloaded or independently verified.'}}
        elif tasks['asset']['state'] == 'awaiting_review': w['state'] = 'awaiting_review'
        elif any(t['state'] in ('uncertain', 'interrupted', 'failed', 'unknown', 'cancelled', 'rejected') for t in tasks.values()): w['state'] = 'needs_attention'
        elif w.get('review'): w['state'] = 'awaiting_approval'
        elif w.get('runRequested'): w['state'] = 'running'

    def _asset_result(self, wid, result):
        if not isinstance(result, dict) or not isinstance(result.get('state'), str):
            raise Problem(502, 'Invalid worker status response.')
        status = result['state']
        allowed = {'submitted', 'pending', 'queued', 'running', 'processing', 'generating_shape', 'generating_texture', 'generating_textures', 'texturing', 'rigging', 'exporting', 'awaiting_views', 'awaiting_rig', 'generating_image', 'awaiting_selection',
                   'completed', 'succeeded', 'failed', 'cancelled', 'uncertain', 'unknown'}
        if status not in allowed: status = 'unknown'
        with self._gate:
            def update(w):
                if w['tasks']['asset']['state'] in TERMINAL:
                    return False
                w.pop('approved', None)
                task = w['tasks']['asset']
                task['checkedAt'] = time.time()
                if result.get('errorCode')=='out_of_vram':task['errorCode']='out_of_vram'
                if result.get('memory') and task['nodeId'] in self.resources:
                    m=result['memory']
                    task.update(totalMiB=m['totalMiB'],startFreeMiB=m['freeMiB'],startUsedMiB=m['usedMiB'],
                                peakMiB=m['usedMiB'],profile=task.get('profile','standard'))
                if result.get('jobId'): task['acceptedBy'] = task['nodeId']
                task.update(state='completed' if status in SUCCESS else status, jobId=result.get('jobId'),
                            diagnostic=str(result.get('diagnostic', ''))[:500])
                if status in SUCCESS | {'failed', 'cancelled'}: task['finished'] = time.time()
                self._join(w)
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
                if task_id is None and w.get('planningTiming') and not w.get('plan'):
                    w['planningTiming'].update(finished=time.time(), failed=True)
                if task_id == 'writing': w['tasks'][task_id]['finished'] = time.time()
                if task_id: w['tasks'][task_id].update(state=state, diagnostic=diagnostic)
                if task_id == 'asset': w.pop('approved', None)
                return True
            changed = self.store.change(wid, update)
            if changed and task_id == 'asset': self.store.reserve_gpu(self.store.get(wid)['tasks']['asset']['nodeId'], wid, state)
        self.wake.set()

    def reconcile(self, wid):
        w = self.store.get(wid)
        if not w.get('dispatchId'): raise Problem(409, 'No submitted or uncertain dispatch exists for this workflow.')
        with self._gate:
            if wid in self._polling: self._poll_again.add(wid)
            else: self._queue_poll(wid, w)
        return {'checking': True}

    def _queue_poll(self, wid, w):
        if wid in self._polling or len(self._polling) >= 4 or self.stop.is_set(): return False
        self._polling.add(wid); self._last_poll[wid] = time.time()
        self.controls.submit(self._poll, wid, w)
        return True

    def _poll(self, wid, w):
        try:
            self._asset_result(wid, self.call(w['tasks']['asset']['nodeId'], 'status', dispatchId=w['dispatchId']))
        except Exception:
            self.store.change(wid, lambda current: current['tasks']['asset'].update(
                diagnostic='Status unavailable. Last known state and GPU reservation retained; no generation retry.'))
        finally:
            with self._gate:
                self._polling.discard(wid)
                if wid in self._poll_again:
                    self._poll_again.discard(wid)
                    self._queue_poll(wid, self.store.get(wid))
            self.wake.set()

    def cancel(self, wid):
        with self._gate:
            def cancel(w):
                if w.get('dispatchId'): raise Problem(409, 'A potentially submitted job cannot be cancelled here. Inspect it in Shapecast.')
                w.pop('review', None); w.pop('approved', None); w.pop('prepareRequest', None)
                if w.get('retrySource') and w.get('assetAttempts'):
                    attempts=w['assetAttempts']
                    old=attempts[-1] if isinstance(attempts,list) else None
                    if (not isinstance(old,dict) or old.get('nodeId')!=w['tasks']['asset']['nodeId']
                            or not old.get('dispatchId') or not old.get('jobId')):
                        raise Problem(409,'Previous attempt is incomplete. Retry left unchanged.')
                    attempts.pop()
                    w['dispatchId']=old.pop('dispatchId')
                    w['requestSettings']=old.pop('settings',{})
                    if 'referenceDecision' in old:w['referenceDecision']=old.pop('referenceDecision')
                    if not w['assetAttempts']:
                        w.pop('retrySource',None)
                        w.pop('retryMode',None)
                    w['tasks']['asset']=old
                    w['state']='needs_attention'
                    w['diagnostic']='Image retry cancelled before submission. Previous job and writing retained.'
                    return
                w['state'] = 'cancelled'; w['tasks']['asset']['state'] = 'cancelled'
                if w['tasks']['writing']['state'] != 'running': w['tasks']['writing']['state'] = 'cancelled'
            self.store.change(wid, cancel); self.store.release_gpu(wid)
        self.wake.set()
        return {'cancelled': True}

    def set_priority(self,node,enabled):
        if node not in self.resources or type(enabled) is not bool:
            raise Problem(400,'Select the local Shapecast device and a valid preference.')
        with self._gate:
            with self.store.connection() as db:
                db.execute('INSERT OR REPLACE INTO gpu_priority VALUES (?,?)',(node,int(enabled)))
            if enabled:self.priority.add(node)
            else:self.priority.discard(node)
        self.wake.set()
        return dict(enabled=enabled)

    def holds(self,rows,reservations):
        # Capacity waits release a validation slot between checks. Keep the
        # local text lane quiet for that whole interval, even across projects.
        held={r['nodeId'] for r in reservations if r['nodeId'] in self.resources}
        for row in rows:
            node=row['tasks']['asset']['nodeId']
            if node in self.priority and row.get('prepareRequest',{}).get('owner') and row['state'] in ('queued_for_capacity','preparing'):
                held.add(node)
        return held

    def priority_info(self,rows,reservations):
        held=self.holds(rows,reservations)
        result={}
        for node in self.resources:
            active=node in held and node in self.priority
            paused=sum(int(w['state']=='planning' and w.get('planner',self.config['director'])==node and w['id'] not in self.text_running.values())
                       +int(w['tasks']['writing']['nodeId']==node and w['tasks']['writing']['state']=='queued')
                       for w in rows) if node in held else 0
            result[node]=dict(enabled=node in self.priority,active=active,waiting=paused,
                              draining=active and (node in self.text_running or self.print_active))
        return result

    def begin_print(self):
        with self._gate:
            if self.priority and self.priority.intersection(self.holds(self.store.list(),self.store.reservations())):
                raise Problem(409,'Shapecast priority is active. Retry print preparation after it finishes.')
            self.print_active=True

    def end_print(self):
        with self._gate:self.print_active=False
        self.wake.set()

    def snapshot(self, owner):
        with self._gate:
            rows = self.store.list()
            reservations=self.store.reservations()
            priority=self.priority_info(rows,reservations)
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
                w['review'] = {k: review[k] for k in ('id', 'payload', 'schemaHash', 'expires')} if review['owner'] == owner else {'otherSession': True}
        return {'workflows': rows, 'nodes': [{k:n[k] for k in ('id','label','capabilities','transport','original') if k in n} for n in self.config['nodes']], 'director': self.config['director'],
                'reservations':reservations,'priority':priority,'prototype': '0.2', 'demo': getattr(self, 'demo', False),
                'schedulerError': self.scheduler_error, 'sharing':self.sharing.view(),
                'diagnostic': 'FIFO admission is integrated. Status has separate capacity. No automatic retry of uncertain generation.'}

    def _tick(self):
        with self._gate:
            if self.scheduler_error: return
            now = time.time()
            rows = self.store.list()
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
                if self.sharing.reason(node,'shapecast'):continue
                if node in self.priority and self.print_active:continue
                if self.store.reserve_gpu(node, w['id'], 'validating'):
                    self.store.change(w['id'], lambda current: current.update(state='preparing'))
                    self._launch(node, self._prepare, w['id'], pending['id'])
            rows = self.store.list()
            for w in sorted(rows, key=lambda w: (w['tasks']['asset'].get('queuedAt', w['created']), w['id'])):
                task = w['tasks']['asset']
                if w.get('approved') and task['state'] in ('queued', 'busy') and task.get('nextCheck', 0) <= now:
                    if self.sharing.reason(task['nodeId'],'shapecast'):continue
                    if task['nodeId'] in self.priority and self.print_active:continue
                    if self.store.owns_gpu(task['nodeId'], w['id']): self._launch(task['nodeId'], self._asset, w['id'])
            held=self.holds(rows,self.store.reservations()) if self.resources else set()
            for w in sorted(rows, key=lambda w: (w['tasks']['writing'].get('queuedAt', w['created']), w['id'])):
                task = w['tasks']['writing']
                if w['state'] != 'cancelled' and task['state'] == 'queued' and task.get('nextCheck', 0) <= now:
                    if task['nodeId'] in held or self.sharing.reason(task['nodeId'],'qwen'):continue
                    self._launch(task['nodeId'], self._write, w['id'])
            for w in sorted(rows, key=lambda w: (w['created'], w['id'])):
                if w['state'] == 'planning' and w.get('planCheck',0)<=now:
                    planner=w.get('planner',self.config['director'])
                    if planner in held or self.sharing.reason(planner,'qwen'):continue
                    self._launch(planner, self._plan, w['id'])
            # Polling has its own bounded executor and never shares the engine
            # queue. Rotate by last-poll time so more nodes do not starve one.
            for w in sorted(rows, key=lambda w: self._last_poll.get(w['id'], 0)):
                if (w.get('dispatchId') and w['tasks']['asset']['state'] not in TERMINAL | {'dispatching', 'uncertain'} and (w['tasks']['asset']['state'] != 'unknown' or w['tasks']['asset'].get('jobId'))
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
