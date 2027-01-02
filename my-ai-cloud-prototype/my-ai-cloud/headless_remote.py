"""Fixed fresh Linux onboarding program, run through an owner-opened SSH tty."""
import base64
import getpass
import hashlib
import http.client
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

ORIGIN = re.compile(r'https://[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.ts\.net')
LIMIT = 4 * 1024 * 1024
UNIT = 'my-ai-cloud-agent.service'
UNIT_CONTENT = b'''[Unit]
Description=My AI Cloud Linux agent
After=network-online.target
[Service]
Type=simple
ExecStart=/usr/bin/python3 -I -B "%h/.local/share/my-ai-cloud-ota/linux_ota.py" run
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=64
[Install]
WantedBy=default.target
'''


def output(args, timeout=15):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=timeout).stdout


def run(args, timeout=300):
    subprocess.run(args, check=True, timeout=timeout)


def ts_executable():
    return next((str(p) for p in (Path('/usr/bin/tailscale'),Path('/usr/local/bin/tailscale')) if p.is_file()),None)


def ts_status():
    exe=ts_executable()
    if not exe:return 'missing',None
    try:
        raw=subprocess.run([exe,'status','--json','--peers=false'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15).stdout
        if len(raw)>2*1024*1024:return 'unknown',None
        d=json.loads(raw)
        me=d.get('Self') or {}
        tail=d.get('CurrentTailnet') or {}
        if d.get('BackendState')=='Running' and me.get('Expired') is not True and me.get('Online') is True:
            name=me.get('DNSName','').rstrip('.')
            suffix=tail.get('MagicDNSSuffix') or name.partition('.')[2]
            return 'connected',suffix
        return {'NeedsLogin':'login','NeedsMachineAuth':'approval','Stopped':'stopped'}.get(d.get('BackendState'),'unknown'),None
    except (OSError,ValueError,AttributeError,subprocess.SubprocessError):
        return 'unknown',None


def install_tailscale():
    # Vendor's documented Linux installer; downloaded over verified HTTPS
    # to a private temp file, never a user-supplied URL or shell pipeline.
    curl=shutil.which('curl')
    if not curl:raise ValueError('Install curl using your OS package manager, then run setup again.')
    with tempfile.TemporaryDirectory(prefix='my-ai-cloud-ts-') as d:
        script=Path(d)/'install.sh'
        run([curl,'--proto','=https','--tlsv1.2','--fail','--silent','--show-error','--location',
             '--max-time','60','--max-filesize','1048576','--output',str(script),'https://tailscale.com/install.sh'],75)
        if not script.is_file() or not 0<script.stat().st_size<=1048576:raise ValueError('Tailscale installer unavailable.')
        run(['/bin/sh',str(script)],600)


def connect_network(origin):
    print('\nSTEP 1: Private Tailscale network',flush=True)
    state,suffix=ts_status()
    if state=='missing':
        if input('Install official Tailscale on this Linux device? [y/N] ').strip().lower()!='y':
            raise ValueError('Tailscale installation cancelled.')
        install_tailscale()
        state,suffix=ts_status()
    if state=='unknown' and ts_executable():
        if input('Start the existing Tailscale system service? [y/N] ').strip().lower()=='y':
            run(['sudo','systemctl','enable','--now','tailscaled'],120)
            state,suffix=ts_status()
    if state in ('login','stopped'):
        exe=ts_executable()
        if not exe:raise ValueError('Tailscale was not installed.')
        print('Follow the Tailscale sign-in URL or scan its QR code. Use the same tailnet as the coordinator.',flush=True)
        # No reset, SSH server, routes, auth key, Funnel or skipped risk checks.
        try:run(['sudo',exe,'up','--qr','--timeout=5m'],330)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):pass
        state,suffix=ts_status()
    if state=='approval':
        print('Approve this device using your Tailscale admin account before continuing.')
        input('Press Enter after Tailscale approval. ')
        state,suffix=ts_status()
    if state!='connected':raise ValueError('Tailscale not connected. Existing network configuration left unchanged.')
    if type(suffix) is not str or suffix.lower().rstrip('.')!=origin.split('.',1)[1]:
        raise ValueError('This device is not on the expected coordinator tailnet. Verify Tailscale login.')
    print('Connected to the intended private tailnet.',flush=True)


