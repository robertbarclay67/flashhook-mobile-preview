"""One immutable GLB, three independent reviews. No print/stock writes."""
import io
import zipfile
import re
import secrets
import time
import threading

import color_solids
import plate_codec
from common import Problem, canonical, identifier, strict_json
from no_ams_layout import layout
from host_studio import HOST, HostStudio
from print_exports import prepare, stl
from slicing import HOLD, LIMITS, MAX_INPUT, PROFILE, digest, require, unpack

MODES = ('stl', 'ams', 'no-ams')


def _plate(part):
    color, vs, ts = part
    origin = [min(axis) for axis in zip(*vs)]
    local = [tuple(x-y for x, y in zip(v, origin)) for v in vs]
    return [(color, stl([(color, local, ts)]))]


def _message(exc):
    return exc.message[:300] if isinstance(exc, Problem) else 'Model preparation stopped. Check the attached GLB and installed geometry tools.'


def _stage(plates):
    stages = {r['stage'] for r in plates}
    for stage in ('blocked', 'slicing', 'queued', 'review', 'approved', 'rejected', 'cancelled', 'ready'):
        if stage in stages:
            return stage
    return 'blocked'


def _retryable(batch, mode, plates):
    # Cancellation is only possible before pickup. Never replay unknown,
    # partially collected, reviewed or approved work, even after a restart.
    variant = batch['variants'][mode]
    return bool(batch['stage'] == 'prepared' and batch['profile'] == PROFILE
                and variant.get('sha256') and plates
                and len(plates) == len(variant['plates']) == len(set(variant['plates']))
                and all(p['stage'] == 'cancelled' and 'stats' not in p and 'previewSha256' not in p
                        and p['plate'] == i and p['id'] == variant['plates'][i-1]
                        and p['storageId'] == 'plate_' + p['id'] and p['mode'] == mode
                        and p['batch'] == batch['id'] and p.get('inputSha256')
                        and all(p[k] == batch[k] for k in ('workflowId','jobId','printer','sizeMm','profile'))
                        for i, p in enumerate(plates, 1)))


def _preview_model(parts, dims, mode, printer):
    from print_previews import scenes_for_parts
    try:
        return scenes_for_parts(parts, dims, mode, printer)
    except (Problem, ValueError):
        # Keep the models downloadable even if the interactive scene is too complex.
        return None


def _candidates(raw, b):
    printer, size = b['printer'], b['sizeMm']
    try:
        parts, dims = prepare(raw, 'stl', printer, size, 1)
        data = stl(parts)
        require(len(data) <= MAX_INPUT, 'Reduce the triangle count on a copy.')
        yield 'stl', (data, dims, ['One color. The STL stores geometry in mm.'], [(data, [b['color']])], None,
                      _preview_model([(b['color'],vs,ts) for _,vs,ts in parts],dims,'stl',printer))
    except Exception as exc:
        yield 'stl', _message(exc)
    try:
        parts, dims, notes = color_solids.build(raw, printer, size, b['recipe'])
    except Exception as exc:
        for mode in MODES[1:]:
            yield mode, _message(exc)
        return
    for mode in MODES[1:]:
        try:
            source = color_solids.package(parts, dims, mode, notes)
            groups = ([(part[0], stl([part])) for part in parts],) if mode == 'ams' else map(_plate, parts)
            plates = []
            for group in groups:
                payload = plate_codec.encode(group)
                plate_codec.decode(payload, mode)
                plates.append((payload, list(dict.fromkeys(c for c, _ in group))))
            if mode=='no-ams':
                yield mode, (layout(parts), dims, notes, plates, source, _preview_model(parts,dims,mode,printer))
            else:
                yield mode, (source, dims, notes, plates, None, _preview_model(parts,dims,mode,printer))
        except Exception as exc:
            yield mode, _message(exc)


