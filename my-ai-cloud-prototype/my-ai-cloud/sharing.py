"""Coordinator admission rules. They apply to new work only, never to reconciliation."""
import json
import time
from common import Problem

DEFAULT = dict(paused=False, start=0, end=0, minBattery=0, minFreeMiB=0,
               maxCpu=100, maxRam=100, prefer=False)


def validate(rule):
    if not isinstance(rule, dict) or set(rule)!=set(DEFAULT):
        raise Problem(400, 'Supply a complete sharing rule.')
    for k,maximum in dict(start=1439,end=1439,minBattery=100,minFreeMiB=262144,
                          maxCpu=100,maxRam=100).items():
        minimum=1 if k in ('maxCpu','maxRam') else 0
        if type(rule[k]) is not int or not minimum<=rule[k]<=maximum:
            raise Problem(400, 'Invalid sharing limit for '+k+'.')
    if not all(type(rule[k]) is bool for k in ('paused','prefer')):
        raise Problem(400, 'Invalid device preference.')
    return dict(rule)


def decision(rule, cap, sample, minutes, gpu=None, now=None):
    if rule['paused']: return 'New tasks paused by owner.'
    a,b=rule['start'],rule['end']
    if (a<b and not a<=minutes<b) or (a>b and b<=minutes<a):
        return f"Outside sharing hours. Opens at {a//60:02d}:{a%60:02d} coordinator time."
    if rule['minBattery'] and sample.get('ac') is not True:
        if sample.get('ac') is not False or type(sample.get('battery')) is not int:
            return 'Waiting for battery or mains status.'
        if sample['battery'] < rule['minBattery']:return 'Battery below sharing limit.'
    for key,field in (('cpu','maxCpu'),('memory','maxRam')):
        if rule[field]<100:
            if key not in sample:return 'Waiting for a current '+key+' reading.'
            if sample[key]>rule[field]:return key.upper()+' above sharing limit.'
    if cap=='shapecast' and rule['minFreeMiB']:
        now=time.time() if now is None else now
        if (not gpu or type(gpu.get('freeMiB')) is not int or type(gpu.get('at')) not in (int,float)
                or not 0<=now-gpu['at']<=15):
            return 'Waiting for fresh GPU memory readings.'
        gap=rule['minFreeMiB']-gpu['freeMiB']
        if gap>0:return f'Need {gap} MiB more VRAM for your sharing limit.'
    return ''


class Sharing:
    def __init__(self,cloud):
        self.cloud=cloud
        with cloud.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS sharing_rules (node TEXT PRIMARY KEY, rule TEXT NOT NULL)')
            self.rules={n:validate(json.loads(v)) for n,v in db.execute('SELECT node,rule FROM sharing_rules')}
        self.local={s['id'] for s in cloud.config['nodes'] if s['transport']=='local'}

    def save(self,node,rule):
        rule=validate(rule)
        with self.cloud._gate:
            spec=next((s for s in self.cloud.config['nodes'] if s['id']==node),None)
            if spec is None:raise Problem(404,'Choose an enrolled device.')
            if rule['minFreeMiB'] and 'shapecast' not in spec['capabilities']:
                raise Problem(400,'VRAM minimum applies only to a Shapecast device.')
            with self.cloud.store.connection() as db:
                db.execute('INSERT OR REPLACE INTO sharing_rules VALUES (?,?)',(node,json.dumps(rule)))
            self.rules[node]=rule
            self.cloud.wake.set()
        return dict(saved=True)

    def sample(self,node):
        if node in self.local:
            import telemetry
            return dict(telemetry.sample(),**telemetry.power())
        c=self.cloud.clients.get(node)
        t=getattr(c,'sampled',None)
        if t is None or not 0<=time.monotonic()-t<15:return {}
        return dict(getattr(c,'load',{}),**getattr(c,'power',{}))

    def reason(self,node,cap):
        client=self.cloud.clients.get(node)
        if cap=='qwen' and getattr(client,'digest',None) and not client.pending:
            status=client.status()
            if status!='Ready':return 'Waiting on this device. '+status
        rule=self.rules.get(node)
        if not rule:return ''
        now=time.localtime()
        needs=rule['maxCpu']<100 or rule['maxRam']<100 or rule['minBattery']
        return decision(rule,cap,self.sample(node) if needs else {},now.tm_hour*60+now.tm_min,
                        getattr(self.cloud.resources.get(node),'current',None))

    def rank(self,node,cap):
        data=self.sample(node)
        pressure=data.get('cpu',50)+data.get('memory',50)
        if cap=='shapecast':
            gpu=getattr(self.cloud.resources.get(node),'current',{}) or {}
            if gpu.get('totalMiB') and time.time()-gpu.get('at',0)<15:
                pressure+=100*gpu.get('usedMiB',0)/gpu['totalMiB']
            else:pressure+=50
        return (not self.rules.get(node,DEFAULT)['prefer'],pressure)

    def view(self):
        return {s['id']:dict(rule=self.rules.get(s['id'],DEFAULT),
                holds={c:r for c in (*s['capabilities'],'studio') if (r:=self.reason(s['id'],c))})
                for s in self.cloud.config['nodes']}
