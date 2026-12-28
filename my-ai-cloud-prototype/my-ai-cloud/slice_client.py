"""Opt-in client for the private coordinator. Never submits to a printer."""
import base64
import hashlib
import re
import threading
import time

from maintenance import atomic
from slicing import PROFILE, LIMITS, PART, MAX_STACK, digest, checked_png, stats_for


def binding(secret):
    # A replacement pairing never inherits the old laptop's choice.
    return digest((secret['origin']+'|'+secret['id']).encode('ascii'))


class StudioShare:
    def __init__(self,folder):
        self.folder=folder
        self.enabled=threading.Event()
        self.phone=threading.Event()
        self._permission=threading.RLock()
        self.binding=None
        self.checked=0
        self.previous=None

    def bind(self,secret):
        with self._permission:
            self.binding=binding(secret)
            def opted_in(name):
                try:
                    return (self.folder/name).read_text('ascii')==self.binding
                except (OSError,UnicodeError):
                    return False
            (self.enabled.set if opted_in('allow-studio') else self.enabled.clear)()
            (self.phone.set if self.enabled.is_set() and opted_in('allow-phone-open') else self.phone.clear)()
            self.checked=0

    def toggle(self,yes):
        with self._permission:
            if not self.binding:raise ValueError('Pair first.')
            if yes:
                atomic(self.folder/'allow-studio',self.binding.encode('ascii'))
                self.checked=0
                self.enabled.set()
            else:
                self.enabled.clear()
                self.toggle_phone(False)
                (self.folder/'allow-studio').unlink(missing_ok=True)

    def toggle_phone(self,yes):
        with self._permission:
            path=self.folder/'allow-phone-open'
            if yes:
                if not self.binding or not self.enabled.is_set():
                    raise ValueError('Enable slicing first.')
                atomic(path,self.binding.encode('ascii'))
                self.phone.set()
            else:
                self.phone.clear()
                path.unlink(missing_ok=True)

    def forget(self):
        with self._permission:
            self.enabled.clear()
            self.toggle_phone(False)
            (self.folder/'allow-studio').unlink(missing_ok=True)
            self.binding=None

    def capability(self):
        if not self.enabled.is_set():return None
        if self.previous is None or time.monotonic()-self.checked>45:
            try:
                from bambu_slice import detect
                self.previous=dict(detect(),profile=PROFILE)
            except Exception:
                self.previous=dict(ready=False,profile=PROFILE,printers=[],message='Cannot check the local Bambu Studio profiles.')
            self.checked=time.monotonic()
        # Keep the local permission separate from the cached profile probe.
        if self.phone.is_set() and self.previous.get('ready') is True and self.previous.get('printers'):
            return dict(self.previous,phoneOpen=True)
        return self.previous

    @property
    def root(self):
        if not self.binding:raise ValueError()
        return self.folder/'slices'/self.binding[:16]

    def verified_path(self,record):
        if not self.enabled.is_set():raise ValueError()
        return self._path(record)

    def open_for_review(self,record,*,guard=None):
        # Manual click or a separately enabled one-shot request. The laptop
        # owns both paths. Never accept a URL, file association or print flag.
        import subprocess
        from bambu_slice import _studio, SliceError
        file=self.verified_path(record)
        try:
            studio=_studio()
        except SliceError:
            raise ValueError('Bambu Studio unavailable.') from None
        with self._permission:
            # A pause or opt-out during the disk check wins over the request.
            if not self.enabled.is_set() or (guard and not guard()):
                raise ValueError('Approval expired or sharing paused.')
            subprocess.Popen([str(studio),str(file)],cwd=studio.parent,shell=False,
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def open_from_phone(self,reply,capability,started,stop,send,report):
        """Consume an authenticated poll offer once, even after a lost acknowledgment."""
        req=reply.get('openPlate')
        if (not isinstance(req,dict) or set(req)!={'id','sha256','request'} or
                not all(isinstance(req[k],str) and re.fullmatch('[a-f0-9]{%d}'%n,req[k])
                        for k,n in (('id',32),('request',32),('sha256',64)))):
            report(('phone','Invalid Studio request. Nothing opened.'))
            return
        opened=False
        paired=self.binding
        def allowed():
            return (paired and self.binding==paired and self.enabled.is_set() and self.phone.is_set()
                    and not stop.is_set() and 0 <= time.monotonic()-started <= 15)
        try:
            if (not paired or not self.phone.is_set() or not self.enabled.is_set() or not capability
                    or capability.get('phoneOpen') is not True or capability.get('ready') is not True):
                raise ValueError()
            # Burn each valid request ID before any launch. Even stale or
            # declined offers cannot become actionable on a later poll.
            used=self.root/'phone-open'
            used.mkdir(parents=True,exist_ok=True)
            if used.resolve(strict=True)!=used:raise ValueError()
            (used/req['request']).touch(exist_ok=False)
            if not allowed() or reply.get('task') is not None or reply.get('slice') or reply.get('release'):
                raise ValueError()
            # Require this poll's current receipt, never an old UI selection.
            records=reply.get('approved')
            if not isinstance(records,list) or len(records)>100:raise ValueError()
            record,=[r for r in records if isinstance(r,dict) and r.get('id')==req['id']]
            if (record.get('sha256')!=req['sha256'] or record.get('mode') not in ('stl','ams','no-ams')
                    or record.get('printer') not in capability['printers'] or type(record.get('sizeMm')) is not int
                    or not 10<=record['sizeMm']<=LIMITS[record['printer']]):
                raise ValueError()
            self.open_for_review(record,guard=allowed)
            opened=True
        except Exception:
            pass
        message=('Asked Studio to open '+req['sha256'][:12]+'. Printing stays manual.' if opened
                 else 'Studio request declined. Check permissions, receipt and local file.')
        try:
            send('slice-open-result',task=req['id'],request=req['request'],opened=opened)
        except Exception:
            message+=' Could not confirm with the coordinator.'
        report(('phone',message))

    def _path(self,record):
        if not re.fullmatch('[a-f0-9]{32}',record['id']):
            raise ValueError()
        path=self.root/record['id']/'plate.gcode.3mf'
        if path.resolve(strict=True)!=path or not path.is_file() or not 0<path.stat().st_size<=128*1024**2:
            raise ValueError()
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=record['sha256']:
                raise ValueError()
        return path

    def process(self,task,post,sample,report,stop):
        from bambu_slice import run, SliceError
        task_id=task['id']
        done=threading.Event()
        def beat():
            while not done.wait(4):
                try:post('slice-beat',task=task_id,**sample())
                except Exception:pass
        try:
            caps=self.capability()
            if not caps or stop.is_set() or not caps.get('ready'):
                raise SliceError('Laptop slicing is paused. Enable it before sending another handoff.')
            mode=task.get('mode','stl')
            keys={'id','profile','printer','sizeMm','sha256'}
            if mode in ('ams','no-ams'):keys.add('mode')
            if (mode not in ('stl','ams','no-ams') or set(task)!=keys or task['profile']!=PROFILE or
                    not re.fullmatch('[a-f0-9]{32}',task_id) or not re.fullmatch('[a-f0-9]{64}',task['sha256']) or
                    task['printer'] not in caps['printers'] or type(task['sizeMm']) is not int or
                    not 10<=task['sizeMm']<=LIMITS[task['printer']]):
                raise SliceError('Unexpected slice profile. Update both devices before trying again.')
            report('Receiving a checked STL copy for Bambu Studio…')
            threading.Thread(target=beat,daemon=True).start()
            raw=post('slice-input',task=task_id)
            if not self.enabled.is_set() or stop.is_set() or digest(raw)!=task['sha256']:
                raise SliceError('Sharing paused or the STL checksum changed. No slice started.')
            report('Slicing in Bambu Studio. Printing stays manual.')
            if mode=='stl':
                stats,png=run(self.root,task,raw)
            else:
                import plate_codec, studio_color
                stats,png,extra=studio_color.run(self.root,task,plate_codec.decode(raw,mode))
            stats_for(stats)
            checked_png(png)
            record=dict(id=task_id,sha256=stats['sha256'])
            path=self._path(record)
            report('Preparing layer previews for your phone…')
            samples=[]
            try:
                if mode=='stl':
                    from bambu_slice import sample_layers
                    extra=sample_layers(path,task['printer'],stats['layers'],stats['sha256'])
                for n,img in sorted(extra.items()):
                    if len(png)+len(img)>MAX_STACK or len(samples)>=4:break
                    checked_png(img)
                    samples.append(dict(layer=n,length=len(img)))
                    png+=img
            except Exception:
                # Additional sampled layers are optional. The first is mandatory.
                pass
            self._path(record)
            report('Sending the first layer and available samples…')
            meta=dict(task=task_id,inputSha256=task['sha256'])
            for start in range(0,len(png),PART):
                part=png[start:start+PART]
                ack=post('slice-part',**meta,offset=start,chunk=base64.b64encode(part).decode('ascii'))
                if ack.get('offset')!=start+len(part):raise ValueError()
            post('slice-finish',**meta,stats=stats,samples=samples,previewSha256=digest(png))
            report('First layer ready. Review it on your phone.')
        except Exception as exc:
            reason=str(exc) if isinstance(exc,SliceError) else 'Transfer or validation stopped. Inspect this slice before trying again.'
            report(reason)
            try:post('slice-error',task=task_id,reason=reason)
            except Exception:pass
        finally:
            done.set()
