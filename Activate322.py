"""One-time, owner-run, pinned repair. Never enroll or submit work."""
import base64, ctypes, hashlib, json, os, re, sqlite3, subprocess as sp, sys, time
from pathlib import Path
from contextlib import closing
import http.client, threading, secrets

ROOT=Path(__file__).resolve().parent
APP=ROOT/'my-ai-cloud-prototype'/'my-ai-cloud'
sys.path.insert(0,str(APP))
import maintenance as m, managed, preview_upgrade as up
from server import InstanceLock
from nodes import load_config
OLD='383d13f94b943f4e135eeea4fad32c6b737b39d9'
MID='7b26ff03b2575299a68cf8b788388c984785e3f3'
NEW='8b9233713bcca4f6af3b1a884c1fc8cb6873a5cf'
BRANCH='review/my-ai-cloud-322-console-release'
ORIGIN=''
HOSTNAME=ACCOUNT=ADDRESS=''
MARK='FLASHHOOK-322-READY'
LOCAL=Path(os.environ.get('LOCALAPPDATA','.'))
HOST=LOCAL/'CloudRuntime027'/'ota-management'
WORK=LOCAL/'FlashHookQwen'

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def check_pair():
    pair=json.loads(m.protect((WORK/'pair.dpapi').read_bytes(),True))
    need(pair['origin']==ORIGIN,'Unexpected pairing origin')
    for file in WORK.glob('worker-*.sqlite3'):
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
            need(db.execute('pragma quick_check').fetchone()==('ok',),'Worker database error')
            need(not db.execute("select 1 from dispatches where state not in ('completed','succeeded','failed','cancelled')").fetchone(),'Unresolved laptop job')
            need(not db.execute('select 1 from lease where expires>?',(time.time(),)).fetchone(),'Laptop worker busy')

def candidate(home,old,worker):
    need(old['commit'] in (OLD,MID,NEW),'Unexpected installed revision')
    need((Path(old['package'])/'my-ai-cloud'/'maintenance.py').is_file(),'Missing prior package')
    need(m.latest()==NEW,'OTA channel moved. No switch.')
    print('Validating', 'laptop worker' if worker else 'coordinator', 'with full Git fetch...',flush=True)
    if old['commit']==NEW:
        return old
    package=m.stage(home,NEW,old['commit'],worker=worker)
    return dict(old,package=package,commit=NEW,previous={k:old[k] for k in ('package','commit')} if worker else old['package'],
                **({} if worker else {'previousCommit':old['commit']}))

def page():
    c=http.client.HTTPConnection('127.0.0.1',47844,timeout=4)
    try:
        c.request('GET','/')
        r=c.getresponse()
        need(r.status==200,'Unexpected local HTTP status')
        return r.read(300000)
    finally:c.close()

def validate_host(home,state):
    need(state['origin']==ORIGIN and state['port']==47844,'Unexpected private route')
    need(not (home/'request.json').exists(),'Existing maintenance request; inspect first')
    if (home/'updates.json').exists():
        policy=m.read(home/'updates.json')
        need(not policy.get('pending') and not policy.get('auto'),'Pause automatic maintenance before running')
    m.credentials(home)
    up.check_state(Path(state['state']),load_config(state['config']))
    need(m.read(home/'current.json')==state,'Managed state changed')

def owner_ids(path):
    """Read only. Restart Manager enumerates file users; never requests shutdown."""
    import ctypes as c
    from ctypes import wintypes as w
    class Unique(c.Structure):
        _fields_=[('pid',w.DWORD),('created',w.FILETIME)]
    class Info(c.Structure):
        _fields_=[('process',Unique),('name',c.c_wchar*256),('svc',c.c_wchar*64),
                  ('kind',w.DWORD),('status',w.DWORD),('session',w.DWORD),('restart',w.BOOL)]
    rm=c.WinDLL('Rstrtmgr.dll')
    key=c.create_unicode_buffer(33)
    session=w.DWORD()
    need(rm.RmStartSession(c.byref(session),0,key)==0,'Cannot inspect file owners')
    try:
        files=(c.c_wchar_p*1)(str(path))
        need(rm.RmRegisterResources(session,1,files,0,None,0,None)==0,'File query failed')
        needed,count,reason=w.UINT(),w.UINT(32),w.DWORD()
        entries=(Info*32)()
        need(rm.RmGetList(session,c.byref(needed),c.byref(count),entries,c.byref(reason))==0,'Cannot list file owners')
        return {entries[i].process.pid for i in range(count.value)}
    finally:
        rm.RmEndSession(session)