def fresh_paths(base):
    ota=base/'.local/share/my-ai-cloud-ota'
    state=base/'.local/state/my-ai-cloud/linux-agent'
    legacy=base/'.local/share/my-ai-cloud'
    unit=base/'.config/systemd/user'/UNIT
    for path in (ota,state,legacy,unit,unit.with_name(UNIT+'.d')):
        if os.path.lexists(path):raise ValueError('Existing My AI Cloud installation or pairing found. Use Updates, not fresh setup.')
    return ota,state,unit


def download(origin,pin):
    if not ORIGIN.fullmatch(origin) or not re.fullmatch('[0-9]{4}',pin):
        raise ValueError('Enter the configured private address and four-digit PIN.')
    conn=http.client.HTTPSConnection(origin[8:],timeout=60)
    try:
        body=json.dumps(dict(action='linux-bootstrap',version='qwen-pull/1',pin=pin)).encode()
        conn.request('POST','/api/worker',body,{'Content-Type':'application/json','Origin':origin})
        response=conn.getresponse()
        if response.status!=200:raise ValueError('Coordinator refused setup. Check PIN, v0.5.8 release readiness and private HTTPS.')
        cap=LIMIT*2
        if response.getheader('Content-Type','').split(';')[0]!='application/json' or response.length is None or not 0<response.length<=cap:
            raise ValueError('Unexpected release response.')
        data=json.loads(response.read(cap+1))
        if set(data)!={'commit','sha256','size','archive'} or not re.fullmatch('[a-f0-9]{40}',data['commit']) or not re.fullmatch('[a-f0-9]{64}',data['sha256']):
            raise ValueError('Invalid release description.')
        raw=base64.b64decode(data['archive'],validate=True)
        if type(data['size']) is not int or len(raw)!=data['size'] or not 0<len(raw)<=LIMIT or hashlib.sha256(raw).hexdigest()!=data['sha256']:
            raise ValueError('Release digest or size mismatch.')
        return data['commit'],data['sha256'],raw
    finally:
        conn.close()


def extract_checked(raw,commit,where):
    # Do not import any package code before validating every entry and hash.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries=z.infolist();names={i.filename for i in entries}
        if len(entries)!=len(names) or not 0<len(entries)<=401 or sum(i.file_size for i in entries)>16*1024*1024:
            raise ValueError('Unexpected release entries.')
        for i in entries:
            name=i.filename;parts=PurePosixPath(name).parts
            valid=(name=='release.json' or (len(parts)==2 and parts[0] in ('my-ai-cloud','local-bridge') and re.fullmatch('[a-z][a-z0-9_]*\\.py',parts[1])) or
                   (len(parts)==3 and parts[:2]==('my-ai-cloud','tests') and re.fullmatch('test_[a-z0-9_]+\\.py',parts[2])))
            if not valid or name!='/'.join(parts) or i.is_dir() or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG) or i.file_size>2*1024*1024:
                raise ValueError('Unsafe release entry.')
        m=json.loads(z.read('release.json'))
        if m.get('schema')!=1 or m.get('commit')!=commit or not re.fullmatch(r'\d+\.\d+\.\d+',m.get('version','')) or set(m.get('files',{}))!=names-{'release.json'}:
            raise ValueError('Release manifest mismatch.')
        for name,expected in m['files'].items():
            content=z.read(name)
            if hashlib.sha256(content).hexdigest()!=expected:raise ValueError('Release file digest mismatch.')
            p=where/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(content)
        return m['version']


