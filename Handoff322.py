"""Cached upgrade via the app restart and the existing single-instance locks."""
import sys, os, json, subprocess as sp, hashlib, re, time, threading, http.client
from pathlib import Path
from contextlib import closing
import ipaddress

FIX='7361f55e055c3814eb86be1b862c4c020bf8bdac'
TARGET='8b9233713bcca4f6af3b1a884c1fc8cb6873a5cf'
LOCAL=Path(os.environ.get('LOCALAPPDATA','.'))

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def git(folder,*args):
    return sp.check_output(['git','--no-replace-objects','-C',str(folder),*args],
        env=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',GIT_TERMINAL_PROMPT='0'),
        timeout=35,stderr=sp.DEVNULL)

def matches(path,digest):
    raw=path.read_bytes()
    def blob(data):
        return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    return blob(raw)==digest or (b'\0' not in raw and blob(raw.replace(b'\r\n',b'\n'))==digest)

def verified(root,sha,launcher=False):
    need((root/'.git').is_dir(),'No cached Git metadata')
    need(not root.is_symlink() and not getattr(root,'is_junction',lambda:False)(),'Unexpected linked package root')
    if launcher:need(git(root,'rev-parse','HEAD').decode().strip()==sha,'Launcher mismatch')
    paths=['my-ai-cloud-prototype/my-ai-cloud','my-ai-cloud-prototype/local-bridge']
    if launcher:paths.append('Activate322.py')
    files={}
    for item in git(root,'ls-tree','-rz',sha,'--',*paths).split(b'\0'):
        if not item:continue
        meta,name=item.split(b'\t',1)
        mode,kind,digest=meta.split()
        need(kind==b'blob' and mode in (b'100644',b'100755'),'Unsupported Git entry')
        name=name.decode()
        path=root/name
        need(path.resolve().is_relative_to(root.resolve()) and not path.is_symlink() and matches(path,digest.decode()),'Changed package file')
        files[name]=True
    for folder in paths[:2]:
        need((root/folder).is_dir(),'Incomplete release')
        for f in (root/folder).rglob('*'):
            need(not f.is_symlink() and not getattr(f,'is_junction',lambda:False)(),'Linked file in cache')
            if f.is_file() and f.suffix.lower() in ('.py','.pyd','.dll','.js','.html','.css','.pyw'):
                need(f.relative_to(root).as_posix() in files,'Extra source file in cache')
    need('my-ai-cloud-prototype/my-ai-cloud/server.py' in files and 'my-ai-cloud-prototype/local-bridge/bridge.py' in files,'Missing application')
    if launcher:need('Activate322.py' in files,'Missing helper')
    return root

def find(pattern,folder,sha,launcher=False):
    for p in sorted(folder.glob(pattern),key=lambda p:p.stat().st_mtime,reverse=True):
        try:return verified(p,sha,launcher)
        except (OSError,RuntimeError,sp.SubprocessError):continue
    raise RuntimeError('No verified cached '+('Repair 3 launcher' if launcher else 'v0.3.2.2 package')+'. No download or switch.')

def candidate(home,old,worker):
    need(old['commit'] in (a.OLD,a.MID,TARGET),'Unexpected installed build')
    need((Path(old['package'])/'my-ai-cloud'/'maintenance.py').is_file(),'Prior package missing')
    if old['commit']==TARGET:
        verified(Path(old['package']).parent,TARGET)
        return old
    root=find(TARGET+'-*',home/'releases',TARGET)
    package=root/'my-ai-cloud-prototype'
    app=package/'my-ai-cloud'
    print('Using verified local files:',root.name,flush=True)
    cmd=[sys.executable,'-E','-s','-B','-m','unittest','discover','-s','tests','-v']
    if worker:cmd+=['-p','test_outbound.py']
    print('Rechecking cached files with local tests. No Git fetch.',flush=True)
    r=sp.run(cmd,cwd=app,capture_output=True,timeout=330)
    count=re.search(rb'Ran (\d+) tests?',r.stderr)
    need(r.returncode==0 and count and int(count[1])>0 and b'skipped=' not in r.stderr and b'OK' in r.stderr,'Validation failed or skipped. No switch.')
    print('Passed:',int(count[1]),'tests',flush=True)
    sp.run([sys.executable,'-E','-s','-B','-c','import laptop,tkinter'] if worker else ['node','--check','web/app.js'],cwd=app,check=True,timeout=45)
    verified(root,TARGET)
    return dict(old,package=str(package),commit=TARGET,previous={k:old[k] for k in ('package','commit')} if worker else old['package'],
                **({} if worker else {'previousCommit':old['commit']}))

