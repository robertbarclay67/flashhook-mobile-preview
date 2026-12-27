"""Windows outbound Qwen worker. No inbound server, remote shell or provider selection."""
import http.client
import os
from pathlib import Path
import queue
import re
import socket
import threading
from urllib.parse import urlsplit
from common import LocalTransport, MODEL, PROTOCOL, Problem, canonical, strict_json
from maintenance import atomic, protect
from outbound import VERSION
from worker import Worker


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


def windows_load():
    """Coarse host totals only. Unavailable metrics do not block inference."""
    if os.name != 'nt':
        return {}
    import ctypes as c
    k = c.windll.kernel32
    totals = {}
    mem = (c.c_ulonglong * 8)()
    mem[0] = c.sizeof(mem)
    if k.GlobalMemoryStatusEx(c.byref(mem)):
        totals['memory'] = mem[0] >> 32
    idle, kernel, user = (c.c_ulonglong() for _ in range(3))
    if k.GetSystemTimes(c.byref(idle), c.byref(kernel), c.byref(user)):
        now = (idle.value, kernel.value + user.value)
        old = getattr(windows_load, 'previous', now)
        windows_load.previous = now
        if now[1] > old[1]:
            totals['cpu'] = round(100 * (1 - (now[0]-old[0])/(now[1]-old[1])))
    return totals


def share(folder, origin, code, stop, report):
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
            task = post(origin,'poll',secret,ready=ready,**windows_load())['task']
            if task:
                result = None
                if ready and not stop.is_set():
                    report('Running Qwen on this laptop…')
                    try:
                        result = process(worker,task)
                    except Exception:
                        report('Local inference failed.')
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
        except (OSError,http.client.HTTPException):
            report('Check Tailscale and DAMIEN. Reconnecting…')
            stop.wait(6)


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox
    folder = Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    folder.mkdir(exist_ok=True)
    file = folder/'pair.dpapi'
    app = tk.Tk()
    app.title('My AI Cloud · Laptop worker')
    box = ttk.Frame(app,padding=22)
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
    label('Share Qwen for planning and writing, device name, CPU and memory usage. Close the window to stop sharing. Pause lets current work finish.')
    status = tk.StringVar(value='Ready to pair')
    ttk.Label(box,textvariable=status,wraplength=400).pack(anchor='w',pady=10)
    stop = threading.Event()
    events = queue.Queue()
    def reset():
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
        try:
            share(folder,origin,code,stop,events.put)
            events.put('Paused')
        except Problem as e:
            events.put('Pairing refused. Check code or revoke old pairing. HTTP '+str(e.status))
        except Exception:
            events.put('Connection failed. Check HTTPS address, Tailscale and pairing.')
        finally:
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
            file.unlink(missing_ok=True)
            reset()
            status.set('Local pairing removed')
    def tick():
        while not events.empty():
            value = events.get()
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
    reset()
    tick()
    app.mainloop()


if __name__ == '__main__':
    main()
