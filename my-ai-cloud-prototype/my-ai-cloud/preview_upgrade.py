"""Supervised preview for an existing local-only managed installation. No provider POST."""
import json, os, re, socket, sqlite3, subprocess, sys, time, threading, http.client
from pathlib import Path
from contextlib import closing, ExitStack

from server import InstanceLock, CloudServer
from coordinator import Coordinator, Store
from nodes import load_config, NodeClient
from maintenance import read, credentials, backup, mirror, idle
from worker import Worker
from common import Manager, LocalTransport, Problem
from schema import validate, Invalid
from shapecast_adapter import schema_digest, JOB_HASH

def require(ok, message):
    if not ok:
        raise SystemExit('STOP: '+message)

def probe():
    print('Checking installed Shapecast API. No generation submitted.')
    manager=Manager(LocalTransport(),Worker.installed_token())
    doc=manager.contract()
    version=doc.get('info',{}).get('version','')
    print('Shapecast API version',version if isinstance(version,str) and re.fullmatch(r'[0-9.]{1,18}',version) else 'unknown')
    raw=doc.get('components',{}).get('schemas',{}).get('JobCreate')
    print('JobCreate SHA256',schema_digest(raw),'reviewed match',schema_digest(raw)==JOB_HASH)
    if isinstance(raw,dict) and schema_digest(raw)!=JOB_HASH:
        reference=Path(__file__).resolve().parents[1]/'local-bridge'/'shapecast-0.3.31-job-create.json'
        fields=json.loads(reference.read_bytes())['properties']
        actual=raw.get('properties',{})
        if isinstance(actual,dict):
            print('Changed or missing reviewed fields:',[k for k,v in fields.items() if actual.get(k)!=v])
            print('Additional field count:',len(set(actual)-set(fields)))
    op=doc.get('paths',{}).get('/v1/jobs',{}).get('post',{})
    print('Security declared globally / on job:', 'security' in doc, 'security' in op)
    try:
        compiled,_,_=manager.schema(doc)
        validate(compiled,{'prompt':'Stylized vintage harbor tugboat'})
    except Problem as e:
        raise SystemExit('STOP: '+e.message.replace(manager.token,'[redacted]'))
    except Invalid:
        raise SystemExit('STOP: Installed schema does not accept a prompt-only request.')
    print('Shapecast contract and sample validation passed.')

def check_state(folder,config):
    class View:
        def connection(self):
            return closing(sqlite3.connect((folder/'projects.sqlite3').as_uri()+'?mode=ro',uri=True))
    store=View()
    require(idle(store),'Pending work or GPU reservation. Review the existing project first.')
    with store.connection() as db:
        require(db.execute('PRAGMA quick_check').fetchone()==('ok',),'Database integrity check failed.')
        count=db.execute('SELECT COUNT(*) FROM workflows').fetchone()[0]
        devices=db.execute('SELECT COUNT(*) FROM paired_qwen').fetchone()[0]
        previews=db.execute('SELECT COUNT(*) FROM asset_previews WHERE length(glb)>0').fetchone()[0]
        print('Projects:',count,'Paired workers:',devices,'Saved GLBs:',previews)
        require(count and devices and previews,'Expected projects, laptop pairing or GLB missing.')
    ledgers=list((folder/'workers').glob('worker-*.sqlite3'))
    require(all(folder/'workers'/('worker-'+n['id']+'.sqlite3') in ledgers for n in config['nodes']),'Missing worker ledger.')
    for file in ledgers:
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
            require(not db.execute("SELECT 1 FROM dispatches WHERE state NOT IN ('completed','succeeded','failed','cancelled')").fetchone(),'Unresolved dispatch. Do not retry.')
            require(not db.execute('SELECT 1 FROM lease WHERE expires>?',(time.time(),)).fetchone(),'Worker busy. Wait for idle.')