# Read only the four ancestors of the listener, plus their direct children.
# Keep unredacted process arguments and executable paths inside PowerShell.
INVENTORY=r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$ports=@(Get-NetTCPConnection -LocalPort 47844 -State Listen)
if($ports.Count -ne 1 -or $ports[0].LocalAddress -ne '127.0.0.1'){exit 2}
$all=@(Get-CimInstance Win32_Process)
$n=$ports[0].OwningProcess
$rows=@()
$systemHost=Join-Path ([Environment]::SystemDirectory) 'conhost.exe'
for($i=0;$i -lt 4;$i++){
    $found=@($all | Where-Object { $_.ProcessId -eq $n })
    if($found.Count -ne 1){exit 3}
    $x=$found[0]
    if($x.Name -ne 'python.exe' -or !$x.ExecutablePath -or !$x.CreationDate){exit 4}
    $line=([string]$x.CommandLine).ToLowerInvariant()
    $isServer=$true
    foreach($s in @('--managed-dir',$env:FH_HOME,$env:FH_SERVER,'--state-dir',$env:FH_STATE)){
        if(!$line.Contains($s.ToLowerInvariant())){ $isServer=$false }
    }
    $kids=@()
    foreach($item in $all){
        if($item.ParentProcessId -ne $n){continue}
        if($item.CreationDate -and $item.CreationDate -lt $x.CreationDate){continue}
        $isHost=($item.Name -eq 'conhost.exe' -and $item.ExecutablePath -eq $systemHost -and $item.SessionId -eq $x.SessionId -and $null -ne $item.CreationDate)
        $kids+=@{id=[int]$item.ProcessId;name=($item.Name -replace '[^a-zA-Z0-9._-]','_');osHost=[bool]$isHost}
    }
    if($i -eq 0){$base=$x.ExecutablePath}
    $rows+=@{id=[int]$n;parent=[int]$x.ParentProcessId;session=[int]$x.SessionId;
        start=$x.CreationDate.ToFileTimeUtc();server=$isServer;kids=$kids;
        base=($x.ExecutablePath -eq $base);venv=($x.ExecutablePath -eq $env:FH_VENV)}
    $n=$x.ParentProcessId
}
ConvertTo-Json -InputObject $rows -Depth 5 -Compress
"""

class Busy(RuntimeError):pass

def check_chain(rows):
    need(len(rows)==4,'Expected four Python processes')
    ids=[p['id'] for p in rows]
    need(len(set(ids))==4 and min(ids)>0,'Duplicate or invalid PID')
    os_hosts=[]
    for i,p in enumerate(rows):
        name=('server','server wrapper','manager','manager wrapper')[i]
        need(p['session']==rows[0]['session'],'Session mismatch on '+name)
        need(p['base']==(i%2==0) and p['venv']==(i%2==1),'Interpreter path mismatch on '+name)
        need(p['server']==(i<2),'Unexpected managed server arguments on '+name)
        kids=p['kids']
        if i:
            child=rows[i-1]
            need(child['parent']==p['id'] and sum(k['id']==child['id'] for k in kids)==1,
                 'Missing parent/child link at '+name+' PID '+str(p['id']))
            need(child['start']>=p['start'],'Process start order changed')
            if i in (1,3):need(child['start']-p['start']<=30000000,'Wrapper start time mismatch on '+name)
        for kid in kids:
            if i and kid['id']==ids[i-1]:continue
            if i==3 and kid['osHost'] and not os_hosts and kid['id'] not in ids:
                os_hosts.append(kid['id'])
            else:
                raise Busy('Extra child of '+name+' PID '+str(p['id'])+': '+kid['name']+' PID '+str(kid['id'])+'. No signal sent.')
    return ids,os_hosts

def inventory(home,state):
    env=dict(os.environ,FH_HOME=str(home),FH_SERVER=str(Path(state['package'])/'my-ai-cloud/server.py'),
             FH_STATE=state['state'],FH_VENV=str(LOCAL/'CloudRuntime027/venv/Scripts/python.exe'))
    for attempt in range(3):
        result=sp.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',INVENTORY],env=env,capture_output=True,timeout=30)
        need(result.returncode==0,'Cannot confirm '+{1:'Windows process data',2:'loopback binding',3:'ancestor identity',4:'Python image'}.get(result.returncode,'process inventory'))
        rows=json.loads(result.stdout)
        try:ids,hosts=check_chain(rows)
        except Busy as e:
            if attempt==2:raise
            print(str(e),'Rechecking.',flush=True)
            time.sleep(2)
            continue
        if hosts:print('Verified Windows system console host outside the Python chain:',hosts[0],flush=True)
        need(a.owner_ids(Path(state['state'])/'coordinator.lock')=={ids[0]} and a.owner_ids(home/'coordinator.lock')=={ids[2]},'Lock ownership changed')
        return [(p['id'],p['start']) for p in rows]

# Take the same single-instance byte as server.py. Never break a lock, alter
# the old package, send console events, terminate a process, or edit request.json.
import errno
from contextlib import ExitStack

def try_lock(f):
    f.seek(0)
    try:
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else: # exercise the same coordination as InstanceLock in local tests
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno not in (errno.EACCES,errno.EDEADLK,errno.EAGAIN):raise
        return False

def lock_file(folder):
    path=folder/'coordinator.lock'
    need(path.is_file() and not path.is_symlink(),'Expected existing coordinator lock file')
    return path.open('r+b',buffering=0)

def lock_report(label,folder):
    try:
        with lock_file(folder) as f: held=not try_lock(f)
    except Exception as e:
        print(label,'lock check failed:',type(e).__name__,getattr(e,'winerror',''),flush=True)
        return None
    users=''
    if held:
        try:users=' file users '+str(sorted(a.owner_ids(folder/'coordinator.lock')-{os.getpid()}))
        except Exception:users=' (owner list unavailable)'
    print(label+' lock:',('BUSY'+users if held else 'FREE'),flush=True)
    return held

def report(home,folder):
    port=a.up.listening(47844)
    print('Coordinator loopback port 47844:',('OPEN' if port else 'CLOSED'),flush=True)
    state=lock_report('Project state',folder)
    manager=lock_report('Management',home)
    return port,state,manager

def check_online(home,old):
    need(b'Unlock My AI Cloud' in a.page(),'Unexpected application on port 47844')
    pairs=inventory(home,old)
    print('Verified coordinator PID',pairs[0][0],'and launcher PID',pairs[2][0],flush=True)
    return pairs

def acquire(f,seconds,label,delay):
    end=time.monotonic()+seconds
    while not try_lock(f):
        if time.monotonic()>=end:
            raise RuntimeError(label+' lock still busy. No pointer switch.')
        time.sleep(delay)

def handoff(home,old,new,online,wait=240,manager_wait=45):
    folder=Path(old['state'])
    previous=False
    with ExitStack() as locks:
        with ExitStack() as state:
            state_fd=state.enter_context(lock_file(folder))
            if online:
                need(not try_lock(state_fd),'Unexpected release before phone restart. Check status.')
                print('READY FOR PHONE RESTART - 4 minutes',flush=True)
                print('In Updates & remote maintenance, enter the workspace PIN and tap Restart My AI Cloud ONCE.',flush=True)
                print('Do not select Install when idle or restart Windows. Leave this window open.',flush=True)
                acquire(state_fd,wait,'Project state',0.012)
            else:
                need(try_lock(state_fd),'Project state became busy')
            print('Project state acquired. Waiting for the management lock.',flush=True)
            need(not a.up.listening(47844),'Port 47844 still occupied. No switch.')
            manager=locks.enter_context(lock_file(home))
            acquire(manager,manager_wait,'Management',0.1)
            print('Both locks acquired. Verifying backup before activation.',flush=True)
            need(not a.up.listening(47844),'Listener returned. No switch.')
            a.validate_host(home,old)
            try:
                backup=a.m.backup(home,old)
                print('Verified coordinator backup:',backup.name,flush=True)
                a.validate_host(home,old)
                need(not a.up.listening(47844),'Port became busy')
                if old!=new:
                    verified(Path(new['package']).parent,TARGET)
                    new['message']='Verified backup '+backup.name
                    a.m.write(home/'current.json',new)
            except Exception as exc:
                if a.up.listening(47844) or a.m.read(home/'current.json')!=old:raise
                a.validate_host(home,old)
                print('Backup or activation failed:',type(exc).__name__,'- restoring previous launch. Keep this window open.',flush=True)
                previous=True
        # This supervisor keeps the management lock until the server shuts down.
        if previous:return a.managed.run(home)
        print('Starting cached coordinator. Keep this window open.',flush=True)
        threading.Thread(target=a.announce,args=(home,),daemon=True).start()
        return a.managed.run(home,old if old!=new else None)

def host():
    home=a.HOST
    old=a.m.read(home/'current.json')
    folder=Path(old['state'])
    print('Installed revision:',old['commit'][:12],flush=True)
    port,busy,managed=report(home,folder)
    a.validate_host(home,old)
    if old['commit']==TARGET and port:
        need(b'v0.3.2.2 preview' in a.page() and busy and managed,'Existing server not confirmed')
        print(a.MARK,flush=True)
        return 0
    if port:
        need(busy and managed,'Listener and lock status disagree. Nothing stopped.')
        prior=check_online(home,old)
    else:
        need(busy is False and managed is False,'Offline with a held or inaccessible lock. No switch.')
        print('Offline and unlocked. No phone restart required.',flush=True)
    new=candidate(home,old,False)
    a.up.probe()
    a.validate_host(home,old)
    if port:need(check_online(home,old)==prior,'Server changed during preflight')
    else:need(not a.up.listening(47844),'Coordinator restarted during validation')
    try:
        return handoff(home,old,new,port)
    except (Exception,SystemExit):
        report(home,folder)
        raise

def laptop(account,addr,hostname,origin):
    need((a.WORK/'pair.dpapi').is_file(),'Saved pairing missing')
    try:lock=a.InstanceLock(a.WORK)
    except Exception:raise RuntimeError('Close the paused worker first')
    with closing(lock):
        check=sp.run(['powershell.exe','-NoProfile','-Command',r"""$ErrorActionPreference='Stop'
