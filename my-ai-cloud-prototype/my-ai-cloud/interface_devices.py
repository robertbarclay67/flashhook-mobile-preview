"""Owner-enrolled browser interfaces, separate from AI execution nodes.

The per-browser key is an identity hint, NOT a login/session credential. A
private authenticated workspace and CSRF checks are always required to use it.
No native software inventory, MAC, IP, hardware fingerprint, or work dispatch.
Optional, bounded browser hardware and capability hints only after separate consent.
"""
import hashlib
import re
import secrets
import threading
import time
import unicodedata

from common import Problem

KINDS = frozenset(('phone','tablet','desktop','laptop','display'))
PLATFORMS = frozenset(('android','ios','windows','linux','macos','other'))
KEY = re.compile(r'[0-9a-f]{64}\Z')
ID = re.compile(r'interface-[0-9a-f]{32}\Z')
STALE = 45
MAX_DEVICES = 64
BROWSER_FEATURES = ('wasm','webgpu','fileAccess','shareSheet')

def digest(key):
    if not isinstance(key,str) or not KEY.fullmatch(key):
        return None
    return hashlib.sha256(key.encode('ascii')).hexdigest()

def label(value):
    if not isinstance(value,str) or any(unicodedata.category(c).startswith('C') for c in value):
        raise Problem(400,'Enter a single-line device name.')
    value=' '.join(unicodedata.normalize('NFKC',value).split())
    if not 1<=len(value)<=40:
        raise Problem(400,'Choose a name up to 40 characters.')
    return value

def browser_report(raw):
    # Browser hints are advisory, not a physical CPU count or actual GPU probe.
    if not isinstance(raw,dict):return None
    clean={}
    for name,lo,hi in (('threads',1,256),('screenW',100,16384),('screenH',100,16384),('touchPoints',0,32)):
        value=raw.get(name)
        if type(value) is int and lo<=value<=hi:clean[name]=value
    value=raw.get('memoryGiB')
    if type(value) in (int,float) and value in (.25,.5,1,2,4,8,16,32):
        clean['memoryGiB']=value
    features=raw.get('features')
    if isinstance(features,dict):
        clean['features']={k:features[k] for k in BROWSER_FEATURES if type(features.get(k)) is bool}
    return clean or None

class Interfaces:
    def __init__(self,cloud):
        self.cloud=cloud
        self.lock=threading.RLock()
        # Persistent registration, but live presence must be freshly observed.
        self.active={}
        self.reports={}
        with cloud.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS interface_devices ('
                       'id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, label TEXT NOT NULL, '
                       'kind TEXT NOT NULL, platform TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS interface_sharing (id TEXT PRIMARY KEY, hardware INTEGER NOT NULL)')
    def _unique(self,db,name,exclude=None):
        names=[n['label'] for n in self.cloud.config['nodes']]
        names.extend(r[0] for r in db.execute('SELECT label FROM interface_devices WHERE id != ?', (exclude or '',)))
        if any(n.casefold()==name.casefold() for n in names):
            raise Problem(409,'Another device already uses that name.')
    def manage(self,data,verify):
        action=data.get('action')
        schemas={'register':{'action','key','label','kind','platform','pin'},
                 'rename':{'action','id','label','pin'},'forget':{'action','id','pin'},
                 'sharing':{'action','id','key','hardware','pin'}}
        if not isinstance(action,str) or action not in schemas or set(data)!=schemas[action]:
            raise Problem(400,'Invalid interface device request.')
        # Exactly the same PIN verification and retry budget as other management.
        verify(data['pin'])
        with self.lock,self.cloud.store.connection() as db:
            if action=='register':
                proof=digest(data['key'])
                name=label(data['label'])
                kind,platform=data['kind'],data['platform']
                if not proof or not isinstance(kind,str) or kind not in KINDS or not isinstance(platform,str) or platform not in PLATFORMS:
                    raise Problem(400,'Select a device type and platform.')
                old=db.execute('SELECT id FROM interface_devices WHERE digest=?',(proof,)).fetchone()
                if old:
                    # An interrupted registration can safely be recovered using the same key.
                    return {'id':old[0]}
                if db.execute('SELECT COUNT(*) FROM interface_devices').fetchone()[0]>=MAX_DEVICES:
                    raise Problem(409,'Interface device limit reached.')
                self._unique(db,name)
                node='interface-'+secrets.token_hex(16)
                db.execute('INSERT INTO interface_devices VALUES (?,?,?,?,?)',(node,proof,name,kind,platform))
                self.active[node]=time.monotonic()
                return {'id':node}
            node=data['id']
            if not isinstance(node,str) or not ID.fullmatch(node) or not db.execute('SELECT 1 FROM interface_devices WHERE id=?',(node,)).fetchone():
                raise Problem(404,'Interface device not registered.')
            if action=='sharing':
                enabled=data['hardware']
                if type(enabled) is not bool:raise Problem(400,'Select a sharing preference.')
                # Only the registered browser can enable reporting; the owner
                # may revoke from any unlocked interface. Identity is not auth.
                stored=db.execute('SELECT digest FROM interface_devices WHERE id=?',(node,)).fetchone()[0]
                if enabled and digest(data['key'])!=stored:
                    raise Problem(403,'Enable hardware reporting on that device itself.')
                db.execute('INSERT OR REPLACE INTO interface_sharing VALUES (?,?)',(node,int(enabled)))
                if not enabled:self.reports.pop(node,None)
                return {'id':node}
            if action=='rename':
                name=label(data['label'])
                self._unique(db,name,node)
                db.execute('UPDATE interface_devices SET label=? WHERE id=?',(name,node))
            else:
                db.execute('DELETE FROM interface_devices WHERE id=?',(node,))
                self.active.pop(node,None)
                self.reports.pop(node,None)
                db.execute('DELETE FROM interface_sharing WHERE id=?',(node,))
            return {'id':node}
    def snapshot(self,key=None,report=None):
        proof=digest(key)
        with self.lock,self.cloud.store.connection() as db:
            current=None
            now=time.monotonic()
            settings=dict(db.execute('SELECT id,hardware FROM interface_sharing'))
            if proof:
                row=db.execute('SELECT id FROM interface_devices WHERE digest=?',(proof,)).fetchone()
                if row:
                    current=row[0]
                    self.active[current]=now
                    if settings.get(current)==1:
                        sample=browser_report(report)
                        if sample:self.reports[current]=(now,sample)
            records=[]
            for node,name,kind,platform in db.execute('SELECT id,label,kind,platform FROM interface_devices ORDER BY label COLLATE NOCASE'):
                seen=self.active.get(node)
                online=seen is not None and 0<=now-seen<STALE
                shared=settings.get(node)==1
                sample=self.reports.get(node)
                if sample and (not shared or not online or now-sample[0]>=STALE):
                    self.reports.pop(node,None);sample=None
                records.append(dict(id=node,label=name,kind=kind,platform=platform,
                                    online=online,role='interface',visualInterface=True,
                                    coordination='workspace-client',
                                    hardwareShared=shared, browserHardware=sample[1] if sample else None,
                                    nativeAgent=False))
            return dict(devices=records,current=current)
