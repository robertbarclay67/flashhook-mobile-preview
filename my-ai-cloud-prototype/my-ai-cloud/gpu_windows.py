"""On-demand, host-only Windows GPU accounting and narrowly scoped app release.

Only the executable basename and estimated MiB are intended for display. Keep
the identity and allowlist key on the coordinator. No file names, command lines,
window captions, coordinates, or arguments come from a phone.
"""
import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


# Trusted locations relative to Windows' Program Files known folder. Never
# discover executable paths via PATH, a shortcut, or saved command arguments.
_APPS = {
    'bambu': ('Bambu Studio', 'bambu-studio.exe'),
    'vlc': ('VideoLAN/VLC', 'vlc.exe'),
}
_LABEL = {'bambu':'Bambu Studio', 'vlc':'VLC media player'}
_KEYS = {entry[1]: key for key, entry in _APPS.items()}
_ANCHOR = re.compile(r'([1-9][0-9]{0,18})\.([1-9][0-9]{0,9})\.([a-f0-9]{64})')


def _require(ok):
    if not ok:
        raise RuntimeError('Windows could not verify this app on the signed-in desktop.')


def _totals(samples):
    # Multiple adapter instances can belong to one process. Never aggregate
    # across apps to estimate how much VRAM a close will actually release.
    totals = {}
    for label, value in samples:
        found = re.match(r'pid_(\d{1,10})_luid_', label or '', re.I)
        if found and math.isfinite(value) and value > 0:
            pid = int(found[1])
            if 0 < pid < 2**32:
                totals[pid] = totals.get(pid, 0) + value
    return {pid: max(1, round(n / 1048576)) for pid, n in totals.items()}


def _usage():
    # Use the same localized Windows PDH handling as the GPU activity graph.
    from telemetry import Item
    pdh = c.windll.pdh
    query, counter = c.c_void_p(), c.c_void_p()
    _require(not pdh.PdhOpenQueryW(None, 0, c.byref(query)))
    try:
        path = r'\GPU Process Memory(*)\Dedicated Usage'
        if pdh.PdhAddCounterW(query, path, 0, c.byref(counter)):
            _require(not pdh.PdhAddEnglishCounterW(query, path, 0, c.byref(counter)))
        _require(not pdh.PdhCollectQueryData(query))
        size, count = w.DWORD(), w.DWORD()
        # PDH_FMT_DOUBLE | PDH_FMT_NOSCALE preserves bytes for the MiB conversion.
        args = counter, 0x0200 | 0x1000, c.byref(size), c.byref(count)
        pdh.PdhGetFormattedCounterArrayW(*args, None)
        _require(0 < size.value <= 8*1024*1024)
        buf = c.create_string_buffer(size.value)
        _require(not pdh.PdhGetFormattedCounterArrayW(*args, buf))
        _require(count.value * c.sizeof(Item) <= len(buf))
        items = c.cast(buf, c.POINTER(Item))
        return _totals((items[i].name, items[i].data.value) for i in range(count.value)
                       if items[i].data.status in (0, 1))
    finally:
        pdh.PdhCloseQuery(query)


class _Entry(c.Structure):
    _fields_ = [('size', w.DWORD), ('refs', w.DWORD), ('pid', w.DWORD),
                ('heap', c.c_size_t), ('module', w.DWORD), ('threads', w.DWORD),
                ('parent', w.DWORD), ('priority', w.LONG), ('flags', w.DWORD),
                ('exe', w.WCHAR * 260)]


def _processes():
    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    handle = w.HANDLE(k.CreateToolhelp32Snapshot(2, 0))
    _require(handle.value not in (None, w.HANDLE(-1).value))
    try:
        entry = _Entry()
        entry.size = c.sizeof(entry)
        _require(k.Process32FirstW(handle, c.byref(entry)))
        names = {}
        while True:
            names[entry.pid] = entry.exe
            if not k.Process32NextW(handle, c.byref(entry)):
                _require(c.get_last_error() == 18)  # ERROR_NO_MORE_FILES
                return names
    finally:
        k.CloseHandle(handle)


