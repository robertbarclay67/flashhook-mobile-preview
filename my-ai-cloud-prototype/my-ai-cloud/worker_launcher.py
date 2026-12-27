"""Stable worker launcher. No inbound service, custom URLs or remote commands."""
import os
from pathlib import Path
import subprocess
import sys
from maintenance import stage, git, write, read, SHA
from server import InstanceLock


def previous(state):
    old=state.get('previous')
    if not old or not (Path(old['package'])/'my-ai-cloud'/'laptop.py').is_file():
        raise ValueError('No previous worker available.')
    return old


def run(home):
    pointer=home/'worker.json'
    if not pointer.exists():
        root=Path(__file__).resolve().parents[1]
        rev=git('rev-parse','HEAD',cwd=root)
        if not SHA.fullmatch(rev):raise ValueError('Use a pinned Git checkout.')
        write(pointer,dict(package=str(root),commit=rev))
    state=read(pointer)
    notice=''
    resume=False
    ready=home/'worker-ready'
    flag=home/'follow-releases'
    request=home/'requested.txt'
    if '--rollback' in sys.argv:
        state=previous(state)
        flag.unlink(missing_ok=True)
        write(pointer,state)
        notice='Previous worker restored. Updates paused.'
    while True:
        ready.unlink(missing_ok=True)
        request.unlink(missing_ok=True)
        app=Path(state['package'])/'my-ai-cloud'
        env=dict(os.environ,FLASHHOOK_WORKER_REVISION=state['commit'],FLASHHOOK_NOTICE=notice,
                 FLASHHOOK_RESUME='1' if resume else '0')
        try:
            code=subprocess.run([sys.executable,'-E','-s','laptop.py'],cwd=app,env=env).returncode
        except OSError:code=1
        if not ready.exists() and state.get('previous'):
            state=state['previous']
            write(pointer,state)
            flag.unlink(missing_ok=True)
            notice='Startup failed. Previous worker restored. Updates paused.'
            continue
        if code!=73 or not request.exists() or not flag.exists():return code
        target=request.read_text('ascii')
        request.unlink()
        resume=True
        try:
            if target==state.get('previous',{}).get('commit'):
                state=previous(state)
                flag.unlink(missing_ok=True)
                write(pointer,state)
                notice='Coordinator rolled back. Restored the previous worker and paused updates.'
                continue
            print('Checking the managed GitHub release and testing Qwen pairing…',flush=True)
            package=stage(home,target,state['commit'],worker=True)
            candidate=dict(package=package,commit=target,previous={k:state[k] for k in ('package','commit')})
            write(pointer,candidate)
            state=candidate
            notice='Updated to '+target[:12]
        except Exception:
            flag.unlink(missing_ok=True)
            notice='Release unavailable or failed validation. Previous worker retained. Updates paused.'


if __name__=='__main__':
    home=Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    home.mkdir(exist_ok=True)
    lock=InstanceLock(home)
    try:sys.exit(run(home))
    finally:lock.close()
