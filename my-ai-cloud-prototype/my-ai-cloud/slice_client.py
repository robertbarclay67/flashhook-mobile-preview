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
        self.binding=None
        self.checked=0
        self.previous=None

    def bind(self,secret):
        self.binding=binding(secret)
        try:
            saved=(self.folder/'allow-studio').read_text('ascii')==self.binding
        except (OSError,UnicodeError):
            saved=False
        (self.enabled.set if saved else self.enabled.clear)()
        self.checked=0

    def toggle(self,yes):
        if not self.binding:raise ValueError('Pair first.')
        if yes:
            atomic(self.folder/'allow-studio',self.binding.encode('ascii'))
            self.checked=0
            self.enabled.set()
        else:
            (self.folder/'allow-studio').unlink(missing_ok=True)
            self.enabled.clear()

    def capability(self):
        if not self.enabled.is_set():return None
        if self.previous is None or time.monotonic()-self.checked>45:
            try:
                from bambu_slice import detect
                self.previous=dict(detect(),profile=PROFILE)
            except Exception:
                self.previous=dict(ready=False,profile=PROFILE,printers=[],message='Cannot check the local Bambu Studio profiles.')
            self.checked=time.monotonic()
        return self.previous

    @property
    def root(self):
        if not self.binding:raise ValueError()
        return self.folder/'slices'/self.binding[:16]

    def verified_path(self,record):
        if not self.enabled.is_set():raise ValueError()
        return self._path(record)

    def open_for_review(self,record):
        # Only a direct laptop click can open the reviewed file. No send, upload
        # or print options, no file association or environment-supplied command.
        import subprocess
        from bambu_slice import _studio, SliceError
        file=self.verified_path(record)
        try:
            studio=_studio()
        except SliceError:
            raise ValueError('Bambu Studio unavailable.') from None
        subprocess.Popen([str(studio),str(file)],cwd=studio.parent,shell=False,
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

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
            if (set(task)!={'id','profile','printer','sizeMm','sha256'} or task['profile']!=PROFILE or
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
            stats,png=run(self.root,task,raw)
            stats_for(stats)
            checked_png(png)
            record=dict(id=task_id,sha256=stats['sha256'])
            path=self._path(record)
            report('Preparing layer previews for your phone…')
            samples=[]
            try:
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
