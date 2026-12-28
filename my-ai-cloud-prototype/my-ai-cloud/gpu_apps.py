"""Phone approvals for the local Shapecast desktop. No user-supplied paths or PIDs."""
from contextlib import contextmanager
import json
import secrets
import threading
import time

from common import Problem, canonical
from vram import policy, history

MESSAGES = {
    'closing': 'Requesting a normal window close.',
    'pending': 'Check the desktop for a save prompt. Nothing will be forced.',
    'closed': 'Closed. Will reopen when Shapecast releases this GPU.',
    'skipped': 'Left alone. Check for edits, a dialog or a changed window.',
    'open': 'Still open. The close request will not be repeated.',
    'restoring': 'Opening a fresh window.',
    'reopened': 'Reopened. Use Recent projects to return to saved work.',
    'already': 'An instance is open. No extra window requested.',
    'manual': 'Check this app on the desktop. No automatic retry.',
}
RUNNING = {'submitted','pending','queued','running','processing','generating_shape',
           'generating_texture','generating_textures','texturing','rigging','exporting',
           'awaiting_views','awaiting_rig','generating_image','awaiting_selection'}
REVIEW_SECONDS = 90
PROMPT_SECONDS = 60


class GPUApps:
    """Only enabled on the Windows managed private coordinator with one local GPU."""
    def __init__(self, cloud, desktop):
        self.cloud, self.desktop = cloud, desktop
        self.node, = cloud.resources
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.issue = ''
        self.last_scan = None
        with cloud.store.connection() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS gpu_app_actions (
                seq INTEGER PRIMARY KEY, node TEXT, workflow TEXT, cycle TEXT,
                original TEXT, status TEXT, updated REAL)''')
            # Neither a request interrupted in flight nor a late save prompt
            # proves we closed this app. Never replay either OS action.
            db.execute("""UPDATE gpu_app_actions SET status='manual',updated=?
                WHERE node=? AND status IN ('closing','pending','restoring')""",(time.time(),self.node))

    def _rows(self, active=False):
        suffix = " AND status IN ('closing','pending','closed','restoring')" if active else ''
        with self.cloud.store.connection() as db:
            return [(seq,cycle,json.loads(raw),status,at) for seq,cycle,raw,status,at in
                    db.execute('SELECT seq,cycle,original,status,updated FROM gpu_app_actions WHERE node=?'
                               +suffix+' ORDER BY seq DESC LIMIT 32',(self.node,))]

    def _record(self, wid, cycle, row):
        with self.cloud.store.connection() as db:
            original = {key:row[key] for key in ('pid','app','name','identity')}
            seq = db.execute('INSERT INTO gpu_app_actions(node,workflow,cycle,original,status,updated) VALUES(?,?,?,?,?,?)',
                             (self.node,wid,cycle,canonical(original),'closing',time.time())).lastrowid
            db.execute("""DELETE FROM gpu_app_actions WHERE seq<=? AND status NOT IN
                          ('closing','pending','closed','restoring')""",(seq-100,))
            return seq

    def _mark(self, seq, status):
        with self.cloud.store.connection() as db:
            db.execute('UPDATE gpu_app_actions SET status=?,updated=? WHERE seq=?',(status,time.time(),seq))

    def _target(self, owner):
        """Caller holds cloud._gate. Bind approval to one queue entry, review or actual job."""
        c,n = self.cloud,self.node
        if self.stop.is_set() or c.stop.is_set() or c.scheduler_error or self.issue:
            return None,self.issue or 'Desktop actions paused. Check coordinator status.'
        if n not in c.priority:
            return None,'Enable Shapecast priority to request an app close.'
        if c.print_active or n in c.text_running:
            return None,'Wait for local writing or print preparation to finish.'
        rows = [w for w in c.store.list() if w['tasks']['asset']['nodeId']==n]
        slot = next((r for r in c.store.reservations() if r['nodeId']==n),None)
        if slot:
            w = next((r for r in rows if r['id']==slot['workflowId']),None)
        else:
            queue = [r for r in rows if r['state']=='queued_for_capacity'
                     and r.get('prepareRequest',{}).get('owner')]
            w = min(queue,key=lambda r:(r['prepareRequest']['queuedAt'],r['id']),default=None)
        if not w:
            return None,'Queue a Shapecast request to make app closing available.'
        task = w['tasks']['asset']
        wid = w['id']
        if w.get('dispatchId'):
            if slot and task.get('jobId') and task.get('state') in RUNNING:
                return (wid,'job',w['dispatchId']), ''
            return None,'Waiting for a confirmed Shapecast job status.'
        pending = w.get('prepareRequest')
        if pending and w['state'] in ('queued_for_capacity','preparing') and pending.get('owner')==owner:
            return (wid,'queue',pending['id']), ''
        review = w.get('review') or w.get('approved')
        if slot and review and review.get('owner')==owner and review['expires']>time.time():
            return (wid,'review',review['id']), ''
        return None,'Open the session that queued this request or wait for a confirmed job.'

    def snapshot(self, owner):
        with self.cloud._gate:
            target,reason = self._target(owner)
        required = gap = None
        if target and target[1]!='job':
            task = self.cloud.store.get(target[0])['tasks']['asset']
            reading = self.cloud.resources[self.node].current
            required = policy(reading,history(self.cloud,self.node),task.get('profile','standard')).get('requiredMiB')
            if required is not None:
                gap = max(0,required-reading['freeMiB'])
        items = [dict(name=row['name'],pid=row['pid'],status=status,message=MESSAGES[status])
                 for _,_,row,status,_ in self._rows()[:12]]
        return dict(node=self.node,enabled=True,workflowId=target[0] if target else None,
                    reason=reason,requiredMiB=required,gapMiB=gap,items=items)

    @contextmanager
    def _exclusive(self):
        if not self.lock.acquire(False):
            raise Problem(409,'Another desktop check is in progress. Wait and refresh.')
        try:
            yield
        finally:
            self.lock.release()

    def handle(self, data, session, owner, control):
        if data.get('node')!=self.node:
            raise Problem(400,'Select the local Shapecast device.')
        with self._exclusive():
            if data==dict(action='scan',node=self.node):
                return self._scan(session,owner)
            fields={'action','node','workflowId','ticket','selected','saved','pin'}
            if set(data)!=fields or data['action']!='close' or data['saved'] is not True:
                raise Problem(400,'Confirm that the selected apps are idle and all edits are saved.')
            scan = session.get('gpuAppScan')
            if not scan or scan['owner']!=owner or scan['ticket']!=data['ticket'] or not scan['target'] or (
                    scan['target'][0]!=data['workflowId'] or time.monotonic()>=scan['expires']):
                raise Problem(409,'App review changed or expired. Refresh the list.')
            selected = data['selected']
            if (not isinstance(selected,list) or not 1<=len(selected)<=4
                    or any(not isinstance(key,str) or key not in scan['eligible'] for key in selected)
                    or len(set(selected))!=len(selected)):
                raise Problem(400,'Choose up to four different eligible apps from this review.')
            control.verify_desktop_pin(data['pin'])
            session.pop('gpuAppScan',None)
            self.last_scan = None
            return self._close(scan,[scan['eligible'][key] for key in selected])

    def _scan(self,session,owner):
        if self.last_scan is not None and time.monotonic()-self.last_scan<2:
            raise Problem(429,'Wait two seconds before refreshing the app list.')
        self.last_scan = time.monotonic()
        session.pop('gpuAppScan',None)
        try:
            rows = self.desktop.scan()
        except Exception:
            raise Problem(503,'Windows GPU counters unavailable. Check the desktop session on this device.') from None
        with self.cloud._gate:
            target,reason = self._target(owner)
        entries = self._rows(True)
        active = {r['identity'] for _,_,r,_,_ in entries}
        eligible,apps = {},[]
        for row in sorted(rows,key=lambda r:-r['usedMiB'])[:96]:
            key = secrets.token_hex(12)
            why = row['reason']
            if row['app'] and row['identity'] in active:
                why = 'A request is already being tracked.'
            if row['app'] and not why and row['identity'] and row['usedMiB']>0:
                eligible[key]=row
            apps.append(dict(id=key,pid=row['pid'],name=row['name'],usedMiB=row['usedMiB'],
                             eligible=key in eligible,reason=why))
        ticket=secrets.token_hex(20)
        session['gpuAppScan']=dict(owner=owner,ticket=ticket,target=target,eligible=eligible,
                                    expires=time.monotonic()+REVIEW_SECONDS)
        return dict(ticket=ticket,workflowId=target[0] if target else None,
                    apps=apps,measuredAt=time.time(),reason=reason)

    def _close(self, scan, rows):
        # Revalidate the complete selection before sending the first request.
        # The desktop adapter additionally checks identity at the actual window.
        try:
            current = {r['identity']:r for r in self.desktop.scan() if r['app'] and not r['reason'] and r['usedMiB']>0}
        except Exception:
            raise Problem(503,'Could not recheck Windows apps. Refresh the list.') from None
        active = self._rows(True)
        held = {r['identity'] for _,_,r,_,_ in active}
        if (len(active)+len(rows)>12 or len({r['identity'] for r in rows})!=len(rows)
                or any(r['identity'] in held or any(current.get(r['identity'],{}).get(k)!=r[k]
                       for k in ('pid','app','name')) for r in rows)):
            raise Problem(409,'An app or window changed. Refresh before closing.')
        cycle = active[0][1] if active else secrets.token_hex(12)
        counts = dict(closed=0,pending=0,skipped=0,manual=0)
        for index,row in enumerate(rows):
            with self.cloud._gate:
                target,_ = self._target(scan['owner'])
                if target!=scan['target'] or time.monotonic()>=scan['expires']:
                    if not index:
                        raise Problem(409,'Shapecast request changed. Refresh before closing.')
                    counts['skipped']+=len(rows)-index
                    break
                seq = self._record(target[0],cycle,row)
            # Never hold a scheduler lock while a Windows app responds.
            try:
                outcome = self.desktop.close(row)
                if outcome not in ('closed','pending','skipped'):
                    outcome='manual'
            except Exception:
                outcome='manual'
            self._mark(seq,outcome)
            counts[outcome]+=1
        self.cloud.wake.set()
        return dict(message=f"{counts['closed']} closed · {counts['pending']} waiting for the desktop · "
                            f"{counts['skipped']} skipped · {counts['manual']} need a manual check.")

    def _idle(self,claimed=False):
        c,n = self.cloud,self.node
        if c.scheduler_error or c.stop.is_set() or self.stop.is_set() or c.print_active or (not claimed and n in c._busy):
            return False
        rows = c.store.list()
        if n in c.holds(rows,c.store.reservations()):
            return False
        for w in rows:
            a=w['tasks']['asset']
            if a['nodeId']!=n:continue
            if w.get('dispatchId') and a['state'] not in ('completed','cancelled','failed'):
                return False
            if w.get('prepareRequest',{}).get('owner') or w.get('approved') or w.get('review'):
                return False
        return True

    def tick(self):
        if not self.lock.acquire(False):return
        try:
            entries = self._rows(True)
            if not entries:return
            for seq,_,row,state,at in entries:
                if state!='pending':continue
                try:
                    alive = self.desktop.alive(row)
                except Exception:
                    self._mark(seq,'manual')
                    continue
                if time.time()-at>=PROMPT_SECONDS:
                    self._mark(seq,'open' if alive else 'manual')
                elif not alive:
                    self._mark(seq,'closed')
            entries = self._rows(True)
            if not entries or any(e[3]!='closed' for e in entries):return
            c,n=self.cloud,self.node
            # Claim a local scheduler slot for the restore only. Status polls
            # stay independent. New work must pass the normal fresh VRAM gate.
            with c._gate:
                if not self._idle():return
                c._busy.add(n)
            try:
                if c.call(n,'capacity').get('available') is not True:return
                for seq,cycle,row,_,_ in reversed(entries):
                    with c._gate:
                        if not self._idle(claimed=True):break
                        self._mark(seq,'restoring')
                    try:
                        with c.store.connection() as db:
                            prior = db.execute("SELECT original FROM gpu_app_actions WHERE cycle=? AND status='reopened'",(cycle,))
                            allowed = sum(json.loads(raw)['app']==row['app'] for raw, in prior)
                        status=self.desktop.reopen(row,allowed=allowed)
                        if status not in ('reopened','already'):status='manual'
                    except Exception:
                        status='manual'
                    self._mark(seq,status)
            finally:
                with c._gate:
                    c._busy.discard(n)
                    c.wake.set()
        finally:
            self.lock.release()

    def _watch(self):
        while not self.stop.wait(2):
            try:
                self.tick()
                self.issue=''
            except Exception:
                self.issue='Desktop recovery paused. Check the local worker and the desktop.'

    def start(self):
        self.thread=threading.Thread(target=self._watch,name='gpu-app-restore',daemon=True)
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        if self.thread:self.thread.join()
