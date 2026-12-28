"""Local GPU measurements only. All amounts are MiB, no process names leave this node."""
import http.client
import os
from pathlib import Path
import subprocess
import threading
import time
from common import strict_json


def read_json(port,path,token=None):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
    try:
        c.request('GET',path,headers={'Authorization':'Bearer '+token} if token else {})
        r=c.getresponse()
        if r.status!=200:return {}
        data=r.read(131073)
        if len(data)>131072:return {}
        return strict_json(data)
    finally:c.close()


def nvidia():
    if os.name=='nt':
        paths=[Path(os.environ['SystemRoot'])/'System32'/'nvidia-smi.exe',
               Path(os.environ['ProgramFiles'])/'NVIDIA Corporation/NVSMI/nvidia-smi.exe']
    else:paths=[Path('/usr/bin/nvidia-smi')]
    exe=next(p for p in paths if p.is_file())
    result=subprocess.run([str(exe),'--query-gpu=memory.total,memory.used,memory.free',
        '--format=csv,noheader,nounits'],capture_output=True,check=True,timeout=3,text=True,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    lines=result.stdout.strip().splitlines()
    if len(lines)!=1:return {}
    total,used,free=map(int,lines[0].split(','))
    return measurement(total,used,free,'NVIDIA')


def measurement(total,used,free,source):
    if not 0<total<=1048576 or not 0<=free<=total or not 0<=used<=total or free+used>total+4:return {}
    return dict(totalMiB=total,usedMiB=used,freeMiB=free,source=source)


def provider_memory(payload):
    # Accept only unambiguous units. Never assume bare numbers are bytes or MiB.
    for suffix,divisor in (('_bytes',1048576),('_mib',1)):
        for prefix in ('','memory_','vram_'):
            total,free=[payload.get(prefix+k+suffix) for k in ('total','free')]
            if all(type(x) is int for x in (total,free)) and 0<=free<=total:
                total,free=total//divisor,free//divisor
                return measurement(total,total-free,free,'Shapecast')
    return {}


def probe(worker=None):
    try:info=nvidia()
    except Exception:info={}
    if not info and worker:
        try:
            info=provider_memory(read_json(47607,'/v1/system/gpu-memory',worker.token_loader()))
        except Exception:pass
    try:
        models=read_json(11434,'/api/ps')['models']
        info['ollamaMiB']=sum(max(0,int(m['size_vram'])) for m in models)//1048576
    except Exception:pass
    info['at']=time.time()
    return info


def unload_local_qwen():
    """Fixed local target. Called only with per-retry permission for a dedicated Ollama host."""
    import json
    try:
        models=read_json(11434,'/api/ps')['models']
        if len(models)!=1 or models[0].get('name')!='qwen3:4b' or not models[0].get('size_vram',0)>0:
            return 'No eligible dedicated Qwen cache. Other models left alone.'
        conn=http.client.HTTPConnection('127.0.0.1',11434,timeout=5)
        try:
            body=json.dumps(dict(model='qwen3:4b',keep_alive=0,stream=False)).encode()
            conn.request('POST','/api/generate',body,{'Content-Type':'application/json'})
            r=conn.getresponse()
            if r.status==200 and strict_json(r.read(4096)).get('done_reason')=='unload':
                return 'Qwen unloaded. It reloads on the next local request.'
        finally:
            conn.close()
    except Exception:
        pass
    return 'Unload unconfirmed. Checking actual VRAM without repeating the request.'


def policy(info,history=(),profile='standard'):
    total=info.get('totalMiB')
    if not total or time.time()-info.get('at',0)>15:
        return dict(allowed=False,reason='Waiting for a current GPU memory reading.')
    floor=(total*3+3)//4
    # Match comparable jobs only. Observations count all GPU use during sampling.
    def mib(value):
        return value if type(value) is int and 0 <= value <= total else 0

    for item in history:
        if not isinstance(item,dict) or item.get('profile')!=profile or item.get('totalMiB')!=total:continue
        if item.get('state')=='completed':
            floor=max(floor,mib(item.get('peakMiB'))-mib(item.get('startUsedMiB'))+512)
        if item.get('errorCode')=='out_of_vram':
            floor=max(floor,mib(item.get('startFreeMiB'))+512)
    floor=min(total,floor)
    reason=''
    if info.get('ollamaMiB',0)>0:
        reason='Ollama is using GPU memory on this device. Waiting for it to unload.'
    elif info['freeMiB']<floor:
        gap=floor-info['freeMiB']
        reason=f"Need {gap} MiB more VRAM ({info['freeMiB']} of {floor} MiB free). "
        reason+=("Ollama reports zero GPU usage. " if info.get('ollamaMiB')==0 else "Ollama usage unknown. ")
        reason+="Check other GPU apps on this host. Rechecking automatically."
    return dict(allowed=not reason,reason=reason,requiredMiB=floor)


def history(cloud,nid):
    """Only use samples explicitly attributed to this GPU worker.

    Older attempts can lack a device ID. Never assign those to the current
    worker or let them hide later samples. Routing still requires a live ID.
    """
    if not isinstance(nid,str) or not nid:
        return
    for w in cloud.store.list():
        if not isinstance(w,dict):
            continue
        attempts=w.get('assetAttempts')
        if isinstance(attempts,list):
            for attempt in attempts:
                if isinstance(attempt,dict) and attempt.get('nodeId')==nid:
                    yield attempt
        tasks=w.get('tasks')
        asset=tasks.get('asset') if isinstance(tasks,dict) else None
        if isinstance(asset,dict) and asset.get('nodeId')==nid:
            yield asset


class Monitor:
    def __init__(self,cloud,nid):
        self.cloud=cloud
        self.nid=nid
        self.worker=cloud.clients[nid].worker
        self.current={}
        self.lock=threading.Lock()
        threading.Thread(target=self.run,daemon=True,name='vram-monitor').start()

    def read(self,fresh=False):
        with self.lock:
            if fresh or time.time()-self.current.get('at',0)>5:self.current=probe(self.worker)
            return dict(self.current)

    def check(self,profile,fresh=False):
        info=self.read(fresh)
        return dict(info,**policy(info,history(self.cloud,self.nid),profile))

    def run(self):
        while not self.cloud.stop.is_set():
            try:
                info=self.read(True)
                if 'usedMiB' in info:
                    for slot in self.cloud.store.reservations():
                        if slot['nodeId']!=self.nid:continue
                        wid=slot['workflowId']
                        w=self.cloud.store.get(wid)
                        a=w['tasks']['asset']
                        if not w.get('dispatchId') or a.get('finished') or info['usedMiB']<=a.get('peakMiB',0):continue
                        def sample(row):
                            task=row['tasks']['asset']
                            if row.get('dispatchId')==w['dispatchId'] and not task.get('finished'):
                                task['peakMiB']=max(task.get('peakMiB',0),info['usedMiB'])
                        self.cloud.store.change(wid,sample)
            except Exception:pass
            self.cloud.stop.wait(5)
