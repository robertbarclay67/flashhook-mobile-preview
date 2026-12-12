"""Reproducible process-isolated scaling experiments against the unmodified app."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time

APP = Path(__file__).resolve().parents[1] / 'my-ai-cloud'
sys.path.insert(0, str(APP))
from common import Problem, WorkerRefusal, PROTOCOL, canonical, strict_json
from coordinator import Coordinator, Store

TOPOLOGIES = [
    ('1 combined', 1, 1, True), ('2 split', 1, 1, False),
    ('3: more Qwen', 2, 1, False), ('3: more GPU', 1, 2, False),
    ('4 balanced', 2, 2, False), ('6 GPU-heavy', 2, 4, False),
    ('8 balanced', 4, 4, False), ('12 GPU-heavy', 4, 8, False),
    ('16 balanced', 8, 8, False)]


class ProcessClient:
    def __init__(self, spec, folder, args, timeout_submit=False):
        self.spec, self.folder, self.args = spec, Path(folder), args
        self.timeout_submit = timeout_submit
        self.offline = False
        self.lock = threading.Lock()
        self.errors = []
        self.start()

    def start(self):
        command = [sys.executable, '-u', str(Path(__file__).with_name('virtual_worker.py')),
            '--node-id', self.spec['id'], '--caps', ','.join(self.spec['capabilities']), '--state-dir', str(self.folder),
            '--plan-seconds', str(self.args.plan), '--write-seconds', str(self.args.write),
            '--gpu-seconds', str(self.args.gpu), '--roundtrip-seconds', str(self.args.rtt)]
        if self.timeout_submit:
            command += ['--timeout-submit']
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        ready = self.process.stdout.readline()
        if not ready or not strict_json(ready).get('ready'):
            raise RuntimeError('Synthetic worker did not start.')

    def exchange(self, request):
        with self.lock:
            self.process.stdin.write(canonical(request).encode() + b'\n')
            self.process.stdin.flush()
            raw = self.process.stdout.readline(2 * 1024 * 1024)
        if not raw:
            raise Problem(502, 'Synthetic worker process disconnected.')
        return strict_json(raw)

    def call(self, operation, **data):
        if self.offline:
            raise Problem(502, 'Injected worker disconnect; no network was changed.')
        reply = self.exchange(dict(data, operation=operation, protocol=PROTOCOL, nodeId=self.spec['id']))
        if 'error' in reply:
            self.errors.append({'operation': operation, 'status': reply.get('status'), 'message': reply['error']})
            if (reply.get('notSubmitted') is True and reply.get('refusal') in WorkerRefusal.CODES
                    and reply.get('protocol') == PROTOCOL and reply.get('nodeId') == self.spec['id']):
                raise WorkerRefusal(reply['error'], reply['refusal'], reply.get('status', 409))
            raise Problem(reply.get('status', 502), reply['error'])
        if reply.get('nodeId') != self.spec['id'] or reply.get('protocol') != PROTOCOL:
            raise Problem(403, 'Simulation response identity mismatch.')
        return reply['result']

    def stats(self):
        return self.exchange({'simulationControl': 'stats'})

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.terminate(); self.process.wait(timeout=3)
        self.process.stdout.close()


def topology(label, qwen, gpu, combined):
    if combined:
        nodes = [{'id': 'combined', 'label': 'Synthetic combined worker', 'capabilities': ['qwen', 'shapecast'], 'transport': 'simulated-process'}]
    else:
        nodes = [{'id': f'qwen_{i}', 'label': f'Synthetic Qwen {i}', 'capabilities': ['qwen'], 'transport': 'simulated-process'} for i in range(qwen)]
        nodes += [{'id': f'gpu_{i}', 'label': f'Synthetic GPU {i}', 'capabilities': ['shapecast'], 'transport': 'simulated-process'} for i in range(gpu)]
    qnodes = [n['id'] for n in nodes if 'qwen' in n['capabilities']]
    gnodes = [n['id'] for n in nodes if 'shapecast' in n['capabilities']]
    return {'director': qnodes[0], 'nodes': nodes}, qnodes, gnodes


def until(getter, predicate, timeout=30):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        value = getter()
        if predicate(value):
            return value
        time.sleep(.015)
    raise RuntimeError('Timed out waiting for simulation state: ' + str(getter()))


def run_case(folder, name, qwen, gpu, combined, mode, args, repeat):
    folder.mkdir(parents=True, exist_ok=False)
    cfg, qnodes, gnodes = topology(name, qwen, gpu, combined)
    started = time.perf_counter()
    clients = {n['id']: ProcessClient(n, folder / n['id'], args) for n in cfg['nodes']}
    startup = time.perf_counter() - started
    store = Store(folder / 'coordinator.sqlite3')
    cloud = Coordinator(cfg, clients, store, poll_interval=.08)
    ids, accepted, completed, completion_times, admission_waits = [], {}, set(), [], []
    t0 = time.perf_counter()
    try:
        for i in range(args.workflows):
            wid = cloud.create(f'Synthetic project {i}: a lighthouse prop and a scene introduction.', 'Copper roof.',
                               gnodes[i % len(gnodes)], qnodes[i % len(qnodes)])['workflowId']
            ids.append(wid)
        until(store.list, lambda ws: all(w['state'] == 'awaiting_review' for w in ws))
        planned_at = time.perf_counter() - t0
        for wid in ids:
            cloud.prepare(wid, {}, 'simulation-owner')
        until(store.list, lambda ws: all(w['state'] == 'awaiting_approval' for w in ws))
        reviewed_at = time.perf_counter() - t0
        pending = list(ids)
        occupied = {}
        end = time.perf_counter() + 45
        while len(completed) < args.workflows and time.perf_counter() < end:
            ws = {w['id']: w for w in store.list()}
            for node_id, wid in list(occupied.items()):
                if ws[wid]['tasks']['asset']['state'] == 'completed':
                    del occupied[node_id]
            for wid in list(pending):
                w = ws[wid]; node_id = w['tasks']['asset']['nodeId']
                if mode == 'controlled' and node_id in occupied:
                    continue
                review = w['review']
                cloud.start(wid, review['id'], True, 'simulation-owner')
                accepted[wid] = time.perf_counter() - t0
                admission_waits.append(accepted[wid] - reviewed_at)
                occupied[node_id] = wid
                pending.remove(wid)
            for wid, w in ws.items():
                terminal_for_experiment = w['state'] == 'completed' or (
                    mode == 'burst' and w['tasks']['asset']['state'] in ('uncertain', 'failed') and
                    w['tasks']['writing']['state'] == 'completed')
                if wid not in completed and terminal_for_experiment:
                    completed.add(wid); completion_times.append(time.perf_counter() - t0)
            time.sleep(.015)
        wall = time.perf_counter() - t0
        states = store.list()
        success = sum(w['state'] == 'completed' for w in states)
        stats = {node_id: client.stats() for node_id, client in clients.items()}
        posts = sum(v['stats']['posts'] for v in stats.values())
        gpu_service = sum(v['stats']['gpuServiceSeconds'] for v in stats.values())
        qwen_service = sum(v['stats']['planServiceSeconds'] + v['stats']['writeServiceSeconds'] for v in stats.values())
        workflow_latencies = sorted(w['updated'] - w['created'] for w in states if w['state'] == 'completed')
        result = {'scenario': name, 'mode': mode, 'repeat': repeat, 'nodes': len(cfg['nodes']), 'qwenNodes': qwen, 'gpuNodes': gpu,
            'workflows': args.workflows, 'completed': success, 'needsAttention': args.workflows - success,
            'generationPosts': posts, 'duplicatePosts': max(0, posts - args.workflows), 'startupSeconds': startup,
            'batchSeconds': wall, 'throughputPerMinute': success * 60 / wall,
            'p50WorkflowSeconds': statistics.median(workflow_latencies) if workflow_latencies else None,
            'p95WorkflowSeconds': workflow_latencies[min(len(workflow_latencies) - 1, int(.95 * len(workflow_latencies)))] if workflow_latencies else None,
            'maxAdmissionWaitSeconds': max(admission_waits, default=0), 'planningPhaseSeconds': planned_at,
            'reviewPhaseSeconds': reviewed_at - planned_at,
            'modeledGpuBusyFraction': gpu_service / (gpu * wall), 'modeledQwenBusyFraction': qwen_service / (qwen * wall),
            'clientErrors': [dict(node=node_id, **e) for node_id, c in clients.items() for e in c.errors],
            'workflowStates': {w['id']: {'state': w['state'], 'asset': w['tasks']['asset']['state'], 'writing': w['tasks']['writing']['state']} for w in states}}
        if mode == 'controlled':
            assert success == args.workflows, 'Controlled admission did not complete all workflows.'
            assert posts == args.workflows, 'Expected exactly one POST per approved workflow.'
        (folder / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        return result
    finally:
        cloud.close()
        for client in clients.values(): client.close()


def resilience(folder, args, kind):
    folder.mkdir(parents=True, exist_ok=False)
    cfg, qnodes, gnodes = topology(kind, 1, 1, False)
    clients = {n['id']: ProcessClient(n, folder / n['id'], args, timeout_submit=(kind == 'lost-submit-response' and 'shapecast' in n['capabilities'])) for n in cfg['nodes']}
    store = Store(folder / 'coordinator.sqlite3')
    cloud = Coordinator(cfg, clients, store, poll_interval=.08)
    try:
        wid = cloud.create('Synthetic recovery lighthouse project.', '', gnodes[0], qnodes[0])['workflowId']
        until(lambda: store.get(wid), lambda w: w['state'] == 'awaiting_review')
        cloud.prepare(wid, {}, 'simulation-owner')
        review = until(lambda: store.get(wid), lambda w: w['state'] == 'awaiting_approval')['review']
        cloud.start(wid, review['id'], True, 'simulation-owner')
        if kind == 'lost-submit-response':
            until(lambda: store.get(wid), lambda w: w['tasks']['asset']['state'] == 'uncertain' and w['tasks']['writing']['state'] == 'completed')
            time.sleep(args.gpu + .1)
            cloud.reconcile(wid)
            until(lambda: store.get(wid), lambda w: w['tasks']['asset']['state'] == 'uncertain')
            expected = 'needs_attention'
        else:
            until(lambda: store.get(wid), lambda w: bool(w['tasks']['asset'].get('jobId')))
            if kind == 'disconnect':
                clients[gnodes[0]].offline = True
                cloud.reconcile(wid)
                until(lambda: store.get(wid), lambda w: 'unavailable' in w['tasks']['asset'].get('diagnostic', ''))
                time.sleep(.3)
                clients[gnodes[0]].offline = False
            elif kind == 'worker-restart':
                # Quiesce coordinator requests while restarting only the virtual
                # adapter; synthetic engine job state persists independently.
                with cloud.node_locks[gnodes[0]]:
                    clients[gnodes[0]].close(); clients[gnodes[0]].start()
            elif kind == 'coordinator-restart':
                until(lambda: store.get(wid), lambda w: w['tasks']['writing']['state'] == 'completed')
                cloud.close(); cloud = Coordinator(cfg, clients, store, poll_interval=.08)
            cloud.reconcile(wid)
            until(lambda: store.get(wid), lambda w: w['state'] == 'completed')
            expected = 'completed'
        result = store.get(wid)
        posts = clients[gnodes[0]].stats()['stats']['posts']
        assert posts == 1 and result['state'] == expected
        record = {'scenario': kind, 'passed': True, 'state': result['state'], 'generationPosts': posts,
                  'writing': result['tasks']['writing']['state'], 'asset': result['tasks']['asset']['state']}
        (folder / 'result.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
        return record
    finally:
        cloud.close()
        for client in clients.values(): client.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--workflows', type=int, default=8)
    parser.add_argument('--plan', type=float, default=.06)
    parser.add_argument('--write', type=float, default=.35)
    parser.add_argument('--gpu', type=float, default=1.2)
    parser.add_argument('--rtt', type=float, default=.03)
    args = parser.parse_args()
    if getattr(Coordinator, 'QUEUE_VERSION', 0):
        parser.error('This historical harness targets the pre-queue prototype (commit add21bfee3a3aef329afd09c10c3108a9964fe90). Use run_queue.py for the current native queue.')
    if not 1 <= args.workflows <= 8 or not 1 <= args.repeats <= 5:
        parser.error('Use 1–8 workflows and 1–5 repeats.')
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    manifest = {'syntheticOnly': True, 'isolatedVenv': sys.prefix != sys.base_prefix, 'python': sys.version,
        'simulationInputs': {'planSeconds': args.plan, 'writeSeconds': args.write, 'gpuSeconds': args.gpu,
                             'adapterRoundtripSeconds': args.rtt, 'workflowsPerBatch': args.workflows},
        'prototypeHashes': {name: hashlib.sha256((APP / name).read_bytes()).hexdigest() for name in ('coordinator.py', 'worker.py', 'common.py')},
        'controlledAdmission': 'Experiment driver holds each GPU slot until the previous asset completes. This policy is NOT integrated into the production coordinator.',
        'excluded': ['real inference', 'GPU VRAM contention', 'hardware power/thermal behavior', 'SSH/TLS overhead', 'human approval time', 'asset quality']}
    (args.output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    for index, top in enumerate(TOPOLOGIES):
        for repeat in range(args.repeats):
            result = run_case(args.output / f'controlled-{index:02d}-{repeat}', *top, 'controlled', args, repeat)
            records.append(result)
            print(json.dumps({k: result[k] for k in ('scenario','mode','repeat','nodes','completed','batchSeconds','throughputPerMinute')}), flush=True)
    for index, top in enumerate([TOPOLOGIES[1], TOPOLOGIES[4], TOPOLOGIES[6], TOPOLOGIES[8]]):
        result = run_case(args.output / f'burst-{index:02d}', *top, 'burst', args, 0)
        records.append(result)
        print(json.dumps({k: result[k] for k in ('scenario','mode','nodes','completed','needsAttention','generationPosts')}), flush=True)
    failures = []
    for kind in ('disconnect', 'worker-restart', 'coordinator-restart', 'lost-submit-response'):
        record = resilience(args.output / ('failure-' + kind), args, kind)
        failures.append(record); print(json.dumps(record), flush=True)
    (args.output / 'results.json').write_text(json.dumps({'manifest': manifest, 'runs': records, 'resilience': failures}, indent=2), encoding='utf-8')
    scalar_fields = [k for k in records[0] if k not in ('clientErrors', 'workflowStates')]
    with (args.output / 'runs.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=scalar_fields); writer.writeheader()
        writer.writerows({k: r[k] for k in scalar_fields} for r in records)
    print('SIMULATION COMPLETE', flush=True)


if __name__ == '__main__': main()
