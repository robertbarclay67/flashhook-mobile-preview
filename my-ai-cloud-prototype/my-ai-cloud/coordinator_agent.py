"""Read-only health of the host's existing managed boot task.

The coordinator already runs as the local agent. Never create a second host
service or change a task while applying an OTA release.
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


# No executable, argument, or user name from the task is sent to a client.
# The short PowerShell program is constant. No paths are interpolated into it.
_QUERY = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$task = Get-ScheduledTask -TaskPath '\' -TaskName 'FlashHook My AI Cloud Managed'
if (@($task).Count -ne 1 -or @($task.Actions).Count -ne 1 -or @($task.Triggers).Count -ne 1) { exit 1 }
$account = [Security.Principal.WindowsIdentity]::GetCurrent()
$action = $task.Actions[0]
$trigger = $task.Triggers[0]
$owner = [string]$task.Principal.UserId
$result = @{
    owner = ($owner -in @($account.Name, $account.User.Value, $env:USERNAME))
    limited = ([string]$task.Principal.RunLevel -in @('Limited','0'))
    unattended = ([string]$task.Principal.LogonType -in @('Password','1'))
    boot = ($trigger.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger')
    taskEnabled = $task.Settings.Enabled
    triggerEnabled = $trigger.Enabled
    executable = $action.Execute
    arguments = $action.Arguments
    directory = $action.WorkingDirectory
}
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($result | ConvertTo-Json -Compress)))
"""


def _matches(home, task):
    if not all(task.get(k) is True for k in ('owner', 'limited', 'unattended', 'boot')):
        return False
    if Path(task['executable']) != Path(sys.executable):
        return False
    cwd = Path(task['directory'])
    if not cwd.is_absolute() or str(cwd).startswith('\\\\') or '..' in cwd.parts:
        return False
    args = task['arguments'].casefold()
    # Register-ManagedStartup.ps1 starts a stable launcher directly. Its path
    # may differ from the active release, but its --home must be ours.
    if args == f'"{cwd / "managed.py"}" --home "{home}"'.casefold():
        return (cwd / 'managed.py').is_file()

    # The boot wrapper uses a pinned launcher in a prior OTA release.
    if (home != Path(os.environ['LOCALAPPDATA']) / 'CloudRuntime027' / 'ota-management'
            or cwd != home.parent):
        return False
    wrapper = cwd / 'MyAICloudStartup-v1.py'
    anchor = cwd / 'MyAICloudStartup-v1.launcher'
    if not wrapper.is_file() or not anchor.is_file() or anchor.stat().st_size > 4096:
        return False
    pinned = Path(anchor.read_text(encoding='utf-8'))
    return (pinned.is_relative_to(home / 'releases') and '..' not in pinned.parts
            and pinned.name == 'my-ai-cloud'
            and args == f'-I -B -u "{wrapper}" --boot "{pinned}"'.casefold()
            and (pinned / 'managed.py').is_file() and (pinned / 'maintenance.py').is_file())


def _probe(home):
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not shell.is_absolute():
        return 'unverified'
    result = subprocess.run(
        [str(shell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _QUERY],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=12, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    task = json.loads(base64.b64decode(result.stdout.strip(), validate=True))
    if not _matches(home, task):
        return 'unverified'
    flags = task.get('taskEnabled'), task.get('triggerEnabled')
    if not all(isinstance(flag, bool) for flag in flags):
        return 'unverified'
    return 'registered' if all(flags) else 'disabled'


class CoordinatorAgent:
    """One background check per five minutes at most, even with many viewers."""
    def __init__(self, managed_dir):
        self.home = Path(managed_dir) if managed_dir is not None else None
        self._lock = threading.Lock()
        self._next = 0
        self._startup = 'unverified'

    def _refresh(self):
        try:
            status = _probe(self.home)
        except Exception:
            # Missing task, an unreadable definition, or a timeout cannot be
            # taken as evidence that the user deliberately disabled startup.
            status = 'unverified'
        with self._lock:
            self._startup = status
            self._next = time.monotonic() + 300

    def snapshot(self):
        with self._lock:
            if self.home is not None and sys.platform == 'win32' and time.monotonic() >= self._next:
                self._next = float('inf')
                try:
                    threading.Thread(target=self._refresh, daemon=True, name='boot-status').start()
                except RuntimeError:
                    self._startup = 'unverified'
                    self._next = time.monotonic() + 300
            return dict(version='0.5.6', managed=self.home is not None, startup=self._startup)
