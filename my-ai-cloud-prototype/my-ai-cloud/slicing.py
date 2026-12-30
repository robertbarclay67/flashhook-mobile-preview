"""Private, one-shot slice requests. No printer commands or remote execution."""
import base64
import hashlib
import re
import secrets
import struct
import threading
import time
import zlib

from common import Problem, canonical, identifier, strict_json
from plate_codec import LIMIT as MAX_INPUT
from print_exports import prepare, stl

PROFILE = 'bambu-pla-04-020-textured-v1'
LIMITS = {'x1c':245,'a1-mini':170}
MAX_IMAGE = 512*1024
MAX_STACK = 768*1024
PART = 32768
DISCONNECTED = 'Slicing was interrupted. Check the laptop before requesting a new slice. No automatic retry.'
HOLD = 'Waiting for the selected laptop. Enable Bambu Studio slicing there and check its profile.'
ACTIVE = {'queued','pending','submitted','running','processing','generating_shape','generating_texture',
          'generating_textures','texturing','rigging','exporting','awaiting_views','awaiting_rig',
          'generating_image','awaiting_selection','reconciling','completed'}


def require(ok, message='The slice changed. Refresh this project.', status=409):
    if not ok:
        raise Problem(status,message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checked_png(raw):
    """Accept only the size and basic RGB PNG dialect rendered by the worker."""
    bad = 'Unsupported first-layer preview.'
    require(40<len(raw)<=MAX_IMAGE and raw[:8]==b'\x89PNG\r\n\x1a\n',bad,400)
    pos=8
    payload=bytearray()
    for tag in (b'IHDR',b'IDAT',b'IEND'):
        require(pos+12<=len(raw),bad,400)
        length=struct.unpack_from('>I',raw,pos)[0]
        chunk=raw[pos+4:pos+8+length]
        pos+=length+12
        require(pos<=len(raw) and chunk[:4]==tag and
                zlib.crc32(chunk)==struct.unpack_from('>I',raw,pos-4)[0],bad,400)
        if tag==b'IHDR':
            require(chunk[4:]==struct.pack('>IIBBBBB',512,512,8,2,0,0,0),bad,400)
        elif tag==b'IDAT':
            payload.extend(chunk[4:])
        else:
            require(not length and pos==len(raw),bad,400)
    dec=zlib.decompressobj()
    expected=512*(512*3+1)
    try:
        lines=dec.decompress(payload,expected+1)
    except zlib.error:
        raise Problem(400,bad) from None
    require(dec.eof and not dec.unused_data and len(lines)==expected and
            all(v<=4 for v in lines[::1537]),bad,400)


def stats_for(value):
    fields={'sha256','layers','time','filament','preview','version'}
    require(isinstance(value,dict) and set(value)==fields and
            type(value['layers']) is int and 1<=value['layers']<=50000 and
            isinstance(value['sha256'],str) and re.fullmatch('[a-f0-9]{64}',value['sha256']) and
            all(isinstance(value[k],str) and 0<len(value[k])<=60 and value[k].isprintable()
                for k in fields-{'layers','sha256'}), 'Invalid slice details.',400)
    return value


def unpack(raw,samples,layers):
    require(isinstance(samples,list) and len(samples)<=4 and len(raw)<=MAX_STACK,'Invalid layer samples.',400)
    offset=len(raw)
    images=[]
    for entry in reversed(samples):
        require(isinstance(entry,dict) and set(entry)=={'layer','length'} and
                type(entry['layer']) is int and 1<entry['layer']<=layers and
                type(entry['length']) is int and 40<entry['length']<offset,'Invalid sample boundary.',400)
        offset-=entry['length']
        layer=raw[offset:offset+entry['length']]
        checked_png(layer)
        images.append(dict(layer=entry['layer'],png=base64.b64encode(layer).decode('ascii')))
        layers=entry['layer']-1
    checked_png(raw[:offset])
    return dict(png=base64.b64encode(raw[:offset]).decode('ascii'),samples=images[::-1])


class Handoffs:
    """Small JSON records in the project DB. Input and preview never enter snapshots."""
    def __init__(self,server):
        self.server=server
        self.hub=server.paired
        self.store=server.coordinator.store
        self.lock=self.hub.lock
        self.active={}
        self.stop=threading.Event()
        self.thread=None
        with self.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS batch_plates (wid TEXT PRIMARY KEY, data TEXT NOT NULL, model BLOB, png BLOB)')
            db.execute('CREATE TABLE IF NOT EXISTS slice_jobs (wid TEXT PRIMARY KEY, data TEXT NOT NULL, model BLOB, png BLOB)')
        for row in self.rows():
            if row['stage']=='slicing':
                self.set_stage(row,'blocked',DISCONNECTED)
            if row['stage']=='preparing':
                self.set_stage(row,'waiting','Resuming the geometry check.')
        from print_batch import Batches
        self.batches=Batches(self)
        self.hub.slicing=self

    def rows(self):
        with self.store.connection() as db:
            return [strict_json(r[0]) for table in ('slice_jobs','batch_plates')
                    for r in db.execute(f'SELECT data FROM {table} ORDER BY rowid')]

    def get(self,wid):
        with self.store.connection() as db:
            rec=db.execute('SELECT data FROM slice_jobs WHERE wid=? UNION ALL SELECT data FROM batch_plates WHERE wid=?',
                           (identifier(wid),wid)).fetchone()
        return strict_json(rec[0]) if rec else None

    def set_stage(self,row,stage,message,model=None,png=None):
        row.update(stage=stage,message=message,updated=time.time())
        with self.store.connection() as db:
            table='batch_plates' if 'storageId' in row else 'slice_jobs'
            db.execute(f'''INSERT INTO {table}(wid,data,model,png) VALUES(?,?,?,?)
                ON CONFLICT(wid) DO UPDATE SET data=excluded.data,model=CASE WHEN ? THEN {table}.model ELSE excluded.model END,
                png=CASE WHEN ? THEN {table}.png ELSE excluded.png END''',
                (row.get('storageId',row['workflowId']),canonical(row),model,png,stage=='slicing',stage in ('approved','rejected')))
        if stage in ('blocked','review','cancelled'):
            lease=self.active.get(row['node'])
            if lease and lease['id']==row['id']:
                self.active.pop(row['node'])
                client=self.hub.workers.get(row['node'])
                if client:
                    client.slicing=False
                    client.ready=False

    def asset(self,wid,job_id):
        w=self.store.get(wid)
        a=w['tasks']['asset']
        require(w.get('dispatchId') and w.get('state')!='cancelled' and a.get('jobId')==identifier(job_id)
                and a.get('engine')=='shapecast' and a.get('state') in ACTIVE and
                any(n['id']==a['nodeId'] and n['transport']=='local' for n in self.server.coordinator.config['nodes']),
                'Select this project’s current running or completed local Shapecast job.')
        return a

    def snapshot(self):
        with self.lock:
            workers=[]
            for node,client in self.hub.workers.items():
                caps=getattr(client,'studio',{})
                message=caps.get('message','Turn on “Allow Bambu Studio slicing” in My AI Cloud Agent.')
                ready=caps.get('ready',False)
                if client.status()=='Offline':
                    ready,message=False,'Laptop offline. Resume sharing on the paired laptop.'
                elif getattr(client,'grants',None) is not None and 'studio' not in client.grants:
                    ready,message=False,'Studio access was not approved during enrollment.'
                elif self.hub.release and getattr(client,'revision',None)!=self.hub.release:
                    ready,message=False,'Update My AI Cloud Agent on the laptop to match the coordinator.'
                elif client.pending or client.slicing:
                    ready,message=False,'Laptop is finishing another task.'
                workers.append(dict(id=node,label=self.hub.aliases.get(node,client.spec['label']),
                                    ready=ready,message=message,printers=caps.get('printers',[])))
                if getattr(client,'agent',None):
                    online = client.last is not None and time.monotonic()-client.last < 15
                    workers[-1]['agent']=dict(client.agent,online=online)
            rows=self.rows()
            host=getattr(self.server,'coordinator_agent',None)
            return dict(enabled=True,workers=workers,coordinatorAgent=host.snapshot() if host else None,
                        jobs={r['workflowId']:r for r in rows if 'storageId' not in r},
                        **self.batches.snapshot(rows))

    def handle(self,data,session):
        action=data.get('action')
        if action in ('studio-host','batch-sources','batch-open','batch-model','generate-all','batch-send','batch-preview','batch-download','batch-approve',
                      'batch-reject','batch-cancel','batch-retry'):
            return self.batches.handle(data,session)
        wid=identifier(data.get('workflowId'))
        require(action in ('arm','cancel','preview','approve','reject'),'Unknown slice action.',400)
        if action!='preview':
            self.server.control.verify_desktop_pin(data.get('pin'))
        with self.lock:
            row=self.get(wid)
            require(not row or 'storageId' not in row)
            if action=='arm':
                self.batches.check_single(wid)
                require(data.get('previousId')==(row['id'] if row else None),
                        'A newer handoff exists. Refresh before requesting another slice.')
                require(not row or row['stage'] in ('cancelled','rejected','blocked'),
                        'There is already a handoff for this model.')
                node=identifier(data.get('node'))
                printer=data.get('printer')
                size=data.get('sizeMm')
                require(isinstance(printer,str) and printer in LIMITS and
                        type(size) is int and 10<=size<=LIMITS[printer], 'Check printer and longest dimension.',400)
                client=self.hub.workers.get(node)
                require(client and client.digest,'Choose a paired laptop.',400)
                self.asset(wid,data.get('jobId'))
                row=dict(id=secrets.token_hex(16),workflowId=wid,node=node,
                         label=self.hub.aliases.get(node,client.spec['label']),jobId=data['jobId'],
                         printer=printer,sizeMm=size,created=time.time(),profile=PROFILE)
                self.set_stage(row,'waiting','Waiting for the exact Shapecast job to finish and release the GPU.')
                return dict(id=row['id'],stage='waiting')
            require(row and row['id']==data.get('id'))
            if action=='cancel':
                require(row['stage'] in ('waiting','queued'),'This slice has already been collected or finished.')
                self.set_stage(row,'cancelled','Handoff cancelled. The original job is unchanged.')
                return dict(stage='cancelled')
            require(row['stage']=='review')
            sha=row['stats']['sha256']
            if action=='preview':
                with self.store.connection() as db:
                    raw=db.execute('SELECT png FROM slice_jobs WHERE wid=?',(wid,)).fetchone()[0]
                require(raw and digest(raw)==row['previewSha256'],'Preview unavailable. Reject this slice and recheck the laptop.')
                result=unpack(raw,row.get('samples',[]),row['stats']['layers'])
                session['sliceView']=(row['id'],sha,time.monotonic()+900)
                return dict(result,sha256=sha)
            require(sha==data.get('sha256'))
            if action=='approve':
                require(self.asset(wid,row['jobId'])['state']=='completed' and row['profile']==PROFILE)
                require(row['node'] in self.hub.workers,'The paired laptop is no longer authorized.')
                ticket=session.get('sliceView')
                require(ticket and ticket[:2]==(row['id'],sha) and ticket[2]>time.monotonic(),
                        'Open this slice’s first-layer preview again before approval.')
                self.set_stage(row,'approved','Approved for manual review on the laptop. No print was sent.')
            else:
                self.set_stage(row,'rejected','Slice rejected. No print was sent.')
            session.pop('sliceView',None)
            return dict(stage=row['stage'])

    def revoke(self,node):
        with self.lock:
            for row in self.rows():
                if row['node']==node and row['stage'] in ('waiting','preparing','queued','slicing','review'):
                    self.set_stage(row,'blocked','The destination pairing was revoked. No slice will be released.')

    def tick(self):
        self.batches.tick()
        self.batches.host.tick()
        with self.lock:
            for row in self.rows():
                if row.get('storageId') and row['node'] in ('local-studio','any-studio'):
                    continue
                if row['stage']=='slicing':
                    lease=self.active.get(row['node'])
                    if not lease or time.monotonic()-lease['last']>120 or time.time()-row['updated']>1800:
                        self.set_stage(row,'blocked',DISCONNECTED)
                    continue
                if row['stage'] not in ('waiting','queued'):continue
                try:
                    require(row['node'] in self.hub.workers,'The selected laptop is no longer paired.')
                    asset=self.asset(row['workflowId'],row['jobId'])
                except Problem as e:
                    self.set_stage(row,'blocked',e.message)
                    continue
                if row['stage']=='waiting' and asset['state']=='completed':
                    break
            else:
                return
        # Never hold the directory lock during a provider read or geometry work.
        server=self.server
        if not server.print_slot.acquire(False):return
        try:
            try:server.coordinator.begin_print()
            except Problem:return
            try:
                with self.lock:
                    current=self.get(row['workflowId'])
                    if current['id']!=row['id'] or current['stage']!='waiting':return
                    self.set_stage(row,'preparing','Checking the completed GLB and preparing a geometry-only copy.')
                try:
                    from auto_asset import ensure_asset
                    raw=ensure_asset(server.previews,row['workflowId'],row['jobId'],cloud=server.coordinator)
                    parts,dims=prepare(raw,'stl',row['printer'],row['sizeMm'],1)
                    model=stl(parts)
                    require(len(model)<=MAX_INPUT,'Reduce the triangle count on a copy.')
                    row.update(dimensions=[round(v,2) for v in dims],inputSha256=digest(model))
                    self.asset(row['workflowId'],row['jobId'])
                except Exception as e:
                    message=e.message if isinstance(e,Problem) else 'Could not prepare this model. Check the exported GLB.'
                    with self.lock:
                        if self.get(row['workflowId'])['stage']=='preparing':
                            self.set_stage(row,'blocked',message[:300])
                    return
                with self.lock:
                    current=self.get(row['workflowId'])
                    if current['stage']=='preparing' and current['id']==row['id']:
                        self.set_stage(row,'queued',HOLD,model=model)
            finally:
                server.coordinator.end_print()
        finally:
            server.print_slot.release()

    def start(self):
        def monitor():
            while not self.stop.wait(2):
                with self.server.activity:
                    if self.server.draining:return
                    self.server.writers+=1
                try:
                    self.tick()
                except Exception:
                    # Do not replay uncertain dispatches on an internal error.
                    with self.lock:
                        for row in self.rows():
                            if row['stage']=='preparing':
                                self.set_stage(row,'blocked','Preparation stopped. Inspect the completed project.')
                finally:
                    with self.server.activity:self.server.writers-=1
        self.thread=threading.Thread(target=monitor,name='slice-watch',daemon=True)
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        if self.thread:self.thread.join()
        self.batches.host.shutdown()

    # Called inside Directory.lock, after validating the existing worker token.
    def poll(self,node,client,capability,offer):
        client.studio={}
        if not isinstance(capability,dict) or capability.get('profile')!=PROFILE:
            return {}
        if self.hub.release and client.revision!=self.hub.release:
            return {}
        printers=capability.get('printers')
        if not isinstance(printers,list) or any(not isinstance(p,str) or p not in LIMITS for p in printers):
            return {}
        ready=capability.get('ready') is True and bool(printers)
        message=capability.get('message')
        client.studio=dict(ready=ready,printers=printers,phoneOpen=capability.get('phoneOpen') is True,
                           message=message if isinstance(message,str) and message.isprintable() and len(message)<=180
                           else 'Check the local Bambu Studio installation.')
        rows=[r for r in self.rows() if r['node']==node or self.batches.accepts(r,node)]
        approved=[]
        for r in sorted(rows,key=lambda r:-r['updated']):
            if r['stage']!='approved' or r.get('profile')!=PROFILE:continue
            try:
                if self.asset(r['workflowId'],r['jobId'])['state']!='completed':continue
            except Problem:
                continue
            approved.append(dict(id=r['id'],sha256=r['stats']['sha256'],printer=r['printer'],sizeMm=r['sizeMm']))
            if 'mode' in r:
                approved[-1].update(mode=r['mode'],plate=r['plate'],batch=r['batch'])
        out=dict(approved=approved[:100])
        if not offer or not ready or client.pending or node in self.active:
            return out
        rules=getattr(self.server.coordinator,'sharing',None)
        if rules and (reason:=rules.reason(node,'studio')):
            client.studio.update(ready=False,message=reason)
            return out
        opening=self.batches.take_open(node,client,out['approved'])
        if opening:
            return dict(out,openPlate=opening)
        for row in rows:
            if row['stage']!='queued' or row['printer'] not in printers or row.get('profile')!=PROFILE:
                continue
            try:
                require(self.asset(row['workflowId'],row['jobId'])['state']=='completed')
            except Problem as e:
                self.set_stage(row,'blocked',e.message)
                continue
            if row['node']!=node:
                self.batches.assign(row,node)
            # Persist before replying. A disconnected worker cannot cause a second dispatch.
            self.set_stage(row,'slicing','Bambu Studio handoff claimed. Waiting for the laptop’s first layer.')
            self.active[node]=dict(id=row['id'],wid=row.get('storageId',row['workflowId']),last=time.monotonic(),
                                   image=bytearray(),downloaded=False)
            client.slicing=True
            out['slice']=dict(id=row['id'],printer=row['printer'],sizeMm=row['sizeMm'],
                              sha256=row['inputSha256'],profile=PROFILE)
            if row.get('mode') in ('ams','no-ams'):
                out['slice']['mode']=row['mode']
            break
        return out

    def request(self,node,client,data):
        action=data['action']
        if action=='slice-open-result':
            return self.batches.open_result(node,data)
        lease=self.active.get(node)
        require(lease and lease['id']==data.get('task') and time.monotonic()-lease['last']<=120)
        row=self.get(lease['wid'])
        require(row and row['id']==lease['id'] and row['stage']=='slicing' and row['node']==node)
        now=time.monotonic()
        client.last=lease['last']=now
        if action=='slice-beat':
            client.sampled=now
            client.load={k:data[k] for k in ('cpu','memory','gpu') if type(data.get(k)) is int and 0<=data[k]<=100}
            from outbound import worker_memory
            client.vram=worker_memory(data.get('vram'))
            return dict(received=True)
        if action=='slice-error':
            reason=data.get('reason')
            if not isinstance(reason,str) or not reason.isprintable() or not 1<=len(reason)<=180:
                reason='The laptop could not finish the slice. Inspect Bambu Studio and its installed profiles.'
            self.set_stage(row,'blocked','Laptop reported: '+reason)
            return dict(received=True)
        if action=='slice-input':
            require(not lease['downloaded'],'This copy was already collected.')
            require(self.asset(row['workflowId'],row['jobId'])['state']=='completed')
            with self.store.connection() as db:
                table='batch_plates' if 'storageId' in row else 'slice_jobs'
                raw=db.execute(f'SELECT model FROM {table} WHERE wid=?',(lease['wid'],)).fetchone()[0]
            require(raw and len(raw)<=MAX_INPUT and digest(raw)==row['inputSha256'],'Geometry check failed.')
            lease['downloaded']=True
            return raw
        require(lease['downloaded'] and data.get('inputSha256')==row['inputSha256'])
        if action=='slice-part':
            raw=data.get('chunk')
            image=lease['image']
            require(type(data.get('offset')) is int and data['offset']==len(image) and
                    isinstance(raw,str) and 0<len(raw)<=4*((PART+2)//3),'Invalid preview segment.',400)
            try:
                chunk=base64.b64decode(raw,validate=True)
            except ValueError:
                raise Problem(400,'Invalid preview segment.') from None
            require(0<len(chunk)<=PART and len(image)+len(chunk)<=MAX_STACK,'Invalid preview size.',400)
            image.extend(chunk)
            return dict(offset=len(image))
        require(action=='slice-finish','Unknown slice operation.',400)
        require(self.asset(row['workflowId'],row['jobId'])['state']=='completed')
        raw=bytes(lease['image'])
        require(digest(raw)==data.get('previewSha256'),'Preview did not match the transfer.')
        stats=stats_for(data.get('stats'))
        samples=data.get('samples',[])
        unpack(raw,samples,stats['layers'])
        row.update(stats=stats,samples=samples,previewSha256=digest(raw))
        self.set_stage(row,'review','First layer ready for review. Nothing was sent to a printer.',png=raw)
        return dict(received=True)
