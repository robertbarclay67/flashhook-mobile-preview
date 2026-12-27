"""Stable Windows launcher. Keep this initial launcher in place across code upgrades."""
from maintenance_log import record
import argparse
import os
from pathlib import Path
import subprocess
import sys
from maintenance import SHA, ACTIONS, read, write, enroll, switch
from nodes import load_config
from server import InstanceLock


def run(home):
    state=read(home/'current.json')
    fallback=None
    while True:
        ready=home/'ready'
        ready.unlink(missing_ok=True)
        request=home/'request.json'
        request.unlink(missing_ok=True)
        app=Path(state['package'])/'my-ai-cloud'
        cmd=[sys.executable,str(app/'server.py'),'--managed-dir',str(home),'--config',state['config'],
             '--state-dir',state['state'],'--private-origin',state['origin'],'--port',str(state['port'])]
        try:
            code=subprocess.run(cmd,cwd=app).returncode
        except OSError:
            code=1
        if not ready.exists() and fallback:
            write(home/'updates.json',dict(auto=False,pending=None))
            record(home,'restored')
            state=dict(fallback,message='New release failed startup. Previous code restored.')
            write(home/'current.json',state)
            fallback=None
            continue
        if code!=73 or not ready.exists() or not request.exists():return code
        fallback=None
        job=read(request)
        request.unlink()
        action=job['action']
        if action not in ACTIONS:raise ValueError('Invalid action.')
        if action=='restart':continue
        if action=='reboot':
            if state.get('allowReboot'):
                shutdown=Path(os.environ['SystemRoot'])/'System32'/'shutdown.exe'
                if subprocess.run([str(shutdown),'/r','/t','0']).returncode==0:return 0
            record(home,'reboot_failed')
            state['message']='Windows restart failed or disabled. Coordinator restarted.'
            write(home/'current.json',state)
            continue
        try:
            with_lock=InstanceLock(Path(state['state']))
            try:
                new=switch(home,state,job)
            finally:
                with_lock.close()
            fallback,state=state,new
        except Exception as exc:
            write(home/'updates.json',dict(auto=False,pending=None))
            record(home,'failed')
            state['message']='Maintenance failed ('+type(exc).__name__+'). Existing version retained.'
            write(home/'current.json',state)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--home',required=True,type=Path)
    parser.add_argument('--setup',action='store_true')
    parser.add_argument('--reset-access',action='store_true')
    parser.add_argument('--allow-reboot',action='store_true')
    parser.add_argument('--config',type=Path)
    parser.add_argument('--state-dir',type=Path)
    parser.add_argument('--private-origin')
    parser.add_argument('--port',type=int,default=47844)
    parser.add_argument('--commit')
    args=parser.parse_args()
    if sys.platform!='win32':parser.error('Windows user session required.')
    home=args.home.resolve()
    root=Path(__file__).resolve().parents[1]
    if args.setup:
        if not (args.config and args.state_dir and args.private_origin and SHA.fullmatch(args.commit or '')):
            parser.error('Setup requires config, state-dir, private-origin and verified commit.')
        if not (args.state_dir/'projects.sqlite3').is_file():parser.error('Existing coordinator database required.')
        if any(n['transport']!='local' for n in load_config(args.config)['nodes']):
            parser.error('Managed upgrades currently require local workers.')
        if any(home.is_relative_to(p) or p.is_relative_to(home) for p in (root,args.state_dir.resolve())):
            parser.error('Keep maintenance home, code and state separate.')
        if (home/'current.json').exists():parser.error('Already configured.')
        home.mkdir(parents=True,exist_ok=True)
        enroll(home)
        write(home/'current.json',dict(config=str(args.config.resolve()),state=str(args.state_dir.resolve()),
              origin=args.private_origin,port=args.port,commit=args.commit,package=str(root),allowReboot=args.allow_reboot))
        return
    if args.reset_access:
        enroll(home)
        return
    lock=InstanceLock(home)
    try:return run(home)
    finally:lock.close()


if __name__=='__main__':sys.exit(main())
