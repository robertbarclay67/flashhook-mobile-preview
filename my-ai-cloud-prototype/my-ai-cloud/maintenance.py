"""Managed local coordinator. No shell commands or filesystem paths from HTTP."""
import ctypes
import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from common import Problem

REPO='https://github.com/robertbarclay67/flashhook-mobile-preview.git'
REF='refs/heads/releases/my-ai-cloud-managed'
SHA=re.compile('[0-9a-f]{40}')
ACTIONS=('restart','install','rollback','reboot')


def protect(raw, decrypt=False):
    if sys.platform!='win32':
        raise RuntimeError('Managed credentials require Windows.')
    class Blob(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('data',ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buf))
    dest=Blob()
    api=ctypes.windll.crypt32
    call=api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not call(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dest)):
        raise RuntimeError('Windows could not access the credential for this account.')
    try:
        return ctypes.string_at(dest.data,dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def atomic(path,raw):
    temp=path.with_name(path.name+'.'+secrets.token_hex(8))
    temp.write_bytes(raw)
    os.replace(temp,path)


def write(path,data):
    atomic(path,json.dumps(data).encode())


def read(path):
    return json.loads(path.read_bytes())


def enroll(home):
    if not sys.stdin.isatty():raise RuntimeError('Use an interactive Windows console.')
    while True:
        pin=getpass.getpass('Choose a four-digit PIN for workspace and maintenance: ')
        if not re.fullmatch('[0-9]{4}',pin):
            print('Enter exactly four digits (0–9). Please try again.')
            continue
        if pin==getpass.getpass('Confirm PIN: '):
            break
        print('PINs did not match. Please enter both again.')
    secret=dict(pin=pin)
    encrypted=protect(json.dumps(secret).encode())
    if json.loads(protect(encrypted,True))!=secret:raise RuntimeError('Credential check failed.')
    atomic(home/'access.dpapi',encrypted)


def derive(value,salt):
    return hashlib.scrypt(value.encode(),salt=salt,n=16384,r=8,p=1)


def credentials(home):
    # Older records also carry a separate verifier. Ignore it without rewriting the file.
    pin=json.loads(protect((home/'access.dpapi').read_bytes(),True))['pin']
    if not isinstance(pin,str) or not re.fullmatch('[0-9]{4}',pin):
        raise ValueError('Invalid saved PIN.')
    salt=secrets.token_bytes(32)
    return dict(pin=pin,salt=salt.hex(),verifier=derive(pin,salt).hex())


def git(*args,cwd=None):
    return subprocess.run(['git',*args],cwd=cwd,check=True,capture_output=True,timeout=120,
                          env={**os.environ,'GIT_TERMINAL_PROMPT':'0','GCM_INTERACTIVE':'never'}).stdout.decode().strip()


def latest():
    try:
        value=git('ls-remote','--exit-code',REPO,REF).split()[0]
        if SHA.fullmatch(value):return value
    except (OSError,subprocess.SubprocessError,IndexError):
        pass
    raise Problem(503,'Cannot check the release branch. Verify Git access on the host.')


def idle(store):
    with store.connection() as db:
        if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_plates'").fetchone()
                and any(json.loads(r[0])['stage']=='slicing' for r in db.execute('SELECT data FROM batch_plates'))):
            return False
        if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='print_batches'").fetchone()
                and any(json.loads(r[0])['stage']=='preparing' for r in db.execute('SELECT data FROM print_batches'))):
            return False
        if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='slice_jobs'").fetchone()
                and any(json.loads(r[0])['stage'] in ('preparing','slicing') for r in db.execute('SELECT data FROM slice_jobs'))):
            return False
        if db.execute('SELECT 1 FROM gpu_reservations LIMIT 1').fetchone():return False
        if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gpu_app_actions'").fetchone()
                and db.execute("SELECT 1 FROM gpu_app_actions WHERE status IN ('closing','pending','closed','restoring') LIMIT 1").fetchone()):
            return False
        for row in db.execute('SELECT data FROM workflows'):
            w=json.loads(row[0])
            if w.get('state')=='needs_attention':
                asset=w['tasks'].get('asset',{})
                if not (w.get('dispatchId') and asset.get('jobId') and asset.get('state')=='failed'
                        and asset.get('finished') and w['tasks'].get('writing',{}).get('state')=='completed'
                        and not w.get('review') and not w.get('approved')):return False
            elif w.get('state') not in ('completed','failed','cancelled','awaiting_review'):return False
            if w.get('prepareRequest') or any(t.get('state') not in ('completed','failed','cancelled','awaiting_review','waiting_for_plan') for t in w['tasks'].values()):return False
    return True


def available(home,current):
    """Only a forward release on the fixed managed channel is eligible."""
    target=latest()
    if target==current:return None
    cache=home/'channel.git'
    if not cache.exists():git('init','--bare','-q',str(cache))
    git('fetch','--no-tags',REPO,REF,cwd=cache)
    if git('rev-parse','FETCH_HEAD',cwd=cache)!=target:
        raise Problem(409,'Channel moved during check. Check again.')
    try:git('merge-base','--is-ancestor',current,target,cwd=cache)
    except subprocess.CalledProcessError:
        raise Problem(409,'Release channel is older or unrelated. Keeping this build.') from None
    return target


