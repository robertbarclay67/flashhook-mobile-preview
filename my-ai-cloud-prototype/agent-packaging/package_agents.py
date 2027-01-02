"""Build platform-specific, versioned onboarding ZIPs from a committed Git tree."""
import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

BASE = 'my-ai-cloud-prototype/'
HELPER = BASE+'agent-packaging/onboard.py'
TARGETS = (('RaspberryPi','linux','aarch64'), ('Linux','linux','x86_64'), ('Windows','win32','x86_64'))


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_files(root, revision):
    """Allow only committed runtime source/docs; never include state or private config."""
    names = git(root, 'ls-tree', '-r', '-z', '--name-only', revision, '--', BASE).decode().split('\0')
    sources = {}
    for name in names:
        if not name or not name.startswith(BASE):
            continue
        rel = name[len(BASE):]
        parts = PurePosixPath(rel).parts
        if len(parts)==2 and parts[0]=='my-ai-cloud':
            if PurePosixPath(rel).suffix not in ('.py','.md','.cmd','.ps1','.service','.txt') and parts[1]!='config.cluster.example.json':
                continue
        elif len(parts)==3 and parts[:2]==('my-ai-cloud','web'):
            if PurePosixPath(rel).suffix not in ('.js','.css','.html','.svg'):
                continue
        elif len(parts)==2 and parts[0]=='local-bridge':
            if PurePosixPath(rel).suffix not in ('.py','.json'):
                continue
        elif len(parts)==1 and rel in ('README.md','MANAGED.md','ARCHITECTURE.md','QUEUE.md'):
            pass
        else:
            continue
        # Reject symlinks: git show on a symlink supplies a target string, not source.
        entry = git(root,'ls-tree',revision,'--',name).decode()
        if not entry.startswith(('100644 blob ','100755 blob ')):
            raise ValueError('Non-regular tracked file: '+rel)
        sources[rel] = git(root, 'show', revision+':'+name)
    required = {'my-ai-cloud/linux_agent.py','my-ai-cloud/agent_settings.py','my-ai-cloud/worker_launcher.py',
                'my-ai-cloud/my-ai-cloud-agent.service','my-ai-cloud/laptop.py','local-bridge/bridge.py'}
    if not required.issubset(sources):
        raise ValueError('Incomplete source tree.')
    return sources


def version_of(data):
    for stmt in ast.parse(data).body:
        if isinstance(stmt,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='VERSION' for x in stmt.targets):
            val=ast.literal_eval(stmt.value)
            if isinstance(val,str) and re.fullmatch(r'\d+\.\d+\.\d+',val):
                return val
    raise ValueError('Missing valid agent version.')


def build(root, revision, out):
    sha=git(root,'rev-parse','--verify',revision+'^{commit}').decode().strip()
    if not re.fullmatch('[0-9a-f]{40}',sha):
        raise ValueError('Use an exact source commit.')
    source=source_files(root,sha)
    ver=version_of(source['my-ai-cloud/agent_settings.py'])
    if version_of(source['my-ai-cloud/linux_agent.py'])!=ver:
        raise ValueError('Agent versions disagree.')
    helper=git(root,'show',sha+':'+HELPER)
    out.mkdir(parents=True,exist_ok=True)
    packages=[]
    for label,osname,arch in TARGETS:
        name=f'MyAICloud-{label}-v{ver}'
        files=dict(source)
        files['onboard.py']=helper
        files['START-HERE.md']=f"""# My AI Cloud {label} agent · v{ver}

Reviewed source revision: `{sha}`. This is a source-based onboarding kit,
not a bootable OS image or a bundled AI model. Obtain it from the trusted
reviewed GitHub release and confirm the archive SHA-256 before extraction.

{'Double-click Start-Agent.cmd to check, install, and open the Windows agent.' if osname=='win32' else 'Run ./install-agent.sh to perform a guided installation, or ./install-agent.sh --check for read-only preflight. Alternatively, launch the Windows SSH setup wizard from your private workspace on a PC.'}
Python 3.11+ is required. Guided setup checks Tailscale first, offers the official Linux installer or Windows download and sign-in, then continues into agent installation and pairing. Windows also needs
Git and Tk for the managed agent and OTA; Linux requires the target architecture
and existing systemd for startup. Use a regular user. The kit never installs drivers or Ollama/models. Linux Tailscale installation requires explicit approval; Windows uses its official installer. Tailscale sign-in starts only with local approval; it never resets existing network configuration or
existing agent files by itself. Linux guided setup retrieves the exact managed release and enables OTA. Existing installations must use the reviewed
upgrade path, not this fresh-install kit. It does not make a backup coordinator
active. See the included agent documentation.
""".encode()
        if osname=='win32':
            files['Start-Agent.cmd']=b'@echo off\r\ncd /d "%~dp0" || exit /b 1\r\nwhere py >nul 2>nul\r\nif errorlevel 1 goto python\r\npy -3 -I -B onboard.py --guide\r\ngoto done\r\n:python\r\npython -I -B onboard.py --guide\r\n:done\r\npause\r\n'
        else:
            files['install-agent.sh']=b'#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nif [ "$#" -eq 0 ]; then set -- --guide; fi\nexec python3 -I -B onboard.py "$@"\n'
        manifest=dict(schema=1,version=ver,sourceCommit=sha,platform=osname,arch=arch,
                      files={p:digest(data) for p,data in sorted(files.items())})
        files['package.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
        archive=out/(name+'.zip')
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for p,data in sorted(files.items()):
                info=zipfile.ZipInfo(name+'/'+p,(1980,1,1,0,0,0))
                info.create_system=3
                info.external_attr=(0o100755 if p.endswith('.sh') else 0o100644)<<16
                info.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(info,data,compresslevel=9)
        packages.append(dict(platform=osname,arch=arch,filename=archive.name,sha256=digest(archive.read_bytes()),size=archive.stat().st_size))
    index=dict(schema=1,version=ver,sourceCommit=sha,packages=packages)
    (out/'package-index.json').write_text(json.dumps(index,indent=2)+'\n',encoding='utf-8')
    (out/'SHA256SUMS').write_text(''.join(f"{p['sha256']}  {p['filename']}\n" for p in packages),encoding='ascii')
    return index


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',default='HEAD')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    root=Path(git(Path(__file__).parent,'rev-parse','--show-toplevel').decode().strip())
    print(json.dumps(build(root,args.revision,args.out),indent=2))


if __name__=='__main__':
    main()
