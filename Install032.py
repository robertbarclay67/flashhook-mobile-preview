"""One-time Windows setup for the v0.3.2 preview. No provider generation calls."""
import base64, json, os, re, sqlite3, subprocess, sys, time, threading
from pathlib import Path
from contextlib import ExitStack, closing

APP='383d13f94b943f4e135eeea4fad32c6b737b39d9'
BRANCH='review/my-ai-cloud-032-install'
REPO='https://github.com/robertbarclay67/flashhook-mobile-preview.git'
ROOT=Path(__file__).resolve().parent

def need(ok,why):
    if not ok:raise SystemExit('STOP: '+why)

def git(path,*args):
    return subprocess.check_output(['git',*args],cwd=path,text=True).strip()

def checkout():
    rev=git(ROOT,'rev-parse','HEAD')
    need(re.fullmatch('[a-f0-9]{40}',rev) and git(ROOT,'rev-parse','HEAD^')==APP,'Installer parent mismatch.')
    path=ROOT.parent/(ROOT.name+'-app')
    git(ROOT,'worktree','add','--detach',str(path),APP)
    need(git(path,'rev-parse','HEAD')==APP and not git(path,'status','--porcelain'),'Checkout verification failed.')
    app=path/'my-ai-cloud-prototype'/'my-ai-cloud'
    os.chdir(app)
    sys.path.insert(0,str(app))
    print('Verified v0.3.2',APP,'at',app,flush=True)
    return rev,app

def tests(worker):
    cmd=[sys.executable,'-B','-m','unittest','discover','-s','tests','-v']
    if worker:cmd+=['-p','test_outbound.py']
    print('Running', 'worker tests' if worker else 'DAMIEN regression tests',flush=True)
    res=subprocess.run(cmd,capture_output=True,timeout=400)
    lines=res.stderr.decode(errors='replace').splitlines()
    for line in lines:
        if line.startswith(('Ran ','OK','FAIL','ERROR:')):print(line[:150],flush=True)
    need(res.returncode==0 and any(re.match('Ran [1-9]',line) for line in lines),'Regression tests failed.')
    need(all(not worker and 'test_manufacturing.' in line for line in lines if ' ... skipped ' in line),'Unexpected test skip.')
    if not worker:subprocess.run(['node','--check','web/app.js'],check=True)

def remote_command(rev,account):
    need(re.fullmatch("[A-Za-z0-9_-]+",account),"Invalid SSH account.")
    script=r"""
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne 'DAMIEN' -or $env:USERNAME -ne 'ACCOUNT'){throw 'Wrong computer or Windows account'}
$py="$env:LOCALAPPDATA\CloudRuntime027\venv\Scripts\python.exe"
if(!(Test-Path -LiteralPath $py)){throw 'Existing DAMIEN Python environment missing'}
$dir=Join-Path $env:LOCALAPPDATA ('FlashHook032-'+[guid]::NewGuid().ToString('N'))
git clone -q --no-checkout --depth 2 --single-branch -b BRANCH REPO $dir
if($LASTEXITCODE -ne 0){throw 'Git download failed'}
Set-Location -LiteralPath $dir
if((git rev-parse HEAD) -ne 'REV'){throw 'Installer revision mismatch'}
git checkout -q --detach REV
if($LASTEXITCODE -ne 0){throw 'Checkout failed'}
& $py -B -u Install032.py host
exit $LASTEXITCODE
"""
    script=script.replace('BRANCH',BRANCH).replace('REPO',REPO).replace('REV',rev).replace('ACCOUNT',account)
    return base64.b64encode(script.encode('utf-16-le')).decode()

def enable_priority(folder,node):
    with closing(sqlite3.connect((folder/'projects.sqlite3').as_uri()+'?mode=rw',uri=True)) as db:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS gpu_priority (node TEXT PRIMARY KEY, enabled INTEGER NOT NULL)')
            db.execute('INSERT OR REPLACE INTO gpu_priority VALUES (?,1)',(node,))
        need(db.execute('SELECT enabled FROM gpu_priority WHERE node=?',(node,)).fetchone()==(1,),'Priority was not saved.')

