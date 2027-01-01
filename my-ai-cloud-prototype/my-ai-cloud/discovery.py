"""Local inventory for paired devices. Reports are advisory, never routing grants.

Only fixed adapters and bounded enum/number fields can cross the wire.
The cache does no work until the owner enables reports or opens the private host.
"""
import ctypes
import hardware
import os
from pathlib import Path
import platform
import sys
import threading
import time

TOOLS = ('ollama', 'qwen', 'shapecast', 'meshy', 'meshmixer', 'meshlab', 'blender',
         'freecad', 'openscad', 'bambu', 'orca', 'prusa', 'cura', 'resolve',
         'comfyui', 'ltxdesktop', 'wan2gp', 'pinokio', 'obs', 'ffmpeg', 'audacity',
         'reaper', 'lmms', 'whisper', 'piper', 'kdenlive', 'shotcut', 'gimp', 'krita', 'inkscape',
         'libreoffice', 'xtoolstudio', 'xcs', 'lightburn', 'cricut', 'kicad', 'arduino',
         'arduinocli', 'platformio', 'espidf')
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
    details = hardware.sanitize(raw.get('hardware'))
    if details: clean['hardware'] = details
    for name in TOOLS:
        item = raw['tools'].get(name)
        if not isinstance(item, dict):
            continue
        detected = item.get('detected') is True
        clean['tools'][name] = {
            'detected': detected,
            'compatible': detected and name in ADAPTERS and item.get('compatible') is True,
        }
        # Installation metadata is evidence only, not a grant or workflow result.
        from qualification import sanitize_evidence
        evidence = sanitize_evidence(item.get('versionEvidence')) if detected else None
        if evidence:
            clean['tools'][name]['versionEvidence'] = evidence
        if name == 'comfyui' and detected and item.get('localApi') is True:
            clean['tools'][name]['localApi'] = True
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
        if name not in data['tools'] and name not in shared and not live:
            continue  # Older agents did not report this tool; absence is not a negative scan.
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


