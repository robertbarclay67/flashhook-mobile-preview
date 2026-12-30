"""Local inventory for paired devices. Reports are advisory, never routing grants.

Only fixed adapters and bounded enum/number fields can cross the wire.
The cache does no work until the owner enables reports or opens the private host.
"""
import ctypes
import os
from pathlib import Path
import platform
import sys
import threading
import time

TOOLS = ('ollama', 'qwen', 'shapecast', 'bambu', 'orca', 'resolve')
ADAPTERS = frozenset(('qwen', 'shapecast', 'bambu'))
_PLATFORMS = ('windows', 'linux', 'other')
_ARCH = ('x86_64', 'arm64', 'other')
_GPU = ('nvidia', 'amd', 'intel', 'other', 'unknown')


def _enum(value, choices):
    return value if value in choices else choices[-1]


def _number(value, cap, minimum=1):
    return value if type(value) is int and minimum <= value <= cap else None


def sanitize(raw):
    """Rebuild a report from safe fields, discarding worker-supplied permissions."""
    if not isinstance(raw, dict) or not isinstance(raw.get('tools'), dict):
        return None
    total = _number(raw.get('vramMiB'), 1048576)
    clean = dict(platform=_enum(raw.get('platform'), _PLATFORMS),
                 arch=_enum(raw.get('arch'), _ARCH),
                 cpuThreads=_number(raw.get('cpuThreads'), 4096),
                 ramMiB=_number(raw.get('ramMiB'), 2**26),
                 gpu=_enum(raw.get('gpu'), _GPU), vramMiB=total,
                 freeVramMiB=_number(raw.get('freeVramMiB'), total, 0) if total else None,
                 tools={})
    for name in TOOLS:
        item = raw['tools'].get(name)
        if not isinstance(item, dict):
            continue
        detected = item.get('detected') is True
        clean['tools'][name] = {
            'detected': detected,
            'compatible': detected and name in ADAPTERS and item.get('compatible') is True,
        }
    return clean


def describe(raw, shared=(), ready=(), *, online=True, busy=False):
    """Annotate local adapter checks with independently established live state."""
    data = sanitize(raw)
    if data is None:
        return None
    if not online:
        data['freeVramMiB'] = None
    for name in TOOLS:
        live = name in ADAPTERS and name in ready and online
        cap = data['tools'].setdefault(name, dict(detected=False, compatible=False))
        if live:
            cap.update(detected=True, compatible=True)
        cap['shared'] = name in ADAPTERS and name in shared
        cap['available'] = bool(live and cap['shared'] and not busy)
    return data


def _ram():
    if os.name == 'nt':
        mem = (ctypes.c_ulonglong * 8)()
        mem[0] = ctypes.sizeof(mem)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return mem[1] // 1048576
    elif hasattr(os, 'sysconf'):
        pages = os.sysconf('SC_PHYS_PAGES')
        size = os.sysconf('SC_PAGE_SIZE')
        if pages > 0 and size > 0:
            return pages * size // 1048576


def _windows_vendor():
    # The only strings leaving this function are four fixed vendor categories.
    from ctypes import wintypes as w

    class Display(ctypes.Structure):
        _fields_ = [('size', w.DWORD), ('name', w.WCHAR * 32),
                    ('desc', w.WCHAR * 128), ('flags', w.DWORD),
                    ('id', w.WCHAR * 128), ('key', w.WCHAR * 128)]

    for i in range(16):
        item = Display()
        item.size = ctypes.sizeof(item)
        if not ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(item), 0):
            break
        for vid, name in [('10DE', 'nvidia'), ('1002', 'amd'), ('8086', 'intel')]:
            if 'VEN_' + vid in item.id.upper():
                return name
    return 'unknown'


def _linux_gpu():
    devices = []
    for index in range(8):
        dev = Path('/sys/class/drm') / ('card' + str(index)) / 'device'
        try:
            vendor = (dev/'vendor').read_text('ascii').strip().lower()
        except (OSError, ValueError):
            continue
        devices.append((dev, {'0x1002': 'amd', '0x8086': 'intel',
                               '0x10de': 'nvidia'}.get(vendor, 'other')))
    if len(devices) != 1:   # Never aggregate memory from multiple GPUs.
        return 'unknown', None, None
    dev, name = devices[0]
    if name == 'amd':
        try:
            total, used = (int((dev/('mem_info_vram_' + key)).read_text('ascii'))
                           for key in ('total', 'used'))
            if 0 <= used <= total and total > 0:
                return name, total // 1048576, (total - used) // 1048576
        except (OSError, ValueError):
            pass
    return name, None, None