def host(local,app):
    import preview_upgrade as up
    from maintenance import credentials,read,write,backup,mirror
    from managed import run
    from server import InstanceLock
    base=local/'CloudRuntime027'
    old=base/'management'
    home=base/'ota-management'
    already=(home/'current.json').is_file()
    src=home if already else old
    cfg=read(src/'current.json')
    folder=Path(cfg['state'])
    if already:
        need(cfg['commit']==APP,'Another managed version exists. Use its maintenance panel.')
        package=Path(cfg['package'])
        need(git(package,'rev-parse','HEAD')==APP and not git(package,'status','--porcelain','--untracked-files=no'),'Existing checkout differs.')
    need(cfg['origin']=='https://damien.tail69c1d8.ts.net' and cfg['port']==47844,'Unexpected origin or port.')
    config=up.load_config(cfg['config'])
    nodes=config['nodes']
    need(len(nodes)==1 and nodes[0]['transport']=='local' and 'shapecast' in nodes[0]['capabilities'],'Expected a single local configured Shapecast host plus paired workers.')
    credentials(src)
    up.probe()
    tests(False)
    up.check_state(folder,config)
    if up.listening(47844):
        if already:
            raise SystemExit('Managed v0.3.2 already configured and port occupied. Verify version and priority in Settings. Nothing stopped.')
        print('READY TO SWITCH. Only if idle, press Ctrl+C in the ORIGINAL preview launcher. Leave this window open.',flush=True)
        for _ in range(150):
            if not up.listening(47844):break
            time.sleep(2)
        need(not up.listening(47844),'Old coordinator still listening. No switch.')
    home.mkdir(exist_ok=True)
    with ExitStack() as stack:
        stack.callback(InstanceLock(home).close)
        with ExitStack() as checks:
            if not already:checks.callback(InstanceLock(old).close)
            checks.callback(InstanceLock(folder).close)
            need(not up.listening(47844),'Port in use.')
            need(read(src/'current.json')==cfg,'Configuration changed during setup.')
            up.check_state(folder,config)
            up.probe()
            dest=backup(src,cfg)
            for p in src.iterdir():
                if p.name not in ('backups','coordinator.lock','channel.git','releases') and not (dest/p.name).exists():
                    mirror(p,dest/p.name)
            print('Verified backup:',dest,flush=True)
            if not already:
                need(not (home/'current.json').exists(),'Another setup has started.')
                if (home/'access.dpapi').exists():
                    need((home/'access.dpapi').read_bytes()==(old/'access.dpapi').read_bytes(),'Existing protected PIN record differs.')
                else:mirror(old/'access.dpapi',home/'access.dpapi')
                credentials(home)
                write(home/'current.json',dict(config=cfg['config'],state=cfg['state'],origin=cfg['origin'],
                      port=47844,package=str(app.parent),commit=APP,allowReboot=False))
            enable_priority(folder,nodes[0]['id'])
        print('Shapecast priority ON. Keep this SSH window open. No generation requested.',flush=True)
        threading.Thread(target=up.confirm_ui,args=(cfg['origin'],),daemon=True).start()
        return run(home)

def laptop(local,rev,app):
    from maintenance import read,protect,mirror
    import tkinter
    folder=local/'FlashHookQwen'
    need((folder/'pair.dpapi').is_file(),'Saved laptop pairing not found. Use the paired Windows account.')
    pair=json.loads(protect((folder/'pair.dpapi').read_bytes(),True))
    need(pair['origin']=='https://damien.tail69c1d8.ts.net','Pairing is for another coordinator.')
    del pair
    pointer=folder/'worker.json'
    if pointer.exists():
        prior=read(pointer)
        need(prior['commit']==APP,'Another managed worker version exists. No overwrite.')
        package=Path(prior['package'])
        need(git(package,'rev-parse','HEAD')==APP and not git(package,'status','--porcelain','--untracked-files=no'),'Existing worker checkout differs.')
    check=r'''$ErrorActionPreference='Stop'
if (Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'python.exe','pythonw.exe' -and $_.CommandLine -match '(laptop|worker_launcher)\.py' }) {exit 7}'''
    need(subprocess.run(['powershell.exe','-NoProfile','-Command',check]).returncode==0,
         'Check that the old laptop worker is paused and closed before setup.')
    tests(True)
    dest=local/(ROOT.name+'-worker-backup')
    mirror(folder,dest)
    print('Verified worker backup:',dest,flush=True)
    ready=folder/'worker-ready'
    ready.unlink(missing_ok=True)
    child=subprocess.Popen([sys.executable,'-E','-s','worker_launcher.py'],cwd=app,creationflags=subprocess.CREATE_NEW_CONSOLE)
    for _ in range(60):
        if child.poll() is not None:raise SystemExit('Worker failed to start. Check the worker console.')
        if ready.exists():break
        time.sleep(.5)
    need(ready.exists(),'Worker readiness not confirmed.')
    print('Laptop worker ready. Wait for DAMIEN before clicking Resume sharing.',flush=True)
    return subprocess.call(['ssh','-T','-o','ServerAliveInterval=30',sys.argv[2]+'@damien.tail69c1d8.ts.net',
                            'powershell.exe','-NoProfile','-OutputFormat','Text','-EncodedCommand',remote_command(rev,sys.argv[2])])

def main():
    role=sys.argv[1]
    need(os.name=='nt' and sys.version_info>=(3,11),'Windows with Python 3.11+ required.')
    need((role=='host' and os.environ['COMPUTERNAME'].upper()=='DAMIEN') or (role=='laptop' and os.environ['COMPUTERNAME'].upper()!='DAMIEN' and len(sys.argv)==3),'Unexpected computer.')
    local=Path(os.environ['LOCALAPPDATA'])
    rev,app=checkout()
    return host(local,app) if role=='host' else laptop(local,rev,app)

if __name__=='__main__':
    try:sys.exit(main())
    except KeyboardInterrupt:raise SystemExit('Interrupted. Check service status before continuing.')
    except Exception as e:
        import traceback
        frame=traceback.extract_tb(e.__traceback__)[-1]
        raise SystemExit('STOP: '+type(e).__name__+' at '+Path(frame.filename).name+' line '+str(frame.lineno)+'. No generation requested.')
