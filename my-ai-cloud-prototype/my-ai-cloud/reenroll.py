"""Discovery-only proof; never authenticate jobs with the recovery key."""
import hashlib
import json
import re
import secrets
import time
from common import Problem

HEX=re.compile('[a-f0-9]{64}')


def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


class History:
    def __init__(self, hub):
        self.hub=hub
        with hub.cloud.store.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS recovery_devices (
                proof TEXT PRIMARY KEY, node TEXT UNIQUE NOT NULL, hostname TEXT NOT NULL,
                label TEXT NOT NULL, grants TEXT NOT NULL, state TEXT NOT NULL,
                candidate TEXT, request TEXT, expiry REAL)""")
            db.execute('CREATE TABLE IF NOT EXISTS revoked_recovery_tokens (digest TEXT PRIMARY KEY)')

    def register(self,node,client,proof):
        """First authenticated report pins an independent recovery identity."""
        if type(proof) is not str or not HEX.fullmatch(proof):return
        with self.hub.cloud.store.connection() as db:
            old=db.execute('SELECT proof,state FROM recovery_devices WHERE node=?',(node,)).fetchone()
            if old:
                if old[0]==proof and old[1]=='approved':
                    db.execute("UPDATE recovery_devices SET state='active',candidate=NULL,request=NULL,expiry=NULL WHERE node=?",(node,))
                return
            if db.execute('SELECT COUNT(*) FROM recovery_devices').fetchone()[0]>=64:return
            from enrollment import SCOPES
            grants=sorted(SCOPES if client.grants is None else client.grants)
            db.execute("INSERT OR IGNORE INTO recovery_devices VALUES (?,?,?,?,?,'active',NULL,NULL,NULL)",
                       (proof,node,client.spec['label'],self.hub.aliases.get(node,client.spec['label']),json.dumps(grants)))

    def retire(self,db,node,label,old_digest,forget=False):
        if old_digest:db.execute('INSERT OR IGNORE INTO revoked_recovery_tokens VALUES (?)',(old_digest,))
        if forget:db.execute('DELETE FROM recovery_devices WHERE node=?',(node,))
        else:db.execute("UPDATE recovery_devices SET state='retired',label=?,candidate=NULL,request=NULL,expiry=NULL WHERE node=?",(label,node))

    def request(self,data):
        if set(data)!={'action','version','key','candidate'}:
            raise Problem(400,'Invalid reconnect request.')
        key,candidate=data['key'],data['candidate']
        if not all(type(x) is str and HEX.fullmatch(x) for x in (key,candidate)):
            raise Problem(403,'Reconnect identity not recognized.')
        with self.hub.cloud._gate,self.hub.lock,self.hub.cloud.store.connection() as db:
            row=db.execute('SELECT node,grants,state,candidate,expiry FROM recovery_devices WHERE proof=?',(digest(key),)).fetchone()
            if not row or row[2]=='active':
                raise Problem(403,'Reconnect identity not recognized. Request a new pairing code.')
            node,grants,state,prior,expiry=row
            if state=='approved':
                if prior!=candidate:raise Problem(403,'Reconnect identity not recognized.')
                return dict(id=node,scopes=json.loads(grants),scanInventory=True)
            now=time.time()
            if state=='pending' and expiry>now:
                if prior!=candidate:raise Problem(409,'Reconnect request already pending.')
            else:
                db.execute("UPDATE recovery_devices SET state='pending',candidate=?,request=?,expiry=? WHERE proof=?",
                           (candidate,secrets.token_hex(16),now+300,digest(key)))
            return dict(pending=True)

    def pending(self):
        with self.hub.lock,self.hub.cloud.store.connection() as db:
            rows=db.execute("SELECT request,hostname,label,grants FROM recovery_devices WHERE state='pending' AND expiry>?",
                            (time.time(),)).fetchall()
            return [dict(request=r[0],hostname=r[1],label=r[2],scopes=json.loads(r[3])) for r in rows]

    def decide(self,request,reuse,block=False):
        """Requires the existing owner session and fresh workspace PIN in enrollment.manage."""
        if type(request) is not str or not re.fullmatch('[a-f0-9]{32}',request) or type(reuse) is not bool:
            raise Problem(400,'Invalid reconnect decision.')
        h=self.hub
        with h.cloud._gate,h.lock:
            with h.cloud.store.connection() as db:
                row=db.execute("SELECT proof,hostname,label,grants,candidate FROM recovery_devices WHERE request=? AND state='pending' AND expiry>?",
                               (request,time.time())).fetchone()
                if not row:raise Problem(409,'Reconnect request expired or already handled.')
                proof,hostname,oldlabel,grants,candidate=row
                if block:
                    db.execute('DELETE FROM recovery_devices WHERE proof=?',(proof,))
                    return {'ok':True}
                if len(h.cloud.config['nodes'])>=16:raise Problem(409,'Directory full.')
                label=oldlabel if reuse else hostname
                if any(x.casefold() in (n['original'].casefold(),n['label'].casefold()) for x in (hostname,label) for n in h.cloud.config['nodes']):
                    raise Problem(409,'Device name is already in use. Choose the original hostname or resolve the duplicate.')
                # A candidate cannot use an active auth digest or the discovery proof as its worker credential.
                if candidate==proof or any(c.digest==candidate for c in h.workers.values()) or db.execute('SELECT 1 FROM revoked_recovery_tokens WHERE digest=?',(candidate,)).fetchone():
                    raise Problem(400,'Invalid replacement credential.')
                node='pull-'+secrets.token_hex(10)
                db.execute('INSERT INTO private_agents VALUES (?,?,?,?)',(node,hostname,candidate,grants))
                if label!=hostname:db.execute('INSERT INTO device_names VALUES (?,?)',(node,label))
                db.execute("UPDATE recovery_devices SET node=?,label=?,state='approved',request=NULL,expiry=NULL WHERE proof=?",
                           (node,label,proof))
            if label!=hostname:h.aliases[node]=label
            h.attach(node,hostname,candidate,json.loads(grants))
            return dict(ok=True,id=node,label=label)
