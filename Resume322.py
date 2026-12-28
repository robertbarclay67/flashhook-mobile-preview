"""Resume an existing, pinned Repair 3 from its cached releases only."""
import sys, os, json, ctypes, subprocess as sp, hashlib, re, time, threading, http.client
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

def stop(home,state):
    # Re-identify the two Windows venv/interpreter pairs by comparing each
    # executable against the other pair, plus parentage, lock users and start times.
    script=r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$ports=@(Get-NetTCPConnection -LocalPort 47844 -State Listen)
if($ports.Count -ne 1 -or $ports[0].LocalAddress -ne '127.0.0.1'){exit 2}
$all=@(Get-CimInstance Win32_Process)
$n=$ports[0].OwningProcess
$p=@()
for($i=0;$i -lt 4;$i++){
    $x=$all | Where-Object ProcessId -eq $n
    if(!$x -or $x.Name -ne 'python.exe' -or !$x.ExecutablePath){exit 3}
    $kids=@($all | Where-Object {$_.ParentProcessId -eq $n -and $_.CreationDate -ge $x.CreationDate})
    if($i -eq 0 -and $kids.Count){exit 4}
    if($i -gt 0 -and ($kids.Count -ne 1 -or $kids[0].ProcessId -ne $p[$i-1].ProcessId)){exit 5}
    if($i -lt 2){
        $line=$x.CommandLine.ToLowerInvariant()
        foreach($s in @('--managed-dir',$env:FH_HOME,$env:FH_SERVER,$env:FH_STATE)){
            if(!$line.Contains($s.ToLowerInvariant())){exit 6}
        }
    }
    $p+=$x
    $n=$x.ParentProcessId
}
if($p[0].ExecutablePath -ne $p[2].ExecutablePath -or $p[1].ExecutablePath -ne $p[3].ExecutablePath -or $p[1].ExecutablePath -ne $env:FH_VENV){exit 7}
foreach($i in 0,2){
    $delta=($p[$i].CreationDate-$p[$i+1].CreationDate).TotalSeconds
    if($delta -lt 0 -or $delta -gt 3){exit 8}
}
$p | ForEach-Object { [int]$_.ProcessId }
"""
    env=dict(os.environ,FH_HOME=str(home),FH_SERVER=str(Path(state['package'])/'my-ai-cloud/server.py'),
             FH_STATE=state['state'],FH_VENV=str(LOCAL/'CloudRuntime027/venv/Scripts/python.exe'))
    result=sp.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,capture_output=True,timeout=30)
    need(result.returncode==0,'Process chain check stopped at '+str(result.returncode))
    ids=list(map(int,result.stdout.split()))
    need(len(set(ids))==len(ids)==4,'Unexpected process list')
    a.validate_host(home,state)
    need(a.owner_ids(Path(state['state'])/'coordinator.lock')=={ids[0]} and a.owner_ids(home/'coordinator.lock')=={ids[2]},'Lock ownership changed')
    print('Confirmed two matching Python pairs and lock holders:',ids,flush=True)
    code="""
import ctypes as c, sys, time, os
k=c.WinDLL('kernel32',use_last_error=True)
ids=set(map(int,sys.argv[1:]))
k.FreeConsole()
if not k.AttachConsole(int(sys.argv[1])):sys.exit(10)
if not k.SetConsoleCtrlHandler(None,1):sys.exit(11)
buf=(c.c_ulong*32)()
n=k.GetConsoleProcessList(buf,32)
if n!=5 or set(buf[:n])!=ids|{os.getpid()}:sys.exit(12)
if not k.GenerateConsoleCtrlEvent(0,0):sys.exit(13)
time.sleep(1)
"""
    status=sp.run([sys._base_executable,'-I','-c',code,*map(str,ids)],creationflags=8,
        stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=10).returncode
    need(status==0,'Console safety check stopped at '+str(status))
    print('Graceful stop requested. Waiting for the locks to clear.',flush=True)

def host():
    home=a.HOST
    old=a.m.read(home/'current.json')
    a.validate_host(home,old)
    if old['commit']==TARGET and a.up.listening(47844):
        need(b'v0.3.2.2 preview' in a.page(),'Existing server version mismatch')
        print(a.MARK,flush=True)
        return 0
    new=candidate(home,old,False)
    a.up.probe()
    a.validate_host(home,old)
    if a.up.listening(47844):
        need(b'Unlock My AI Cloud' in a.page(),'Unexpected listener')
        stop(home,old)
    for _ in range(90):
        if not a.up.listening(47844):
            try:lock=a.InstanceLock(home);break
            except Exception:pass
        time.sleep(1)
    else:raise RuntimeError('Old launcher has not released the port or management lock')
    with closing(lock):
        try:
            with closing(a.InstanceLock(Path(old['state']))):
                a.validate_host(home,old)
                need(not a.up.listening(47844),'Port occupied')
                backup=a.m.backup(home,old)
                print('Verified backup:',backup,flush=True)
                a.validate_host(home,old)
                if old!=new:
                    new['message']='Verified backup '+backup.name
                    a.m.write(home/'current.json',new)
        except Exception:
            if a.up.listening(47844) or a.m.read(home/'current.json')!=old:raise
            with closing(a.InstanceLock(Path(old['state']))):a.validate_host(home,old)
            print('Switch blocked. Restarting prior revision. Keep this window open.',flush=True)
            return a.managed.run(home)
        print('Repaired launcher:',a.APP/'managed.py',flush=True)
        threading.Thread(target=a.announce,args=(home,),daemon=True).start()
        return a.managed.run(home,old if old!=new else None)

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
