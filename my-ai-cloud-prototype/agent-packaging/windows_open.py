"""My AI Cloud managed desktop launcher. No network access or credential changes."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MARKER='My AI Cloud managed desktop launcher'


def active_app(home):
    pointer=home/'worker.json'
    if not pointer.is_file() or pointer.is_symlink() or pointer.stat().st_size>128*1024:
        raise ValueError('No managed agent installation found.')
    state=json.loads(pointer.read_bytes())
    if not isinstance(state,dict) or not isinstance(state.get('package'),str) or not isinstance(state.get('commit'),str):
        raise ValueError('Invalid managed agent pointer.')
    package=Path(state['package'])
    if (not package.is_absolute() or str(package).startswith(('\\\\','//')) or
            not re.fullmatch('[0-9a-f]{40}',state['commit'])):
        raise ValueError('Invalid managed agent pointer.')
    app=package/'my-ai-cloud'
    if not (app/'worker_launcher.py').is_file() or not (app/'laptop.py').is_file():
        raise ValueError('Managed agent source is missing. Use your reviewed recovery path.')
    return app


def launch(home, executable, origin=None):
    app=active_app(home)
    python=Path(executable).with_name('python.exe')
    if not python.is_file():
        raise ValueError('Managed Python installation is missing.')
    env=dict(os.environ,FLASHHOOK_SIGNIN='0')
    # The coordinator address is only an initial, non-secret UI hint.
    if origin:env['FLASHHOOK_ORIGIN']=origin
    return subprocess.Popen([str(python),'-E','-s','-B',str(app/'worker_launcher.py')],
                    cwd=app,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


if __name__=='__main__':
    try:
        child=launch(Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen',Path(sys.executable))
        try:
            if child.wait(timeout=10):
                raise ValueError('Agent startup failed.')
        except subprocess.TimeoutExpired:
            pass
    except (ValueError,OSError,TypeError,KeyError):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,'Open My AI Cloud Setup and choose Repair / relaunch agent. '
            'Your pairing has not been reset.','My AI Cloud Agent could not start',0x10)