def verified_ids(chain,server,launcher):
    if len(chain)<2 or not chain[0]['server'] or server!={chain[0]['id']} or len(launcher)!=1:
        return []
    ids=[]
    for entry in chain:
        if entry['extra']:return []
        ids.append(entry['id'])
        if entry['id'] in launcher:
            if len(ids)<2 or entry['server'] or not all(r['server'] for r in chain[:len(ids)-1]):return []
            # A venv redirector runs the same command and waits on this interpreter.
            if len(ids)<len(chain):
                parent=chain[len(ids)]
                if parent['wrapper'] and not parent['extra']:ids.append(parent['id'])
            return ids
    return []

def try_interrupt(home,state):
    script=r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$id0=@(Get-NetTCPConnection -State Listen -LocalPort 47844)
if ($id0.Count -ne 1 -or $id0[0].LocalAddress -ne '127.0.0.1'){exit 2}
$n=$id0[0].OwningProcess
$rows=@()
$all=@(Get-CimInstance Win32_Process)
$child=$null
for($i=0;$i -lt 5;$i++){
  $p=$all | Where-Object ProcessId -eq $n
  if(!$p -or $p.Name -ne 'python.exe'){break}
  $line=$p.CommandLine
  $srv=($line -match 'server\.py' -and $line -match '--managed-dir' -and $line -like ('*'+$env:FH_HOME+'*') -and $line -like ('*'+$env:FH_SERVER+'*'))
  $kids=@($all | Where-Object { $_.ParentProcessId -eq $n -and $_.CreationDate -ge $p.CreationDate })
  $extra=($kids.Count -gt 1 -or ($kids.Count -eq 1 -and $kids[0].ProcessId -ne $child.ProcessId))
  $prefix='^\s*(?:"[^"]+"|\S+)\s+'
  $wrapper=($child -and $p.ExecutablePath -eq $env:FH_PY -and $line -and ($line -creplace $prefix,'') -ceq ($child.CommandLine -creplace $prefix,''))
  # The venv redirector can pass a rewritten command line to its base Python.
  if ($child -and $p.ExecutablePath -eq $env:FH_PY -and $child.ExecutablePath -eq $env:FH_BASE -and
      $kids.Count -eq 1 -and !$extra -and ($child.CreationDate-$p.CreationDate).TotalSeconds -ge 0 -and
      ($child.CreationDate-$p.CreationDate).TotalSeconds -lt 3) { $wrapper=$true }
  $rows+=@{id=[int]$n;server=[bool]$srv;extra=[bool]$extra;wrapper=[bool]$wrapper}
  $child=$p
  $n=$p.ParentProcessId
}
ConvertTo-Json -InputObject $rows -Compress
"""
    env=dict(os.environ,FH_HOME=str(home),FH_SERVER=str(Path(state['package'])/'my-ai-cloud'/'server.py'),FH_PY=sys.executable,FH_BASE=sys._base_executable)
    chain=json.loads(sp.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
        env=env,timeout=25,stderr=sp.DEVNULL))
    server=owner_ids(Path(state['state'])/'coordinator.lock')
    launcher=owner_ids(home/'coordinator.lock')
    print('State file users:',sorted(server),'Management file users:',sorted(launcher),flush=True)
    ids=verified_ids(chain,server,launcher)
    if not ids:
        print('Cannot verify process ownership:',chain,flush=True)
        return False
    print('Verified coordinator chain:',ids,flush=True)
    validate_host(home,state)
    if not up.listening(47844):return True
    helper="""
import ctypes,sys,os,time
k=ctypes.WinDLL('kernel32',use_last_error=True)
ids=list(map(int,sys.argv[2:]))
if not k.FreeConsole():sys.exit(5)
if not k.AttachConsole(ids[0]):sys.exit(100+ctypes.get_last_error())
if not k.SetConsoleCtrlHandler(None,1):sys.exit(2)
a=(ctypes.c_ulong*32)()
n=k.GetConsoleProcessList(a,32)
if n<2 or n>=32 or ids[0] not in a[:n] or set(a[:n])-{os.getpid()}-set(ids):
    with open(sys.argv[1],'x',encoding='ascii') as f:
        f.write(str(sorted(set(a[:n])-{os.getpid()})))
    sys.exit(3)