def quiet(server):
    import sqlite3
    from contextlib import closing
    cloud=server.coordinator
    if server.writers or getattr(cloud,'_busy',None) or getattr(cloud,'_polling',None) or getattr(cloud,'scheduler_error',None):
        return False
    if not idle(cloud.store):return False
    root=cloud.store.path.resolve().parent/'workers'
    for n in getattr(cloud,'config',{}).get('nodes',[]):
        if n['transport']=='outbound':continue
        if n['transport']!='local' or not (root/('worker-'+n['id']+'.sqlite3')).is_file():return False
    for file in root.glob('worker-*.sqlite3'):
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            if db.execute("SELECT 1 FROM dispatches WHERE state NOT IN ('completed','succeeded','failed','cancelled') LIMIT 1").fetchone():return False
            if db.execute('SELECT 1 FROM lease WHERE expires>?',(time.time(),)).fetchone():return False
    return True


class Control:
    def __init__(self,home,secret):
        self.home=home
        self.salt=bytes.fromhex(secret['salt'])
        self.verifier=bytes.fromhex(secret['verifier'])
        self.errors=[]
        self.lock=threading.Lock()
        self.action=None
        self.offer=None
        self.file=home/'updates.json'
        self.policy=read(self.file) if self.file.exists() else dict(auto=False,pending=None)
        self.next_check=0
        self.checked=None
        self.note=''
        self.current=read(home/'current.json')['commit'] if (home/'current.json').exists() else None
        self.checking=False

    def save(self,**changes):
        policy=dict(self.policy,**changes)
        write(self.file,policy)
        self.policy=policy

    def info(self):
        return dict(auto=self.policy['auto'],pending=self.policy['pending'],offer=self.offer,
                    note=self.note,checked=self.checked,checking=self.checking,installed=self.current)

    def check(self):
        with self.lock:
            if self.checking:return
            self.checking=True
        try:
            target=available(self.home,self.current)
            with self.lock:
                self.offer=target
                self.checked=time.time()
                self.note=''
                if target and self.policy['auto'] and not self.policy['pending'] and not self.action:
                    self.save(pending=dict(action='install',commit=target))
        except Exception as err:
            with self.lock:
                self.offer=None
                self.checked=time.time()
                self.note=err.message if isinstance(err,Problem) else 'GitHub check failed. Will retry.'
        finally:
            with self.lock:
                self.next_check=time.monotonic()+900
                self.checking=False

    def dispatch(self,server,job):
        with server.activity:
            if server.draining or not quiet(server):return False
            write(self.home/'request.json',job)
            self.save(pending=None)
            self.action=job['action']
            server.draining=True
        threading.Thread(target=server.shutdown,daemon=True).start()
        return True

    def tick(self,server):
        with self.lock:
            if self.action:return
            pending=self.policy['pending']
            if pending:
                self.dispatch(server,pending)
                return
        if time.monotonic()>=self.next_check:self.check()

    def watch(self,server):
        while not server.coordinator.stop.wait(5):
            try:self.tick(server)
            except Exception:
                self.note='Idle check failed. Update held.'

    def verify_desktop_pin(self,password):
        # Share the maintenance lock and retry budget across browser sessions.
        if not self.lock.acquire(False):raise Problem(409,'Maintenance is already in progress.')
        try:
            if self.action:raise Problem(409,'Maintenance already requested.')
            self._verify_pin(password)
        finally:
            self.lock.release()

    def _verify_pin(self,password):
        now=time.monotonic()
        self.errors=[t for t in self.errors if now-t<900]
        if len(self.errors)>=5:raise Problem(429,'Maintenance locked. Wait 15 minutes.')
        if not isinstance(password,str) or not re.fullmatch('[0-9]{4}',password) or not hmac.compare_digest(derive(password,self.salt),self.verifier):
            self.errors.append(now)
            raise Problem(403,'Incorrect PIN. Please try again.')
        self.errors.clear()

    def handle(self,server,data):
        if not self.lock.acquire(False):raise Problem(409,'Maintenance is already in progress.')
        try:
            action=data.get('action')
            if self.action:raise Problem(409,'Maintenance already requested.')
            state=read(self.home/'current.json')
            if action=='status':
                return dict(enabled=True,reboot=bool(state.get('allowReboot')),current=state['commit'],previous=state.get('previousCommit'),message=state.get('message',''),**self.info())
            if action not in (*ACTIONS,'check','enable','pause','cancel'):raise Problem(400,'Unknown maintenance action.')
            self._verify_pin(data.get('password'))
            if action=='check':
                if self.checking:raise Problem(409,'Update check already in progress. Refresh status.')
                self.checking=True
                self.current=state['commit']
                try:
                    self.offer=available(self.home,self.current)
                    self.checked=time.time()
                    self.note=''
                except Exception as err:
                    self.offer=None
                    self.checked=time.time()
                    self.note=err.message if isinstance(err,Problem) else 'GitHub check failed. Will retry.'
                    if isinstance(err,Problem):raise
                    raise Problem(503,self.note) from None
                finally:
                    self.checking=False
                return dict(commit=self.offer or self.current,current=self.current,**self.info())
            if data.get('confirm')!=action.upper():raise Problem(400,'Confirm the selected action.')
            if action in ('pause','cancel','enable'):
                if action=='enable' and self.policy['pending']:raise Problem(409,'A switch is queued.')
                self.save(auto=action=='enable',pending=None)
                self.next_check=0
                return dict(saved=True,**self.info())
            if self.policy['pending']:raise Problem(409,'Cancel queued maintenance first.')
            if action=='reboot' and not state.get('allowReboot'):raise Problem(403,'Windows reboot is disabled on this host.')
            if action=='rollback' and not state.get('previous'):raise Problem(409,'No previous managed version.')
            if action=='install' and (self.checking or self.note or not self.offer or
                                      self.offer==state['commit'] or data.get('commit')!=self.offer):
                raise Problem(409,'Check for a new revision first.')
            job=dict(action=action,commit=self.offer if action=='install' else None)
            if action in ('install','rollback'):
                self.save(pending=job,auto=False if action=='rollback' else self.policy['auto'])
            if self.dispatch(server,job):return dict(accepted=True)
            if action in ('install','rollback'):return dict(queued=True,**self.info())
            raise Problem(409,'Finish active work and resolve reservations before maintenance.')
        finally:
            self.lock.release()


