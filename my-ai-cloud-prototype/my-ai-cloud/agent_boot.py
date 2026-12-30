"""User-launched Windows GUI bootstrap. No network access or tasks of its own.

The sign-in copy lives beside worker.json. Use the managed pointer to follow
OTA switches. Keep the console interpreter for subprocesses and update tests.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def launch(home, executable, *, login):
    if login:
        if not (home/'worker.json').is_file():
            raise ValueError('Missing managed worker')
        state = json.loads((home/'worker.json').read_bytes())
        package = Path(state['package'])
        if (not package.is_absolute() or str(package).startswith('\\\\')
                or not re.fullmatch('[0-9a-f]{40}', state['commit'])):
            raise ValueError('Invalid managed worker')
        app = package / 'my-ai-cloud'
        # A rollback to a pre-agent release must not enable unattended sharing.
        if not (app/'agent_boot.py').is_file():
            return
    else:
        app = Path(__file__).resolve().parent
    launcher = app/'worker_launcher.py'
    python = executable.with_name('python.exe')
    if not launcher.is_file() or not python.is_file():
        raise ValueError('Missing Python or launcher')
    env = dict(os.environ, FLASHHOOK_SIGNIN='1' if login else '0')
    return subprocess.Popen([str(python), '-E', '-s', '-B', str(launcher)], cwd=app, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=subprocess.CREATE_NO_WINDOW)


if __name__ == '__main__':
    try:
        child = launch(Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen', Path(sys.executable),
                       login=sys.argv[1:] == ['--sign-in'])
        if child is not None:
            try:
                if child.wait(timeout=10):
                    raise ValueError('Startup failed')
            except subprocess.TimeoutExpired:
                pass  # The managed launcher remains independent of the bootstrap.
    except (ValueError, TypeError, KeyError, OSError):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, 'Check the managed installation and Python. '
            'Your pairing was not reset.', 'My AI Cloud Agent could not start', 0x10)
