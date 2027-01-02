"""Local, advisory private-link status, independent of enrollment and routing.

Connected means the local Tailscale daemon reports control-plane connectivity.
It says nothing about reachability of a specific phone, worker or HTTPS service.
Periodic probe exposes only coarse state. Explicit PIN-approved discovery provides
a separate minimal peer list. No network configuration changes.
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


# Explicit owner-only discovery; never part of the frequent snapshot above.
# Reports only peer names, platform categories and Tailscale-assigned IPs.
# This is not identity verification, a host scan or proof of reachability.
import ipaddress
import re

_PEER_LIMIT = 64
_PEER_LOCK = threading.Lock()
_PEER_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\Z')
_PEER_OS = frozenset(('windows','linux','android','ios','macos','freebsd','tvOS'))
_TAILNET_V4 = ipaddress.ip_network('100.64.0.0/10')
_TAILNET_V6 = ipaddress.ip_network('fd7a:115c:a1e0::/48')


def _peer_address(values):
    if not isinstance(values,list):return None
    addresses=[]
    for value in values[:16]:
        if not isinstance(value,str) or len(value)>45 or '%' in value:continue
        try:
            ip=ipaddress.ip_address(value)
        except ValueError:
            continue
        if ip in _TAILNET_V4 or ip in _TAILNET_V6:
            addresses.append(ip)
    return str(min(addresses,key=lambda x:(x.version,int(x)))) if addresses else None


def _discovery_report(raw):
    state=_classify(raw)
    result=dict(state=state,peers=[],truncated=False)
    if state!='connected':return result
    peers=raw.get('Peer')
    if peers is None:peers={}
    if not isinstance(peers,dict) or len(peers)>512:
        return dict(state='unknown',peers=[],truncated=False)
    clean=[]
    for value in peers.values():
        if not isinstance(value,dict):continue
        name=value.get('HostName')
        if not isinstance(name,str) or not _PEER_NAME.fullmatch(name):continue
        address=_peer_address(value.get('TailscaleIPs'))
        if not address:continue
        platform=value.get('OS')
        if not isinstance(platform,str) or platform not in _PEER_OS:platform='other'
        online=value.get('Online')
        online=False if value.get('Expired') is True else online if type(online) is bool else None
        clean.append(dict(name=name,platform=platform,address=address,online=online))
    clean.sort(key=lambda p:(p['online'] is not True,p['name'].casefold(),p['address']))
    result.update(peers=clean[:_PEER_LIMIT],truncated=len(clean)>_PEER_LIMIT)
    return result


def discover():
    """One explicit bounded local daemon read. Never log or return raw JSON."""
    unknown=dict(state='unknown',peers=[],truncated=False)
    if not _PEER_LOCK.acquire(False):return dict(state='checking',peers=[],truncated=False)
    try:
        executable=_executable()
        if not executable:return unknown
        response=subprocess.run([executable,'status','--json'],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            shell=False,timeout=_TIMEOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if response.returncode or len(response.stdout)>_MAX_JSON:return unknown
        return _discovery_report(json.loads(response.stdout))
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return unknown
    finally:
        _PEER_LOCK.release()
