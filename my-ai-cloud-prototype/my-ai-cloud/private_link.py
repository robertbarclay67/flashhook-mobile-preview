"""Local, advisory private-link status, independent of enrollment and routing.

Connected means the local Tailscale daemon reports control-plane connectivity.
It says nothing about reachability of a specific phone, worker or HTTPS service.
No discovery or network changes. Only the coarse state leaves the probe.
"""
import json
import os
from pathlib import Path
import subprocess
import threading
import time

_TTL = 15
_TIMEOUT = 2
_MAX_JSON = 2 * 1024 * 1024


def _executable():
    # Do not let a working directory or inherited PATH select an executable.
    if os.name == 'nt':
        folders = (os.environ.get('ProgramW6432'), os.environ.get('ProgramFiles'))
        candidates = (Path(folder) / 'Tailscale' / 'tailscale.exe'
                      for folder in folders if folder and Path(folder).is_absolute()
                      and not folder.startswith(('\\\\', '//')))
    else:
        candidates = (Path('/usr/bin/tailscale'), Path('/usr/local/bin/tailscale'))
    return next((str(path) for path in candidates if path.is_file()), None)


def _classify(status):
    if not isinstance(status, dict):
        return 'unknown'
    state = status.get('BackendState')
    if state in ('NeedsLogin', 'NeedsMachineAuth', 'Stopped'):
        return 'offline'
    if state == 'Starting':
        return 'checking'
    device = status.get('Self')
    if state != 'Running' or not isinstance(device, dict):
        return 'unknown'
    if device.get('Expired') is True or device.get('Online') is False:
        return 'offline'
    if device.get('Online') is True and device.get('Expired', False) is False:
        return 'connected'
    return 'unknown'


def _probe():
    executable = _executable()
    if not executable:
        return 'unknown'
    # Suppress all diagnostics, which may include a login URL or device identity.
    result = subprocess.run([executable, 'status', '--json', '--peers=false'],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, shell=False, timeout=_TIMEOUT,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or len(result.stdout) > _MAX_JSON:
        return 'unknown'
    return _classify(json.loads(result.stdout))


class _Cache:
    """At most one probe in flight. Never reuse an expired connected result."""

    def __init__(self, probe=_probe, clock=time.monotonic):
        self.probe = probe
        self.clock = clock
        self.lock = threading.Lock()
        self.state = 'unknown'
        self.until = float('-inf')
        self.started = None

    def _complete(self, state):
        with self.lock:
            self.state = state if state in ('offline', 'connected', 'checking') else 'unknown'
            self.until = self.clock() + _TTL
            self.started = None

    def _refresh(self):
        try:
            state = self.probe()
        except Exception:
            # A timeout, malformed JSON or unavailable CLI is inconclusive.
            # Never copy subprocess output or exception strings into a snapshot.
            state = 'unknown'
        self._complete(state)

    def get(self):
        with self.lock:
            now = self.clock()
            if now < self.until:
                return self.state
            if self.started is not None:
                return 'checking' if now - self.started < _TIMEOUT + 2 else 'unknown'
            self.started = now
        try:
            threading.Thread(target=self._refresh, name='private-link', daemon=True).start()
        except RuntimeError:
            self._complete('unknown')
            return 'unknown'
        return 'checking'


_cache = _Cache()


def snapshot():
    """Safe for a frequent UI refresh. Does no I/O on the caller's thread."""
    return {'transport': 'tailscale', 'state': _cache.get()}