if not k.GenerateConsoleCtrlEvent(0,0):sys.exit(4)
time.sleep(1)
"""
    report=ROOT/('console-'+secrets.token_hex(8)+'.txt')
    result=sp.run([sys._base_executable,'-I','-c',helper,str(report),*map(str,ids)],creationflags=8,
                  stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=10)
    if result.returncode==3 and report.exists():
        print('Attached console PIDs:',report.read_text('ascii'),flush=True)
    if result.returncode:
        print('Console check:',{3:'Unverified console members',5:'Helper could not detach',106:'No attached console',105:'Access denied'}.get(result.returncode,result.returncode),flush=True)
    return result.returncode==0

def announce(home):
    for _ in range(100):
        try:
            if (home/'ready').exists() and up.listening(47844):
                rev=m.read(home/'current.json')['commit']
                if rev==NEW and b'v0.3.2.2 preview' in page():
                    print(MARK,flush=True)
                    return
                if rev!=NEW:
                    print('Previous version retained. No worker change.',flush=True)
                    return
        except Exception:pass
        time.sleep(1)
    print('Startup not verified. Check the managed status before retrying.',flush=True)

def host(home):
    old=m.read(home/'current.json')
    print('Installed revision:',old['commit'],flush=True)
    validate_host(home,old)
    if old['commit']==NEW and up.listening(47844):
        need(b'v0.3.2.2 preview' in page(),'Version mismatch')
        print('Already online. Confirm stable launcher separately.')
        print(MARK,flush=True)
        return 0
    new=candidate(home,old,False)
    up.probe()
    validate_host(home,old)
    if up.listening(47844):
        need(b'Unlock My AI Cloud' in page(),'Unexpected listener')
        print('Checking for a dedicated old My AI Cloud console...',flush=True)
        try:sent=try_interrupt(home,old)
        except Exception as e:
            print('Ownership check blocked:',type(e).__name__,flush=True)
            sent=False
        if not sent:
            print('Cannot isolate the old console. No forced stop. Waiting up to 3 minutes for a graceful exit of the old coordinator only.',flush=True)
        for _ in range(180):
            if not up.listening(47844):break
            time.sleep(1)
        need(not up.listening(47844),'Old coordinator still running; no switch.')
    for _ in range(30):
        try:
            lock=InstanceLock(home)
            break
        except Exception:time.sleep(1)
    else:raise RuntimeError('Existing managed launcher owns the lock. No switch.')
    try:
        state=Path(old['state'])
        with closing(InstanceLock(state)):
            validate_host(home,old)
            need(not up.listening(47844),'Port occupied')
            backup=m.backup(home,old)
            print('Verified coordinator backup:',backup,flush=True)
            validate_host(home,old)
            if new!=old:
                new['message']='Verified backup '+backup.name
                m.write(home/'current.json',new)
        print('Repaired launcher:',APP/'managed.py',flush=True)
        threading.Thread(target=announce,args=(home,),daemon=True).start()
        return managed.run(home,old if new!=old else None)
    finally:lock.close()

def remote(rev):
    script=r"""
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne 'HOSTPC' -or $env:USERNAME -ne 'OWNER'){throw 'Wrong host'}
$dest=Join-Path $env:LOCALAPPDATA ('FHfix-'+[guid]::NewGuid().ToString('N').Substring(0,10))
git clone --quiet --single-branch --depth 1 --no-checkout -b BRANCH REPO $dest
if($LASTEXITCODE){throw 'Clone failed'}
Set-Location $dest
if((git rev-parse HEAD) -ne 'REV'){throw 'Installer verification failed'}
git checkout -q --detach REV
if($LASTEXITCODE){throw 'Checkout failed'}
& "$env:LOCALAPPDATA\CloudRuntime027\venv\Scripts\python.exe" -I -B -u Activate322.py host HOSTPC BASEURL
exit $LASTEXITCODE
"""
    script=script.replace('BRANCH',BRANCH).replace('REPO',m.REPO).replace('REV',rev)
    script=script.replace('HOSTPC',HOSTNAME).replace('OWNER',ACCOUNT).replace('BASEURL',ORIGIN)
    return ['ssh','-T','-o','ServerAliveInterval=15','-o','ConnectTimeout=12',ACCOUNT+'@'+ADDRESS,
        'powershell.exe','-NoProfile','-OutputFormat','Text','-EncodedCommand',base64.b64encode(script.encode('utf-16-le')).decode()]

def worker_install(old,new):
    with closing(InstanceLock(WORK)):
        check_pair()
        need(m.read(WORK/'worker.json')==old,'Worker configuration changed')
        dest=LOCAL/('FH-backup-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3))
        m.mirror(WORK,dest)
        print('Verified laptop backup:',dest)
        if old!=new:m.write(WORK/'worker.json',new)
    print('Repaired worker launcher:',APP/'Start-Managed-Worker.cmd')
    (WORK/'worker-ready').unlink(missing_ok=True)
    child=sp.Popen([sys.executable,'-E','-s','worker_launcher.py'],cwd=APP,creationflags=sp.CREATE_NEW_CONSOLE)
    for _ in range(45):
        if child.poll() is not None:break
        if (WORK/'worker-ready').exists() and m.read(WORK/'worker.json')['commit']==NEW:
            print('Laptop worker launched. Click Resume sharing once. Keep this PowerShell window open.',flush=True)
            return
        time.sleep(1)
    print('Worker startup not verified. Check the worker console.',flush=True)

def laptop():
    need((WORK/'pair.dpapi').is_file(),'Saved pairing missing')
    try:lock=InstanceLock(WORK)
    except Exception:raise RuntimeError('Pause sharing, wait for Paused and close the laptop worker first.')
    with closing(lock):
        existing=sp.run(['powershell.exe','-NoProfile','-Command',r"""$ErrorActionPreference='Stop'
