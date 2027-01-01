"""One-time owner-approved migration of the existing Linux user service."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from linux_ota import HOME,STATE,UNIT,private,atomic,save,verify_stage,status
from linux_release import digest,read_archive

HERE=Path(__file__).resolve().parent
LEGACY=Path.home()/'.local/share/my-ai-cloud/my-ai-cloud/linux_agent.py'
DROP=Path.home()/'.config/systemd/user'/f'{UNIT}.d'/'70-managed-ota.conf'
CONTENT=b'[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I -B "%h/.local/share/my-ai-cloud-ota/linux_ota.py" run\n'


def systemctl(*args):
    return subprocess.run(['systemctl','--user',*args],check=True,text=True,capture_output=True,timeout=250).stdout.strip()


def check():
    if sys.platform!='linux' or os.getuid()==0 or not Path('/usr/bin/python3').is_file():
        raise ValueError('Run as the existing Linux agent user, not root.')
    source=LEGACY
    if not source.is_file() or source.is_symlink():raise ValueError('Existing Linux agent source not found')
    profile=STATE/'pairing.json';info=profile.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or not 0<info.st_size<=4096:
        raise ValueError('Expected existing private pairing profile')
    tree=ast.parse(source.read_bytes())
    versions=[ast.literal_eval(x.value) for x in tree.body if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in x.targets)]
    if len(versions)!=1 or versions[0] not in ('0.5.2','0.5.3','0.5.4'):raise ValueError('Expected installed v0.5.2–v0.5.4 source')
    if systemctl('is-enabled',UNIT) not in ('enabled','enabled-runtime') or systemctl('is-active',UNIT)!='active':
        raise ValueError('Expected enabled, active agent user service')
    command=systemctl('show','-p','ExecStart','--value',UNIT)
    if str(source) not in command or not re.search(r'\brun\b',command):
        raise ValueError('Unexpected existing service command')
    if HOME.exists() or HOME.is_symlink() or DROP.exists() or DROP.is_symlink():
        raise ValueError('Existing OTA installation or drop-in; review before replacing.')
    return versions[0]


def wait_ready():
    deadline=time.monotonic()+120
    while time.monotonic()<deadline:
        if (HOME/'ready').is_file() and systemctl('is-active',UNIT)=='active':return
        time.sleep(2)
    raise ValueError('New service did not confirm readiness')


def restore_legacy():
    if DROP.is_symlink() or not DROP.is_file() or DROP.read_bytes()!=CONTENT:
        raise ValueError('Managed drop-in differs; inspect it before removing')
    systemctl('stop',UNIT);DROP.unlink()
    systemctl('daemon-reload');systemctl('start',UNIT)
    print('Restored original Linux agent service. Pairing and original source retained.')


def install():
    v=check()
    metadata=json.loads((HERE/'bootstrap.json').read_text())
    raw=(HERE/'release.zip').read_bytes()
    commit,sha=metadata['commit'],metadata['sha256']
    manifest,_=read_archive(raw,commit,sha)
    if manifest['version']!='0.5.4':raise ValueError('Unexpected bootstrap release')
    for f in ('linux_ota.py','linux_release.py'):
        if digest((HERE/f).read_bytes())!=metadata['launcher'][f]:raise ValueError('Bootstrap file integrity failed')
    print('Existing agent:',v,'→',manifest['version'],'| revision:',commit[:12])
    print('Keeps the original service and source files, existing pairing, Qwen model approval, timer, drivers and network.')
    if input('Confirm this device has no running or pending job in My AI Cloud. Type IDLE to enable OTA: ').strip()!='IDLE':
        raise ValueError('Cancelled')
    private(HOME)
    installed=False;stopped=False
    try:
        for f in ('linux_ota.py','linux_release.py'):
            atomic(HOME/f,(HERE/f).read_bytes())
        verify_stage(HOME,raw,commit,sha)
        save(HOME/'current.json',dict(current=commit,previous=None,pending=False))
        atomic(HOME/'follow',b'yes');status(HOME,'following')
        systemctl('stop',UNIT);stopped=True
        DROP.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        if DROP.exists() or DROP.is_symlink():raise ValueError('Drop-in changed')
        with DROP.open('xb') as f:f.write(CONTENT)
        DROP.chmod(0o600);installed=True
        systemctl('daemon-reload');systemctl('start',UNIT)
        wait_ready()
        print('PASS: Linux OTA enabled. Existing agent service authenticated or locally paused.')
        print('Open My AI Cloud → Settings → Updates to confirm version and follow status.')
    except BaseException:
        if installed:
            try:restore_legacy()
            except Exception:print('Restore the original user service by removing only the managed OTA drop-in and restarting it.')
        elif stopped:
            try:systemctl('start',UNIT)
            except Exception:pass
        # Keep staged files for investigation and refuse implicit overwrite.
        raise


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true');mode.add_argument('--apply',action='store_true');mode.add_argument('--rollback',action='store_true')
    args=p.parse_args()
    try:
        if args.rollback:
            if sys.platform!='linux' or os.getuid()==0:raise ValueError('Use the existing Linux agent user')
            if input('Confirm the device is idle. Type RESTORE: ').strip()!='RESTORE':raise ValueError('Cancelled')
            restore_legacy()
        elif args.check:print('Ready to bootstrap existing Linux agent v'+check())
        else:install()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print('Bootstrap stopped:',type(e).__name__,str(e) if isinstance(e,ValueError) else 'Check user service and file access.')
        return 1
    return 0


if __name__=='__main__':sys.exit(main())