def mirror(src,dest):
    if src.is_symlink() or getattr(src,'is_junction',lambda:False)():
        raise ValueError('Linked paths require manual backup.')
    if src.is_dir():
        dest.mkdir()
        for item in src.iterdir():
            if item.name!='coordinator.lock':mirror(item,dest/item.name)
    else:
        shutil.copy2(src,dest)
        def digest(path):
            with path.open('rb') as f:return hashlib.file_digest(f,'sha256').digest()
        if digest(src)!=digest(dest):raise IOError('Backup verification failed.')


def backup(home,state):
    folder=home/'backups'/(time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3))
    folder.mkdir(parents=True)
    for name,key in [('state','state'),('config.json','config'),('package','package')]:
        mirror(Path(state[key]),folder/name)
    mirror(home/'current.json',folder/'current.json')
    for name in ('access.dpapi','updates.json'):
        if (home/name).is_file():mirror(home/name,folder/name)
    return folder


def stage(home,target,current,worker=False):
    if not SHA.fullmatch(target) or not SHA.fullmatch(current) or target==current:raise ValueError('Invalid revision.')
    dest=home/'releases'/(target+'-'+secrets.token_hex(4))
    dest.mkdir(parents=True)
    git('init','-q',cwd=dest)
    git('fetch','--no-tags',REPO,REF,cwd=dest)
    if git('rev-parse','FETCH_HEAD',cwd=dest)!=target:raise ValueError('Release branch changed.')
    git('merge-base','--is-ancestor',current,target,cwd=dest)
    git('restore','--source='+target,'--worktree','--','my-ai-cloud-prototype',cwd=dest)
    package=dest/'my-ai-cloud-prototype'
    app=package/'my-ai-cloud'
    if not (app/'maintenance.py').is_file():raise ValueError('Unsupported release.')
    if not (app/'worker_launcher.py').is_file():raise ValueError('Release lacks managed worker support.')
    if worker:
        commands=[[sys.executable,'-E','-s','-m','unittest','discover','-s','tests','-p','test_outbound.py','-v'],
                  [sys.executable,'-E','-s','-m','unittest','discover','-s','tests','-p','test_phone_open.py','-v'],
                  [sys.executable,'-E','-s','-c','import laptop, tkinter, studio_color']]
    else:
        commands=[[sys.executable,'-m','unittest','discover','-s','tests','-v'],['node','--check','web/app.js'],['node','--check','web/print-batch.js']]
    for cmd in commands:
        result=subprocess.run(cmd,cwd=app,timeout=300,capture_output=True,check=True)
        if 'unittest' in cmd and (b'OK' not in result.stderr or b'skipped=' in result.stderr or b'Ran 0 tests' in result.stderr):
            raise ValueError('Incomplete tests.')
    if latest()!=target:raise ValueError('Release moved during tests.')
    return str(package)


def switch(home,state,request):
    action=request['action']
    if action=='install':
        target=request['commit']
        package=stage(home,target,state['commit'])
    elif action=='rollback':
        target=state['previousCommit']
        package=state['previous']
    else:raise ValueError('Invalid action.')
    folder=backup(home,state)
    new=dict(state,commit=target,package=package,previous=state['package'],previousCommit=state['commit'],
             message='Code switched. Verified backup '+folder.name)
    write(home/'current.json',new)
    return new
