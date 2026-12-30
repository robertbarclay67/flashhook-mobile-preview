"""Outbound Qwen and optional local Bambu Studio worker. No printer connection."""
import http.client
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import time
import threading
from urllib.parse import urlsplit
from common import LocalTransport, MODEL, PROTOCOL, Problem, canonical, strict_json
from maintenance import atomic, protect
from outbound import VERSION
from worker import Worker
from slice_client import StudioShare
from slicing import MAX_INPUT


def origin_for(address):
    origin = address.strip().lower().rstrip('/')
    if not re.fullmatch(r'https://[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*\.ts\.net', origin):
        raise ValueError('Use the private HTTPS device address')
    return origin


def post(origin, action, credentials=None, **data):
    origin = origin_for(origin)
    conn = http.client.HTTPSConnection(urlsplit(origin).hostname, timeout=12)
    headers = {'Content-Type':'application/json','Origin':origin}
    if credentials:
        if credentials['origin'] != origin:
            raise ValueError('Pairing is bound to a different coordinator.')
        headers['Authorization'] = 'Bearer ' + credentials['token']
        data['id'] = credentials['id']
    try:
        raw = canonical(dict(data, action=action, version=VERSION)).encode()
        if len(raw)>65536:
            raise ValueError('Oversized response')
        conn.request('POST','/api/worker',raw,headers)
        response = conn.getresponse()
        if response.status != 200:
            raise Problem(response.status,'Coordinator rejected request.')
        if action=='slice-input':
            if (response.getheader('Content-Type')!='application/octet-stream' or
                    response.length is None or not 284<=response.length<=MAX_INPUT):
                raise ValueError('Invalid STL transfer')
            return response.read(MAX_INPUT+1)
        return strict_json(response.read(65537))
    finally:
        conn.close()


def process(worker, task):
    op = task['operation']
    allowed = {'plan':{'brief','constraints'},'write':{'instruction'}}
    if op not in allowed or set(task['data']) != allowed[op]:
        raise ValueError('Unexpected operation')
    return worker.handle(dict(task['data'], nodeId=worker.node_id,
                              protocol=PROTOCOL,operation=op))['result']


from telemetry import sample as device_load

# A slow or unavailable GPU driver must not delay worker polling or inference.
_gpu_sample = None
def sample():
    result=device_load()
    current=_gpu_sample
    if current and 0<=time.monotonic()-current[0]<10:
        result['vram']=current[1]
    return result

def sample_gpu(done):
    global _gpu_sample
    from vram import nvidia
    while not done.is_set():
        try:
            value=nvidia()
            _gpu_sample=(time.monotonic(),value) if value else None
        except Exception:
            _gpu_sample=None
        done.wait(5)



def heartbeat(origin, secret, task_id, done):
    while not done.wait(3):
        try:
            post(origin, 'telemetry', secret, task=task_id, **sample())
        except Exception:
            pass  # Monitoring must never retry inference or interfere with results.