class Batches:
    def __init__(self, jobs):
        self.jobs, self.store, self.lock = jobs, jobs.store, jobs.lock
        self.host = HostStudio(jobs)
        self.opens = {}
        self.source_slot = threading.BoundedSemaphore(1)
        with self.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS studio_settings(id INTEGER PRIMARY KEY, enabled INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS print_batches(wid TEXT PRIMARY KEY,data TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS print_candidates(batch TEXT,mode TEXT,raw BLOB,PRIMARY KEY(batch,mode))')
            for (raw,) in db.execute('SELECT data FROM print_batches').fetchall():
                b = strict_json(raw)
                if b['stage'] == 'preparing':
                    b.update(stage='waiting', message='Resuming geometry checks.')
                    self._save(db, b)

    def destination(self,node):
        allowed = [key for key,v in self.jobs.hub.workers.items() if v.digest]
        if self.host._enabled():
            allowed.append(HOST)
        if node=='any-studio':
            require(allowed,'Pair a laptop or enable coordinator slicing first.')
            return 'Any available device',allowed
        require(node in allowed,'Choose a paired device or enable coordinator slicing.')
        if node==HOST:
            return self.host.capability()['label'],[node]
        client=self.jobs.hub.workers[node]
        return self.jobs.hub.aliases.get(node,client.spec['label']),[node]

    @staticmethod
    def waiting(node):
        return ('Waiting for a compatible, opted-in Studio device.' if node=='any-studio' else
                'Waiting for the coordinator to be idle with Studio enabled.' if node==HOST else HOLD)

    @staticmethod
    def accepts(row,node):
        return row.get('node')=='any-studio' and row['stage']=='queued' and node in row.get('allowed',[])

    def assign(self,row,node):
        # First compatible idle device claims this entire variant under Directory.lock.
        # No subsequent dispatch may split a No-AMS set between computers.
        require(self.accepts(row,node))
        label,_=self.destination(node)
        with self.store.connection() as db:
            for r in self.jobs.rows():
                if r.get('batch')==row['batch'] and r['mode']==row['mode']:
                    require(self.accepts(r,node))
                    r.update(node=node,label=label,message=self.waiting(node))
                    db.execute('UPDATE batch_plates SET data=? WHERE wid=?',(canonical(r),r['storageId']))
        row.update(node=node,label=label)

    def request_open(self,r):
        node=r['node']
        if node==HOST:
            result=self.host.open_approved(r['id'],r['stats']['sha256'])
            if not result['opened']:
                result['message']+=' '+result['path']
            return result
        client=self.jobs.hub.workers.get(node)
        require(client and client.status()!='Offline' and getattr(client,'studio',{}).get('phoneOpen'),
                'Resume sharing and enable phone opening in the laptop worker. You can also open this approval manually there.')
        require(not client.pending and not client.slicing,'Wait until this device finishes its current task.')
        now=time.monotonic()
        require(node not in self.opens or self.opens[node]['expires']<now,'A Studio request is already pending.')
        self.opens[node]=dict(id=r['id'],sha256=r['stats']['sha256'],request=secrets.token_hex(16),
                              sent=False,expires=now+15)
        return dict(message='Sent an open request. Check Studio if no receipt arrives within 30 seconds.')

    def take_open(self,node,client,approved):
        request=self.opens.get(node)
        if not request or request['sent'] or request['expires']<time.monotonic():
            return
        if client.studio.get('phoneOpen') and any(r['id']==request['id'] and r['sha256']==request['sha256']
                                                 for r in approved):
            request.update(sent=True,expires=time.monotonic()+20)
            return {k:request[k] for k in ('id','sha256','request')}

    def open_result(self,node,data):
        item=self.opens.get(node)
        require(item and item['sent'] and item['request']==data.get('request') and item['id']==data.get('task')
                and item['expires']>=time.monotonic() and type(data.get('opened')) is bool)
        row=self.jobs.get('plate_'+item['id'])
        require(row and row['node']==node and row['stage']=='approved' and row['stats']['sha256']==item['sha256'])
        row['openStatus']=('Studio launch requested on the laptop. Confirm the printer in Studio.' if data['opened']
                           else 'Could not open Studio. Check the laptop worker.')
        row['openTime']=time.time()
        self.jobs.set_stage(row,'approved',row['message'])
        del self.opens[node]
        return dict(received=True)

    def _save(self, db, b):
        db.execute('INSERT OR REPLACE INTO print_batches VALUES(?,?)', (b['workflowId'], canonical(b)))

    def _get(self, wid):
        with self.store.connection() as db:
            row = db.execute('SELECT data FROM print_batches WHERE wid=?', (wid,)).fetchone()
        return strict_json(row[0]) if row else None

    def _list(self):
        with self.store.connection() as db:
            return [strict_json(r[0]) for r in db.execute('SELECT data FROM print_batches')]

    def _rows(self, b):
        return [r for r in self.jobs.rows() if r.get('batch') == b['id']]

    def check_single(self, wid):
        b = self._get(wid)
        require(not b or (b['stage'] not in ('waiting','preparing') and
                          not any(r['stage'] in ('slicing','queued') for r in self._rows(b))),
                'The three-version handoff is already in progress.')

    def snapshot(self, rows):
        result = {}
        plates = {r['id']: r for r in rows if 'storageId' in r}
        for b in self._list():
            for mode, v in b['variants'].items():
                if not v.get('plates'):
                    continue
                current = [plates[i] for i in v['plates']]
                v.update(plates=current, stage=_stage(current), retryable=_retryable(b, mode, current))
            result[b['workflowId']] = b
        enabled = self.host._enabled()
        return dict(batches=result,studioHost=enabled,localStudio=self.host.capability() if enabled else None)

    def _sources(self, wid, job):
        from auto_asset import source_choices
        require(self.jobs.asset(wid,job)['state']=='completed','Wait for the model to finish.')
        server = self.jobs.server
        require(self.source_slot.acquire(False), 'Checking another model. Try again shortly.')
        try:
            return source_choices(server.previews,wid,job,cloud=server.coordinator)
        finally:
            self.source_slot.release()

    def _select_source(self, wid, data, session):
        # Validate the owner-session choice before replacing any previous review.
        # No worker network request runs while holding the paired device lock.
        job, key = data.get('jobId'), data['sourceKey']
        stale = 'Check the Shapecast files again and select the current model.'
        offered = session.get('printChoices')
        require(isinstance(key,str) and re.fullmatch('[a-f0-9]{64}',key) and offered and
                offered['workflow']==wid and offered['job']==job and
                time.monotonic() < offered['until'] and key in offered['keys'],stale)
        require(data.get('autoSend') is False,'Review the models before sending one for slicing.')
        current = next((s for s in self._sources(wid,job) if s['key']==key),None)
        require(current and offered is session.get('printChoices') and time.monotonic()<offered['until'],stale)
        return current

    def handle(self, data, session):
        action = data['action']
        if action=='studio-host':
            self.jobs.server.control.verify_desktop_pin(data.get('pin'))
            enabled=data.get('enabled')
            require(type(enabled) is bool,'Choose whether the coordinator can slice.',400)
            with self.lock,self.store.connection() as db:
                db.execute('INSERT OR REPLACE INTO studio_settings VALUES(1,?)',(int(enabled),))
            return dict(enabled=enabled,message='Coordinator slicing enabled.' if enabled else 'Coordinator slicing disabled. Active work can finish.')
        wid = identifier(data.get('workflowId'))
        if action == 'batch-sources':
            job = identifier(data.get('jobId'))
            session.pop('printChoices',None)
            sources = self._sources(wid,job)
            if sources:
                session['printChoices'] = dict(workflow=wid,job=job,until=time.monotonic()+900,
                                               keys={s['key'] for s in sources})
            return dict(sources=sources,attached=not sources)
        if action not in ('batch-preview','batch-download','batch-model'):
            self.jobs.server.control.verify_desktop_pin(data.get('pin'))
        if action == 'batch-retry':
            return self._retry(wid, data)
        choice = None
        if action=='generate-all' and 'sourceKey' in data:
            choice = self._select_source(wid,data,session)
        with self.lock:
            b = self._get(wid)
            if action == 'generate-all':
                result = self._arm(wid, b, data, choice)
                session.pop('printChoices',None)
                return result
            require(b and b['id'] == data.get('id'))
            if action == 'batch-cancel':
                return self._cancel(b)
            if action == 'batch-download':
                require(b['stage']=='prepared' and self.jobs.asset(wid,b['jobId'])['state']=='completed')
                return self._download(b,data.get('mode'))
            mode = data.get('mode')
            if action == 'batch-send':
                require(mode in (*MODES,'all') and b['stage']=='prepared')
                require(self.jobs.asset(wid,b['jobId'])['state']=='completed')
                plates=[r for r in self._rows(b) if mode=='all' or r['mode']==mode]
                require(plates and all(r['stage']=='ready' for r in plates))
                if mode=='all':
                    require({p['mode'] for p in plates}==set(MODES))
                node=identifier(data.get('node'))
                label,allowed=self.destination(node)
                with self.store.connection() as db:
                    for r in plates:
                        r.update(node=node, label=label,allowed=allowed,
                                 updated=time.time(),stage='queued',message=self.waiting(node))
                        db.execute('UPDATE batch_plates SET data=? WHERE wid=?',(canonical(r),r['storageId']))
                return dict(stage='queued')
            require(b['stage'] == 'prepared' and mode in MODES and b['variants'][mode].get('plates'))
            require(self.jobs.asset(wid, b['jobId'])['state'] == 'completed')
            v = b['variants'][mode]
            if action == 'batch-model':
                with self.store.connection() as db:
                    record = db.execute('SELECT raw FROM print_candidates WHERE batch=? AND mode=?',
                                        (b['id'],'model-'+mode)).fetchone()
                require(record and digest(record[0])==v.get('modelSha'),'This preview is unavailable.')
                return record[0]
            by_id = {r['id']:r for r in self._rows(b) if r['mode'] == mode}
            require(set(by_id) == set(v['plates']))
            plates = [by_id[p] for p in v['plates']]
            if action == 'batch-open':
                r=by_id.get(identifier(data.get('plate')))
                require(r and all(p['stage']=='approved' for p in plates) and r['stats']['sha256']==data.get('sha256'))
                return self.request_open(r)
            if action == 'batch-preview':
                plate = by_id.get(identifier(data.get('plate')))
                require(plate and plate['stage'] in ('review','approved'))
                return self._preview(plate, session)
            require(action in ('batch-approve','batch-reject') and all(r['stage']=='review' for r in plates))
            hashes = [r['stats']['sha256'] for r in plates]
            require(data.get('hashes') == hashes)
            approve = action == 'batch-approve'
            if approve:
                require(all(r['node']==HOST or r['node'] in self.jobs.hub.workers for r in plates) and b['profile'] == PROFILE)
                views = session.get('batchViews', {})
                now = time.monotonic()
                for r in plates:
                    ticket = views.get(r['id'])
                    require(ticket and ticket[0] == r['stats']['sha256'] and ticket[1] > now,
                            'Open every plate preview again before approval.')
                require(data.get('checked') is True, 'Confirm the profile and preview for this version.')
            stage = 'approved' if approve else 'rejected'
            # Release all component plates together or none of them.
            with self.store.connection() as db:
                for r in plates:
                    r.update(stage=stage, updated=time.time(), message='Approved for manual review.' if approve else 'Rejected.')
                    db.execute('UPDATE batch_plates SET data=? WHERE wid=?', (canonical(r), r['storageId']))
                self._save(db,b)
            for r in plates:
                session.get('batchViews', {}).pop(r['id'], None)
            return dict(stage=stage)

    def _download(self, b, mode):
        require(mode in (*MODES,'all','parts'))
        files = {}
        with self.store.connection() as db:
            for key in (MODES if mode=='all' else [mode]):
                variant = b['variants']['no-ams' if key=='parts' else key]
                row = db.execute('SELECT raw FROM print_candidates WHERE batch=? AND mode=?',
                                 (b['id'],key)).fetchone()
                require(row and digest(row[0]) == variant.get('partsSha' if key=='parts' else 'sha256'),
                        'This file is unavailable. Check the model preparation message.')
                if mode!='all':
                    return row[0]
                files[key] = row[0]
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,'w') as z:
            for key, body in files.items():
                z.writestr('Single.stl' if key=='stl' else 'AMS.3mf' if key=='ams' else 'No-AMS.3mf',body)
        return archive.getvalue()

    def _preview(self, plate, session):
        with self.store.connection() as db:
            raw = db.execute('SELECT png FROM batch_plates WHERE wid=?', (plate['storageId'],)).fetchone()[0]
        require(raw and digest(raw) == plate['previewSha256'], 'Preview unavailable. Recheck the laptop.')
        result = unpack(raw, plate.get('samples',[]), plate['stats']['layers'])
        now = time.monotonic()
        views = {k:v for k,v in session.get('batchViews',{}).items() if v[1] > now}
        if len(views) >= 64:
            views.pop(next(iter(views)))
        sha = plate['stats']['sha256']
        views[plate['id']] = (sha, now + 900)
        session['batchViews'] = views
        return dict(result, sha256=sha)

    def _retry_selection(self, wid, data):
        b = self._get(wid)
        mode = data.get('mode')
        require(b and b['id'] == data.get('id') and mode in MODES and mode in b['variants'])
        require(self._ready(b))
        ids = b['variants'][mode]['plates']
        require(ids and ids == data.get('plateIds'), 'The plates changed. Refresh before retrying.')
        rows = [r for r in self._rows(b) if r['mode'] == mode]
        by_id = {r['id']:r for r in rows}
        require(len(rows) == len(ids) and set(by_id) == set(ids))
        plates = [by_id[p] for p in ids]
        require(_retryable(b, mode, plates), 'Only a fully cancelled, unclaimed version can be retried.')
        return b, plates

    def _retry(self, wid, data):
        from retry_inputs import recover
        node, mode = identifier(data.get('node')), data.get('mode')
        with self.lock:
            batch, original = self._retry_selection(wid, data)
            self.destination(node)
        # v0.3.4.1 discarded the delivery buffer on cancellation. Decode the
        # saved, hash-checked file outside the worker lock. Never rebuild from
        # a GLB, contact Shapecast, or accept replacement bytes from the phone.
        server = self.jobs.server
        require(server.print_slot.acquire(False), 'Another print operation is running. Try again when idle.')
        try:
            server.coordinator.begin_print()
            try:
                saved = self._download(batch, 'parts' if mode == 'no-ams' else mode)
                try:
                    buffers = recover(mode, saved)
                except ValueError:
                    raise Problem(409, 'Cannot recover the saved plate geometry. Nothing was queued.') from None
                require(len(buffers) == len(original) and all(
                    0 < len(raw) <= MAX_INPUT and digest(raw) == row['inputSha256']
                    for raw,row in zip(buffers,original)),
                    'Saved geometry does not match the original slicing request. Nothing was queued.')
            finally:
                server.coordinator.end_print()
        finally:
            server.print_slot.release()

        # Recheck after decoding. Fresh plate IDs invalidate double taps, old
        # worker messages and a stale browser even if this retry is cancelled.
        with self.lock:
            b, rows = self._retry_selection(wid, data)
            require(rows == original and b['variants'][mode] == batch['variants'][mode])
            label, allowed = self.destination(node)
            now = time.time()
            ids = []
            with self.store.connection() as db:
                for row, raw in zip(rows, buffers):
                    pid = secrets.token_hex(16)
                    fresh = dict(row, id=pid, storageId='plate_'+pid, stage='queued', node=node,
                                 label=label, allowed=allowed, created=now, updated=now,
                                 message=self.waiting(node))
                    changed = db.execute('UPDATE batch_plates SET wid=?,data=?,model=? '
                                         'WHERE wid=? AND data=? AND png IS NULL',
                                         (fresh['storageId'],canonical(fresh),raw,row['storageId'],canonical(row)))
                    require(changed.rowcount == 1)
                    ids.append(pid)
                b['variants'][mode]['plates'] = ids
                b['message'] = 'Review each version separately. Printing stays manual.'
                self._save(db, b)
        return dict(stage='queued', message='Slicing retry queued on '+label+'.')

    def _cancel(self, b):
        rows = self._rows(b)
        require(b['stage'] == 'waiting' or (b['stage']=='prepared' and any(r['stage']=='queued' for r in rows)))
        require(all(r['stage']!='slicing' for r in rows), 'Wait for the current plate to finish.')
        with self.store.connection() as db:
            for r in rows:
                if r['stage']=='queued':
                    r.update(stage='cancelled', message='Cancelled before the laptop claimed this plate.')
                    db.execute('UPDATE batch_plates SET data=?,model=NULL WHERE wid=?',(canonical(r),r['storageId']))
            if not rows:
                b['stage']='cancelled'
            b['message']='Unclaimed plates cancelled. Existing slices and the original job are unchanged.'
            self._save(db,b)
        return dict(stage='cancelled')

    def _arm(self, wid, old, data, choice=None):
        require(data.get('previousId') == (old['id'] if old else None))
        self.check_single(wid)
        legacy = self.jobs.get(wid)
        require(not legacy or ('storageId' not in legacy and legacy['stage'] not in ('waiting','preparing','queued','slicing')),
                'Finish the single handoff first.')
        auto = data.get('autoSend',False)
        require(type(auto) is bool,'Choose a delivery option.',400)
        node = identifier(data.get('node')) if auto else ''
        printer, size = data.get('printer'), data.get('sizeMm')
        require(isinstance(printer,str) and printer in LIMITS and type(size) is int and 10 <= size <= LIMITS[printer],
                'Check printer and size.', 400)
        recipe = color_solids.recipe(data.get('recipe'))
        require(not recipe.get('joint'), 'Choose plain cuts for the shared color assembly.', 400)
        color = data.get('color')
        require(isinstance(color,str) and re.fullmatch('#[0-9A-Fa-f]{6}',color), 'Choose the single PLA color.',400)
        label,allowed=self.destination(node) if auto else ('',[])
        self.jobs.asset(wid,data.get('jobId'))
        b = dict(id=secrets.token_hex(16), workflowId=wid, node=node, printer=printer, sizeMm=size,
                 jobId=data['jobId'], autoSend=auto, label=label, allowed=allowed,
                 profile=PROFILE,
                 recipe=recipe, color=color.upper(), created=time.time(), stage='waiting', variants={},
                 message='Waiting for this model to finish and release the GPU.')
        if choice:
            b.update(source=choice,message='Preparing a review copy from the selected Shapecast file.')
        with self.store.connection() as db:
            if old:
                require(data.get('replace') is True, 'Confirm replacing the previous three-version review.')
                db.execute('DELETE FROM print_candidates WHERE batch=?',(old['id'],))
                for r in self._rows(old):
                    db.execute('DELETE FROM batch_plates WHERE wid=?',(r['storageId'],))
            self._save(db,b)
        return dict(id=b['id'], stage=b['stage'])

    def _ready(self, b):
        return self.jobs.asset(b['workflowId'],b['jobId'])['state']=='completed'

    def _blocked(self,b,exc):
        with self.lock, self.store.connection() as db:
            b.update(stage='blocked', variants={}, message=_message(exc))
            self._save(db,b)

    def tick(self):
        with self.lock:
            for b in self._list():
                if b['stage']!='waiting':
                    continue
                try:
                    if self._ready(b):
                        break
                except Problem as e:
                    self._blocked(b,e)
            else:
                return
        server = self.jobs.server
        if not server.print_slot.acquire(False):
            return
        try:
            try:
                server.coordinator.begin_print()
            except Problem:
                return
            try:
                with self.lock:
                    cur = self._get(b['workflowId'])
                    if cur['id']!=b['id'] or cur['stage']!='waiting':
                        return
                    b.update(stage='preparing', message='Checking the finished model and building three versions.')
                    with self.store.connection() as db:
                        self._save(db,b)
                try:
                    from auto_asset import ensure_asset, read_choice
                    if 'source' in b:
                        raw = read_choice(server.previews,b['workflowId'],b['jobId'],b['source']['key'],
                                          cloud=server.coordinator)
                    else:
                        raw = ensure_asset(server.previews,b['workflowId'],b['jobId'],cloud=server.coordinator)
                    b['modelSha256'] = digest(raw)
                    built = list(_candidates(raw,b))
                    with self.lock:
                        require(self._ready(b))
                        self._commit(b,built)
                except Exception as e:
                    self._blocked(b,e)
            finally:
                server.coordinator.end_print()
        finally:
            server.print_slot.release()

    def _commit(self,b,built):
        with self.store.connection() as db:
            for mode, value in built:
                if isinstance(value,str):
                    b['variants'][mode] = dict(stage='blocked',message=value,plates=[])
                    continue
                raw, dims, notes, plates, separate, model = value
                db.execute('INSERT INTO print_candidates VALUES(?,?,?)',(b['id'],mode,raw))
                v = b['variants'][mode] = dict(plates=[], colors=[], notes=notes, dimensions=[round(d,2) for d in dims],
                                              sha256=digest(raw))
                if model is not None:
                    db.execute('INSERT INTO print_candidates VALUES(?,?,?)',(b['id'],'model-'+mode,model))
                    v['modelSha'] = digest(model)
                if separate is not None:
                    db.execute('INSERT INTO print_candidates VALUES(?,?,?)',(b['id'],'parts',separate))
                    v['partsSha'] = digest(separate)
                for i,(payload,colors) in enumerate(plates,1):
                    pid = secrets.token_hex(16)
                    row = {k:b[k] for k in ('workflowId','node','printer','sizeMm','jobId','label','profile')}
                    row.update(id=pid,storageId='plate_'+pid,stage='queued',message=self.waiting(b['node']),allowed=b['allowed'],batch=b['id'],mode=mode,
                               plate=i, colors=colors, created=time.time(),updated=time.time(),inputSha256=digest(payload))
                    if not b['autoSend']:
                        row.update(stage='ready',message='File ready. Send for review when you choose.')
                    db.execute('INSERT INTO batch_plates(wid,data,model) VALUES(?,?,?)',
                               (row['storageId'],canonical(row),payload))
                    v['plates'].append(pid)
                    v['colors'].extend(c for c in colors if c not in v['colors'])
            b.update(stage='prepared', message='Review each version separately. Printing stays manual.')
            self._save(db,b)
