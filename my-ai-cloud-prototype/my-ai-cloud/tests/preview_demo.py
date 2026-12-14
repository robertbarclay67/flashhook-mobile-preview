"""Disposable UI demonstration. Synthetic engines only; NEVER loads credentials."""
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_cloud import Engine, config, test_temp
from coordinator import Coordinator, Store
from nodes import NodeClient
from worker import Worker
from server import CloudServer


class DemoEngine(Engine):
    def __init__(self):
        super().__init__()
        self.accepted_at = None

    def __call__(self, engine, path, token='', body=None, timeout=6):
        if path == '/api/chat':
            time.sleep(2 if 'summary' in body.get('format', {}).get('properties', {}) else 5)
        if path == '/v1/jobs':
            self.accepted_at = time.monotonic()
            time.sleep(1)
        if path.startswith('/v1/jobs/') and self.accepted_at:
            self.state = 'completed' if time.monotonic() - self.accepted_at > 14 else 'running'
        return super().__call__(engine, path, token, body, timeout)


def main():
    fixture = test_temp()
    folder = Path(fixture.name)
    engine = DemoEngine()
    cfg = config()
    clients = {n['id']: NodeClient(n, folder, Worker(folder / n['id'], n['id'], n['capabilities'],
               engine, lambda: 'synthetic-demo-token-only')) for n in cfg['nodes']}
    cloud = Coordinator(cfg, clients, Store(folder / 'demo.sqlite3'), poll_interval=2)
    cloud.demo = True
    server = CloudServer(47842, 'synthetic-demo-only-123', cloud)
    print('SYNTHETIC DEMO ONLY · http://127.0.0.1:47842 · passphrase: synthetic-demo-only-123', flush=True)
    try:
        server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close(); cloud.close(); fixture.cleanup()


if __name__ == '__main__': main()