def listening(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1',port))==0

def confirm_ui(origin):
    try:
        with closing(http.client.HTTPSConnection(origin[8:],timeout=10)) as conn:
            conn.request('GET','/')
            r=conn.getresponse()
            page=r.read(500000)
            if r.status==200 and b'v0.3.1 preview' in page and b'id="nameDevice"' in page:
                print('PRIVATE HTTPS VERIFIED',origin+'/')
                return
    except Exception:
        pass
    print('Local preview running. Private HTTPS check inconclusive. Check phone before proceeding.')

def main():
    require(os.environ.get('COMPUTERNAME','').upper()=='DAMIEN','Wrong computer.')
    home=Path(os.environ['LOCALAPPDATA'])/'CloudRuntime027'/'management'
    cfg=read(home/'current.json')
    folder=Path(cfg['state'])
    origin=cfg['origin']
    port=cfg['port']
    require(origin=='https://damien.tail69c1d8.ts.net' and port==47844,'Unexpected origin or port.')
    require((folder/'projects.sqlite3').is_file(),'Existing database missing.')
    config=load_config(cfg['config'])
    require(all(n['transport']=='local' for n in config['nodes']),'Remote ledger backup required.')
    require(any('shapecast' in n['capabilities'] for n in config['nodes']),'No local Shapecast worker.')
    credentials(home)
    from maintenance import git,write,SHA
    from managed import run
    root=Path(__file__).resolve().parents[1]
    revision=git('rev-parse','HEAD',cwd=root)
    require(SHA.fullmatch(revision) and not git('status','--porcelain','--untracked-files=no',cwd=root),'Expected clean pinned checkout.')
    managed_home=home.parent/'ota-management'
    require(not (managed_home/'current.json').exists(),'Already initialized. Start managed.py with the existing ota-management home.')
    probe()
    print('Running tests in the installed Python environment...')
    tests=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests','-v'],capture_output=True,timeout=300)
    lines=tests.stderr.decode(errors='replace').splitlines()
    for line in lines:
        if line.startswith(('Ran ','OK','FAILED','ERROR: test','FAIL: test')): print(line[:130])
    require(tests.returncode==0 and any(line.startswith('Ran ') and not line.startswith('Ran 0 ') for line in lines),'Regression tests failed.')
    require(all('test_manufacturing.' in line for line in lines if ' ... skipped ' in line),'Unexpected skipped test.')
    subprocess.run(['node','--check','web/app.js'],check=True)
    check_state(folder,config)
    if listening(port):
        print('READY TO SWITCH. Leave this window open. If idle, stop ONLY the old preview in its original window with Ctrl+C.')
        for _ in range(150):
            if not listening(port): break
            time.sleep(2)
        require(not listening(port),'Old server still running. No changes to existing installation.')
    with ExitStack() as stack:
        for path in (home,folder):
            stack.callback(InstanceLock(path).close)
        check_state(folder,config)
        probe()
        print('Backing up previous package, configuration, state, ledgers and protected enrollment...')
        dest=backup(home,cfg)
        for p in home.iterdir():
            if p.name not in ('backups','current.json','coordinator.lock'): mirror(p,dest/p.name)
        print('Verified backup:',dest)
        managed_home.mkdir(exist_ok=True)
        mirror(home/'access.dpapi',managed_home/'access.dpapi')
        credentials(managed_home)
        write(managed_home/'current.json',dict(config=cfg['config'],state=cfg['state'],origin=origin,
              port=port,package=str(root),commit=revision,allowReboot=False))
    lock=InstanceLock(managed_home)
    try:
        print('Starting supervised update channel. Keep this SSH window open.')
        threading.Thread(target=confirm_ui,args=(origin,),daemon=True).start()
        return run(managed_home)
    finally:lock.close()

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: pass
    except Problem as e: raise SystemExit('STOP: '+e.message)
    except Exception as e:
        import traceback
        frame=traceback.extract_tb(e.__traceback__)[-1]
        raise SystemExit(f'STOP: {type(e).__name__} at {Path(frame.filename).name} line {frame.lineno}. No generation requested.')
