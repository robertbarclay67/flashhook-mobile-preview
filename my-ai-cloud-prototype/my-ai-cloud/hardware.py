"""Read-only, bounded hardware snapshots. No elevated privileges or GPU changes."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

NUMBERS = {
    'physicalCores': (1, 4096), 'cpuMHz': (1, 20000),
    'cpuTempC': (-20, 150), 'gpuTempC': (-20, 150),
    'gpuBusyPercent': (0, 100), 'gpuPowerW': (0, 2000),
    'activeCUs': (1, 4096), 'cuWriteMode': (0, 4),
    'vramTotalMiB': (1, 1048576), 'vramUsedMiB': (0, 1048576),
    'gttTotalMiB': (1, 1048576), 'gttUsedMiB': (0, 1048576),
    'ramAvailableMiB': (0, 2**26), 'diskTotalMiB': (1, 2**36),
    'diskFreeMiB': (0, 2**36), 'uptimeSeconds': (0, 2**31),
    'sampledAt': (1, 2**40),
}
STRINGS = ('cpuModel', 'gpuModel', 'board', 'osRelease', 'kernel', 'gpuPciId')
_LABEL = re.compile(r'^[A-Za-z0-9 .,_()+:/\-®™]{1,120}$')


def sanitize(raw):
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, (low, high) in NUMBERS.items():
        value = raw.get(key)
        if type(value) is int and low <= value <= high:
            out[key] = value
    for key in STRINGS:
        value = raw.get(key)
        if isinstance(value, str) and _LABEL.fullmatch(value):
            out[key] = value
    for used, total in (('vramUsedMiB', 'vramTotalMiB'), ('gttUsedMiB', 'gttTotalMiB'),
                        ('diskFreeMiB', 'diskTotalMiB')):
        if used in out and (total not in out or out[used] > out[total]):
            out.pop(used)
    # A configured unlock mode is not evidence of active CUs.
    if raw.get('cuSource') == 'Vulkan' and 'activeCUs' in out:
        out['cuSource'] = 'Vulkan'
    else:
        out.pop('activeCUs', None)
    return out


def read(path):
    try:
        return Path(path).read_text(errors='replace')[:65536].strip().strip('\0')
    except OSError:
        return ''


def number(path, divisor=1):
    try:
        return round(int(read(path)) / divisor)
    except ValueError:
        return None


def single_gpu():
    devices = [p/'device' for p in Path('/sys/class/drm').glob('card[0-9]*')
               if re.fullmatch(r'card\d+', p.name) and read(p/'device/vendor')]
    return devices[0] if len(devices) == 1 else None


def linux_gpu_load():
    dev = single_gpu()
    return number(dev/'gpu_busy_percent') if dev else None


def command(args, timeout=4):
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, errors='replace', timeout=timeout, check=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return result.stdout[:2_000_000]
    except (OSError, subprocess.SubprocessError):
        return ''


def vulkan_report(text, vendor, device):
    # Match the physical GPU by PCI vendor/device and refuse ambiguous adapters.
    # vulkaninfo emits one VkPhysicalDeviceProperties block per GPU.
    blocks = re.split(r'(?m)^[ \t]*GPU\d+:[ \t]*$', text)
    matches = []
    for part in blocks[1:]:
        def field(name):
            m = re.search(r'(?m)^\s*' + name + r'\s*=\s*([^\r\n]+)', part)
            return m.group(1).strip() if m else ''
        try:
            if int(field('vendorID'), 0) != int(vendor, 0) or int(field('deviceID'), 0) != int(device, 0):
                continue
        except ValueError:
            continue
        item = {'gpuModel': field('deviceName')}
        cu = field('activeComputeUnitCount')
        if cu.isdigit():
            item.update(activeCUs=int(cu), cuSource='Vulkan')
        matches.append(item)
    return sanitize(matches[0]) if len(matches) == 1 else {}


_static_lock = threading.Lock()
_static_at = -1000
_static_value = {}


def static_probe():
    global _static_at, _static_value
    with _static_lock:
        if time.monotonic() - _static_at < 300:
            return dict(_static_value)
        out = {}
        if sys.platform.startswith('linux'):
            info = read('/proc/cpuinfo')
            m = re.search(r'(?m)^model name\s*:\s*(.+)$', info)
            if m:
                out['cpuModel'] = m.group(1).strip()
            board = read('/proc/device-tree/model')
            if board:
                out['board'] = board
            ids = set()
            for path in Path('/sys/devices/system/cpu').glob('cpu[0-9]*'):
                package, core = [read(path/'topology'/key) for key in ('physical_package_id','core_id')]
                if package.isdigit() and core.isdigit() and read(path/'online') != '0':
                    ids.add((package, core))
            if ids:
                out['physicalCores'] = len(ids)
            release = re.search(r'(?m)^PRETTY_NAME=(.*)$', read('/etc/os-release'))
            if release:
                out['osRelease'] = release.group(1).strip('"')
            out['kernel'] = os.uname().release
            dev = single_gpu()
            if dev:
                vendor, device = read(dev/'vendor'), read(dev/'device')
                if re.fullmatch(r'0x[0-9a-f]{4}', vendor) and re.fullmatch(r'0x[0-9a-f]{4}', device):
                    out['gpuPciId'] = vendor[2:] + ':' + device[2:]
                    if vendor == '0x1002' and Path('/usr/bin/vulkaninfo').is_file():
                        out.update(vulkan_report(command(['/usr/bin/vulkaninfo'], 8), vendor, device))
        elif os.name == 'nt':
            # Fixed CIM properties; no serials, usernames, paths or network calls.
            exe = Path(os.environ.get('SystemRoot', 'C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
            script = "$c=@(Get-CimInstance Win32_Processor);$v=@(Get-CimInstance Win32_VideoController);$o=Get-CimInstance Win32_OperatingSystem;[pscustomobject]@{cpuModel=$c[0].Name;physicalCores=($c|Measure-Object NumberOfCores -Sum).Sum;gpuModel=if($v.Count -eq 1){$v[0].Name}else{''};osRelease=$o.Caption;kernel=$o.Version}|ConvertTo-Json -Compress"
            try:
                data = json.loads(command([str(exe), '-NoProfile', '-NonInteractive', '-Command', script], 8))
                for key in ('cpuModel','gpuModel','osRelease','kernel'):
                    if isinstance(data.get(key), str):
                        out[key] = data[key].strip()
                if type(data.get('physicalCores')) in (float, int):
                    out['physicalCores'] = int(data['physicalCores'])
            except (ValueError, AttributeError, TypeError):
                pass
        _static_value = sanitize(out)
        _static_at = time.monotonic()
        return dict(_static_value)


def linux_dynamic():
    out = {}
    dev = single_gpu()
    if dev:
        for key, file in [('gpuBusyPercent','gpu_busy_percent'), ('vramTotalMiB','mem_info_vram_total'),
                          ('vramUsedMiB','mem_info_vram_used'), ('gttTotalMiB','mem_info_gtt_total'),
                          ('gttUsedMiB','mem_info_gtt_used')]:
            out[key] = number(dev/file, 1 if key == 'gpuBusyPercent' else 1048576)
        sensors = list((dev/'hwmon').glob('hwmon*'))
        if len(sensors) == 1:
            out['gpuTempC'] = number(sensors[0]/'temp1_input', 1000)
            out['gpuPowerW'] = number(sensors[0]/'power1_average', 1000000)
        if read(dev/'vendor') == '0x1002':
            out['cuWriteMode'] = number('/sys/module/amdgpu/parameters/bc250_cc_write_mode')
    temps = []
    for p in Path('/sys/class/hwmon').glob('hwmon*'):
        if read(p/'name') in ('k10temp','coretemp','cpu_thermal','soc_thermal','zenpower'):
            t = number(p/'temp1_input', 1000)
            if t is not None:
                temps.append(t)
    for p in Path('/sys/class/thermal').glob('thermal_zone*'):
        if read(p/'type') in ('cpu-thermal','cpu_thermal','x86_pkg_temp','soc_thermal'):
            t = number(p/'temp', 1000)
            if t is not None:
                temps.append(t)
    if temps:
        out['cpuTempC'] = max(temps)
    m = re.search(r'(?m)^MemAvailable:\s+(\d+) kB', read('/proc/meminfo'))
    if m: out['ramAvailableMiB'] = int(m.group(1))//1024
    try: out['uptimeSeconds'] = int(float(read('/proc/uptime').split()[0]))
    except (ValueError, IndexError): pass
    return out


def windows_dynamic():
    out = {}
    try:
        buf = (ctypes.c_ulonglong * 8)()
        buf[0] = ctypes.sizeof(buf)
        k = ctypes.windll.kernel32
        if k.GlobalMemoryStatusEx(ctypes.byref(buf)):
            out['ramAvailableMiB'] = buf[2]//1048576
        k.GetTickCount64.restype = ctypes.c_ulonglong
        out['uptimeSeconds'] = k.GetTickCount64()//1000
    except (AttributeError, OSError):
        pass
    paths = [Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/nvidia-smi.exe',
             Path(os.environ.get('ProgramFiles','C:/Program Files'))/'NVIDIA Corporation/NVSMI/nvidia-smi.exe']
    exe = next((p for p in paths if p.is_file()), None)
    if exe:
        lines = command([str(exe), '--query-gpu=name,temperature.gpu,power.draw,memory.total,memory.used',
                         '--format=csv,noheader,nounits']).splitlines()
        if len(lines) == 1:
            fields = lines[0].split(',')
            if len(fields) == 5:
                out['gpuModel'] = fields[0].strip()
                for key, value in zip(('gpuTempC','gpuPowerW','vramTotalMiB','vramUsedMiB'),fields[1:]):
                    try: out[key] = round(float(value))
                    except (ValueError, OverflowError): pass
    return out


def report():
    out = static_probe()
    out.update(windows_dynamic() if os.name == 'nt' else linux_dynamic() if sys.platform.startswith('linux') else {})
    try:
        disk = shutil.disk_usage(Path.home())
        out.update(diskTotalMiB=disk.total//1048576, diskFreeMiB=disk.free//1048576)
    except OSError: pass
    out['sampledAt'] = int(time.time())
    return sanitize(out)


def performance(raw):
    """Validated numeric Ollama counters only, never prompts or response content."""
    if not isinstance(raw, dict) or raw.get('operation') not in ('plan','write'):
        return None
    clean = {'operation': raw['operation']}
    for k, limit in [('sampledAt', 2**40), ('evalCount', 1000000), ('promptCount', 1000000),
                     ('evalNs', 86400*10**9), ('promptNs', 86400*10**9),
                     ('totalNs', 86400*10**9), ('loadNs', 86400*10**9)]:
        v = raw.get(k)
        if type(v) is int and 0 <= v <= limit:
            clean[k] = v
    if not clean.get('sampledAt') or not clean.get('totalNs') or not clean.get('evalCount') or not clean.get('evalNs'):
        return None
    return clean


def ollama_performance(reply, operation):
    return performance(dict(operation=operation, sampledAt=int(time.time()),
                            **{k:reply.get(v) for k,v in [('evalCount','eval_count'),
                                ('evalNs','eval_duration'),('promptCount','prompt_eval_count'),
                                ('promptNs','prompt_eval_duration'),('totalNs','total_duration'),
                                ('loadNs','load_duration')]}))
