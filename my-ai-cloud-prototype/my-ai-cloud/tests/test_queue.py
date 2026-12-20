"""Queue/admission regressions use real stores, workers, tickets and schedulers."""
from pathlib import Path
import time
import threading
import unittest
from unittest.mock import patch

from test_cloud import Engine, config, test_temp, wait_for
from common import WorkerRefusal, Problem, PROTOCOL, canonical
from coordinator import Coordinator, Store
from nodes import NodeClient
from worker import Worker


class TimedEngine(Engine):
    def __init__(self, duration=.08):
        super().__init__()
        self.duration = duration
        self.jobs = {}
        self.write_delay = 0
        self.fail_acceptance = False

    def __call__(self, engine, path, token='', body=None, timeout=6):
        if path == '/v1/jobs':
            self.posts += 1
            job = 'queue_job_' + str(self.posts)
            self.jobs[job] = time.monotonic() + self.duration
            if self.fail_acceptance:
                raise Problem(502, 'Synthetic acceptance response lost.')
            return {'id': job}
        if path.startswith('/v1/jobs/'):
            return {'status': 'completed' if time.monotonic() >= self.jobs[path.rsplit('/', 1)[-1]] else 'running'}
        if path == '/api/chat' and 'text' in body.get('format', {}).get('properties', {}) and self.write_delay:
            time.sleep(self.write_delay)
        return super().__call__(engine, path, token, body, timeout)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = test_temp(); self.root = Path(self.tmp.name)
        self.engine = TimedEngine()
        self.cfg = config()
        self.store = Store(self.root / 'projects.sqlite3')
        self.clients = {n['id']: NodeClient(n, self.root, Worker(self.root / n['id'], n['id'], n['capabilities'],
            self.engine, lambda: 'queue-fixture-token-long')) for n in self.cfg['nodes']}
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=.02)

    def tearDown(self):
        self.cloud.close(); self.tmp.cleanup()

    def plans(self, count, gpu='gpu'):
        ids = [self.cloud.create(f'Synthetic project {i}', '', gpu, 'director')['workflowId'] for i in range(count)]
        wait_for(lambda: [self.store.get(wid) for wid in ids], lambda ws: all(w['state'] == 'awaiting_review' for w in ws))
        return ids

    def queue(self, ids):
        for wid in ids: self.cloud.prepare(wid, {}, 'owner')

    def approve(self, wid):
        w = wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        self.cloud.start(wid, w['review']['id'], True, 'owner')

    def drain(self, ids):
        end = time.monotonic() + 12
        approved_order = []
        while time.monotonic() < end:
            ws = [self.store.get(wid) for wid in ids]
            for w in ws:
                if w['state'] == 'awaiting_approval':
                    approved_order.append(w['id'])
                    self.cloud.start(w['id'], w['review']['id'], True, 'owner')
            if all(w['state'] == 'completed' for w in ws): return approved_order
            self.assertIsNone(self.cloud.scheduler_error)
            time.sleep(.015)
        self.fail('Native queue did not finish: ' + str([(w['id'], w['state']) for w in ws]))

    def test_eight_project_burst_drains_without_harness_admission(self):
        ids = self.plans(8); self.queue(ids)
        order = self.drain(ids)
        self.assertEqual(order, ids)
        self.assertEqual(self.engine.posts, 8)
        self.assertEqual(self.store.reservations(), [])

    def test_gpu_reserved_before_review_and_fifo_visible(self):
        ids = self.plans(3); self.queue(ids)
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['state'] == 'awaiting_approval')
        self.assertEqual(self.store.reservations()[0]['workflowId'], ids[0])
        self.assertNotIn('review', self.store.get(ids[1]))
        snap = {w['id']: w for w in self.cloud.snapshot('owner')['workflows']}
        self.assertEqual(snap[ids[1]]['tasks']['asset']['queuePosition'], 1)
        self.assertEqual(snap[ids[2]]['tasks']['asset']['queuePosition'], 2)
        self.assertEqual(self.engine.posts, 0)

    def test_cancel_or_expiry_releases_slot_to_next_request(self):
        ids = self.plans(3); self.queue(ids)
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['state'] == 'awaiting_approval')
        self.cloud.cancel(ids[0])
        wait_for(lambda: self.store.get(ids[1]), lambda w: w['state'] == 'awaiting_approval')
        self.store.change(ids[1], lambda w: w['review'].update(expires=0))
        self.cloud.wake.set()
        wait_for(lambda: self.store.get(ids[2]), lambda w: w['state'] == 'awaiting_approval')
        self.assertEqual(self.store.get(ids[1])['state'], 'awaiting_review')
        self.assertEqual(self.engine.posts, 0)

    def test_restart_retains_queue_intent_but_requires_new_session_review(self):
        ids = self.plans(3); self.queue(ids)
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['state'] == 'awaiting_approval')
        order_before = {wid: self.store.get(wid).get('queueOrigin') for wid in ids}
        self.cloud.close(); self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=.02)
        self.assertEqual(self.engine.posts, 0)
        for wid in ids:
            w = self.store.get(wid)
            self.assertEqual(w['state'], 'awaiting_review')
            self.assertTrue(w['prepareRequest']['requiresSession'])
            self.assertIsNone(w['prepareRequest']['owner'])
            self.cloud.prepare(wid, w['requestSettings'], 'owner')
            self.assertEqual(self.store.get(wid)['queueOrigin'], order_before[wid])
        self.assertEqual(self.drain(ids), ids)

    def test_uncertain_job_holds_capacity_and_blocks_later_ticket(self):
        self.engine.fail_acceptance = True
        ids = self.plans(2); self.queue(ids); self.approve(ids[0])
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['tasks']['asset']['state'] == 'uncertain')
        time.sleep(.2)
        self.assertNotIn('review', self.store.get(ids[1]))
        self.assertEqual(self.store.reservations()[0]['workflowId'], ids[0])
        self.cloud.close(); self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=.02)
        self.cloud.reconcile(ids[0])
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['tasks']['asset']['state'] == 'uncertain')
        self.assertEqual(self.engine.posts, 1)
        self.assertEqual(self.store.reservations()[0]['workflowId'], ids[0])

    def test_explicit_busy_refusal_is_queued_not_uncertain(self):
        original = self.clients['gpu'].call
        count = {'submit': 0}
        def busy_once(operation, **data):
            if operation == 'submit':
                count['submit'] += 1
                if count['submit'] == 1: raise WorkerRefusal('Synthetic busy before POST.', 'busy')
            return original(operation, **data)
        self.clients['gpu'].call = busy_once
        wid = self.plans(1)[0]; self.queue([wid]); self.approve(wid)
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'busy')
        self.assertNotIn('dispatchId', self.store.get(wid))
        self.assertEqual(self.engine.posts, 0)
        wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'completed')
        self.assertEqual(self.engine.posts, 1)
        self.assertEqual(count['submit'], 2)

    def test_ambiguous_transport_failure_never_requeues_generation(self):
        original = self.clients['gpu'].call
        count = {'submit': 0}
        def unavailable(operation, **data):
            if operation == 'submit':
                count['submit'] += 1; raise Problem(502, 'Synthetic disconnect during dispatch.')
            return original(operation, **data)
        self.clients['gpu'].call = unavailable
        ids = self.plans(2); self.queue(ids); self.approve(ids[0])
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['tasks']['asset']['state'] == 'uncertain')
        time.sleep(.2)
        self.assertEqual(count['submit'], 1)
        self.assertNotIn('review', self.store.get(ids[1]))

    def test_offline_worker_keeps_request_queued_without_approval(self):
        original = self.clients['gpu'].call; offline = {'value': True}
        def route(operation, **data):
            if offline['value']: raise Problem(502, 'Synthetic worker offline.')
            return original(operation, **data)
        self.clients['gpu'].call = route
        wid = self.plans(1)[0]; self.queue([wid])
        wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'waiting_for_worker')
        self.assertNotIn('review', self.store.get(wid))
        offline['value'] = False
        self.drain([wid]); self.assertEqual(self.engine.posts, 1)

    def test_changed_credential_is_rejected_before_post_and_releases_capacity(self):
        ids = self.plans(2); self.queue(ids)
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['state'] == 'awaiting_approval')
        self.clients['gpu'].worker.token_loader = lambda: 'changed-fixture-credential'
        self.approve(ids[0])
        wait_for(lambda: self.store.get(ids[0]), lambda w: w['state'] == 'awaiting_review')
        self.assertEqual(self.engine.posts, 0)
        self.assertNotIn('dispatchId', self.store.get(ids[0]))
        wait_for(lambda: self.store.get(ids[1]), lambda w: w['state'] == 'awaiting_approval')

    def test_blocked_gpu_does_not_block_another_node(self):
        self.cloud.close()
        other = dict(self.cfg['nodes'][1], id='gpu_two', label='Synthetic second GPU')
        self.cfg['nodes'].append(other)
        self.clients['gpu_two'] = NodeClient(other, self.root, Worker(self.root / 'gpu_two', 'gpu_two', ['shapecast'], self.engine, lambda: 'queue-fixture-token-long'))
        original = self.clients['gpu'].call
        self.clients['gpu'].call = lambda operation, **data: {'available': False, 'state': 'busy'} if operation == 'capacity' else original(operation, **data)
        self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=.02)
        blocked = self.plans(1)[0]; free = self.plans(1, gpu='gpu_two')[0]
        self.queue([blocked, free])
        self.drain([free]); self.assertNotIn('review', self.store.get(blocked))

    def test_status_polling_has_capacity_while_engine_executor_is_full(self):
        wid = self.plans(1)[0]; self.queue([wid]); self.approve(wid)
        wait_for(lambda: self.store.get(wid), lambda w: bool(w['tasks']['asset'].get('jobId')))
        # Occupy every engine thread without occupying the control executor.
        release = threading.Event()
        futures = [self.cloud.pool.submit(release.wait, 2) for _ in range(8)]
        try:
            self.cloud.reconcile(wid)
            wait_for(lambda: self.store.get(wid), lambda w: w['tasks']['asset']['state'] == 'completed')
        finally:
            release.set()
            for future in futures: future.result()

    def test_cancel_queued_approved_work_prevents_dispatch(self):
        wid = self.plans(1)[0]; self.queue([wid])
        wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        with self.cloud._gate:
            self.cloud._busy.add('gpu')
            self.approve(wid)
            self.cloud.cancel(wid)
            self.cloud._busy.discard('gpu')
        time.sleep(.1)
        self.assertEqual(self.engine.posts, 0)
        self.assertEqual(self.store.get(wid)['state'], 'cancelled')
        self.assertEqual(self.store.reservations(), [])

    def test_manual_refresh_during_poll_gets_a_fresh_followup(self):
        original = self.clients['gpu'].call
        seen, release = threading.Event(), threading.Event()
        calls = {'status': 0}
        def delayed(operation, **data):
            if operation == 'status':
                calls['status'] += 1
                if calls['status'] == 1:
                    seen.set(); release.wait(2)
                    return {'state': 'running', 'jobId': 'queue_job_1'}
            return original(operation, **data)
        self.clients['gpu'].call = delayed
        wid = self.plans(1)[0]; self.queue([wid]); self.approve(wid)
        try:
            self.assertTrue(seen.wait(3))
            self.cloud.poll_interval = 100
            self.engine.jobs['queue_job_1'] = 0
            self.cloud.reconcile(wid)
            release.set()
            wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'completed')
            self.assertGreaterEqual(calls['status'], 2)
        finally: release.set()

    def test_restart_between_dispatch_mark_and_post_never_resubmits(self):
        wid = self.plans(1)[0]; self.queue([wid])
        wait_for(lambda: self.store.get(wid), lambda w: w['state'] == 'awaiting_approval')
        with self.cloud._gate:
            self.store.change(wid, lambda w: (w.update(dispatchId='unknown_crash_window', state='running'),
                w['tasks']['asset'].update(state='dispatching')))
        self.cloud.close(); self.cloud = Coordinator(self.cfg, self.clients, self.store, poll_interval=.02)
        self.cloud.reconcile(wid)
        wait_for(lambda: self.store.get(wid), lambda w: 'unavailable' in w['tasks']['asset'].get('diagnostic', ''))
        self.assertEqual(self.engine.posts, 0)
        self.assertEqual(self.store.reservations()[0]['workflowId'], wid)

    def test_terminal_results_ignore_late_status_and_failure(self):
        wid = self.plans(1)[0]; self.queue([wid]); self.drain([wid])
        self.cloud._asset_result(wid, {'state': 'running', 'jobId': 'queue_job_1'})
        self.cloud._problem(wid, 'asset', 'Synthetic late network error.', 'uncertain')
        self.assertEqual(self.store.get(wid)['state'], 'completed')
        self.assertEqual(self.store.get(wid)['tasks']['asset']['state'], 'completed')
        self.assertEqual(self.store.reservations(), [])


class WorkerProtocolTests(unittest.TestCase):
    def test_refusal_requires_verified_identity_and_protocol(self):
        node = config()['nodes'][1]
        for node_id, protocol, expected in [('gpu', PROTOCOL, WorkerRefusal), ('other', PROTOCOL, Problem), ('gpu', 'flashhook-worker/1', Problem)]:
            with self.subTest(node=node_id, protocol=protocol), patch('nodes.subprocess.run') as run:
                run.return_value.returncode = 0
                run.return_value.stdout = canonical({'error': 'busy', 'status': 409, 'notSubmitted': True,
                    'refusal': 'busy', 'protocol': protocol, 'nodeId': node_id}).encode()
                with self.assertRaises(expected) as e: NodeClient(node, '.').call('submit')
                if node_id != 'gpu' or protocol != PROTOCOL: self.assertNotIsInstance(e.exception, WorkerRefusal)


if __name__ == '__main__': unittest.main(verbosity=2)