@contextmanager
def _handle(pid):
    k = c.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = w.HANDLE
    handle = w.HANDLE(k.OpenProcess(0x1000, False, pid))  # QUERY_LIMITED_INFORMATION only
    if not handle:
        if c.get_last_error() == 87:
            raise ProcessLookupError()
        raise PermissionError()
    try:
        yield handle
    finally:
        k.CloseHandle(handle)


def _sid(handle):
    a = c.windll.advapi32
    token = w.HANDLE()
    _require(a.OpenProcessToken(handle, 8, c.byref(token)))
    try:
        n = w.DWORD()
        a.GetTokenInformation(token, 1, None, 0, c.byref(n))
        _require(0 < n.value <= 65536)
        buf = c.create_string_buffer(n.value)
        _require(a.GetTokenInformation(token, 1, buf, len(buf), c.byref(n)))
        sid = c.c_void_p.from_buffer(buf)
        _require(sid and a.IsValidSid(sid))
        return c.string_at(sid, a.GetLengthSid(sid))
    finally:
        c.windll.kernel32.CloseHandle(token)


def _session(pid):
    session = w.DWORD()
    _require(c.windll.kernel32.ProcessIdToSessionId(pid, c.byref(session)))
    return session.value


def _started(handle):
    creation, exit_time, kernel, user = (c.c_uint64() for _ in range(4))
    _require(c.windll.kernel32.GetProcessTimes(handle, c.byref(creation), c.byref(exit_time),
                                               c.byref(kernel), c.byref(user)))
    # GetProcessTimes leaves exit_time undefined for a live process.
    code = w.DWORD()
    _require(c.windll.kernel32.GetExitCodeProcess(handle, c.byref(code)))
    if code.value != 259:  # STILL_ACTIVE
        raise ProcessLookupError()
    return creation.value


def _executable(app):
    buf = c.create_unicode_buffer(260)
    _require(c.windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, buf) == 0)
    base = Path(buf.value)
    target = base.joinpath(*_APPS[app])
    _require(base.is_absolute() and target.is_file() and target.resolve(strict=True) == target)
    for p in (target, *target.parents):
        _require(not p.stat().st_file_attributes & 0x400)  # reject reparse points
    return target


def _identity(pid, app, started, session, path):
    # Bind approval to the process, Windows account, login session and file.
    s = path.stat()
    uid = _sid(w.HANDLE(-1))
    facts = [pid, app, started, session, str(path).casefold(), s.st_dev, s.st_ino,
             s.st_size, s.st_mtime_ns]
    digest = hashlib.sha256(uid + json.dumps(facts).encode()).hexdigest()
    return f'{started}.{session}.{digest}'


def _verify(pid, app, handle):
    session = _session(pid)
    _require(session and session != 0xffffffff and _sid(handle) == _sid(w.HANDLE(-1)))
    path = _executable(app)
    buf = c.create_unicode_buffer(32768)
    n = w.DWORD(len(buf))
    _require(c.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, c.byref(n)))
    _require(Path(buf.value) == path)
    return _identity(pid, app, _started(handle), session, path)


def _options_ok():
    # Bambu Studio for Windows can append a checksum line to the JSON.
    # A remembered answer may bypass the save dialog. Never change a setting.
    try:
        path = Path(os.environ['APPDATA'])/'BambuStudio'/'BambuStudio.conf'
        with path.open('rb') as f:
            raw = f.read(4194305)
        _require(len(raw) <= 4194304)
        cfg, _ = json.JSONDecoder().raw_decode(raw.decode('utf-8-sig').lstrip())
        app = cfg['app']
        return isinstance(app, dict) and bool(app) and all(
            app.get(key, '') == '' for key in ('save_project_choise', 'save_preset_choise'))
    except (KeyError, ValueError, RuntimeError, OSError, TypeError):
        return False


def _clean(app, title):
    if app == 'vlc':
        return title == 'VLC media player'
    if app == 'bambu':
        project = re.fullmatch(r'([^*]{1,480}) - Bambu ?Studio', title)
        return bool(project and project[1].strip().lower() not in ('', 'untitled', 'new project')
                    and _options_ok())
    return False


