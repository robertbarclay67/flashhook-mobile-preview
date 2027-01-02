"""Local-only guided installer and preflight for an extracted agent package."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(root):
    m=json.loads((root/'package.json').read_text(encoding='utf-8'))
    if (m.get('schema')!=1 or not re.fullmatch(r'\d+\.\d+\.\d+',m.get('version',''))
            or not re.fullmatch('[a-f0-9]{40}',m.get('sourceCommit',''))
            or (m.get('platform'),m.get('arch')) not in {('linux','aarch64'),('linux','x86_64'),('win32','x86_64')}
            or not isinstance(m.get('files'),dict) or len(m['files'])>500):
        raise ValueError('Invalid package manifest.')
    expected={'package.json',*m['files']}
    paths=list(root.rglob('*'))
    if any(p.is_symlink() for p in paths):
        raise ValueError('Package contains a symbolic link.')
    if {str(p.relative_to(root).as_posix()) for p in paths if p.is_file()}!=expected:
        raise ValueError('Unexpected or missing package files.')
    for name,checksum in m['files'].items():
        p=PurePosixPath(name)
        if (p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name or
                not re.fullmatch('[a-f0-9]{64}',checksum) or sha((root/name).read_bytes())!=checksum):
            raise ValueError('Package checksum or path invalid.')
    return m


def tailscale_executable():
    """Fixed trusted install locations, not an inherited PATH or user command."""
    if sys.platform=='win32':
        roots=(os.environ.get('ProgramW6432'),os.environ.get('ProgramFiles'))
        paths=[Path(d)/'Tailscale'/'tailscale.exe' for d in roots if d and Path(d).is_absolute()
               and not d.startswith(('\\\\','//'))]
    elif sys.platform=='linux':
        paths=[Path('/usr/bin/tailscale'),Path('/usr/local/bin/tailscale')]
    else:
        paths=[]
    return next((str(p) for p in paths if p.is_file()),None)


def tailscale_state():
    exe=tailscale_executable()
    if not exe:return 'not-installed'
    try:
        result=subprocess.run([exe,'status','--json','--peers=false'],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,shell=False,timeout=3,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if len(result.stdout)>2*1024*1024:return 'unknown'
        data=json.loads(result.stdout)
        if not isinstance(data,dict):return 'unknown'
        state=data.get('BackendState')
        if state=='NeedsLogin':return 'sign-in-required'
        if state=='NeedsMachineAuth':return 'approval-required'
        if state=='Stopped':return 'stopped'
        dev=data.get('Self')
        if state=='Running' and isinstance(dev,dict):
            if dev.get('Expired') is True:return 'sign-in-required'
            if not result.returncode and dev.get('Online') is True:return 'connected'
        return 'unknown'
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return 'unknown'


def guide_network():
    """First step of a local installer. Never silently install or elevate."""
    print('Step 1 — Connect this device to your private Tailscale network.')
    for _ in range(4):
        state=tailscale_state()
        print('Tailscale:',state)
        if state=='connected':
            print('Private network connected. Verify the intended tailnet and coordinator address during pairing.')
            return True
        if state=='not-installed':
            url='https://tailscale.com/download/windows' if sys.platform=='win32' else 'https://tailscale.com/docs/install/linux'
            print('Install the official Tailscale client using:',url)
            if sys.platform=='win32' and input('Open official Tailscale download page? [y/N] ').strip().lower()=='y':
                import webbrowser
                webbrowser.open(url)
        elif state in ('sign-in-required','stopped'):
            if input('Connect now using Tailscale’s own sign-in? [y/N] ').strip().lower()=='y':
                exe=tailscale_executable()
                if exe:
                    try:
                        # No auth key, route, tag, reset, SSH, Funnel or admin changes.
                        subprocess.run([exe,'up','--timeout=120s'],check=False,shell=False,timeout=130)
                    except (OSError,subprocess.TimeoutExpired):
                        print('Tailscale sign-in was not completed. Use the installed client.')
        elif state=='approval-required':
            print('Approve the device in your tailnet if required by its administrator.')
        else:
            print('Check the local Tailscale app or daemon. No network settings were reset.')
        if input('Check the connection again and continue? [y/N] ').strip().lower()!='y':
            return False
    return False


def diagnostic(m):
    arch={'amd64':'x86_64','arm64':'aarch64'}.get(platform.machine().lower(),platform.machine().lower())
    version_ok=sys.version_info>=(3,11)
    regular=sys.platform!='linux' or os.getuid()!=0
    tools={k:bool(shutil.which(k)) for k in ('git','tailscale','systemctl')}
    tk=False
    if sys.platform=='win32':
        try:
            import tkinter
            tk=True
        except ImportError:
            pass
    matching=sys.platform==m['platform'] and arch==m['arch']
    ready=matching and version_ok and regular and (sys.platform!='win32' or (tools['git'] and tk))
    return dict(packageVersion=m['version'],sourceCommit=m['sourceCommit'],hostname=platform.node(),
                platform=sys.platform,architecture=arch,python=platform.python_version(),regularUser=regular,
                matchingPackage=matching,prerequisites=tools,tk=tk,readyToInstall=bool(ready),
                networkAuthorized='not checked',tailscaleState=tailscale_state())


def identity_hints(net=Path('/sys/class/net')):
    """Optional LAN MAC hints for owner-approved local provisioning; never authentication."""
    out=[]
    if sys.platform != 'linux':
        return out
    try:
        interfaces=sorted(net.iterdir())[:64]
    except OSError:
        return out
    for interface in interfaces:
        try:
            if not (interface/'device').exists():
                continue  # Skip loopback and software-only interfaces.
            address=(interface/'address').read_text(encoding='ascii').strip().lower()
            if not re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',address):
                continue
            first=int(address[:2],16)
            if first & 1 or address=='00:00:00:00:00:00':
                continue
            out.append({'mac':address,'locallyAdministered':bool(first&2)})
        except (OSError,ValueError):
            continue
        if len(out)>=16:
            break
    return out


def destination(m):
    if m['platform']=='win32':
        base=Path(os.environ['LOCALAPPDATA'])
        return base/'MyAICloud'/'packages'/m['sourceCommit'],base/'FlashHookQwen'
    return Path.home()/'.local/share/my-ai-cloud',Path.home()/'.local/state/my-ai-cloud/linux-agent'


def install(root,m,dest,state):
    if dest.exists() or dest.is_symlink() or state.is_symlink() or (state.exists() and (not state.is_dir() or any(state.iterdir()))):
        raise ValueError('Existing installation or agent state found. Use the reviewed upgrade path, not fresh install.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.mkdir(mode=0o700)
    try:
        for rel in m['files']:
            # The input bundle was already verified; verify copied bytes again.
            target=dest/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            data=(root/rel).read_bytes()
            if sha(data)!=m['files'][rel]:
                raise ValueError('Source changed during installation.')
            target.write_bytes(data)
        (dest/'package.json').write_text((root/'package.json').read_text(encoding='utf-8'),encoding='utf-8')
        if m['platform']=='win32':
            state.mkdir(parents=True,exist_ok=True)
            # No reset of an existing worker pointer or credential.
            with (state/'worker.json').open('x',encoding='utf-8') as f:
                json.dump(dict(package=str(dest.resolve()),commit=m['sourceCommit']),f)
    except BaseException:
        shutil.rmtree(dest)
        raise
    return dest


def run_agent(dest,*args):
    return subprocess.run([sys.executable,'-I','-B',str(dest/'my-ai-cloud/linux_agent.py'),*args],check=True)


def guide_linux(dest):
    origin=input('Private coordinator HTTPS address (empty to pair later): ').strip()
    if not origin:
        print('Installed. Pairing has not started.')
        return
    print('Enter the same four-digit workspace PIN you chose on the coordinator. The agent reports its own hostname.')
    # Agent reads the workspace PIN privately from the interactive terminal.
    run_agent(dest,'pair','--origin',origin,'--share-telemetry','--share-inventory')
    if input('Resume sharing and register the user service now? [y/N] ').strip().lower()!='y':
        print('Paired and paused. Start from the installed package when ready.')
        return
    unit=Path.home()/'.config/systemd/user/my-ai-cloud-agent.service'
    unit.parent.mkdir(parents=True,exist_ok=True)
    content=(dest/'my-ai-cloud/my-ai-cloud-agent.service').read_bytes()
    if unit.exists() and unit.read_bytes()!=content:
        raise ValueError('Existing user service differs. Review it locally.')
    if not unit.exists():
        with unit.open('xb') as f:f.write(content)
        unit.chmod(0o600)
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    run_agent(dest,'resume')
    subprocess.run(['systemctl','--user','enable','--now','my-ai-cloud-agent.service'],check=True)
    print('Service registered. Verify the device on your phone; boot before sign-in still requires owner-approved lingering.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true')
    mode.add_argument('--install',action='store_true')
    mode.add_argument('--guide',action='store_true')
    parser.add_argument('--setup-file',type=Path,help='Owner-selected one-use USB setup file; --install only')
    parser.add_argument('--identity-hints',action='store_true',help='With --check only: include local physical MAC hints; do not log/share by default')
    args=parser.parse_args()
    if args.setup_file and not args.install:
        parser.error('--setup-file requires --install')
    if args.identity_hints and not args.check:
        parser.error('--identity-hints requires --check')
    try:
        root=Path(__file__).resolve().parent
        m=verified(root)
        status=diagnostic(m)
        if args.check:
            if args.identity_hints:status['physicalMacHints']=identity_hints()
            print(json.dumps(status,indent=2))
            return 0 if status['readyToInstall'] else 2
        if not status['readyToInstall']:
            print(json.dumps(status,indent=2))
            raise ValueError('Check the platform, architecture, Python and prerequisites.')
        if args.guide and not sys.stdin.isatty():
            raise ValueError('Use an interactive terminal, or --install for unattended source installation.')
        dest,state=destination(m)
        if args.guide:
            print('Target:',status['hostname'],'| Package:',m['version'],'| Destination:',dest)
            if dest.exists() or state.is_symlink() or (state.exists() and (not state.is_dir() or any(state.iterdir()))):
                raise ValueError('Existing agent found. Use the reviewed OTA or upgrade path.')
            if m['platform']=='linux':
                origin=input('Private coordinator HTTPS address: ').strip()
                # Same reviewed setup program as Windows SSH wizard: direct
                # installation of the managed Linux service, not legacy source.
                run_agent_file=root/'my-ai-cloud/headless_remote.py'
                return subprocess.run([sys.executable,'-I','-B',str(run_agent_file),origin]).returncode
            if not guide_network():
                print('Private network setup not completed. No agent files installed.')
                return 0
            print('Step 2 — Install and pair My AI Cloud.')
            if input('Install agent files for this user? [y/N] ').strip().lower()!='y':
                print('Cancelled. No changes.')
                return 0
        if args.setup_file and m['platform']!='linux':raise ValueError('USB setup import is currently Linux only.')
        install(root,m,dest,state)
        print('Installed agent files at',dest)
        if args.setup_file:
            run_agent(dest,'pair','--setup-file',str(args.setup_file.resolve()),'--share-telemetry','--share-inventory')
            print('Setup ticket redeemed. Agent paired and paused; register/start the service when approved.')
        if args.guide:
            if m['platform']=='linux':
                guide_linux(dest)
            else:
                # Existing managed agent GUI handles the workspace PIN and opt-ins.
                pythonw=Path(sys.executable).with_name('pythonw.exe')
                if not pythonw.is_file():
                    raise ValueError('Python GUI interpreter missing. Run Start-Managed-Worker.cmd from the installed source.')
                subprocess.Popen([str(pythonw),'-I','-B',str(dest/'my-ai-cloud/agent_boot.py')])
    except (ValueError,OSError,KeyError,TypeError,subprocess.CalledProcessError) as exc:
        print('Onboarding stopped:',exc,file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
