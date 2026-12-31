"""Per-user Windows startup and explicit, pairing-bound sharing preferences."""
import hashlib
import json
from pathlib import Path
import sys
from maintenance import atomic

VERSION = '0.5.2'
ENTRY = 'My AI Cloud Agent'
RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'


class LoginEntry:
    """One visible Startup Apps entry, installed only from the local checkbox."""
    def __init__(self, home, registry=None, executable=None):
        self.home = home
        self.entry = home/'MyAICloudAgent.pyw'
        self.python = Path(executable or sys.executable).with_name('pythonw.exe')
        if registry is None and sys.platform == 'win32':
            import winreg as registry
        self.registry = registry

    def command(self):
        command = f'"{self.python}" -I -B "{self.entry}" --sign-in'
        if (len(command.encode('utf-16-le')) > 520 or
                any(not p.is_absolute() or str(p).startswith('\\\\') or '"' in str(p)
                    for p in (self.python, self.entry))):
            raise ValueError('Invalid sign-in path')
        return command

    def _owned(self):
        reg = self.registry
        if reg is None:
            return False
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN, 0, reg.KEY_QUERY_VALUE) as key:
                value, kind = reg.QueryValueEx(key, ENTRY)
        except FileNotFoundError:
            return False
        if kind != reg.REG_SZ or value != self.command():
            raise ValueError('Different registration')
        return True

    def enabled(self):
        return self._owned() and self.entry.is_file() and self.python.is_file()

    def set(self, enabled):
        reg = self.registry
        if reg is None:
            raise ValueError('Windows sign-in required')
        owned = self._owned()
        if not enabled:
            if owned:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN, 0, reg.KEY_SET_VALUE) as key:
                    reg.DeleteValue(key, ENTRY)
            return
        command = self.command()
        if not self.python.is_file() or not (self.home/'worker.json').is_file():
            raise ValueError('Managed installation and pythonw required')
        source = Path(__file__).with_name('agent_boot.py').read_bytes()
        if self.entry.is_symlink() or (self.entry.exists() and self.entry.read_bytes() != source):
            raise ValueError('Different startup file')
        if not self.entry.exists():
            atomic(self.entry, source)
        with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, RUN, 0, reg.KEY_SET_VALUE) as key:
            reg.SetValueEx(key, ENTRY, 0, reg.REG_SZ, command)


class Preferences:
    """No decryption here. A replacement pairing starts with sharing off."""
    def __init__(self, home):
        self.path = home/'agent-settings.json'
        self.credential = home/'pair.dpapi'
        self.resume = False
        self.paused = False
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_bytes())
                if isinstance(saved,dict) and saved.get('pair') == self.identity():
                    self.resume = saved.get('resume') is True
                    self.paused = saved.get('paused') is not False
                else:
                    self.paused = True
            except (OSError,ValueError):
                self.paused = True

    def identity(self):
        raw = self.credential.read_bytes()
        if not raw:
            raise ValueError('Pairing missing')
        return hashlib.sha256(raw).hexdigest()

    def save(self, *, resume=None, paused=None):
        settings = dict(pair=self.identity(), resume=self.resume if resume is None else resume,
                        paused=self.paused if paused is None else paused)
        atomic(self.path, json.dumps(settings).encode('ascii'))
        self.resume, self.paused = settings['resume'], settings['paused']

    def should_connect(self, updating):
        return self.credential.is_file() and not self.paused and (self.resume or updating)

    def forget(self):
        self.path.unlink(missing_ok=True)
        self.resume = self.paused = False