def share(folder, origin, code, stop, report, follow=None, studio=None):
    file = folder/'pair.dpapi'
    if not file.exists():
        name = re.sub('[^a-zA-Z0-9_.-]','-',socket.gethostname())[:63]
        reply = post(origin,'pair',name=name,code=code)
        secret = dict(id=reply['id'],token=reply['token'],origin=origin)
        atomic(file,protect(canonical(secret).encode()))
    else:
        secret = strict_json(protect(file.read_bytes(),True))
        if origin != secret['origin']:
            raise ValueError('Origin mismatch')
    if studio:
        studio.bind(secret)
        report(('paired',studio.enabled.is_set(),studio.phone.is_set()))
    worker = Worker(folder, secret['id'], ['qwen'], LocalTransport())
    while not stop.is_set():
        try:
            ready = worker.handle(dict(nodeId=worker.node_id,protocol=PROTOCOL,
                operation='health'))['result']['capabilities']['qwen']['ready']
        except Exception:
            ready = False
        try:
            if stop.is_set():
                break
            revision=os.environ.get('FLASHHOOK_WORKER_REVISION','')
            caps=studio.capability() if studio else None
            started=time.monotonic()
            reply=post(origin,'poll',secret,ready=ready,revision=revision,studio=caps,
                       follow=bool(follow and follow.is_set() and revision),**sample())
            if not isinstance(reply,dict) or 'task' not in reply:
                raise ValueError('Invalid poll response')
            task=reply['task']
            if studio:
                report(('studio',caps,reply.get('approved',[]),started))
                def send(action,**data):
                    return post(origin,action,secret,**data)
                if 'openPlate' in reply:
                    studio.open_from_phone(reply,caps,started,stop,send,report)
                if not task and reply.get('slice'):
                    studio.process(reply['slice'],send,sample,report,stop)
                    continue
            if not task and reply.get('release') and follow and follow.is_set() and not stop.is_set():
                target=reply['release']
                if re.fullmatch('[a-f0-9]{40}',target):
                    atomic(folder/'requested.txt',target.encode('ascii'))
                    report('Switching to release checks…')
                    return True
            if task:
                result = None
                if ready and not stop.is_set():
                    report('Running Qwen on this laptop…')
                    done = threading.Event()
                    threading.Thread(target=heartbeat, args=(origin, secret, task['id'], done), daemon=True).start()
                    try:
                        result = process(worker,task)
                    except Exception:
                        report('Local inference failed.')
                    finally:
                        done.set()
                try:
                    post(origin,'finish',secret,task=task['id'],result=result)
                except ValueError:
                    post(origin,'finish',secret,task=task['id'],result=None)
                continue
            report('Connected · Qwen ready' if ready else 'Connected · start Ollama and check qwen3:4b')
            stop.wait(3)
        except Problem as e:
            if e.status == 403:
                raise
            report('Coordinator unavailable. Reconnecting…')
            stop.wait(6)
        except ssl.SSLCertVerificationError:
            report('HTTPS certificate rejected. Check the laptop clock and certificate. Retrying…')
            stop.wait(15)
        except (ValueError,OSError,http.client.HTTPException):
            report('No valid coordinator response. Check Tailscale and DAMIEN. Reconnecting…')
            stop.wait(6)


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox
    folder = Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    folder.mkdir(exist_ok=True)
    file = folder/'pair.dpapi'
    app = tk.Tk()
    app.title('My AI Cloud · Laptop worker 0.3.4.2')
    box = ttk.Frame(app,padding=14)
    box.pack(fill='both',expand=True)
    def label(value):
        ttk.Label(box,text=value,wraplength=420).pack(anchor='w',pady=5)
    label('Share Qwen 3 · 4B on '+socket.gethostname())
    label('Private coordinator URL')
    address = ttk.Entry(box,width=50)
    address.pack(fill='x')
    address.insert(0,os.environ.get('FLASHHOOK_ORIGIN',''))
    label('One-time pairing code from Settings → AI Directory')
    pin = ttk.Entry(box,show='*')
    pin.pack(fill='x')
    label('Shares Qwen planning, writing and device load. Pause or close to stop after current work finishes.')
    status = tk.StringVar(value='Ready to pair')
    ttk.Label(box,textvariable=status,wraplength=400).pack(anchor='w',pady=10)
    stop = threading.Event()
    events = queue.Queue()
    follow=threading.Event()
    enabled=folder/'follow-releases'
    if os.environ.get('FLASHHOOK_WORKER_REVISION'):
        def toggle():
            if option.get():
                atomic(enabled,b'yes')
                follow.set()
            else:
                enabled.unlink(missing_ok=True)
                follow.clear()
        option=tk.BooleanVar(value=enabled.exists())
        if option.get():follow.set()
        ttk.Checkbutton(box,text='Auto-update from GitHub after the coordinator updates',
                        variable=option,command=toggle).pack(anchor='w')
        if os.environ.get('FLASHHOOK_NOTICE'):label(os.environ['FLASHHOOK_NOTICE'])
    studio=StudioShare(folder)
    studioOpt=tk.BooleanVar(value=False)
    phoneOpt=tk.BooleanVar(value=False)
    phoneInfo=tk.StringVar(value='')
    studioInfo=tk.StringVar(value='Resume sharing to check this pairing.')
    approvals=[]
    last_receipt=0
    def toggle_studio():
        try:
            studio.toggle(studioOpt.get())
            studioInfo.set('Checking Bambu Studio…' if studioOpt.get() else 'Slicing off. Active work may finish.')
        except (OSError,ValueError):
            studioOpt.set(studio.enabled.is_set())
            messagebox.showerror('Bambu Studio','Could not save your choice. Check the worker folder.')
        phoneOpt.set(studio.phone.is_set())
        phone_check.config(state='normal' if studio.enabled.is_set() else 'disabled')
        phoneInfo.set('')
        open_button.config(state='disabled')
    def toggle_phone():
        try:
            studio.toggle_phone(phoneOpt.get())
            phoneInfo.set('Phone opening enabled. Printing stays manual.' if phoneOpt.get() else 'Phone opening off.')
        except (OSError,ValueError):
            phoneOpt.set(studio.phone.is_set())
            messagebox.showerror('Bambu Studio','Could not save your choice. Check the worker folder.')
    check=ttk.Checkbutton(box,text='Allow Bambu Studio slicing',variable=studioOpt,command=toggle_studio,state='disabled')
    check.pack(anchor='w',pady=(8,0))
    phone_check=ttk.Checkbutton(box,text='Allow phone to open approved slices in Studio',
                                variable=phoneOpt,command=toggle_phone,state='disabled')
    phone_check.pack(anchor='w')
    label('Share layer previews with this pairing. Phone requests can open approved files only. Printing stays manual.')
    ttk.Label(box,textvariable=phoneInfo,wraplength=420).pack(anchor='w')
    ttk.Label(box,textvariable=studioInfo,wraplength=420).pack(anchor='w')
    def open_approved():
        # The local button works independently of the optional phone permission.
        i=chosen.current()
        try:
            if i<0 or i>=len(approvals) or stop.is_set() or time.monotonic()-last_receipt>15:raise ValueError()
            studio.open_for_review(approvals[i])
        except (ValueError,OSError,KeyError,TypeError):
            messagebox.showerror('Bambu Studio','Refresh the laptop connection and check the approved file.')
    chosen=ttk.Combobox(box,state='readonly',width=42)
    chosen.pack(fill='x',pady=(3,0))
    open_button=ttk.Button(box,text='Open approved slice',command=open_approved,state='disabled')
    open_button.pack(fill='x',pady=4)
    switching=False
    def reset():
        check.config(state='disabled')
        phone_check.config(state='disabled')
        phoneOpt.set(False)
        phoneInfo.set('')
        studioOpt.set(False)
        studioInfo.set('Resume sharing to check this pairing.')
        approvals.clear()
        chosen.set('')
        chosen.config(values=())
        open_button.config(state='disabled')
        address.config(state='normal')
        pin.config(state='normal')
        pin.delete(0,'end')
        if file.exists():
            address.delete(0,'end')
            try:
                address.insert(0,strict_json(protect(file.read_bytes(),True))['origin'])
            except Exception:
                status.set('Cannot open this pairing. Check your Windows account.')
            address.config(state='disabled')
            pin.config(state='disabled')
        start.config(state='normal',text='Resume sharing' if file.exists() else 'Pair and share Qwen')
        forget.config(state='normal' if file.exists() else 'disabled')
        pause.config(state='disabled')
    def run(origin,code):
        done=threading.Event()
        threading.Thread(target=sample_gpu,args=(done,),daemon=True).start()
        try:
            if share(folder,origin,code,stop,events.put,follow,studio):
                events.put('switch-release')
                return
            events.put('Paused')
        except Problem as e:
            events.put('Pairing refused. Check code or revoke old pairing. HTTP '+str(e.status))
        except Exception:
            events.put('Connection failed. Check HTTPS address, Tailscale and pairing.')
        finally:
            done.set()
            events.put(None)
    def connect():
        try:
            origin = origin_for(address.get())
        except ValueError:
            status.set('Enter the full https:// device URL ending in .ts.net')
            return
        code = pin.get().strip().upper().replace('-','').replace(' ','')
        if not file.exists() and not re.fullmatch('[0-9A-F]{12}',code):
            status.set('Enter the 12-character temporary pairing code.')
            return
        pin.delete(0,'end')
        for control in (address,pin,start,forget):
            control.config(state='disabled')
        pause.config(state='normal')
        stop.clear()
        status.set('Connecting…')
        threading.Thread(target=run,args=(origin,code),daemon=True).start()
    def remove():
        if messagebox.askyesno('Forget laptop pairing','Revoke this device on DAMIEN as well. Forget the local credential now?'):
            try:
                studio.forget()
                file.unlink(missing_ok=True)
            except OSError:
                messagebox.showerror('Laptop pairing','Could not remove all pairing files. Check the worker folder.')
                return
            reset()
            status.set('Local pairing removed')
    def tick():
        nonlocal switching,last_receipt
        if time.monotonic()-last_receipt>15:open_button.config(state='disabled')
        while not events.empty():
            value = events.get()
            if isinstance(value,tuple):
                if value[0]=='paired':
                    check.config(state='normal')
                    studioOpt.set(value[1])
                    phoneOpt.set(value[2])
                    phone_check.config(state='normal' if value[1] else 'disabled')
                elif value[0]=='phone':
                    phoneInfo.set(value[1])
                elif value[0]=='studio':
                    caps,items,last_receipt=value[1:]
                    studioInfo.set(caps['message'] if caps and studio.enabled.is_set() else 'Slicing off.')
                    if not isinstance(items,list) or len(items)>100:items=[]
                    if items!=approvals:
                        approvals[:]=[r for r in items if isinstance(r,dict) and
                            r.get('printer') in ('x1c','a1-mini') and type(r.get('sizeMm')) is int and
                            isinstance(r.get('id'),str) and re.fullmatch('[a-f0-9]{32}',r['id']) and
                            isinstance(r.get('sha256'),str) and re.fullmatch('[a-f0-9]{64}',r['sha256'])]
                        chosen.config(values=[f"{str(r.get('mode','STL')).upper()} {r.get('plate','')} · {r['printer'].upper()} · {r['sizeMm']} mm · {r['sha256'][:12]}" for r in approvals])
                        if approvals:chosen.current(0)
                        else:chosen.set('')
                    fresh=0<=time.monotonic()-last_receipt<=15
                    open_button.config(state='normal' if fresh and approvals and studio.enabled.is_set() else 'disabled')
                continue
            if value=='switch-release':
                switching=True
                app.destroy()
                return
            if value is None:
                reset()
            else:
                status.set(value)
        app.after(200,tick)
    start = ttk.Button(box,command=connect)
    pause = ttk.Button(box,text='Pause sharing',command=lambda:(stop.set(),status.set('Pausing…')))
    forget = ttk.Button(box,text='Forget local pairing',command=remove)
    for control in (start,pause,forget):
        control.pack(fill='x',pady=3)
    def close_window():
        if str(pause['state'])=='normal':
            stop.set()
            status.set('Finishing current work before closing…')
            app.after(300,close_window)
        else:
            app.destroy()
    app.protocol('WM_DELETE_WINDOW',close_window)
    reset()
    tick()
    if os.environ.get('FLASHHOOK_WORKER_REVISION'):
        atomic(folder/'worker-ready',b'yes')
        if file.exists() and os.environ.get('FLASHHOOK_RESUME')=='1':connect()
    app.mainloop()
    if switching:raise SystemExit(73)


if __name__ == '__main__':
    main()