def _gpu():
    # Reuse the existing fixed NVIDIA query. No process list, shell or user commands.
    try:
        from vram import nvidia
        m = nvidia()
        return 'nvidia', m['totalMiB'], m['freeMiB']
    except Exception:
        if os.name == 'nt':
            return _windows_vendor(), None, None
        if sys.platform.startswith('linux'):
            return _linux_gpu()
        return 'unknown', None, None


def _local_file(path):
    try:
        return path.is_absolute() and not str(path).startswith('\\\\') and path.is_file()
    except (OSError, ValueError):
        return False


def _installs():
    # Presence only. Never read profiles, keys, arbitrary directories or file contents.
    if os.name == 'nt':
        base = Path(os.environ.get('ProgramFiles', ''))
        local = Path(os.environ.get('LOCALAPPDATA', ''))
        candidates = {
            'shapecast': [local/'Shapecast/core-runtime/python/python.exe', base/'Shapecast/Shapecast.exe'],
            'ollama': [local/'Programs/Ollama/ollama.exe', base/'Ollama/ollama.exe'],
            'bambu': [base/'Bambu Studio/bambu-studio.exe'],
            'orca': [base/'OrcaSlicer/orca-slicer.exe'],
            'resolve': [base/'Blackmagic Design/DaVinci Resolve/Resolve.exe'],
        }
    elif sys.platform.startswith('linux'):
        candidates = {
            'ollama': [Path('/usr/bin/ollama'), Path('/usr/local/bin/ollama')],
            'bambu': [Path('/usr/bin/bambu-studio'), Path('/opt/bambu-studio/bambu-studio')],
            'orca': [Path('/usr/bin/orca-slicer'), Path('/opt/OrcaSlicer/orca-slicer')],
            'resolve': [Path('/opt/resolve/bin/resolve')],
        }
    else:
        return set()
    return {tool for tool, paths in candidates.items() if any(_local_file(path) for path in paths)}


def _qwen():
    from vram import read_json
    data = read_json(11434, '/api/tags')
    models = data.get('models') if isinstance(data, dict) else None
    if not isinstance(models, list):
        return set()
    if any(isinstance(m, dict) and m.get('name') == 'qwen3:4b' for m in models):
        return {'ollama', 'qwen'}
    return {'ollama'}


def _studio():
    if os.name == 'nt':
        from bambu_slice import detect
        return detect().get('ready') is True
    return False


def _attempt(fn, fallback):
    try:
        return fn()
    except Exception:
        # Never put paths, driver output or raw provider errors into a report.
        return fallback


def discover():
    """Inspect fixed local locations and loopback. No authority to share or run tools."""
    gpu, total, free = _attempt(_gpu, ('unknown', None, None))
    names = _attempt(_installs, set())
    names.update(_attempt(_qwen, set()))
    compatible = names & {'qwen'}
    if _attempt(_studio, False):
        names.add('bambu')
        compatible.add('bambu')
    return sanitize(dict(
        platform='windows' if os.name == 'nt' else 'linux' if sys.platform.startswith('linux') else 'other',
        arch={'amd64':'x86_64', 'x86_64':'x86_64', 'aarch64':'arm64',
              'arm64':'arm64'}.get(platform.machine().lower(), 'other'),
        cpuThreads=os.cpu_count(), ramMiB=_attempt(_ram, None),
        gpu=gpu, vramMiB=total, freeVramMiB=free,
        tools={k:dict(detected=k in names, compatible=k in compatible) for k in TOOLS}))


class Cache:
    """One probe at a time. Snapshot reads and agent heartbeats never wait on it."""
    def __init__(self, probe=discover):
        self.probe = probe
        self.lock = threading.Lock()
        self.value = None
        self.expiry = 0
        self.next = 0
        self.running = False

    def _refresh(self):
        value = _attempt(self.probe, None)
        with self.lock:
            self.value = value
            self.running = False
            self.next = time.monotonic() + 60
            self.expiry = self.next + 15

    def get(self):
        now = time.monotonic()
        with self.lock:
            if now >= self.next and not self.running:
                self.running = True
                try:
                    threading.Thread(target=self._refresh, daemon=True, name='tool-discovery').start()
                except RuntimeError:
                    self.running = False
                    self.next = now + 60
            return self.value if now < self.expiry else None


