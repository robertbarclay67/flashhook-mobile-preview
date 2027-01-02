"""Owner-approved headless Linux worker. Outbound HTTPS, no shell or listener."""
import argparse
from contextlib import contextmanager
import getpass
import http.client
import os
from pathlib import Path
import platform
import re
import signal
import socket
import stat
import sys
import tempfile
import threading

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import LocalTransport, MODEL, Problem, canonical, strict_json
from laptop import origin_for, post, process
from worker import Worker

VERSION = '0.5.8'
PROFILE = 'pairing.json'
HOME = Path.home() / '.local/state/my-ai-cloud/linux-agent'
UNIT = 'my-ai-cloud-agent.service'
DIGEST = r'[a-f0-9]{64}'


def private(home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = home.lstat()
    if not stat.S_ISDIR(info.st_mode) or (os.name == 'posix' and
            (info.st_uid != os.getuid() or info.st_mode & 0o077)):
        raise ValueError('Unsafe agent state directory')


@contextmanager
def exclusive(home, purpose):
    import fcntl
    private(home)
    fd = os.open(home / (purpose + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def checked(data):
    if (not isinstance(data, dict) or data.get('origin') != origin_for(data['origin'])
            or not re.fullmatch('pull-[a-f0-9]{20}', data['id'])
            or not re.fullmatch(DIGEST, data['token'])
            or any(type(data[k]) is not bool for k in ('inventory', 'paused'))
            or (data['digest'] is not None and not re.fullmatch(DIGEST, data['digest']))):
        raise ValueError('Invalid pairing')
    return data


def load(home):
    private(home)
    path = home / PROFILE
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > 4096 or info.st_nlink != 1
            or (os.name == 'posix' and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise ValueError('Unsafe pairing file')
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)), 'rb') as src:
        return checked(strict_json(src.read(4097)))


def save(home, data):
    raw = canonical(checked(data)).encode()
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, home / PROFILE)
    finally:
        temp.unlink(missing_ok=True)


def enroll(home, origin, name, code, *, share_inventory=False, post=post, setup=False):
    private(home)
    origin = origin_for(origin)
    if os.path.lexists(home / PROFILE):
        raise ValueError('Already paired')
    if not re.fullmatch('[A-Z0-9_.-]{1,63}', name, re.I | re.ASCII) or not re.fullmatch(r'[A-F0-9]{64}' if setup else r'(?:[0-9]{4}|[0-9]{6}|[A-F0-9]{12})', code):
        raise ValueError('Check device name and code')
    pair = (post(origin,'pair-workspace-pin',name=name,pin=code) if not setup and re.fullmatch('[0-9]{4}',code)
            else post(origin,'pair',code=code,name=name))
    save(home, dict(origin=origin, id=pair['id'], token=pair['token'], paused=True,
                    digest=None, inventory=(share_inventory or (pair.get('scanInventory') is True and 'inventory' in pair.get('scopes',[]))),scopes=pair.get('scopes',['inventory','qwen'])))


def setup_ticket(path):
    with Path(path).open('rb') as f:raw=f.read(4097)
    if len(raw)>4096:raise ValueError('Oversized setup file.')
    data=strict_json(raw)
    if (not isinstance(data,dict) or set(data)!={'schema','origin','ticket','expiresAt'} or
            type(data['schema']) is not int or data['schema']!=1 or
            type(data['ticket']) is not str or not re.fullmatch('[A-F0-9]{64}',data['ticket']) or
            type(data['expiresAt']) is not int):
        raise ValueError('Invalid setup file.')
    return origin_for(data['origin']),data['ticket']


