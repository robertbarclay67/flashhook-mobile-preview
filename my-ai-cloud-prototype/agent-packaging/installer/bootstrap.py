"""Obtain the exact reviewed release from GitHub, then launch local setup."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

REPO='https://github.com/robertbarclay67/flashhook-mobile-preview.git'
BRANCH='review/my-ai-cloud-v0.5.9-desktop-repair'
WIN=sys.platform=='win32'


def run(argv,**kw):
    subprocess.run([str(a) for a in argv],check=True,timeout=900,**kw)


def output(argv,**kw):
    return subprocess.check_output([str(a) for a in argv],timeout=60,**kw).decode().strip()


def git_exe():
    paths=[Path(d)/'Git'/'cmd'/'git.exe' for d in (os.environ.get('ProgramW6432'),
        os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA')) if d] if WIN else []
    if WIN and os.environ.get('LOCALAPPDATA'):
        paths.append(Path(os.environ['LOCALAPPDATA'])/'Programs'/'Git'/'cmd'/'git.exe')
    found=shutil.which('git')
    if found:paths.append(Path(found))
    return next((str(p) for p in paths if p.is_file()),None)


def ensure_git():
    git=git_exe()
    if git:return git
    if not WIN:
        raise ValueError('Install Git through the Linux distribution package manager and retry.')
    winget=shutil.which('winget.exe')
    if not winget:raise ValueError('Windows App Installer / WinGet is required.')
    if input('Install Git from Windows Package Manager? [y/N] ').strip().lower()!='y':
        raise ValueError('Cancelled.')
    run([winget,'install','--id','Git.Git','--exact','--source','winget',
         '--accept-package-agreements','--accept-source-agreements'])
    git=git_exe()
    if not git:raise ValueError('Git is not ready. Reopen setup after the installation completes.')
    return git


def acquire(git,revision,base):
    base.mkdir(parents=True,exist_ok=True)
    dest=base/revision
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GCM_INTERACTIVE='never')
    def validate(root):
        # Check checkout identity and clean tracked files before running source.
        if output([git,'-C',root,'rev-parse','HEAD'],env=env)!=revision:
            raise ValueError('Source revision mismatch.')
        if output([git,'-C',root,'remote','get-url','origin'],env=env)!=REPO:
            raise ValueError('Source repository mismatch.')
        if output([git,'-C',root,'status','--porcelain','--untracked-files=no'],env=env):
            raise ValueError('Source checkout has local changes. Review it before continuing.')
        if not (root/'my-ai-cloud-prototype/agent-packaging/unified_setup.py').is_file():
            raise ValueError('Source checkout incomplete.')
    if dest.exists():
        validate(dest)
        return dest
    with tempfile.TemporaryDirectory(prefix='download-',dir=base) as tmp:
        tree=Path(tmp)/'repo'
        run([git,'clone','--depth=2','--filter=blob:none','--sparse','--single-branch',
             '--branch',BRANCH,REPO,tree],env=env)
        run([git,'-C',tree,'sparse-checkout','set','my-ai-cloud-prototype'],env=env)
        run([git,'-C',tree,'checkout','--detach',revision],env=env)
        validate(tree)
        tree.rename(dest)
    return dest


def main():
    if sys.version_info<(3,11) or platform.machine().lower() not in ('amd64','x86_64','arm64','aarch64'):
        raise ValueError('64-bit Python 3.11 or later is required.')
    if WIN and platform.machine().lower() not in ('amd64','x86_64'):
        raise ValueError('This Windows preview is for x86-64 PCs.')
    if not WIN and (sys.platform!='linux' or os.getuid()==0):
        raise ValueError('Run on 64-bit Linux as a regular user.')
    m=json.loads((Path(__file__).resolve().parent/'source.json').read_bytes())
    if m.get('version')!='0.5.9' or not re.fullmatch('[0-9a-f]{40}',m.get('sourceCommit','')):
        raise ValueError('Missing pinned source revision.')
    revision=m['sourceCommit']
    git=ensure_git()
    os.environ['PATH']=str(Path(git).parent)+os.pathsep+os.environ.get('PATH','')
    base=(Path(os.environ['LOCALAPPDATA'])/'MyAICloud' if WIN else Path.home()/'.local/share/my-ai-cloud-installer')/'preview-src'
    print('Retrieving the reviewed My AI Cloud v0.5.9 source…',flush=True)
    root=acquire(git,revision,base)
    # -E -s -B avoids user site/PYTHONPATH and bytecode changes in a pinned checkout.
    run([sys.executable,'-E','-s','-B',root/'my-ai-cloud-prototype/agent-packaging/unified_setup.py',revision])


if __name__=='__main__':
    try:main()
    except ValueError as e:
        print('Setup stopped:',e)
        sys.exit(1)
    except (OSError,subprocess.SubprocessError,KeyboardInterrupt):
        print('Setup stopped. Review the preceding installer message and retry. Existing pairings are retained.')
        sys.exit(1)