class Permission:
    """Windows agent inventory sharing defaults off and is tied to the existing pairing."""
    def __init__(self, folder):
        self.pair = folder/'pair.dpapi'
        self.flag = folder/'share-inventory'
        self.cache = Cache()

    def _id(self):
        import hashlib
        raw = self.pair.read_bytes()
        if not raw:
            raise ValueError('Missing local pairing.')
        return hashlib.sha256(raw).hexdigest().encode('ascii')

    def enabled(self):
        try:
            return self.flag.read_bytes() == self._id()
        except (OSError, ValueError):
            return False

    def set(self, enabled):
        if enabled:
            from maintenance import atomic
            atomic(self.flag, self._id())
        else:
            self.flag.unlink(missing_ok=True)

    def report(self):
        return self.cache.get() if self.enabled() else None


def worker_inventory(client, now, revision):
    """Cached data expires with its device. Do not promote a report into a capability."""
    if client.sampled is None or now - client.sampled >= 15:
        return None
    if now - getattr(client, 'inventory_at', client.sampled) >= 15:
        return None
    raw = getattr(client, 'inventory', None)
    studio = getattr(client, 'studio', {})
    shared = set() if (getattr(client,'agent',None) or {}).get('mode')=='telemetry' else {'qwen'}
    if getattr(client,'grants',None) is not None and 'qwen' not in client.grants:shared.discard('qwen')
    ready = set()
    if client.ready:
        ready.add('qwen')
    if studio:
        shared.add('bambu')
        if studio.get('ready') is True and (not revision or getattr(client,'revision',None)==revision):
            ready.add('bambu')
    blocked = bool(client.pending or client.slicing)
    return describe(raw, shared, ready, busy=blocked)


def host_probe(cloud, nid):
    """Only check the configured local node. Do not contact network or SSH workers."""
    value = discover()
    worker = cloud.clients[nid]
    caps = set()
    with cloud._gate:
        if (cloud.stop.is_set() or nid in cloud._busy or
                any(r['nodeId'] == nid for r in cloud.store.reservations())):
            return value, caps
    lock = cloud.node_locks[nid]
    if lock.acquire(blocking=False):
        try:
            if not cloud.stop.is_set():
                reply = worker.call('health')
                caps = {key for key, cap in reply['capabilities'].items()
                        if key in ('qwen', 'shapecast') and cap.get('ready') is True}
                if 'shapecast' in caps and worker.call('capacity').get('available') is not True:
                    caps.clear()
        except Exception:
            caps.clear()
        finally:
            lock.release()
    return value, caps


def include_host(snapshot, probes):
    """Host inventory is available only in a private, authenticated managed session."""
    studio = snapshot.get('slicing') or {}
    for spec in snapshot['nodes']:
        nid = spec['id']
        if spec.get('transport') != 'local' or nid not in probes:
            continue
        result = probes[nid].get()
        if not result:
            continue
        value, caps = result
        approved = set(spec.get('capabilities', ())) & {'qwen', 'shapecast'}
        ready = caps & approved
        if studio.get('studioHost') is True:
            approved.add('bambu')
            if (studio.get('localStudio') or {}).get('ready') is True:
                ready.add('bambu')
        busy = any(r.get('nodeId') == nid for r in snapshot.get('reservations', []))
        for w in snapshot.get('workflows', []):
            if any(t.get('nodeId') == nid and t.get('state') == 'running'
                   for t in w.get('tasks', {}).values()):
                busy = True
        snapshot['devices'][nid]['inventory'] = describe(value, approved, ready, busy=busy)


def fixture(name):
    """Synthetic reports for simulations only. No live probe loads this data."""
    system, arch, count, ram, gpu, total, free, detected, shared = {
        'workstation': ('windows','x86_64',12,32768,'nvidia',8192,5632,
                   {'ollama','qwen','shapecast','resolve'}, {'qwen','shapecast'}),
        'laptop': ('windows','x86_64',8,16384,'intel',None,None,
                   {'ollama','qwen','bambu','orca'}, {'qwen','bambu'}),
        'pi': ('linux','arm64',4,1843,'other',None,None,set(),set()),
        'bc250': ('linux','x86_64',6,15360,'amd',None,None,{'ollama','qwen'},set()),
    }[name]
    return describe(dict(platform=system, arch=arch, cpuThreads=count, ramMiB=ram,
                         gpu=gpu, vramMiB=total, freeVramMiB=free,
                         tools={k:dict(detected=k in detected,compatible=k in shared) for k in TOOLS}),
                    shared, shared)