if(Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'python.exe','pythonw.exe' -and $_.CommandLine -match '(laptop|worker_launcher)\.py' }){exit 7}"""],timeout=20)
        need(check.returncode==0,'Close the paused laptop worker first')
        a.check_pair()
        old=a.m.read(a.WORK/'worker.json')
        new=candidate(a.ROOT,old,True)
    print('Enter your SSH password privately. Keep this window open.',flush=True)
    py=fr'C:\Users\{account}\AppData\Local\CloudRuntime027\venv\Scripts\python.exe'
    cmd=['ssh','-T','-o','ServerAliveInterval=15','-o','ConnectTimeout=12',account+'@'+addr,py,'-I','-B','-u','-','host',account,addr,hostname,origin]
    child=sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE)
    child.stdin.write(Path(__file__).read_bytes())
    child.stdin.close()
    for raw in child.stdout:
        line=raw.decode('utf8','replace').strip()
        if line!=a.MARK:
            print(line,flush=True)
            continue
        print('Coordinator v0.3.2.2 confirmed on loopback.',flush=True)
        try:
            c=http.client.HTTPSConnection(origin[8:],timeout=12)
            c.request('GET','/')
            r=c.getresponse()
            need(r.status==200 and b'v0.3.2.2 preview' in r.read(500000),'Version mismatch')
            print('Private HTTPS verified.',flush=True)
        except Exception:print('HTTPS not confirmed. Check the private URL.',flush=True)
        try:a.worker_install(old,new)
        except RuntimeError as e:print('Worker switch blocked:',str(e),'Keep this window open.',flush=True)
        except Exception as e:print('Worker switch blocked:',type(e).__name__,'Keep this window open.',flush=True)
    return child.wait()

if __name__=='__main__':
    try:
        role,account,addr,hostname,origin=sys.argv[1:]
        need(os.name=='nt' and sys.version_info>=(3,11),'Windows Python 3.11+ required')
        need(role in ('host','laptop') and re.fullmatch('[a-zA-Z0-9_-]+',account) and ipaddress.IPv4Address(addr).is_private,'Invalid connection parameters')
        need(re.fullmatch('[A-Z0-9-]+',hostname) and re.fullmatch(r'https://[a-z0-9-]+\.[a-z0-9-]+\.ts\.net',origin),'Unexpected private address')
        if role=='host':
            need(os.environ['COMPUTERNAME'].upper()==hostname and os.environ['USERNAME'].lower()==account.lower(),'Wrong SSH host or owner')
        else:need(os.environ['COMPUTERNAME'].upper()!=hostname,'Run on laptop')
        root=find('FHfix-*' if role=='host' else 'FHrepair-*',LOCAL,FIX,True)
        sys.path.insert(0,str(root))
        import Activate322 as a
        a.ORIGIN=origin
        sys.exit(host() if role=='host' else laptop(account,addr,hostname,origin))
    except RuntimeError as e:sys.exit('STOP: '+str(e))
    except Exception as e:
        import traceback
        frame=traceback.extract_tb(e.__traceback__)[-1]
        sys.exit('STOP: '+type(e).__name__+' in '+Path(frame.filename).name+' line '+str(frame.lineno))
