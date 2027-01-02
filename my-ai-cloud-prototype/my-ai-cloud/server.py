"""My AI Cloud local web coordinator. Inherits the bridge's origin/auth boundary."""
import argparse
import discovery
import telemetry
from references import References
import getpass
import os
from pathlib import Path
import secrets
import re
import threading
import sys

from common import Manager, Problem
from bridge import BridgeServer, Handler
from outbound import Directory
from coordinator import Coordinator, Store
from nodes import load_config, NodeClient
from previews import Previews, MAX_PREVIEW
from print_exports import PrintProjects, generate, MAX_FILE
from print_previews import candidate, thumbnails
from assembly import Assemblies
from connectors import coupon

WEB = Path(__file__).with_name('web')


class InstanceLock:
    def __init__(self, state_dir):
        path = Path(state_dir) / 'coordinator.lock'
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open('a+b')
        self.file.write(b'0'); self.file.flush(); self.file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Problem(409, 'Another coordinator already owns this state folder.') from None

    def close(self):
        self.file.close()


class CloudServer(BridgeServer):
    allow_private_pin = True

    def __init__(self, port, passphrase, coordinator, private_origin=None):
        self.activity = threading.Lock()
        self.writers = 0
        self.draining = False
        self.control = None
        self.gpu_apps = None
        self.slicing = None
        self.interfaces = None
        self.coordinator = coordinator
        self.references = References(coordinator)
        self.previews = Previews(coordinator.store)
        self.preview_slot = threading.BoundedSemaphore(2)
        self.print_projects = PrintProjects(self.previews)
        self.assemblies = Assemblies(self.previews)
        self.print_slot = threading.BoundedSemaphore(1)
        super().__init__(port, passphrase, Manager(), private_origin=private_origin)
        self.paired = Directory(coordinator) if self.secure_browser and not getattr(coordinator,'demo',False) else None
        self.RequestHandlerClass = CloudHandler


