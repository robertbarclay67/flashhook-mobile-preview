"""Synthetic engine in a separate process; real prototype Worker and ledgers.

No network calls, models, credentials, SSH, GPUs or provider installations are
used. Fixed engine delays are inputs to a software integration experiment.
"""
import argparse
import json
from pathlib import Path
import sys
import time

APP = Path(__file__).resolve().parents[1] / 'my-ai-cloud'
sys.path.insert(0, str(APP))
from common import Problem, WorkerRefusal, PROTOCOL, canonical, strict_json
from worker import Worker


def contract():
    return {'openapi': '3.0.3', 'security': [{'Bearer': []}], 'components': {
        'securitySchemes': {'Bearer': {'type': 'http', 'scheme': 'bearer'}}},
        'paths': {'/v1/jobs': {'post': {'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object', 'required': ['prompt'], 'properties': {'prompt': {'type': 'string', 'minLength': 1, 'maxLength': 2000}}}}}}}},
            '/v1/jobs/{job_id}': {'get': {}}}}


class SyntheticEngine:
    def __init__(self, folder, plan_seconds, write_seconds, gpu_seconds, timeout_submit=False):
        self.path = Path(folder) / 'synthetic-engine.json'
        self.plan_seconds, self.write_seconds, self.gpu_seconds = plan_seconds, write_seconds, gpu_seconds
        self.timeout_submit = timeout_submit
        self.data = strict_json(self.path.read_text()) if self.path.exists() else {
            'plans': 0, 'writes': 0, 'posts': 0, 'planServiceSeconds': 0,
            'writeServiceSeconds': 0, 'gpuServiceSeconds': 0, 'jobs': {}}

    def save(self):
        self.path.write_text(canonical(self.data), encoding='utf-8')

    def __call__(self, engine, path, token='', body=None, timeout=6):
        if path == '/api/tags':
            return {'models': [{'name': 'qwen3:4b'}]}
        if path == '/api/chat':
            if 'summary' in body.get('format', {}).get('properties', {}):
                self.data['plans'] += 1
                self.data['planServiceSeconds'] += self.plan_seconds
                time.sleep(self.plan_seconds)
                result = canonical({'summary': 'Synthetic two-task project.', 'assetPrompt': 'A stylized lighthouse with a copper roof.',
                                    'writingTask': 'Write a short introduction for the lighthouse scene.'})
            else:
                self.data['writes'] += 1
                self.data['writeServiceSeconds'] += self.write_seconds
                time.sleep(self.write_seconds)
                result = canonical({'text': 'Synthetic scene writing. No real Qwen model was run.'})
            self.save()
            return {'done': True, 'message': {'content': result}}
        if path == '/v1/system':
            return {'version': 'synthetic-only'}
        if path == '/openapi.json':
            return contract()
        if path == '/v1/jobs':
            self.data['posts'] += 1
            self.data['gpuServiceSeconds'] += self.gpu_seconds
            job_id = 'sim_job_' + str(self.data['posts'])
            self.data['jobs'][job_id] = {'accepted': time.time(), 'end': time.time() + self.gpu_seconds}
            self.save()
            if self.timeout_submit:
                raise Problem(502, 'Synthetic acceptance followed by lost response.')
            return {'id': job_id}
        if path.startswith('/v1/jobs/'):
            job = self.data['jobs'].get(path.rsplit('/', 1)[-1])
            if not job:
                raise Problem(404, 'Synthetic job not found.')
            return {'status': 'completed' if time.time() >= job['end'] else 'running'}
        raise Problem(400, 'Synthetic engine route is unsupported.')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--node-id', required=True)
    p.add_argument('--caps', required=True)
    p.add_argument('--state-dir', type=Path, required=True)
    p.add_argument('--plan-seconds', type=float, default=.06)
    p.add_argument('--write-seconds', type=float, default=.35)
    p.add_argument('--gpu-seconds', type=float, default=1.2)
    p.add_argument('--roundtrip-seconds', type=float, default=.03)
    p.add_argument('--timeout-submit', action='store_true')
    args = p.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    engine = SyntheticEngine(args.state_dir, args.plan_seconds, args.write_seconds, args.gpu_seconds, args.timeout_submit)
    worker = Worker(args.state_dir, args.node_id, args.caps.split(','), engine,
                    lambda: 'disposable-synthetic-worker-token')
    print(canonical({'ready': True, 'synthetic': True, 'nodeId': args.node_id}), flush=True)
    for raw in sys.stdin.buffer:
        try:
            req = strict_json(raw)
            if req.get('simulationControl') == 'stats':
                reply = {'stats': engine.data, 'processCpuSeconds': time.process_time()}
            else:
                time.sleep(args.roundtrip_seconds / 2)
                reply = worker.handle(req)
                time.sleep(args.roundtrip_seconds / 2)
        except WorkerRefusal as e:
            reply = {'error': e.message, 'status': e.status, 'refusal': e.code, 'notSubmitted': True,
                     'protocol': PROTOCOL, 'nodeId': args.node_id}
        except Problem as e:
            reply = {'error': e.message, 'status': e.status}
        except Exception:
            reply = {'error': 'Synthetic worker failed.', 'status': 502}
        print(canonical(reply), flush=True)


if __name__ == '__main__':
    main()