def install_agent(origin):
    base=Path.home()
    ota,state,unit=fresh_paths(base)
    if not Path('/usr/bin/python3').is_file():raise ValueError('System Python is required.')
    output(['systemctl','--user','show-environment'])
    print('\nSTEP 2: My AI Cloud setup',flush=True)
    print('Coordinator:',origin,flush=True)
    pin=getpass.getpass('Enter the existing 4-digit workspace PIN: ')
    commit,digest,raw=download(origin,pin)
    ota.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.my-ai-cloud-verified-',dir=ota.parent) as temp:
        verified=Path(temp)/'source'
        verified.mkdir(mode=0o700)
        version=extract_checked(raw,commit,verified)
        app=verified/'my-ai-cloud'
        sys.path.insert(0,str(app))
        from linux_ota import verify_stage,private,atomic,save,status
        from linux_agent import enroll,change,exclusive
        print('Verified My AI Cloud release',version,flush=True)
        fresh_paths(base)
        stage=Path(temp)/'ota';private(stage)
        # Stage and run the existing isolated Linux regressions before enrollment.
        target=verify_stage(stage,raw,commit,digest)
        for filename in ('linux_ota.py','linux_release.py'):
            atomic(stage/filename,(target/'my-ai-cloud'/filename).read_bytes())
        save(stage/'current.json',dict(current=commit,previous=None,pending=False))
        atomic(stage/'follow',b'yes');status(stage,'following')
        name=re.sub('[^a-zA-Z0-9_.-]','-',socket.gethostname())[:63]
        fresh_paths(base)
        stage.rename(ota)
        try:
            with exclusive(state,'settings'):
                enroll(state,origin,name,pin,share_inventory=True)
                del pin
                change(state,'resume')
        except BaseException:
            # Only remove our new staged code if no credential was created.
            # Do not overwrite or erase a paired device or any existing service.
            if not os.path.lexists(state/'pairing.json') and not os.path.lexists(unit):
                shutil.rmtree(ota)
                try:(state/'settings.lock').unlink(missing_ok=True);state.rmdir()
                except OSError:pass
            raise
        unit.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with unit.open('xb') as f:f.write(UNIT_CONTENT)
        run(['systemctl','--user','daemon-reload'])
        run(['systemctl','--user','enable','--now',UNIT])
        # User service must make a real authenticated poll before declaring success.
        deadline=time.monotonic()+65
        while time.monotonic()<deadline:
            if (ota/'ready').is_file():break
            time.sleep(1)
        else:raise ValueError('Agent service installed, but the coordinator has not confirmed it yet. Check Devices.')
        print('Agent completed an authenticated coordinator poll. Inventory sharing is enabled; Qwen requires local qualification.',flush=True)
        user=output(['id','-un']).decode().strip()
        linger=output(['loginctl','show-user',user,'-p','Linger','--value']).decode().strip()
        if linger!='yes':
            if input('Keep the agent online after reboot and without SSH login? [Y/n] ').strip().lower() not in ('n','no'):
                run(['sudo','loginctl','enable-linger',user],90)
                linger=output(['loginctl','show-user',user,'-p','Linger','--value']).decode().strip()
        print('Unattended startup:', 'enabled' if linger=='yes' else 'not enabled',flush=True)
        print('Done. Open Devices in My AI Cloud. Automatic Linux updates are enabled.',flush=True)


def main(origin):
    if not ORIGIN.fullmatch(origin) or sys.platform!='linux' or os.getuid()==0 or sys.version_info<(3,11) or platform.machine().lower() not in ('aarch64','arm64','x86_64','amd64'):
        raise ValueError('Expected supported 64-bit Linux with Python 3.11+, regular SSH user and private coordinator address.')
    os.umask(0o077)
    fresh_paths(Path.home())
    connect_network(origin)
    install_agent(origin)


if __name__=='__main__':
    try:
        main(sys.argv[1])
    except (OSError,ValueError,TypeError,KeyError,IndexError,ImportError,subprocess.SubprocessError,zipfile.BadZipFile,http.client.HTTPException) as exc:
        # Do not dump exceptions with command output or credentials.
        print('Setup stopped:',str(exc) if type(exc) is ValueError else type(exc).__name__,flush=True)
        print('Existing installations are never overwritten. If setup was interrupted after staging, review the target before retrying.')
        code=1
    else:code=0
    try:input('Press Enter to close setup. ')
    except (EOFError,KeyboardInterrupt):pass
    sys.exit(code)