def _window(pid, app):
    # Require exactly one visible top-level window. Ignore neither disabled
    # owners nor modal windows. Any save prompt remains with the desktop user.
    u = c.windll.user32
    found = []
    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def collect(hwnd, _):
        owner = w.DWORD()
        if (u.IsWindowVisible(w.HWND(hwnd)) and
            u.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(owner)) and owner.value == pid):
            found.append(hwnd)
        return True
    _require(u.EnumWindows(collect, 0) and len(found) == 1)
    hwnd = w.HWND(found[0])
    _require(u.IsWindowEnabled(hwnd) and not u.IsHungAppWindow(hwnd) and not u.GetWindow(hwnd, 4))
    buf = c.create_unicode_buffer(512)
    _require(0 < u.GetWindowTextW(hwnd, buf, len(buf)) < 511 and _clean(app, buf.value))
    return hwnd


def _check(row):
    _require(type(row.get('pid')) is int and 0 < row['pid'] < 2**32 and row.get('app') in _APPS)
    match = _ANCHOR.fullmatch(row.get('identity') or '')
    _require(match)
    return int(match[1]), int(match[2])


def _close(row, expires):
    pid, app = row['pid'], row['app']
    with _handle(pid) as h:
        _require(_verify(pid, app, h) == row['identity'])
        hwnd = _window(pid, app)
        owner = w.DWORD()
        u = c.windll.user32
        _require(u.GetWindowThreadProcessId(hwnd, c.byref(owner)) and owner.value == pid)
        _require(time.time() < expires and _started(h) == _check(row)[0])
        if u.PostMessageW(hwnd, 0x0010, 0, 0):  # one WM_CLOSE; no kill or dialog response
            return 'pending'
        return 'skipped'


def _instances(app, session):
    current = []
    for pid, name in _processes().items():
        if name.lower() == _APPS[app][1] and _session(pid) == session:
            with _handle(pid) as h:
                current.append(_verify(pid, app, h))
    return sorted(current)


