"""My AI Cloud local web coordinator. Inherits the bridge's origin/auth boundary."""
import argparse
import getpass
import os
from pathlib import Path
import secrets
import re
import threading
import sys

from common import Manager, Problem
from bridge import BridgeServer, Handler
from coordinator import Coordinator, Store
from nodes import load_config, NodeClient
from previews import Previews, MAX_PREVIEW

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
        self.previews = Previews(coordinator.store)
        self.preview_slot = threading.BoundedSemaphore(2)
        super().__init__(port, passphrase, Manager(), private_origin=private_origin, allow_pin=True)
        self.RequestHandlerClass = CloudHandler


class CloudHandler(Handler):
    def run(self, mutation):
        if self.path.startswith('/api/preview/'):
            return self.preview(mutation)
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
            elif route == 'retry-asset':
                result = cloud.retry_asset(data.get('workflowId'), owner)
            elif route == 'continue-asset':
                result = cloud.continue_asset(data.get('workflowId'), data.get('approved'))
            elif route == 'cancel':
                result = cloud.cancel(data.get('workflowId'))
            else:
                raise Problem(404, 'Unknown coordinator route.')
            self.send(200, result)
        except Problem as e:
            self.send(e.status, {'error': e.message})
        except Exception:
            self.send(500, {'error': 'Coordinator request failed. No automatic generation retry was made.'})

    def preview(self, mutation):
        # All model bytes require the same session, origin and CSRF checks as
        # workflows. No user paths, URL fetching, or provider export requests.
        try:
            match = re.fullmatch(r'/api/preview/(info|attach|view|prepare)/([A-Za-z0-9_-]{1,80})', self.path)
            if mutation and match and match.group(1) != 'attach':
                # Consume bounded JSON before an auth refusal, as the cloud API
                # does, so Windows can deliver the rejection without resetting.
                self.body()
            self.boundary(mutation)
            if not mutation:
                raise Problem(405, 'Use an authenticated same-origin POST.')
            _, session = self.session()
            self.csrf(session)
            if not match or getattr(self.server.coordinator, 'demo', False):
                raise Problem(404, 'Model attachments are available only for real completed jobs.')
            action, wid = match.groups()
            previews = self.server.previews
            if not self.server.preview_slot.acquire(blocking=False):
                raise Problem(429, 'Model transfer is busy. Try again later.')
            try:
                if action == 'attach':
                    previews.job(wid)
                    lengths = self.headers.get_all('Content-Length', [])
                    if self.headers.get_all('Content-Type') != ['model/gltf-binary']:
                        raise Problem(415, 'Choose a GLB model.')
                    if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
                        raise Problem(400, 'A single Content-Length is required.')
                    size = int(lengths[0])
                    if not 28 <= size <= MAX_PREVIEW:
                        raise Problem(413, 'GLB preview must be at most 32 MiB.')
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise Problem(400, 'Incomplete model transfer.')
                    return self.send(200, previews.attach(wid, raw))
                if action == 'prepare':
                    return self.send(200, self.server.coordinator.request_preview(wid))
                if action == 'info':
                    return self.send(200, previews.info(wid))
                return self.send(200, previews.read(wid), 'model/gltf-binary')
            finally:
                self.server.preview_slot.release()
        except Problem as e:
            self.close_connection = True
            self.send(e.status, {'error': e.message})
        except (OSError, TimeoutError):
            self.close_connection = True
        except Exception:
            self.close_connection = True
            self.send(500, {'error': 'Model preview could not be read or saved. No generation was submitted.'})

    def get(self):
        files = {'/': ('index.html', 'text/html; charset=utf-8'),
                 '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/model-preview.js': ('model-preview.js', 'text/javascript; charset=utf-8'),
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
        parser.error('Launch in an interactive terminal to choose a hidden four-digit PIN.')
    phrase = getpass.getpass('Create FlashHook four-digit PIN: ')
    if not re.fullmatch(r'[0-9]{4}', phrase) or phrase != getpass.getpass('Confirm four-digit PIN: '):
        parser.error('PIN must contain exactly four digits and match the confirmation.')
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
