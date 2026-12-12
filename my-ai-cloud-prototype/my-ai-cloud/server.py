"""My AI Cloud local web coordinator. Inherits the bridge's origin/auth boundary."""
import argparse
import getpass
import os
from pathlib import Path
import secrets
import sys

from common import Manager, Problem
from bridge import BridgeServer, Handler
from coordinator import Coordinator, Store
from nodes import load_config, NodeClient

WEB = Path(__file__).with_name('web')


class InstanceLock:
    def __init__(self, state_dir):
        path = Path(state_dir) / 'coordinator.lock'
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open('a+b')
        self.file.write(b'0'); self.file.flush(); self.file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Problem(409, 'Another coordinator already owns this state folder.') from None

    def close(self):
        self.file.close()


class CloudServer(BridgeServer):
    def __init__(self, port, passphrase, coordinator, private_origin=None):
        self.coordinator = coordinator
        super().__init__(port, passphrase, Manager(), private_origin=private_origin)
        self.RequestHandlerClass = CloudHandler


class CloudHandler(Handler):
    def run(self, mutation):
        if not self.path.startswith('/api/cloud/'):
            # Keep session bootstrap/unlock/lock. Legacy engine routes are not
            # exposed here, so all project generation passes the coordinator.
            if self.path.startswith('/api/') and self.path not in ('/api/session', '/api/unlock', '/api/lock'):
                try:
                    if mutation:
                        self.body()
                    self.boundary(mutation)
                    return self.send(404, {'error': 'Use a My AI Cloud workflow.'})
                except Problem as e:
                    return self.send(e.status, {'error': e.message})
            return super().run(mutation)
        try:
            # Reading bounded, well-framed JSON has no side effects and avoids
            # Windows resetting a rejected POST before the error is delivered.
            data = self.body() if mutation else None
            self.boundary(mutation)
            if not mutation:
                raise Problem(405, 'Cloud API requires a same-origin JSON POST.')
            _, session = self.session()
            self.csrf(session)
            owner = session.setdefault('cloudOwner', secrets.token_hex(24))
            cloud = self.server.coordinator
            route = self.path.removeprefix('/api/cloud/')
            if route == 'snapshot':
                result = cloud.snapshot(owner)
            elif route == 'nodes':
                result = {'nodes': cloud.nodes()}
            elif route == 'create':
                result = cloud.create(data.get('brief'), data.get('constraints', ''), data.get('assetNode'), data.get('textNode'))
            elif route == 'schema':
                result = cloud.schema(data.get('workflowId'))
            elif route == 'prepare':
                result = cloud.prepare(data.get('workflowId'), data.get('payload'), owner)
            elif route == 'start':
                result = cloud.start(data.get('workflowId'), data.get('reviewId'), data.get('approved'), owner)
            elif route == 'reconcile':
                result = cloud.reconcile(data.get('workflowId'))
            elif route == 'cancel':
                result = cloud.cancel(data.get('workflowId'))
            else:
                raise Problem(404, 'Unknown coordinator route.')
            self.send(200, result)
        except Problem as e:
            self.send(e.status, {'error': e.message})
        except Exception:
            self.send(500, {'error': 'Coordinator request failed. No automatic generation retry was made.'})

    def get(self):
        files = {'/': ('index.html', 'text/html; charset=utf-8'),
                 '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if self.path in files:
            filename, mime = files[self.path]
            return self.send(200, (WEB / filename).read_bytes(), mime)
        return super().get()


def main():
    parser = argparse.ArgumentParser(description='My AI Cloud two-task prototype')
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('config.local.json'))
    parser.add_argument('--state-dir', type=Path, default=Path(__file__).with_name('state'))
    parser.add_argument('--port', type=int, default=47841)
    parser.add_argument('--private-origin', help='Optional exact existing HTTPS Tailscale device origin; no network settings are changed.')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be between 1024 and 65535.')
    try:
        config = load_config(args.config)
    except Exception:
        parser.error('Node configuration is invalid. See README.md and the cluster example.')
    if not sys.stdin.isatty():
        parser.error('Launch in an interactive terminal to create a hidden session passphrase.')
    phrase = getpass.getpass('Create My AI Cloud session passphrase (12–256 characters): ')
    if not 12 <= len(phrase) <= 256 or phrase != getpass.getpass('Confirm session passphrase: '):
        parser.error('Passphrase length or confirmation did not match.')
    lock = InstanceLock(args.state_dir)
    cloud = None
    server = None
    try:
        clients = {n['id']: NodeClient(n, args.state_dir / 'workers') for n in config['nodes']}
        cloud = Coordinator(config, clients, Store(args.state_dir / 'projects.sqlite3'))
        server = CloudServer(args.port, phrase, cloud, private_origin=args.private_origin)
        del phrase
        print('My AI Cloud prototype · qwen3:4b director · approved Shapecast jobs only.')
        print(f'Open {server.origin}. Workflow data stays in {args.state_dir}. Ctrl+C stops the coordinator.')
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.server_close()
            server.sessions.clear()
        if cloud:
            cloud.close()
        lock.close()


if __name__ == '__main__':
    main()
