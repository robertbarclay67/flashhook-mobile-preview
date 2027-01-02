"""My AI Cloud 0.5.9 fresh-install preview. Run locally as the regular device owner."""
import concurrent.futures
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import webbrowser

APP = Path(__file__).resolve().parents[1] / 'my-ai-cloud'
sys.path.insert(0, str(APP))
from onboard import tailscale_executable
from headless_remote import install_tailscale, install_agent, fresh_paths, ORIGIN
VERSION = '0.5.9'
KEY = re.compile(r'tskey-auth-[A-Za-z0-9_-]{10,256}')
TAG = re.compile(r'tag:[a-z][a-z0-9-]{0,62}')
SHA = re.compile(r'[a-f0-9]{40}')
HOST = re.compile(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.([a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.ts\.net)')
WIN = sys.platform == 'win32'


class SetupError(Exception):
    pass


def yes(prompt):
    return input(prompt + ' [y/N] ').strip().lower() == 'y'


def command(args, timeout=180):
    return subprocess.run([str(a) for a in args], check=True, timeout=timeout)


def capture(args, timeout=10):
    r = subprocess.run([str(a) for a in args], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=timeout)
    if len(r.stdout) > 2*1024*1024:
        raise SetupError('Unexpected network status.')
    return json.loads(r.stdout)


def status():
    exe = tailscale_executable()
    if not exe:
        return {}, None
    try:
        d = capture([exe, 'status', '--json'])
        me = d.get('Self') or {}
        name = me.get('DNSName', '').rstrip('.').lower()
        suffix = (d.get('CurrentTailnet') or {}).get('MagicDNSSuffix', '').rstrip('.').lower()
        if not suffix:
            m = HOST.fullmatch(name)
            suffix = m.group(1) if m else ''
        running = d.get('BackendState') == 'Running' and me.get('Online') is True and not me.get('Expired')
        return d, suffix if running and HOST.fullmatch(name) and name.partition('.')[2] == suffix else None
    except (ValueError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        return {}, None


def origin_ok(origin, suffix=None):
    return isinstance(origin, str) and bool(ORIGIN.fullmatch(origin)) and (
        suffix is None or origin[8:].partition('.')[2] == suffix)


def ticket_read(path, now=None):
    """Accept either a My AI Cloud ticket or a plain Tailscale auth key.
    Raw keys have no embedded coordinator or expiry: Tailscale checks validity,
    and the owner must select the coordinator after network authorization.
    """
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 8192:
        raise SetupError('Select your one-time setup file or Tailscale auth key text file.')
    try:
        with path.open('rb') as stream:
            raw = stream.read(8193)
        if len(raw)>8192:
            raise ValueError()
        encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
        value = raw.decode(encoding).strip()
        if KEY.fullmatch(value):
            return {'origin':None,'authKey':value}
        d = json.loads(value)
        now = time.time() if now is None else now
        if (not isinstance(d,dict) or set(d) != {'schema','origin','authKey','expiresAt'} or d['schema'] != 1
            or not origin_ok(d['origin']) or not isinstance(d['authKey'],str)
            or not KEY.fullmatch(d['authKey']) or type(d['expiresAt']) is not int
            or not now < d['expiresAt'] <= now + 3600):
            raise ValueError()
        return d
    except (ValueError, TypeError, KeyError):
        raise SetupError('File invalid or expired. Select a one-use auth key text file or a valid My AI Cloud setup file.') from None


def ensure_tailscale():
    if tailscale_executable():
        return
    if not yes('Install official Tailscale as part of My AI Cloud?'):
        raise SetupError('Installation cancelled.')
    if WIN:
        winget = shutil.which('winget.exe')
        if not winget:
            raise SetupError('Windows App Installer (WinGet) is required. Enable it and rerun.')
        command([winget, 'install', '--id', 'Tailscale.Tailscale', '--exact', '--source', 'winget',
                 '--accept-package-agreements', '--accept-source-agreements'], 900)
    else:
        install_tailscale()
    if not tailscale_executable():
        raise SetupError('Tailscale installation is not ready. Restart setup.')


def connect(ticket=None):
    ensure_tailscale()
    d, suffix = status()
    if suffix:
        if ticket and ticket.get('origin') and not origin_ok(ticket['origin'], suffix):
            raise SetupError('Already connected to a different tailnet. No network settings changed.')
        if ticket:
            print('Already connected to Tailscale; the supplied key will not be used.')
        return suffix
    exe = tailscale_executable()
    if not WIN and not d:
        if yes('Start the Tailscale service?'):
            command(['sudo','systemctl','enable','--now','tailscaled'])
            d, suffix = status()
            if suffix:
                if ticket and ticket.get('origin') and not origin_ok(ticket['origin'],suffix):
                    raise SetupError('Already connected to a different tailnet. No pairing attempted.')
                return suffix
    if d.get('BackendState') == 'NeedsMachineAuth':
        raise SetupError('Tailnet device approval is pending. Approve this device and rerun.')
    if d.get('BackendState') not in ('NeedsLogin','Stopped'):
        raise SetupError('Tailscale is not ready. Check its system service and rerun.')
    if d.get('BackendState') == 'Stopped' and ticket:
        raise SetupError('An existing Tailscale profile is stopped. Reconnect it before using a setup file.')
    prefix = [] if WIN else ['sudo']
    if ticket:
        if not ticket.get('origin'):
            print('Use only a single-use auth key created for your own Tailscale network.')
            if not yes('Authorize this device with the selected key file?'):
                raise SetupError('Cancelled.')
        # Key stays out of command line arguments and logs. One-off key is read by CLI from file.
        with tempfile.TemporaryDirectory(prefix='my-ai-cloud-key-') as tmp:
            path = Path(tmp)/'key'
            with path.open('x',encoding='ascii') as stream:
                if not WIN:os.fchmod(stream.fileno(),0o600)
                stream.write(ticket['authKey'])
            command([*prefix,exe,'up','--auth-key=file:'+str(path),'--timeout=120s'],135)
    else:
        print('Authorize the private network in the official Tailscale sign-in browser.')
        if not yes('Continue with Tailscale authorization?'):
            raise SetupError('Authorization cancelled.')
        try:command([*prefix,exe,'up','--timeout=120s'],135)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):pass
    for _ in range(20):
        d, suffix = status()
        if suffix:
            if ticket and ticket.get('origin') and not origin_ok(ticket['origin'],suffix):
                raise SetupError('Connected tailnet does not match the setup file. No pairing attempted.')
            return suffix
        if d.get('BackendState') == 'NeedsMachineAuth':
            raise SetupError('Approve this device in your tailnet and rerun setup.')
        time.sleep(1)
    raise SetupError('Tailscale authorization is not complete. Rerun after connecting.')


def probe(origin):
    if not origin_ok(origin):return False
    conn = http.client.HTTPSConnection(origin[8:],timeout=2)
    try:
        conn.request('GET','/',headers={'Accept':'text/html'})
        r=conn.getresponse()
        body=r.read(96*1024)
        return (r.status==200 and b'<title>My AI Cloud</title>' in body and
                b'id="screen"' in body and b'src="/phone.js"' in body)
    except (OSError,http.client.HTTPException):
        return False
    finally:conn.close()


def discover(d,suffix):
    # Only known online peers in the connected tailnet. One HTTPS GET, no PIN.
    raw = [d.get('Self') or {},*(d.get('Peer') or {}).values()]
    candidates = sorted({'https://'+p.get('DNSName','').rstrip('.').lower()
        for p in raw if isinstance(p,dict) and p.get('Online') is True
        and origin_ok('https://'+p.get('DNSName','').rstrip('.').lower(),suffix)})[:32]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        return [o for o,ok in zip(candidates,pool.map(probe,candidates)) if ok]


def choose_origin(suffix,preferred=None):
    if preferred:
        if not origin_ok(preferred,suffix) or not probe(preferred):
            raise SetupError('The setup file coordinator is not reachable over private HTTPS.')
        if not yes('Join existing workspace at '+preferred+'?'):
            raise SetupError('Setup cancelled.')
        return preferred
    d,_ = status()
    found=discover(d,suffix)
    print('Available My AI Cloud workspaces:')
    for i,o in enumerate(found,1):print(f'  {i}. {o}')
    selection=input('Choose a number, or enter the private coordinator HTTPS address: ').strip()
    if selection.isdigit() and 1<=int(selection)<=len(found):selection=found[int(selection)-1]
    if not origin_ok(selection,suffix) or not probe(selection):
        raise SetupError('Coordinator not found. Check the address and that the coordinator is online.')
    return selection


def api_json(url,data,headers):
    # Fixed vendor HTTPS endpoints; no redirects or credential-bearing URL parameters.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(NoRedirect())
    request=urllib.request.Request(url,data=data,headers=headers,method='POST')
    try:
        with opener.open(request,timeout=20) as reply:
            raw=reply.read(65537)
        if len(raw)>65536:raise ValueError()
        return json.loads(raw)
    except (OSError,ValueError):
        raise SetupError('Tailscale refused the request or is unavailable. Check scoped credentials and tag permissions.') from None


def one_time_key(client_id,secret,tag,preapproved):
    if not TAG.fullmatch(tag):
        raise SetupError('Enter the exact authorized tag, e.g. tag:my-ai-cloud-agent.')
    token=api_json('https://api.tailscale.com/api/v2/oauth/token',
        urllib.parse.urlencode({'grant_type':'client_credentials','client_id':client_id,'client_secret':secret}).encode(),
        {'Content-Type':'application/x-www-form-urlencoded'}).get('access_token')
    if not isinstance(token,str) or not token or len(token)>4096 or any(c in token for c in '\r\n'):
        raise SetupError('Tailscale did not return an access token.')
    data={'capabilities':{'devices':{'create':{'reusable':False,'ephemeral':False,
        'preauthorized':bool(preapproved),'tags':[tag]}}},'expirySeconds':3600,
        'description':'My AI Cloud one-time device setup'}
    key=api_json('https://api.tailscale.com/api/v2/tailnet/-/keys',json.dumps(data).encode(),
        {'Content-Type':'application/json','Authorization':'Bearer '+token}).get('key')
    if not isinstance(key,str) or not KEY.fullmatch(key):
        raise SetupError('Tailscale did not return an auth key.')
    return key


def choose_file(save=False):
    if WIN:
        import tkinter as tk
        from tkinter import filedialog
        root=tk.Tk()
        root.withdraw()
        try:
            return (filedialog.asksaveasfilename(title='Save one-time setup file on your USB drive',
                        initialfile='MyAICloud-Setup.json',defaultextension='.json',
                        filetypes=[('My AI Cloud setup file','*.json')]) if save else
                    filedialog.askopenfilename(title='Select setup file or one-time Tailscale auth key',
                        filetypes=[('Setup JSON or auth key text','*.json *.txt *.key'),('All files','*.*')]))
        finally:root.destroy()
    return input('Path to the one-time USB setup file: ').strip().strip('"')


def prepare(suffix):
    from maintenance import protect, atomic
    origin=choose_origin(suffix)
    config=Path(os.environ['LOCALAPPDATA'])/'MyAICloud'/'provisioning.dpapi'
    if config.exists() and yes('Use the saved scoped Tailscale authorization for this tailnet?'):
        creds=json.loads(protect(config.read_bytes(),True))
        if creds.get('suffix')!=suffix:
            raise SetupError('Saved authorization belongs to another tailnet.')
    else:
        print('One-time administrator setup: create a Tailscale OAuth client with auth_keys scope and a dedicated tag.')
        print('Only grant the tag the private HTTPS access needed to reach your coordinator.')
        if yes('Open Tailscale admin trust credentials?'):
            webbrowser.open('https://login.tailscale.com/admin/settings/trust-credentials')
        creds={'suffix':suffix,'clientId':input('OAuth client ID: ').strip(),
               'secret':getpass.getpass('OAuth client secret (not displayed): '),
               'tag':input('Authorized device tag: ').strip()}
        if not creds['clientId'] or not creds['secret'] or not TAG.fullmatch(creds['tag']):
            raise SetupError('Missing or invalid scoped authorization.')
    dest=Path(choose_file(save=True))
    if not dest.is_absolute() or dest.suffix.lower()!='.json' or not dest.parent.is_dir() or dest.exists():
        raise SetupError('Select a new .json file on your trusted USB drive. Existing files are never replaced.')
    preapproved=yes('Pre-approve this one device if your tailnet requires device approval?')
    if not yes('Create a single-use, one-hour Tailscale setup file for '+origin+'?'):
        raise SetupError('Cancelled.')
    key=one_time_key(creds['clientId'],creds['secret'],creds['tag'],preapproved)
    with dest.open('x',encoding='utf-8') as f:
        json.dump({'schema':1,'origin':origin,'authKey':key,'expiresAt':int(time.time())+3540},f)
    if not config.exists() or yes('Replace the saved authorization with this scoped client?'):
        if yes('Remember this authorization securely under this Windows account?'):
            config.parent.mkdir(parents=True,exist_ok=True)
            atomic(config,protect(json.dumps(creds).encode()))
    print('Setup file created. Keep it physically private. No workspace PIN is stored on it.')


def fresh_windows():
    base=Path(os.environ['LOCALAPPDATA'])
    existing=(base/'FlashHookQwen',base/'CloudRuntime027'/'ota-management',base/'MyAICloud'/'coordinator-state',
              base/'MyAICloud'/'coordinator-management')
    if any(p.exists() for p in existing):
        raise SetupError('Existing coordinator or worker state found. Use its managed upgrade path; no changes made.')


def worker(origin,revision):
    fresh_windows()
    import tkinter
    home=Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    home.mkdir()
    with (home/'worker.json').open('x',encoding='utf-8') as f:
        json.dump({'package':str(APP.parent),'commit':revision},f)
    launch_windows_agent(home,origin)
    print('In the My AI Cloud Agent window, enter your existing 4-digit PIN and select Pair device.')
    print('Enable Start at Windows sign-in and Auto-resume sharing if desired. Preview OTA following is off initially.')


def launch_windows_agent(home,origin=None):
    from windows_shortcuts import repair_and_launch
    try:
        links=repair_and_launch(home,Path(sys.executable),origin)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        raise SetupError('Could not open the managed agent. Existing pairing was retained. Check the local Python or agent installation.') from None
    if links:
        print('Desktop and Start menu shortcuts are ready: My AI Cloud Agent.')
    else:
        print('Agent launch requested, but Windows could not create both shortcuts. Use Repair / relaunch again to retry.')
    print('The new agent launch is independent of this setup window. You may close setup.')


def repair_windows_agent():
    home=Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    if not (home/'worker.json').is_file():
        raise SetupError('No existing managed Windows agent found. Choose Join existing workspace only for a new device.')
    print('Repairing launcher and shortcuts only. Existing registration, PIN, settings and Tailscale are preserved.')
    launch_windows_agent(home)
    print('If already running in an old CMD window, Exit agent after current work finishes, then open the new desktop shortcut.')


def serve_setup(origin):
    exe=tailscale_executable()
    before=capture([exe,'serve','status','--json'])
    target='http://127.0.0.1:47844'
    # Do not overwrite existing routes, TCP or Funnel configuration.
    if before:
        web=before.get('Web') or {}
        expected=(web.get(origin[8:]+':443') or {}).get('Handlers') or {}
        if (expected.get('/') or {}).get('Proxy')==target and not before.get('AllowFunnel'):
            return
        raise SetupError('Existing Tailscale Serve configuration found. Preserve it and review manually.')
    if not yes('Enable tailnet-only HTTPS for your new My AI Cloud coordinator?'):
        raise SetupError('Cancelled.')
    import ctypes
    args=subprocess.list2cmdline(['serve','--bg','--https=443',target])
    if ctypes.windll.shell32.ShellExecuteW(None,'runas',exe,args,None,1)<=32:
        raise SetupError('Windows administrator permission was not granted.')
    for _ in range(30):
        time.sleep(2)
        route=capture([exe,'serve','status','--json'])
        handlers=((route.get('Web') or {}).get(origin[8:]+':443') or {}).get('Handlers') or {}
        if (handlers.get('/') or {}).get('Proxy')==target and not route.get('AllowFunnel'):return
    raise SetupError('Private HTTPS not ready. Enable HTTPS certificates in Tailscale if requested, and rerun.')


def coordinator(revision,suffix):
    fresh_windows()
    me=(status()[0].get('Self') or {}).get('DNSName','').rstrip('.').lower()
    origin='https://'+me
    if not origin_ok(origin,suffix):raise SetupError('Private coordinator DNS name unavailable.')
    if not yes('Create a NEW independent workspace on this computer?'):
        raise SetupError('Cancelled.')
    # Refuse another local server even if it is not part of a known managed directory.
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1',47844))==0:raise SetupError('Coordinator port already in use.')
    serve_setup(origin)
    from coordinator import Store
    base=Path(os.environ['LOCALAPPDATA'])/'MyAICloud'
    home=base/'coordinator-management'
    state=base/'coordinator-state'
    state.mkdir(parents=True)
    Store(state/'projects.sqlite3')
    conf=state/'config.json'
    conf.write_text(json.dumps({'director':'coordinator','nodes':[{'id':'coordinator',
        'label':socket.gethostname()[:100],'transport':'local','capabilities':['qwen','shapecast']}]}))
    command([sys.executable,'-E','-s',APP/'managed.py','--setup','--home',home,'--config',conf,
             '--state-dir',state,'--private-origin',origin,'--commit',revision],600)
    subprocess.Popen([sys.executable,'-E','-s',str(APP/'managed.py'),'--home',str(home)],
                     cwd=APP,creationflags=subprocess.CREATE_NEW_CONSOLE)
    for _ in range(30):
        if probe(origin):
            webbrowser.open(origin)
            print('Workspace ready:',origin)
            return
        time.sleep(1)
    print('Coordinator started; private HTTPS not yet confirmed. Keep its console open and check the status.')


def main(revision):
    if not SHA.fullmatch(revision) or sys.version_info<(3,11):
        raise SetupError('Verified source and Python 3.11+ are required.')
    if not WIN and (sys.platform!='linux' or os.getuid()==0):
        raise SetupError('Run as a regular 64-bit Linux user.')
    print('My AI Cloud v'+VERSION+' — fresh setup')
    print('1. Join existing workspace')
    if WIN:
        print('2. Set up the first coordinator')
        print('3. Prepare one-time USB setup file for another device (trusted PC)')
        print('4. Repair / relaunch existing Windows agent')
    choice=input('Select: ').strip()
    if choice not in (('1','2','3','4') if WIN else ('1',)):
        raise SetupError('Cancelled.')
    if choice=='1':
        if WIN:fresh_windows()
        else:fresh_paths(Path.home())
        file=choose_file() if yes('Use a one-time setup file or Tailscale auth key file to skip sign-in?') else ''
        if not file and yes('No setup file selected. Cancel instead of continuing?'):
            raise SetupError('Cancelled.')
        path=Path(file) if file else None
        ticket=ticket_read(path) if path else None
        suffix=connect(ticket)
        origin=choose_origin(suffix,ticket.get('origin') if ticket else None)
        if ticket and yes('Remove the selected setup/auth key file now? (Revoke the key in Tailscale if it was not used.)'):
            path.unlink()
        if WIN:worker(origin,revision)
        else:install_agent(origin)
    elif choice=='2':
        fresh_windows()
        coordinator(revision,connect())
    elif choice=='4':
        repair_windows_agent()
    else:
        _,suffix=status()
        if not suffix:raise SetupError('Prepare setup only on an already connected, trusted Windows PC.')
        prepare(suffix)


if __name__=='__main__':
    try:main(sys.argv[1])
    except SetupError as exc:
        print('Setup stopped:',exc)
        sys.exit(1)
    except (Exception,KeyboardInterrupt):
        # Never echo arguments, OAuth response bodies, credentials or PINs.
        print('Setup stopped. Check the prerequisite, network, or existing installation. No credential is displayed.')
        sys.exit(1)