def _installs(evidence=None):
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
            'meshmixer': [base/'Autodesk/Meshmixer/Meshmixer.exe', base/'Autodesk/Meshmixer/meshmixer.exe'],
            'meshlab': [base/'VCG/MeshLab/meshlab.exe', base/'MeshLab/meshlab.exe'],
            'openscad': [base/'OpenSCAD/openscad.exe'],
            'prusa': [base/'Prusa3D/PrusaSlicer/prusa-slicer.exe'],
            'meshy': [local/'Programs/Meshy/Meshy.exe', local/'Programs/Meshy Agent/Meshy Agent.exe'],

        }
        candidates.update({
            'comfyui': [local/'Programs/ComfyUI/ComfyUI.exe', local/'Programs/Comfy Desktop/Comfy Desktop.exe',
                        local/'Programs/@comfyorgcomfyui-electron/ComfyUI.exe'],
            'ltxdesktop': [local/'Programs/LTX Desktop/LTX Desktop.exe', local/'Programs/LTX-Desktop/LTX-Desktop.exe',
                           base/'LTX Desktop/LTX Desktop.exe'],
            'wan2gp': [local/'Programs/Wan2GP/Wan2GP.exe', local/'Programs/WanGP Manager/WanGPManager.exe'],
            'pinokio': [local/'Programs/Pinokio/Pinokio.exe', base/'Pinokio/Pinokio.exe'],
            'obs': [base/'obs-studio/bin/64bit/obs64.exe'],
            'ffmpeg': [base/'ffmpeg/bin/ffmpeg.exe', Path('C:/ffmpeg/bin/ffmpeg.exe'),
                       Path.home()/'scoop/apps/ffmpeg/current/bin/ffmpeg.exe'],
            'audacity': [base/'Audacity/Audacity.exe'],
            'reaper': [base/'REAPER (x64)/reaper.exe', base/'REAPER/reaper.exe'],
            'lmms': [base/'LMMS/lmms.exe'],
            'whisper': [base/'whisper.cpp/whisper-cli.exe', Path.home()/'whisper.cpp/build/bin/Release/whisper-cli.exe'],
            'piper': [base/'Piper/piper.exe', Path.home()/'piper/piper.exe'],
            'kdenlive': [base/'kdenlive/bin/kdenlive.exe'],
            'shotcut': [base/'Shotcut/shotcut.exe'],
            'gimp': [base/'GIMP 3/bin/gimp-3.0.exe', base/'GIMP 2/bin/gimp-2.10.exe'],
            'krita': [base/'Krita (x64)/bin/krita.exe'],
            'inkscape': [base/'Inkscape/bin/inkscape.exe'],
            'libreoffice': [base/'LibreOffice/program/soffice.exe'],
            'xtoolstudio': [base/'xTool Studio/xTool Studio.exe', local/'Programs/xTool Studio/xTool Studio.exe'],
            'xcs': [base/'xTool Creative Space/xTool Creative Space.exe',
                    local/'Programs/xTool Creative Space/xTool Creative Space.exe'],
            'lightburn': [base/'LightBurn/LightBurn.exe'],
            'cricut': [local/'Programs/Cricut Design Space/Cricut Design Space.exe',
                       Path.home()/'.cricut-design-space/Cricut Design Space.exe'],
            'arduino': [base/'Arduino IDE/Arduino IDE.exe', local/'Programs/Arduino IDE/Arduino IDE.exe'],
            'arduinocli': [base/'Arduino CLI/arduino-cli.exe', Path.home()/'bin/arduino-cli.exe'],
            'platformio': [Path.home()/'.platformio/penv/Scripts/platformio.exe'],
            'espidf': [Path('C:/Espressif/frameworks/esp-idf/tools/idf.py'), Path.home()/'esp/esp-idf/tools/idf.py'],

        })
    elif sys.platform.startswith('linux'):
        candidates = {
            'ollama': [Path('/usr/bin/ollama'), Path('/usr/local/bin/ollama')],
            'bambu': [Path('/usr/bin/bambu-studio'), Path('/opt/bambu-studio/bambu-studio')],
            'orca': [Path('/usr/bin/orca-slicer'), Path('/opt/OrcaSlicer/orca-slicer')],
            'resolve': [Path('/opt/resolve/bin/resolve')],
            'meshlab': [Path('/usr/bin/meshlab')],
            'blender': [Path('/usr/bin/blender'), Path('/opt/blender/blender')],
            'freecad': [Path('/usr/bin/freecad'), Path('/usr/bin/FreeCAD')],
            'openscad': [Path('/usr/bin/openscad')],
            'prusa': [Path('/usr/bin/prusa-slicer')],
            'cura': [Path('/usr/bin/cura')],

        }
        for tool, executable in [('comfyui','comfyui'),('ltxdesktop','ltx-desktop'),('pinokio','pinokio'),
                                 ('obs','obs'),('ffmpeg','ffmpeg'),('audacity','audacity'),('reaper','reaper'),
                                 ('lmms','lmms'),('whisper','whisper-cli'),('piper','piper'),
                                 ('kdenlive','kdenlive'),('shotcut','shotcut'),('gimp','gimp'),
                                 ('krita','krita'),('inkscape','inkscape'),('libreoffice','libreoffice'),
                                 ('lightburn','lightburn'),('kicad','kicad'),('arduino','arduino-ide'),
                                 ('arduinocli','arduino-cli'),('platformio','platformio')]:
            candidates[tool] = [Path('/usr/bin')/executable, Path('/usr/local/bin')/executable,
                                Path.home()/'.local/bin'/executable]
        candidates['ltxdesktop'].append(Path('/opt/LTX Desktop/ltx-desktop'))
        candidates['reaper'].append(Path('/opt/REAPER/reaper'))
        candidates['lightburn'].append(Path('/opt/LightBurn/LightBurn'))
        candidates['platformio'].append(Path.home()/'.platformio/penv/bin/platformio')
        candidates['espidf'] = [Path.home()/'esp/esp-idf/tools/idf.py', Path('/opt/esp/idf/tools/idf.py')]

        candidates['whisper'].append(Path.home()/'whisper.cpp/build/bin/whisper-cli')
    else:
        return set()
    found = {tool for tool, paths in candidates.items() if any(_local_file(path) for path in paths)}
    found.update(_attempt(_source_installs, set()))
    if os.name == 'nt':
        found.update(_attempt(lambda: _windows_installed(evidence), set()))
    if sys.platform.startswith('linux'):
        for tool, app in [('orca','com.orcaslicer.OrcaSlicer'), ('bambu','com.bambulab.BambuStudio'),
                          ('blender','org.blender.Blender'), ('meshlab','net.meshlab.MeshLab'),
                          ('freecad','org.freecad.FreeCAD'), ('openscad','org.openscad.OpenSCAD'),
                          ('prusa','com.prusa3d.PrusaSlicer'), ('cura','com.ultimaker.cura'),
                          ('obs','com.obsproject.Studio'), ('audacity','org.audacityteam.Audacity'),
                          ('kdenlive','org.kde.kdenlive'), ('shotcut','org.shotcut.Shotcut'),
                          ('gimp','org.gimp.GIMP'), ('krita','org.kde.krita'), ('inkscape','org.inkscape.Inkscape'),
                          ('lmms','io.lmms.LMMS'),('libreoffice','org.libreoffice.LibreOffice'),
                          ('kicad','org.kicad.KiCad'),('arduino','cc.arduino.IDE2')]:

            for base in (Path('/var/lib/flatpak/app'), Path.home()/'.local/share/flatpak/app'):
                if (base/app/'current/active').is_dir():
                    found.add(tool)
    return found