if(Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'python.exe','pythonw.exe' -and $_.CommandLine -match '(laptop|worker_launcher)\.py' }){exit 7}"""],timeout=20)
        need(existing.returncode==0,'Check that the previous laptop worker is closed')
        check_pair()
        old=m.read(WORK/'worker.json')
        new=candidate(ROOT,old,True)
    rev=m.git('rev-parse','HEAD',cwd=ROOT)
    need(m.SHA.fullmatch(rev),'Invalid installer revision')
    print('Enter the coordinator password only at the SSH prompt. Keep this window open.',flush=True)
    child=sp.Popen(remote(rev),stdout=sp.PIPE)
    for raw in child.stdout:
        line=raw.decode('utf-8','replace').strip()
        if line!=MARK:
            print(line,flush=True)
            continue
        print('coordinator v0.3.2.2 confirmed locally.',flush=True)
        try:
            c=http.client.HTTPSConnection(ORIGIN[8:],timeout=10)
            c.request('GET','/')
            response=c.getresponse()
            need(response.status==200 and b'v0.3.2.2 preview' in response.read(500000),'Version mismatch')
            print('Private HTTPS verified.')
        except Exception:
            print('Private HTTPS not confirmed. Check Tailscale and the phone URL.')
        try:worker_install(old,new)
        except Exception as exc:print('Laptop installation blocked:',type(exc).__name__, 'Keep this window open.')
    return child.wait()

if __name__=='__main__':
    try:
        need(os.name=='nt' and sys.version_info>=(3,11),'Requires Windows and Python 3.11+')
        role=sys.argv[1]
        if role=='host' and os.environ['COMPUTERNAME'].upper()==sys.argv[2]:
            ORIGIN=sys.argv[3]
            sys.exit(host(HOST))
        if role=='laptop':
            import ipaddress
            HOSTNAME,ACCOUNT,ADDRESS,ORIGIN=sys.argv[2:]
            need(os.environ['COMPUTERNAME'].upper()!=HOSTNAME and re.fullmatch('[A-Z0-9-]+',HOSTNAME),'Wrong host')
            need(re.fullmatch('[a-zA-Z0-9_-]+',ACCOUNT) and ipaddress.IPv4Address(ADDRESS).is_private,'Check account or address')
            need(re.fullmatch(r'https://[a-z0-9-]+\.[a-z0-9-]+\.ts\.net',ORIGIN),'Invalid private origin')
            sys.exit(laptop())
        raise RuntimeError('Wrong device')
    except RuntimeError as e:sys.exit('STOP: '+str(e))
    except Exception as exc:
        import traceback
        f=traceback.extract_tb(exc.__traceback__)[-1]
        sys.exit('STOP: '+type(exc).__name__+' at '+Path(f.filename).name+' line '+str(f.lineno))