def memory():
    try:
        m = {k: int(v.split()[0]) // 1024 for k, v in
             (line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
             if k in ('MemTotal', 'MemAvailable')}
        return m['MemTotal'], m['MemAvailable']
    except (OSError, KeyError, ValueError, IndexError):
        return 0, 0


class Sample:
    def __init__(self, ram):
        self.previous = None
        self.ram = ram

    def __call__(self):
        total, free = self.ram()
        load = {}
        if 0 <= free <= total and total:
            load['memory'] = round(100 * (total - free) / total)
        try:
            with Path('/proc/stat').open() as f:
                counters = list(map(int, f.readline().split()[1:9]))
            total, idle = sum(counters), sum(counters[3:5])
            t, i = self.previous or (total, idle)
            if total > t and 0 <= idle - i <= total - t:
                load['cpu'] = round(100 * (1 - (idle - i) / (total - t)))
            self.previous = total, idle
        except (OSError, ValueError):
            pass
        try:
            from hardware import linux_gpu_load
            busy = linux_gpu_load()
            if type(busy) is int and 0 <= busy <= 100:
                load['gpu'] = busy
        except Exception:
            pass
        return load


def resident():
    conn = http.client.HTTPConnection('127.0.0.1', 11434, timeout=2)
    try:
        conn.request('GET', '/api/ps')
        response = conn.getresponse()
        if response.status != 200 or response.getheader('Content-Type', '').split(';')[0] != 'application/json':
            raise ValueError('Unexpected local model response')
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('Oversized local model response')
        return strict_json(raw)
    finally:
        conn.close()


def inspect_backend(arch, ram, models):
    if arch in ('aarch64', 'arm64'):
        return 'arm64', None
    if arch not in ('x86_64', 'amd64'):
        return 'hardware', None
    total, available = ram()
    if not (total >= 6144 and 1536 <= available <= total):
        return 'memory', None
    try:
        (entry,) = [m for m in models()['models'] if m['name'] == MODEL]
        size, vram = entry['size'], entry['size_vram']
        if type(size) is not int or type(vram) is not int or not (0 < size <= vram):
            return 'backend', None
        if re.fullmatch(DIGEST, entry['digest']):
            return 'ready', entry['digest']
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        pass
    return 'model', None


def startup():
    # This reports registration in the standard user-unit directory only.
    folder = Path.home() / '.config/systemd/user'
    try:
        return (folder / 'default.target.wants' / UNIT).samefile(folder / UNIT)
    except OSError:
        return False


def change(home, command, *, arch=None, ram=memory, models=resident):
    data = load(home)
    if command == 'allow-qwen':
        reason, digest = inspect_backend(arch or platform.machine().lower(), ram, models)
        if not digest:
            raise ValueError(reason)
        data['digest'] = digest
    else:
        key, value = {'deny-qwen': ('digest', None), 'pause': ('paused', True),
                      'resume': ('paused', False), 'share-inventory': ('inventory', True),
                      'hide-inventory': ('inventory', False)}[command]
        data[key] = value
    save(home, data)


class ManagedUpdate:
    """Only the stable, locally enabled supervisor may request a source switch."""
    def __init__(self, home, revision):
        from linux_release import SHA
        if not SHA.fullmatch(revision):raise ValueError('Invalid local revision')
        self.home,self.revision=home,revision
        self.started=False

    def fields(self):
        follow=(self.home/'follow').is_file()
        state='following' if follow else 'paused'
        try:
            value=(self.home/'status').read_text('ascii')
            if value in ('following','paused','failed','updating'):state=value
        except OSError:pass
        return dict(revision=self.revision,follow=follow,linuxOta=True,otaStatus=state)

    def confirmed(self):
        if not self.started:
            from linux_ota import atomic
            atomic(self.home/'ready',b'yes')
            self.started=True

    def offer(self, reply, data, post):
        from linux_release import SHA,DIGEST,MAX_ARCHIVE,digest,read_archive
        from linux_ota import atomic,save,status
        target=reply.get('release')
        if not target or target==self.revision or not (self.home/'follow').is_file():return False
        sha,size=reply.get('releaseDigest'),reply.get('releaseSize')
        if (type(target) is not str or not SHA.fullmatch(target) or type(sha) is not str or not DIGEST.fullmatch(sha)
                or type(size) is not int or not 0<size<=MAX_ARCHIVE):
            # Older coordinators offer Windows-style revision only. Keep the agent working.
            (self.home/'follow').unlink(missing_ok=True);status(self.home,'paused');return False
        try:
            raw=post(data['origin'],'linux-release',data,commit=target,sha256=sha)
            if len(raw)!=size or digest(raw)!=sha:raise ValueError('Invalid package')
            read_archive(raw,target,sha)
            if not (self.home/'follow').is_file():return False
            atomic(self.home/'incoming.zip',raw)
            save(self.home/'requested.json',dict(commit=target,sha256=sha))
            return True
        except (OSError,ValueError,TypeError,Problem,http.client.HTTPException):
            (self.home/'follow').unlink(missing_ok=True);status(self.home,'failed')
            return False


class Agent:
    def __init__(self, home, *, post=post, arch=None, ram=memory, models=resident,
                 inventory=None, sample=None, transport=None, registered=startup, recovery=None, ota=None):
        self.home, self.post = home, post
        self.arch, self.ram, self.models = arch or platform.machine().lower(), ram, models
        self.inventory, self.sample, self.registered = inventory, sample or Sample(ram), registered
        self.inventory_cache = None
        self.transport = transport or LocalTransport()
        self.worker = Worker(home, load(home)['id'], ['qwen'], transport=self.infer)
        self.recovery=recovery
        self.ota=ota
        self.switch_requested=False
        if self.recovery:
            try:self.recovery.bind(load(home))
            except (OSError,ValueError,TypeError,RuntimeError):
                self.recovery=None
                print('Reconnect identity unavailable. Existing pairing retained.',flush=True)
        self.stop = threading.Event()
        self.failures = 0

    def mode(self, data):
        if not data['paused'] and 'qwen' not in data.get('scopes',['qwen']):return 'owner'
        if data['paused'] or self.stop.is_set():
            return 'paused'
        if self.arch in ('aarch64', 'arm64'):
            return 'arm64'
        if not data['digest']:
            return 'owner'
        reason, current = inspect_backend(self.arch, self.ram, self.models)
        if current and current != data['digest']:
            return 'model'
        return reason

    def infer(self, service, path, **kwargs):
        if service != 'ollama' or path not in ('/api/tags', '/api/chat'):
            raise ValueError('Unsupported request')
        if path == '/api/chat':
            if self.mode(load(self.home)) != 'ready':
                raise ValueError('Sharing unavailable')
            # Keep a locally preloaded model warm between plan and write.
            kwargs['body'] = dict(kwargs['body'], keep_alive='5m')
        reply = self.transport(service, path, **kwargs)
        if path == '/api/tags':
            matches = [m['digest'] for m in reply['models'] if m['name'] == MODEL]
            if matches != [load(self.home)['digest']]:
                raise ValueError('Reapprove changed model locally')
        return reply

    def inventory_report(self, data):
        if not data['inventory'] or 'inventory' not in data.get('scopes',['inventory']):
            return None
        if self.inventory is None:
            from discovery import Cache
            self.inventory_cache = Cache()
            self.inventory = self.inventory_cache.get
        return self.inventory()

    def step(self):
        data = load(self.home)
        if data['id'] != self.worker.node_id:
            raise ValueError('Pairing changed')
        reason = self.mode(data)
        if reason == 'paused':
            if self.ota:self.ota.confirmed()
            return
        ready = reason == 'ready'
        agent = dict(version=VERSION, resume=True, startup=self.registered(), tray=False,
                     platform='linux', mode='qwen' if ready else 'telemetry', reason=reason)
        from telemetry import power
        extra = dict(self.sample(),**power())
        if self.recovery:extra['recoveryId']=self.recovery.proof()
        if data['inventory'] and 'inventory' in data.get('scopes',['inventory']):
            extra['inventory'] = self.inventory_report(data)
            if extra['inventory'] is not None: extra['performance'] = self.worker.performance
        if self.ota:extra.update(self.ota.fields())
        # A newly started candidate must authenticate before accepting work.
        ready_for_poll=ready and (not self.ota or self.ota.started)
        reply = self.post(data['origin'], 'poll', data, ready=ready_for_poll, agent=agent, **extra)
        if self.ota:self.ota.confirmed()
        if self.ota and not reply.get('task') and not self.stop.is_set() and self.ota.offer(reply,data,self.post):
            self.switch_requested=True;self.stop.set();return
        if reply.get('rescan') is True and data['inventory'] and self.inventory_cache is not None:
            self.inventory_cache.refresh()
        task = reply.get('task')
        if not task:
            return
        if not ready_for_poll or not re.fullmatch('[a-f0-9]{32}', task['id']):
            raise ValueError('Invalid task assignment')
        finished = threading.Event()

        def heartbeat():
            while not finished.wait(3):
                try:
                    # Recheck consent on each beat. Expiry/withdrawal must not
                    # leave a detailed report visible throughout a long job.
                    current = load(self.home)
                    inventory = self.inventory_report(current) if current['id'] == data['id'] else None
                    self.post(data['origin'], 'telemetry', data, task=task['id'],
                              inventory=inventory, performance=self.worker.performance if inventory else None,
                              **dict(self.sample(), **power()))
                except (OSError, ValueError, Problem, http.client.HTTPException):
                    pass

        result = None
        try:
            with self.worker.connect() as db:
                db.execute('CREATE TABLE IF NOT EXISTS linux_claims (id TEXT PRIMARY KEY)')
                claimed = db.execute('INSERT OR IGNORE INTO linux_claims VALUES (?)', (task['id'],)).rowcount
            if claimed and self.mode(load(self.home)) == 'ready':
                threading.Thread(target=heartbeat, daemon=True).start()
                result = process(self.worker, task)
        except Exception:
            # Do not send exception contents or replay an ambiguous request.
            pass
        finally:
            finished.set()
        self.post(data['origin'], 'finish', data, task=task['id'], result=result)

    def tick(self):
        try:
            self.step()
            self.failures = 0
            return 3
        except (Problem, OSError, ValueError, http.client.HTTPException) as exc:
            if isinstance(exc, Problem) and exc.status==403 and self.recovery and not self.stop.is_set():
                try:
                    replacement=self.recovery.request(self.post)
                except Problem as refused:
                    if refused.status==403:raise
                    return 10
                except (OSError,ValueError,http.client.HTTPException):
                    return 10
                if replacement is None:
                    print('Previously paired; waiting for phone approval.',flush=True)
                    return 10
                # New authorization does not silently reactivate a previously approved model digest.
                save(self.home,dict(replacement,paused=False,digest=None,inventory='inventory' in replacement['scopes']))
                self.recovery.complete(replacement)
                self.worker=Worker(self.home,replacement['id'],['qwen'],transport=self.infer)
                self.failures=0
                print('Reconnected with a fresh credential; review local Qwen approval.',flush=True)
                return 3
            if isinstance(exc, Problem) and exc.status in (401, 403):
                raise
            self.failures = min(6, self.failures + 1)
            if self.failures == 1:
                print('Agent temporarily unavailable. Retrying privately.', flush=True)
            return min(60, 3 * 2**(self.failures - 1))

    def run(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: self.stop.set())
        while not self.stop.is_set():
            self.stop.wait(self.tick())
        return 73 if self.switch_requested else 0


def main():
    if sys.platform != 'linux' or os.getuid() == 0 or platform.machine().lower() not in ('x86_64', 'amd64', 'aarch64', 'arm64'):
        print('Run as a regular user on 64-bit ARM or x86 Linux.')
        return 64
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    pair = subs.add_parser('pair')
    selection=pair.add_mutually_exclusive_group(required=True)
    selection.add_argument('--origin')
    selection.add_argument('--setup-file',type=Path,help='Read one-use setup ticket from an owner-selected file or mounted USB')
    pair.add_argument('--name', default=re.sub('[^a-zA-Z0-9_.-]','-',socket.gethostname())[:63], help='Agent-reported hostname; normally leave unset')
    pair.add_argument('--share-telemetry', action='store_true', required=True)
    pair.add_argument('--share-inventory', action='store_true')
    for command in ('check', 'run', 'pause', 'resume', 'allow-qwen', 'deny-qwen', 'share-inventory', 'hide-inventory'):
        subs.add_parser(command)
    args = parser.parse_args()
    try:
        with exclusive(HOME, 'agent' if args.command == 'run' else 'settings'):
            if args.command == 'pair':
                if args.setup_file:
                    origin,ticket=setup_ticket(args.setup_file)
                    enroll(HOME,origin,args.name,ticket,share_inventory=args.share_inventory,setup=True)
                else:
                    if not sys.stdin.isatty():
                        raise ValueError('Use an interactive terminal')
                    enroll(HOME,args.origin,args.name,getpass.getpass('4-digit workspace PIN: ').strip().upper(),share_inventory=args.share_inventory)
                print('Paired and paused. Run resume when ready.')
            elif args.command == 'run':
                from recovery_identity import Identity
                ota=None
                if os.environ.get('MYAICLOUD_OTA_HOME') and os.environ.get('MYAICLOUD_REVISION'):
                    from linux_ota import HOME as OTA_HOME,private as ota_private
                    if Path(os.environ['MYAICLOUD_OTA_HOME'])==OTA_HOME:
                        ota_private(OTA_HOME);ota=ManagedUpdate(OTA_HOME,os.environ['MYAICLOUD_REVISION'])
                return Agent(HOME,recovery=Identity(HOME),ota=ota).run()
            elif args.command == 'check':
                data = load(HOME)
                reason, _ = inspect_backend(platform.machine().lower(), memory, resident)
                print('Linux agent', VERSION, '| Registered', startup(), '| Mode', Agent(HOME).mode(data),
                      '| Inventory', data['inventory'], '| Qwen preflight', reason)
            else:
                change(HOME, args.command)
                print('Saved', args.command)
    except Problem:
        print('Coordinator rejected the request. Check pairing and private HTTPS.')
        return 77
    except BlockingIOError:
        print('Another instance holds the lock.')
        return 64
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        print('Check private pairing, file permissions and local model readiness.')
        return 64
    return 0


if __name__ == '__main__':
    sys.exit(main())