def _source_installs(home=None):
    """Known app source trees, including Pinokio recipes with installed checkout.
    Do not read recipe scripts, config, model files or arbitrary directory trees.
    A checkout proves presence only, not that a Python environment is ready.
    """
    from itertools import islice
    home = Path.home() if home is None else home
    roots = {tool: [] for tool in ('comfyui','wan2gp')}
    for base in (home, home/'Documents', home/'Downloads'):
        roots['comfyui'].extend([base/'ComfyUI', base/'ComfyUI_windows_portable/ComfyUI'])
        roots['wan2gp'].extend([base/'Wan2GP', base/'WanGP'])
    found = set()
    # Known default workspace; custom external roots may not be discovered.
    for api in (home/'pinokio/api',):
        try:
            for entry in islice(api.iterdir(), 256):
                if not entry.is_dir() or entry.is_symlink():
                    continue
                name = entry.name.lower().removesuffix('.git').removesuffix('.pinokio')
                if name in ('comfyui','comfy','comfyui-pinokio'):
                    roots['comfyui'].extend([entry,entry/'app',entry/'ComfyUI',entry/'app/ComfyUI'])
                if name in ('wan2gp','wan2gp-amd','wangp','wan2gp-pinokio'):
                    roots['wan2gp'].extend([entry,entry/'app',entry/'Wan2GP',entry/'app/Wan2GP'])
        except OSError:
            pass
    for root in roots['comfyui']:
        if _local_file(root/'main.py') and _local_file(root/'server.py') and (root/'comfy').is_dir():
            found.add('comfyui')
    for root in roots['wan2gp']:
        if _local_file(root/'wgp.py') and _local_file(root/'requirements.txt'):
            found.add('wan2gp')
    return found