def _reopen(row, expires, previous):
    started, session = _check(row)
    app = row['app']
    path = _executable(app)
    _require(_identity(row['pid'], app, started, session, path) == row['identity'])
    current = _instances(app, session)
    if current != sorted(previous):
        return 'already' if current else 'manual'
    _require(time.time() < expires)
    # Start a fresh window only, never replay old arguments or document paths.
    p = subprocess.Popen([str(path)], cwd=path.parent, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if p.poll() is not None:
        return 'manual'
    with _handle(p.pid) as h:
        created = _verify(p.pid, app, h)
    time.sleep(1)
    if p.poll() is not None or _instances(app, session) != sorted([*previous, created]):
        return 'manual'
    return 'reopened', created


def _perform(action, row, expires, previous):
    _require(0 < expires - time.time() <= 20)
    _require(_check(row)[1] == _session(os.getpid()))
    _require(not c.windll.shell32.IsUserAnAdmin())
    if action == 'close':
        try:
            return _close(row, expires)
        except (OSError, RuntimeError):
            # _close returns immediately on PostMessage. A validation
            # failure here therefore means no message was sent.
            return 'skipped'
    _require(action == 'reopen')
    return _reopen(row, expires, previous)


# An SSH-launched coordinator can't see desktop windows. Start a single, fixed
# operation under this same user's *existing* interactive token. A one-use
# ticket and short deadline also guard against delayed or repeated starts.
# No triggers, saved password, elevation, or permanent helper.
_TASK = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$q = [Console]::In.ReadToEnd() | ConvertFrom-Json
$owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $q.exe -Argument $q.args
$user = New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $q.name -Action $action -Principal $user -Settings $settings | Out-Null
try {
    Start-ScheduledTask -TaskName $q.name
    for ($i = 0; $i -lt 125; $i++) {
        if (Test-Path -LiteralPath $q.result -PathType Leaf) { break }
        Start-Sleep -Milliseconds 150
    }
} finally {
    Unregister-ScheduledTask -TaskName $q.name -Confirm:$false
}
"""


def _desktop_task(action, row, previous):
    expires = time.time() + 15
    if _session(os.getpid()) == _check(row)[1] and not c.windll.shell32.IsUserAnAdmin():
        return _perform(action, row, expires, previous)
    # The temporary folder contains only a host-side identity and result code.
    # No Python or other executable is written to the temporary directory.
    import secrets
    key = secrets.token_hex(16)
    root = Path(os.environ['LOCALAPPDATA'])
    with tempfile.TemporaryDirectory(prefix='CloudGPU-', dir=root) as folder:
        tmp = Path(folder)
        target = tmp/'done'
        operation = {k: row[k] for k in ('pid', 'app', 'identity')}
        ticket = tmp/key
        ticket.write_text(json.dumps([action, operation, expires, previous]), encoding='ascii')
        exe = Path(sys.executable)
        if exe.with_name('pythonw.exe').is_file():
            exe = exe.with_name('pythonw.exe')
        args = subprocess.list2cmdline(['-I','-B',str(Path(__file__).resolve()),tmp.name,key])
        job = dict(name='CloudGPU-'+key,exe=str(exe),args=args,result=str(target))
        system = c.create_unicode_buffer(260)
        _require(0 < c.windll.kernel32.GetSystemDirectoryW(system, len(system)) < len(system))
        ps = Path(system.value)/'WindowsPowerShell/v1.0/powershell.exe'
        subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',_TASK],
                       input=json.dumps(job).encode('ascii'),capture_output=True,check=True,
                       timeout=32,creationflags=subprocess.CREATE_NO_WINDOW)
        _require(target.is_file())
        return json.loads(target.read_text(encoding='ascii'))


def _interactive(folder, key):
    _require(re.fullmatch('CloudGPU-[a-z0-9_]{8}', folder) and re.fullmatch('[0-9a-f]{32}', key))
    tmp = Path(os.environ['LOCALAPPDATA'])/folder
    ticket = tmp/key
    ticket.rename(tmp/'consumed')
    action, row, expires, previous = json.loads((tmp/'consumed').read_text(encoding='ascii'))
    result = 'skipped' if action == 'close' else 'manual'
    try:
        result = _perform(action, row, expires, previous)
    finally:
        (tmp/'result').write_text(json.dumps(result), encoding='ascii')
        (tmp/'result').rename(tmp/'done')


class Desktop:
    def __init__(self):
        self._opened = {}

    def scan(self):
        _require(os.name == 'nt')
        usage = _usage()
        names = _processes()
        rows = []
        for pid, mib in sorted(usage.items(), key=lambda pair: -pair[1]):
            if pid not in names:
                continue
            name = names[pid]
            app = _KEYS.get(name.lower())
            label = _LABEL.get(app) or re.sub(r'[^\w .()+-]', '', Path(name).stem)[:64] or 'Other'
            row = dict(pid=pid, usedMiB=mib, name=label, identity='', app=None,
                       reason='Read only. System and unapproved apps are protected.')
            if app:
                try:
                    with _handle(pid) as h:
                        identity = _verify(pid, app, h)
                    if app == 'bambu' and not _options_ok():
                        row['reason'] = 'Check Bambu Studio save preferences on the host.'
                    else:
                        row.update(identity=identity, app=app, reason='')
                except (OSError, RuntimeError):
                    row['reason'] = 'Could not verify installation or desktop owner.'
            rows.append(row)
        return rows

    def alive(self, row):
        started, session = _check(row)
        try:
            with _handle(row['pid']) as h:
                return _started(h) == started and _session(row['pid']) == session
        except ProcessLookupError:
            return False  # Reused PID is no longer our approved instance.

    def close(self, row):
        _check(row)
        if not self.alive(row):
            return 'skipped'
        result = _desktop_task('close', row, [])
        if result != 'pending':
            return 'skipped'
        for _ in range(8):
            if not self.alive(row):
                return 'closed'
            time.sleep(.15)
        return 'pending'

    def reopen(self, row, *, allowed=0):
        session = _check(row)[1]
        key = (session, row['app'])
        previous = self._opened.get(key, []) if allowed else []
        if len(previous) != allowed:
            return 'manual'
        result = _desktop_task('reopen', row, previous)
        if result == 'already':
            return 'already'
        if (isinstance(result, (list, tuple)) and len(result) == 2 and result[0] == 'reopened'
                and isinstance(result[1], str) and _ANCHOR.fullmatch(result[1])):
            self._opened[key] = [*previous, result[1]]
            return 'reopened'
        return 'manual'


if __name__ == '__main__':
    _interactive(*sys.argv[1:])
