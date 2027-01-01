"""Owner-enabled stable Linux agent supervisor. No Git credentials or remote shell."""
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from linux_release import SHA, DIGEST, MAX_ARCHIVE, read_archive, digest, version

HOME = Path.home()/'.local/share/my-ai-cloud-ota'
STATE = Path.home()/'.local/state/my-ai-cloud/linux-agent'
UNIT = 'my-ai-cloud-agent.service'


def atomic(path, raw):
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.new-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def save(path, obj):
    atomic(path,json.dumps(obj,sort_keys=True).encode())


def private(path):
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    i=path.lstat()
    if not stat.S_ISDIR(i.st_mode) or i.st_uid!=os.getuid() or i.st_mode&0o077:
        raise ValueError('Unsafe OTA directory')


def load_pointer(home):
    obj=json.loads((home/'current.json').read_text())
    for release in (obj['current'],obj.get('previous')):
        if release is None:continue
        if not SHA.fullmatch(release):raise ValueError('Invalid release pointer')
        p=home/'releases'/release
        if not p.is_dir() or p.is_symlink() or not (p/'my-ai-cloud/linux_agent.py').is_file():
            raise ValueError('Release missing')
    if type(obj['pending']) is not bool:raise ValueError('Invalid release pointer')
    return obj


def verify_stage(home, raw, commit, sha, *, test=True):
    manifest,files=read_archive(raw,commit,sha)
    releases=home/'releases';private(releases)
    target=releases/commit
    if target.exists() or target.is_symlink():
        # Never reuse changed local code just because the directory has a known name.
        if target.is_symlink() or not target.is_dir():raise ValueError('Unsafe release path')
        for name,content in files.items():
            p=target/name
            if not p.is_file() or p.is_symlink() or p.read_bytes()!=content:raise ValueError('Existing release differs')
        return target
    import shutil
    tmp=Path(tempfile.mkdtemp(prefix='.stage-',dir=releases))
    try:
        for name,content in files.items():
            p=tmp/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content);p.chmod(0o600)
        app=tmp/'my-ai-cloud'
        if test:
            with tempfile.TemporaryDirectory(dir=home) as testhome:
                env={**os.environ,'HOME':testhome,'PYTHONDONTWRITEBYTECODE':'1'}
                subprocess.run([sys.executable,'-I','-B',str(app/'linux_agent.py'),'--help'],cwd=app,env=env,
                               capture_output=True,check=True,timeout=25)
                cmd='import sys,unittest;sys.path.insert(0,sys.argv[1]);s=unittest.defaultTestLoader.discover(sys.argv[1]+"/tests",pattern="test_linux_agent.py");r=unittest.TextTestRunner().run(s);sys.exit(0 if r.wasSuccessful() and r.testsRun and not r.skipped else 1)'
                subprocess.run([sys.executable,'-I','-B','-c',cmd,str(app)],cwd=app,env=env,
                               capture_output=True,check=True,timeout=180)
        tmp.rename(target)
    finally:
        if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)
    return target


def restore(home, pointer):
    old=pointer.get('previous')
    if not old:raise ValueError('No managed rollback release')
    result=dict(current=old,previous=None,pending=False)
    save(home/'current.json',result)
    return result


def status(home, value):
    atomic(home/'status',value.encode('ascii'))


def supervise(home=HOME):
    import fcntl
    private(home)
    with (home/'supervisor.lock').open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return run(home)


def run(home):
    pointer=load_pointer(home);stop=False;child=None
    def terminate(*_):
        nonlocal stop
        stop=True
        if child and child.poll() is None:child.terminate()
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,terminate)
    while not stop:
        current=pointer['current'];app=home/'releases'/current/'my-ai-cloud'
        ready=home/'ready';request=home/'requested.json';incoming=home/'incoming.zip'
        for p in (ready,request,incoming):p.unlink(missing_ok=True)
        env={**os.environ,'MYAICLOUD_OTA_HOME':str(home),'MYAICLOUD_REVISION':current}
        try:
            child=subprocess.Popen([sys.executable,'-I','-B',str(app/'linux_agent.py'),'run'],cwd=app,env=env)
        except OSError:
            if pointer['pending'] and pointer.get('previous'):
                (home/'follow').unlink(missing_ok=True);status(home,'failed')
                pointer=restore(home,pointer);continue
            raise
        deadline=time.monotonic()+120;confirmed=False
        while child.poll() is None:
            if ready.exists() and not confirmed:
                confirmed=True
                if pointer['pending']:
                    pointer=dict(pointer,pending=False);save(home/'current.json',pointer)
            if pointer['pending'] and time.monotonic()>deadline:
                child.terminate();break
            time.sleep(.5)
        code=child.wait()
        if ready.exists() and not confirmed:
            confirmed=True
            if pointer['pending']:
                pointer=dict(pointer,pending=False);save(home/'current.json',pointer)
        if stop:return 0
        if pointer['pending'] and not confirmed:
            (home/'follow').unlink(missing_ok=True);status(home,'failed')
            if pointer['previous']:
                pointer=restore(home,pointer);continue
            return 64
        if code!=73:return code
        try:
            if not (home/'follow').is_file():raise ValueError('Updates paused')
            req=json.loads(request.read_text()); target=req['commit'];sha=req['sha256']
            if not SHA.fullmatch(target) or target==current or not DIGEST.fullmatch(sha) or incoming.stat().st_size>MAX_ARCHIVE:
                raise ValueError('Invalid release offer')
            raw=incoming.read_bytes()
            if target==pointer.get('previous'):
                read_archive(raw,target,sha)
                pointer=restore(home,pointer);(home/'follow').unlink(missing_ok=True);status(home,'paused')
                continue
            manifest,_=read_archive(raw,target,sha)
            current_version=version({'my-ai-cloud/linux_agent.py':(app/'linux_agent.py').read_bytes()})
            if tuple(map(int,manifest['version'].split('.')))<tuple(map(int,current_version.split('.'))):
                raise ValueError('Older release is not the verified previous version')
            status(home,'updating')
            verify_stage(home,raw,target,sha)
            if stop:return 0
            pointer=dict(current=target,previous=current,pending=True)
            save(home/'current.json',pointer);status(home,'following')
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
            (home/'follow').unlink(missing_ok=True);status(home,'failed')
            print('Linux OTA validation failed. Previous source retained; updates paused.',flush=True)
        finally:
            request.unlink(missing_ok=True);incoming.unlink(missing_ok=True)
    return 0


def main():
    if sys.platform!='linux' or os.getuid()==0:
        print('Use the existing non-root Linux agent account.');return 64
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('run','check','enable-ota','pause-ota','pair','resume','pause','allow-qwen','deny-qwen','share-inventory','hide-inventory'))
    a,rest=p.parse_known_args()
    try:
        private(HOME)
        if a.command=='run':return supervise()
        if a.command in ('enable-ota','pause-ota'):
            if a.command=='enable-ota':atomic(HOME/'follow',b'yes');status(HOME,'following')
            else:(HOME/'follow').unlink(missing_ok=True);status(HOME,'paused')
            print('Linux OTA',a.command);return 0
        pointer=load_pointer(HOME)
        return subprocess.run([sys.executable,'-I','-B',str(HOME/'releases'/pointer['current']/'my-ai-cloud/linux_agent.py'),a.command,*rest]).returncode
    except (OSError,ValueError,KeyError,TypeError):
        print('Linux OTA unavailable; check the private user service and retained source.');return 64


if __name__=='__main__':sys.exit(main())