class CloudHandler(Handler):
    def run(self, mutation):
        writer = mutation and self.path != '/api/cloud/maintenance'
        with self.server.activity:
            if self.server.draining:
                self.close_connection=True
                return self.send(503, {'error':'Maintenance underway.'})
            if writer:self.server.writers+=1
        try:return self.dispatch(mutation)
        finally:
            if writer:
                with self.server.activity:self.server.writers-=1

    def dispatch(self, mutation):
        if self.path == '/api/worker':
            try:
                self.boundary(True)
                if not mutation or not self.server.paired or self.headers.get('Cookie') or self.headers.get('Sec-Fetch-Mode'):
                    raise Problem(403,'Private worker connection required.')
                data = self.body()
                if data.get('action') in ('pair-workspace-pin','linux-bootstrap'):
                    if not (self.server.control and self.server.secure_browser and self.server.pin_mode
                            and not getattr(self.server.coordinator,'demo',False)):
                        raise Problem(403,'Managed private HTTPS required.')
                    from outbound import VERSION
                    bootstrap=data['action']=='linux-bootstrap'
                    fields={'action','version','pin'} if bootstrap else {'action','version','name','pin'}
                    if (set(data)!=fields or data['version']!=VERSION
                            or type(data['pin']) is not str or not re.fullmatch('[0-9]{4}',data['pin'])
                            or (not bootstrap and (type(data['name']) is not str or not re.fullmatch('[a-zA-Z0-9_.-]{1,63}',data['name'])))
                            or self.headers.get('Authorization')):
                        raise Problem(400,'Invalid workspace pairing request.')
                    self.verify_unlock_secret(data['pin'])
                    if bootstrap:
                        import base64
                        from linux_release import MAX_ARCHIVE
                        hub=self.server.paired
                        bundle=hub.linux_bundle
                        if not bundle or bundle['commit']!=hub.release or not 0<len(bundle['raw'])<=MAX_ARCHIVE:
                            raise Problem(409,'Linux release not ready. Try again after the coordinator loads the release.')
                        result=dict(commit=bundle['commit'],sha256=bundle['sha256'],size=len(bundle['raw']),
                                    archive=base64.b64encode(bundle['raw']).decode('ascii'))
                    else:
                        result=self.server.paired.pair_workspace_pin(data['name'])
                else:
                    result=self.server.paired.request(data,self.headers.get('Authorization',''))
                if isinstance(result,bytes):
                    return self.send(200,result,'application/octet-stream')
                return self.send(200,result)
            except Problem as e:
                return self.send(e.status, {'error':e.message})
            except Exception:
                return self.send(400, {'error':'Worker request failed.'})
        if self.path.startswith('/api/print/'):
            return self.print_export(mutation)
        if self.path.startswith('/api/preview/'):
            return self.preview(mutation)
        if not self.path.startswith('/api/cloud/'):
            # Keep session bootstrap/unlock/lock. Legacy engine routes are not
            # exposed here, so all project generation passes the coordinator.
            if self.path.startswith('/api/') and self.path not in ('/api/session', '/api/unlock', '/api/lock'):
                try:
                    if mutation:
                        self.body()
                    self.boundary(mutation)
                    return self.send(404, {'error': 'Use a My AI Cloud workflow.'})
                except Problem as e:
                    return self.send(e.status, {'error': e.message})
            return super().run(mutation)
        try:
            # Reading bounded, well-framed JSON has no side effects and avoids
            # Windows resetting a rejected POST before the error is delivered.
            data = self.body() if mutation else None
            self.boundary(mutation)
            if not mutation:
                raise Problem(405, 'Cloud API requires a same-origin JSON POST.')
            _, session = self.session()
            self.csrf(session)
            owner = session.setdefault('cloudOwner', secrets.token_hex(24))
            cloud = self.server.coordinator
            route = self.path.removeprefix('/api/cloud/')
            if route == 'pairing':
                if not self.server.paired:
                    raise Problem(403,'Pairing requires private HTTPS mode.')
                result = self.server.paired.manage(data)
            elif route == 'slicing':
                if not (self.server.slicing and self.server.control and self.server.secure_browser and
                        self.server.pin_mode and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Slicing requires a private, managed coordinator.')
                result=self.server.slicing.handle(data,session)
                if isinstance(result,bytes):
                    return self.send(200,result,'application/octet-stream')
            elif route == 'gpu-apps':
                if not (self.server.gpu_apps and self.server.control and self.server.secure_browser
                        and self.server.pin_mode and not getattr(cloud,'demo',False)):
                    raise Problem(403,'GPU app controls require a private managed Windows coordinator.')
                result=self.server.gpu_apps.handle(data,session,owner,self.server.control)
            elif route == 'enrollment':
                import enrollment
                result=enrollment.manage(self.server,data)
            elif route == 'interface-device':
                if not (self.server.interfaces and self.server.control and self.server.secure_browser and self.server.pin_mode
                        and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Managed private HTTPS required.')
                result=self.server.interfaces.manage(data,self.server.control.verify_desktop_pin)
            elif route == 'headless-wizard':
                if not (self.server.paired and self.server.control and self.server.secure_browser
                        and self.server.pin_mode and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Managed private HTTPS required.')
                if data!={}:raise Problem(400,'Invalid setup request.')
                from headless_wizard import wizard_archive
                return self.send(200,wizard_archive(self.server.origin),'application/zip')
            elif route == 'tailscale-discovery':
                if not (self.server.paired and self.server.control and self.server.secure_browser
                        and self.server.pin_mode and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Managed private HTTPS required.')
                if set(data)!={'pin'}:
                    raise Problem(400,'Invalid discovery request.')
                self.server.control.verify_desktop_pin(data['pin'])
                from private_link import discover
                result=discover()
            elif route == 'inventory-refresh':
                if not (self.server.control and self.server.secure_browser and self.server.pin_mode
                        and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Managed private HTTPS required.')
                if set(data)!={'node'} or type(data['node']) is not str:
                    raise Problem(400,'Invalid discovery request.')
                nid=data['node']
                probe=getattr(self.server,'inventory_probes',{}).get(nid)
                if probe:
                    probe.refresh()
                    result={'queued':True}
                elif self.server.paired:
                    result=self.server.paired.refresh_inventory(nid)
                else:
                    raise Problem(404,'Unknown device.')
            elif route == 'sharing':
                if not (self.server.control and self.server.secure_browser and self.server.pin_mode
                        and not getattr(cloud,'demo',False)):
                    raise Problem(403,'Managed private HTTPS required.')
                self.server.control.verify_desktop_pin(data.get('pin'))
                result=cloud.sharing.save(data.get('node'),data.get('rule'))
            elif route == 'priority':
                result=cloud.set_priority(data.get('node'),data.get('enabled'))
            elif route == 'recover-image':
                from image_retry import recovery
                if not self.server.preview_slot.acquire(False):raise Problem(409,'Another preview is loading.')
                try:result=recovery(cloud,data,session,owner)
                finally:self.server.preview_slot.release()
            elif route == 'references':
                result = self.server.references.handle(session,data)
            elif route == 'maintenance':
                if not self.server.control or not self.server.secure_browser or getattr(cloud,'demo',False):
                    if data.get('action')!='status':raise Problem(403,'Managed launch required.')
                    result={'enabled':False}
                else:
                    result=self.server.control.handle(self.server,data)
            elif route == 'snapshot':
                result = cloud.snapshot(owner)
                devices = self.server.paired.telemetry() if self.server.paired else {}
                for node in result['nodes']:
                    if node['transport'] == 'local' and not result['demo']:
                        devices[node['id']] = dict(load=telemetry.sample(), age=0, status='Coordinator',
                                                   revision=self.server.paired.release if self.server.paired else None)
                for nid,monitor in cloud.resources.items():
                    devices[nid]['vram']=monitor.current
                result['devices'] = devices
                if (self.server.paired and self.server.control and self.server.pin_mode and not result['demo']):
                    import enrollment
                    probe=getattr(self.server,'link_status',None)
                    link=probe() if probe else dict(transport='tailscale',state='unknown')
                    result['network']=dict(link,members=enrollment.member_summary(self.server.paired),pending=self.server.paired.history.pending())
                if self.server.slicing:
                    try:result['slicing']=self.server.slicing.snapshot()
                    except Exception:result['slicing']=dict(enabled=False)
                if self.server.gpu_apps:
                    try:result['deviceApps']=self.server.gpu_apps.snapshot(owner)
                    except Exception:
                        result['deviceApps']=dict(enabled=False,reason='GPU app status unavailable.')
                if self.server.interfaces and self.server.control and self.server.secure_browser and self.server.pin_mode and not result['demo']:
                    result['interfaces']=self.server.interfaces.snapshot(data.get('interfaceKey'),data.get('interfaceReport'))
                if self.server.control:result['updates']=self.server.control.info()
                if not result['demo']:
                    discovery.include_host(result, getattr(self.server, 'inventory_probes', {}))
                    for nid, device in devices.items():
                        if device.get('inventory') and nid in getattr(self.server, 'inventory_probes', {}):
                            local_worker = getattr(cloud.clients.get(nid), 'worker', None)
                            device['performance'] = getattr(local_worker, 'performance', None)
            elif route == 'nodes':
                result = cloud.directory()
            elif route == 'create':
                result = cloud.create(data.get('brief'), data.get('constraints', ''), data.get('assetNode'), data.get('textNode'), split=data.get('split') is True)
            elif route == 'schema':
                result = cloud.schema(data.get('workflowId'))
            elif route == 'prepare':
                result = cloud.prepare(data.get('workflowId'), data.get('payload'), owner)
            elif route == 'start':
                result = cloud.start(data.get('workflowId'), data.get('reviewId'), data.get('approved'), owner)
            elif route == 'reconcile':
                result = cloud.reconcile(data.get('workflowId'))
            elif route == 'cancel':
                result = cloud.cancel(data.get('workflowId'))
            else:
                raise Problem(404, 'Unknown coordinator route.')
            self.send(200, result)
        except Problem as e:
            self.send(e.status, {'error': e.message})
        except Exception:
            self.send(500, {'error': 'Coordinator request failed. No automatic generation retry was made.'})

    def preview(self, mutation):
        # All model bytes require the same session, origin and CSRF checks as
        # workflows. No user paths, URL fetching, or provider export requests.
        try:
            self.boundary(mutation)
            if not mutation:
                raise Problem(405, 'Use an authenticated same-origin POST.')
            _, session = self.session()
            self.csrf(session)
            match = re.fullmatch(r'/api/preview/(info|attach|view)/([A-Za-z0-9_-]{1,80})', self.path)
            if not match or getattr(self.server.coordinator, 'demo', False):
                raise Problem(404, 'Model attachments are available only for real completed jobs.')
            action, wid = match.groups()
            previews = self.server.previews
            if not self.server.preview_slot.acquire(blocking=False):
                raise Problem(429, 'Model transfer is busy. Try again later.')
            try:
                if action == 'attach':
                    previews.job(wid)
                    lengths = self.headers.get_all('Content-Length', [])
                    if self.headers.get_all('Content-Type') != ['model/gltf-binary']:
                        raise Problem(415, 'Choose a GLB model.')
                    if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
                        raise Problem(400, 'A single Content-Length is required.')
                    size = int(lengths[0])
                    if not 28 <= size <= MAX_PREVIEW:
                        raise Problem(413, 'GLB preview must be at most 32 MiB.')
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise Problem(400, 'Incomplete model transfer.')
                    return self.send(200, previews.attach(wid, raw))
                self.body()
                if action == 'info':
                    return self.send(200, previews.info(wid))
                return self.send(200, previews.read(wid), 'model/gltf-binary')
            finally:
                self.server.preview_slot.release()
        except Problem as e:
            self.close_connection = True
            self.send(e.status, {'error': e.message})
        except (OSError, TimeoutError):
            self.close_connection = True
        except Exception:
            self.close_connection = True
            self.send(500, {'error': 'Model preview could not be read or saved. No generation was submitted.'})

    def print_export(self, mutation):
        try:
            self.boundary(mutation)
            if not mutation:
                raise Problem(405, 'Use an authenticated same-origin POST.')
            _, session = self.session()
            self.csrf(session)
            match = re.fullmatch(r'/api/print/(info|generate|attach|download|preview|native-views|native-image|coupon|assembly-info|assembly-inspect|assembly-build|assembly-preview|assembly-download)/([A-Za-z0-9_-]{1,80})', self.path)
            if not match or getattr(self.server.coordinator, 'demo', False):
                raise Problem(404, 'Print exports require a real completed asset job.')
            action,wid=match.groups()
            projects=self.server.print_projects
            # A phone can request a download before the preceding response finishes cleanup.
            if not self.server.print_slot.acquire(timeout=0.25):
                raise Problem(429, 'Print preparation is busy. Try again later.')
            heavy=False
            try:
                if action in ('generate','preview','assembly-build','assembly-inspect','assembly-preview','assembly-download','coupon'):
                    self.server.coordinator.begin_print()
                    heavy=True
                projects.previews.job(wid)
                if action=='attach':
                    modes=self.headers.get_all('X-FlashHook-Print-Mode',[])
                    lengths=self.headers.get_all('Content-Length',[])
                    if len(modes)!=1 or modes[0] not in {'ams','no-ams','manual','single'}:
                        raise Problem(400,'Select an explicit print mode.')
                    if self.headers.get_all('Content-Type')!=['model/3mf']:
                        raise Problem(415,'Attach a Bambu Studio 3MF project.')
                    if len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,10}',lengths[0]):
                        raise Problem(400,'A single Content-Length is required.')
                    n=int(lengths[0])
                    if not 22<=n<=MAX_FILE:raise Problem(413,'Project exceeds 32 MiB.')
                    raw=self.rfile.read(n)
                    if len(raw)!=n:raise Problem(400,'Incomplete upload.')
                    return self.send(200,projects.attach(wid,modes[0],raw))
                data=self.body()
                if action=='assembly-info':
                    return self.send(200,self.server.assemblies.info(wid))
                if action=='assembly-inspect':
                    return self.send(200,self.server.assemblies.inspect(wid,data))
                if action=='assembly-build':
                    return self.send(200,self.server.assemblies.build(wid,data))
                if action in ('assembly-preview','assembly-download'):
                    preview=action=='assembly-preview'
                    return self.send(200,self.server.assemblies.read(wid,data.get('revision'),'preview' if preview else 'bundle'),'model/gltf-binary' if preview else 'application/zip')
                if action=='info':
                    return self.send(200,projects.info(wid))
                if action=='coupon':
                    return self.send(200,coupon(data.get('diameterMm'),data.get('lengthMm')),'model/3mf')
                if action=='download':
                    mode=data.get('mode')
                    if not isinstance(mode,str):raise Problem(400,'Select a print mode.')
                    return self.send(200,projects.read(wid,mode),'model/3mf')
                if action in ('native-views','native-image'):
                    mode=data.get('mode')
                    if not isinstance(mode,str):raise Problem(400,'Select a print mode.')
                    raw=projects.read(wid,mode)
                    if action=='native-views':
                        return self.send(200,thumbnails(raw))
                    return self.send(200,thumbnails(raw,data),'image/png')
                raw=projects.previews.read(wid)
                if 'manufacturing' in data:
                    from manufacturing import split
                    from print_exports import export_parts
                    from print_previews import scenes_for_parts
                    mode=data.get('mode')
                    if mode not in ('ams','no-ams'):raise Problem(400,'Choose AMS or No AMS.')
                    parts,dims=split(raw,data)
                    if action=='preview':
                        result=scenes_for_parts(parts,dims,mode,data['printer'])
                        mime='model/gltf-binary'
                    else:
                        result,mime,_=export_parts(parts,mode,dims)
                    if len(result)>MAX_FILE:raise Problem(413,'Prepared file exceeds 32 MiB.')
                    return self.send(200,result,mime)
                if action=='preview':
                    result=candidate(raw,data.get('mode'),data.get('printer'),data.get('sizeMm'),data.get('colors'))
                    return self.send(200,result,'model/gltf-binary')
                result,mime,_=generate(raw,data.get('mode'),data.get('printer'),data.get('sizeMm'),data.get('colors'))
                if len(result)>MAX_FILE:raise Problem(413,'Candidate exceeds the 32 MiB download limit.')
                return self.send(200,result,mime)
            finally:
                if heavy:self.server.coordinator.end_print()
                self.server.print_slot.release()
        except Problem as e:
            self.close_connection=True
            self.send(e.status,{'error':e.message})
        except (OSError,TimeoutError):
            self.close_connection=True
        except Exception:
            self.close_connection=True
            self.send(500,{'error':'Print preparation failed; the original asset and provider jobs were not modified.'})

    def get(self):
        files = {'/': ('phone.html', 'text/html; charset=utf-8'),
                 '/director.html': ('index.html', 'text/html; charset=utf-8'),
                 '/phone.html': ('phone.html', 'text/html; charset=utf-8'),
                 '/phone.css': ('phone.css', 'text/css; charset=utf-8'),
                 '/phone.js': ('phone.js', 'text/javascript; charset=utf-8'),
                 '/phone-tug.svg': ('phone-tug.svg', 'image/svg+xml'),
                 '/print-source.js': ('print-source.js', 'text/javascript; charset=utf-8'),
                 '/print-review.css': ('print-review.css', 'text/css; charset=utf-8'),
                 '/print-batch.js': ('print-batch.js', 'text/javascript; charset=utf-8'),
                 '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/model-preview.js': ('model-preview.js', 'text/javascript; charset=utf-8'),
                 '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if self.path in files:
            filename, mime = files[self.path]
            content = (WEB / filename).read_bytes()
            if self.path in ('/', '/phone.html', '/director.html') and self.server.pin_mode:
                content = (content.replace(b'Session passphrase', b'4-digit PIN')
                           .replace(b'Enter the session passphrase from the coordinator launch window.', b'Enter the PIN you set on the AI PC.')
                           .replace(b'minlength="12" maxlength="256"', b'inputmode="numeric" pattern="[0-9]{4}" minlength="4" maxlength="4"'))
            return self.send(200, content, mime)
        return super().get()


def main():
    parser = argparse.ArgumentParser(description='My AI Cloud two-task prototype')
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('config.local.json'))
    parser.add_argument('--state-dir', type=Path, default=Path(__file__).with_name('state'))
    parser.add_argument('--port', type=int, default=47841)
    parser.add_argument('--private-origin', help='Optional exact existing HTTPS Tailscale device origin; no network settings are changed.')
    parser.add_argument('--managed-dir',type=Path)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be between 1024 and 65535.')
    try:
        config = load_config(args.config)
    except Exception:
        parser.error('Node configuration is invalid. See README.md and the cluster example.')
    if args.managed_dir:
        from maintenance import Control, credentials, read
        state=read(args.managed_dir/'current.json')
        if not args.private_origin or args.private_origin!=state['origin'] or str(args.state_dir)!=state['state'] or str(args.config)!=state['config'] or args.port!=state['port']:
            parser.error('Managed launch settings mismatch.')
        secret=credentials(args.managed_dir)
        phrase=secret.pop('pin')
        if not re.fullmatch('[0-9]{4}',phrase):parser.error('Invalid saved PIN.')
    else:
        if not sys.stdin.isatty():
            parser.error('Launch in an interactive terminal to create a hidden session passphrase.')
        prompt = '4-digit PIN or 12–256 character passphrase' if args.private_origin else '12–256 character passphrase'
        phrase = getpass.getpass(f'Create My AI Cloud session ({prompt}): ')
        pin = args.private_origin and re.fullmatch(r'[0-9]{4}', phrase)
        if not pin and not 12 <= len(phrase) <= 256:
            parser.error(f'Expected {prompt}.')
        if phrase != getpass.getpass('Confirm PIN: ' if pin else 'Confirm session passphrase: '):
            parser.error('Confirmation did not match.')
        del pin
    lock = InstanceLock(args.state_dir)
    cloud = None
    server = None
    try:
        clients = {n['id']: NodeClient(n, args.state_dir / 'workers') for n in config['nodes']}
        cloud = Coordinator(config, clients, Store(args.state_dir / 'projects.sqlite3'))
        server = CloudServer(args.port, phrase, cloud, private_origin=args.private_origin)
        del phrase
        if args.managed_dir:
            server.control=Control(args.managed_dir,secret)
            if (sys.platform=='win32' and server.pin_mode and server.secure_browser
                    and len(cloud.resources)==1 and not getattr(cloud,'demo',False)):
                from gpu_apps import GPUApps
                from gpu_windows import Desktop
                server.gpu_apps=GPUApps(cloud,Desktop())
                server.gpu_apps.start()
            if server.paired:
                server.paired.release=state['commit']
                # Serve only the managed, committed revision. Build off the poll lock.
                def prepare_linux_bundle():
                    try:
                        from linux_release import from_git,digest
                        raw=from_git(Path(__file__).resolve().parents[2],state['commit'])
                        server.paired.linux_bundle=dict(commit=state['commit'],sha256=digest(raw),raw=raw)
                    except Exception:
                        print('Linux OTA bundle unavailable. Existing agents remain connected.',flush=True)
                threading.Thread(target=prepare_linux_bundle,daemon=True).start()
                if server.pin_mode:
                    from slicing import Handoffs
                    from coordinator_agent import CoordinatorAgent
                    server.coordinator_agent=CoordinatorAgent(args.managed_dir)
                    import private_link
                    server.link_status=private_link.snapshot
                    if server.secure_browser and not getattr(cloud,'demo',False):
                        from interface_devices import Interfaces
                        server.interfaces=Interfaces(cloud)
                        server.inventory_probes = {
                            n['id']: discovery.Cache(lambda nid=n['id']: discovery.host_probe(cloud, nid))
                            for n in config['nodes'] if n['transport']=='local'
                        }
                    server.slicing=Handoffs(server)
                    server.slicing.start()
            threading.Thread(target=server.control.watch,args=(server,),daemon=True).start()
            del secret
            (args.managed_dir/'ready').write_text('ready')
        print('My AI Cloud prototype · qwen3:4b director · approved Shapecast jobs only.')
        print(f'Open {server.origin}. Workflow data stays in {args.state_dir}. Ctrl+C stops the coordinator.')
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            if server.slicing:server.slicing.shutdown()
            if server.gpu_apps:server.gpu_apps.shutdown()
            server.server_close()
            server.sessions.clear()
        if cloud:
            cloud.close()
        lock.close()
    if server and server.control and server.control.action:
        raise SystemExit(73)


if __name__ == '__main__':
    main()
