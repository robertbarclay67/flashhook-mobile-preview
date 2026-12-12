"""Native-queue regression: no harness GPU admission or outside slot holding."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

from run_scaling import APP, ProcessClient, topology, until, resilience
from coordinator import Coordinator, Store


def burst(folder, qwen, gpu, args, repeat):
    folder.mkdir(parents=True, exist_ok=False)
    cfg, qnodes, gnodes = topology('native queue', qwen, gpu, False)
    clients = {n['id']: ProcessClient(n, folder / n['id'], args) for n in cfg['nodes']}
    store = Store(folder / 'coordinator.sqlite3')
    cloud = Coordinator(cfg, clients, store, poll_interval=.08)
    t0 = time.perf_counter(); ids = []; approvals = []; peak = 0
    try:
        for i in range(8):
            ids.append(cloud.create(f'Synthetic queued project {i}', 'Copper roof.',
                gnodes[i % len(gnodes)], qnodes[i % len(qnodes)])['workflowId'])
        until(store.list, lambda ws: all(w['state'] == 'awaiting_review' for w in ws))
        # Enqueue all requests immediately. The APPLICATION must reserve capacity
        # and create tickets. The harness only supplies zero-delay human approval
        # when a review appears; it neither checks nor tracks GPU availability.
        for wid in ids: cloud.prepare(wid, {}, 'simulation-owner')
        end = time.perf_counter() + 45
        while time.perf_counter() < end:
            rows = store.list()
            peak = max(peak, sum(w['state'] == 'queued_for_capacity' for w in rows))
            for w in rows:
                if w['state'] == 'awaiting_approval':
                    approvals.append(w['id'])
                    cloud.start(w['id'], w['review']['id'], True, 'simulation-owner')
            assert cloud.scheduler_error is None, cloud.scheduler_error
            if all(w['state'] == 'completed' for w in rows): break
            time.sleep(.015)
        wall = time.perf_counter() - t0
        rows = store.list()
        stats = {node: client.stats() for node, client in clients.items()}
        posts = sum(s['stats']['posts'] for s in stats.values())
        errors = [dict(node=node, **e) for node, client in clients.items() for e in client.errors]
        complete = sum(w['state'] == 'completed' for w in rows)
        assert complete == 8, [(w['state'], w['tasks']['asset']['state']) for w in rows]
        assert posts == 8 and len(set(approvals)) == 8
        assert store.reservations() == []
        assert not [e for e in errors if e['operation'] == 'submit'], errors
        # Every worker's accepted POST has one durable dispatch/ticket row.
        import sqlite3
        ledger_count = 0
        for node in cfg['nodes']:
            db = sqlite3.connect(folder / node['id'] / ('worker-' + node['id'] + '.sqlite3'))
            try:
                count = db.execute('SELECT COUNT(*),COUNT(DISTINCT ticket) FROM dispatches').fetchone()
                assert count[0] == count[1] == stats[node['id']]['stats']['posts']
                ledger_count += count[0]
            finally: db.close()
        record = {'nativeQueue': True, 'repeat': repeat, 'nodes': len(cfg['nodes']), 'qwenNodes': qwen,
                  'gpuNodes': gpu, 'projects': 8, 'completed': complete, 'posts': posts,
                  'dispatchLedgerRows': ledger_count, 'peakQueued': peak, 'batchSeconds': wall,
                  'submitRefusals': 0, 'reservationsAfterCompletion': 0, 'clientErrors': errors}
        (folder / 'result.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
        return record
    finally:
        cloud.close()
        for client in clients.values(): client.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5: parser.error('Use 1–5 repeats.')
    args.output.mkdir(parents=True, exist_ok=False)
    args.workflows, args.plan, args.write, args.gpu, args.rtt = 8, .06, .35, 1.2, .03
    records = []
    manifest = {'syntheticOnly': True, 'isolatedVenv': sys.prefix != sys.base_prefix,
        'nativeQueue': True, 'externalAdmissionDriver': False,
        'humanApproval': 'Scripted zero-delay approval only when an application-created review appears.',
        'inputs': {'projects': 8, 'planSeconds': args.plan, 'writeSeconds': args.write, 'gpuSeconds': args.gpu, 'roundtripSeconds': args.rtt},
        'sourceHashes': {name: hashlib.sha256((APP / name).read_bytes()).hexdigest() for name in ('coordinator.py','scheduler.py','worker.py','common.py','nodes.py')}}
    for qwen, gpu in ((1, 1), (2, 2), (4, 4), (8, 8)):
        for repeat in range(args.repeats):
            row = burst(args.output / f'burst-{qwen+gpu}-{repeat}', qwen, gpu, args, repeat)
            records.append(row); print(json.dumps(row), flush=True)
    failures = []
    for kind in ('disconnect', 'worker-restart', 'coordinator-restart', 'lost-submit-response'):
        row = resilience(args.output / ('failure-' + kind), args, kind)
        failures.append(row); print(json.dumps(row), flush=True)
    summary = []
    for nodes in (2, 4, 8, 16):
        group = [r for r in records if r['nodes'] == nodes]
        summary.append({'nodes': nodes, 'qwen': group[0]['qwenNodes'], 'gpu': group[0]['gpuNodes'],
            'completedEachRun': [r['completed'] for r in group], 'postsEachRun': [r['posts'] for r in group],
            'medianBatchSeconds': statistics.median(r['batchSeconds'] for r in group),
            'minSeconds': min(r['batchSeconds'] for r in group), 'maxSeconds': max(r['batchSeconds'] for r in group)})
    result = {'manifest': manifest, 'runs': records, 'summary': summary, 'resilience': failures}
    (args.output / 'results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('NATIVE QUEUE SIMULATION COMPLETE', flush=True)


if __name__ == '__main__': main()