def _comfy_api():
    """Identify the default loopback service from its documented system response.
    Never queue workflows, ask for model lists, follow redirects or export response data.
    """
    import http.client
    import json
    conn = http.client.HTTPConnection('127.0.0.1', 8188, timeout=1)
    try:
        conn.request('GET', '/system_stats')
        reply = conn.getresponse()
        if reply.status != 200 or reply.getheader('Content-Type','').split(';')[0] != 'application/json':
            return False
        raw = reply.read(65537)
        if len(raw) > 65536:
            return False
        data = json.loads(raw)
        return (isinstance(data,dict) and isinstance(data.get('system'),dict)
                and isinstance(data.get('devices'),list)
                and isinstance(data['system'].get('comfyui_version'),str))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def _windows_installed(evidence=None):
    """Uninstall registration is presence evidence only; never export raw registry data."""
    import winreg
    import re
    names = {'meshy': r'Meshy(?: AI| Agent(?: Desktop)?)?', 'meshmixer': r'(?:Autodesk )?Meshmixer',
             'meshlab':'MeshLab', 'blender':'Blender', 'freecad':'FreeCAD', 'openscad':'OpenSCAD',
             'prusa':'PrusaSlicer', 'cura':'(?:Ultimaker |UltiMaker )?Cura',
             'orca':'OrcaSlicer', 'bambu':'Bambu Studio', 'resolve':'DaVinci Resolve(?: Studio)?',
             'ollama':'Ollama','shapecast':'Shapecast',
             'comfyui':r'Comfy(?:UI| Desktop)', 'ltxdesktop':r'LTX[ -]?Desktop',
             'wan2gp':r'Wan(?:2GP(?: Desktop)?|GP Manager)', 'pinokio':'Pinokio',
             'obs':'OBS Studio', 'ffmpeg':'FFmpeg', 'audacity':'Audacity',
             'reaper':r'REAPER(?: \(x64\))?', 'lmms':'LMMS',
             'whisper':r'whisper(?:\.cpp)?', 'piper':'Piper TTS',
             'kdenlive':'Kdenlive','shotcut':'Shotcut', 'gimp':r'GIMP(?: [0-9.]+)?',
             'krita':'Krita','inkscape':'Inkscape',
             'libreoffice':'LibreOffice', 'xtoolstudio':'xTool Studio',
             'xcs':'xTool Creative Space', 'lightburn':'LightBurn','cricut':'Cricut Design Space',
             'kicad':'KiCad', 'arduino':r'Arduino(?: IDE)?', 'arduinocli':'Arduino CLI',
             'platformio':'PlatformIO', 'espidf':r'(?:Espressif )?ESP-IDF(?: Tools)?'}
    found = set()
    versions = {}
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
                                    0, winreg.KEY_READ|view) as key:
                    count = min(4096, winreg.QueryInfoKey(key)[0])
                    for i in range(count):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, i)) as entry:
                                value = winreg.QueryValueEx(entry,'DisplayName')[0]
                                if isinstance(value,str) and len(value) <= 200:
                                    matched = {k for k, pattern in names.items() if re.fullmatch(pattern+r'(?: v?\d[\w. -]*)?', value.strip(), re.I)}
                                    found.update(matched)
                                    if evidence is not None and matched:
                                        try:
                                            version = winreg.QueryValueEx(entry,'DisplayVersion')[0]
                                        except OSError:
                                            continue
                                        from qualification import sanitize_evidence
                                        record = sanitize_evidence(dict(version=version, source='windows-registry'))
                                        if record:
                                            for tool in matched:
                                                versions.setdefault(tool,set()).add(record['version'])
                        except OSError:
                            pass
            except OSError:
                pass
    if evidence is not None:
        # Several versions installed: don't blindly select one.
        for tool, values in versions.items():
            if len(values)==1:
                evidence[tool] = dict(version=next(iter(values)),source='windows-registry')
    return found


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
    evidence = {}
    names = _attempt(lambda: _installs(evidence), set())
    names.update(_attempt(_qwen, set()))
    comfy_live = _attempt(_comfy_api, False)
    if comfy_live: names.add('comfyui')
    from qualification import installed_versions
    evidence.update(_attempt(lambda: installed_versions(names), {}))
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
        hardware=_attempt(hardware.report, {}),
        tools={k:dict(detected=k in names, compatible=k in compatible,
                      localApi=(k == 'comfyui' and comfy_live), versionEvidence=evidence.get(k)) for k in TOOLS}))


class Cache:
    """One probe at a time. Snapshot reads and agent heartbeats never wait on it."""
    def __init__(self, probe=discover):
        self.probe = probe
        self.lock = threading.Lock()
        self.value = None
        self.expiry = 0
        self.next = 0
        self.running = False
        self.last_forced = None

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

    def refresh(self):
        """Rate-limited request; never wait on a probe or start a second one."""
        now=time.monotonic()
        with self.lock:
            if not self.running and (self.last_forced is None or now-self.last_forced>=10):
                self.last_forced=now
                self.next=0
        return self.get()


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

    def refresh(self):
        return self.cache.refresh() if self.enabled() else None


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
