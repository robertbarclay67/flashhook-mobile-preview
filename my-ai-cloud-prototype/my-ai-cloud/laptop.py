"""Outbound Qwen and optional local Bambu Studio worker. No printer connection."""
import discovery
import http.client
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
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
from agent_settings import LoginEntry, Preferences, VERSION as AGENT_VERSION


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
            message='Coordinator rejected request.'
            if action in ('pair','pair-workspace-pin'):
                try:
                    error=strict_json(response.read(4097)).get('error')
                    if error in ('Request a new pairing code.','Invalid pairing code.',
                                 'Invalid device name.','Pairing code belongs to another device name.',
                                 'Incorrect PIN.','Too many incorrect PINs. Try again in 15 minutes.',
                                 'Managed private HTTPS required.',
                                 'Directory full.','Name already used. Check enrolled devices and display names.'):
                        message=error
                except (OSError, ValueError, AttributeError):
                    pass
            raise Problem(response.status,message)
        if action=='linux-release':
            from linux_release import MAX_ARCHIVE
            if (response.getheader('Content-Type')!='application/octet-stream' or
                    response.length is None or not 1<=response.length<=MAX_ARCHIVE):
                raise ValueError('Invalid Linux release transfer')
            raw=response.read(MAX_ARCHIVE+1)
            if len(raw)>MAX_ARCHIVE:raise ValueError('Oversized Linux release')
            return raw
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
    from telemetry import power
    result=dict(device_load(),**power())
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



def heartbeat(origin, secret, task_id, done, inventory=None, worker=None):
    while not done.wait(3):
        try:
            report = inventory.report() if inventory else None
            post(origin, 'telemetry', secret, task=task_id, inventory=report,
                 performance=worker.performance if report and worker else None, **sample())
        except Exception:
            pass  # Monitoring must never retry inference or interfere with results.


def share(folder, origin, code, stop, report, follow=None, studio=None, agent=None, inventory=None, recovery=None):
    file = folder/'pair.dpapi'
    if not file.exists():
        name = re.sub('[^a-zA-Z0-9_.-]','-',socket.gethostname())[:63]
        reply = (post(origin,'pair-workspace-pin',name=name,pin=code) if re.fullmatch('[0-9]{4}',code)
                 else post(origin,'pair',name=name,code=code))
        secret = dict(id=reply['id'],token=reply['token'],origin=origin)
        if 'scopes' in reply:secret['scopes']=reply['scopes']
        atomic(file,protect(canonical(secret).encode()))
        if reply.get('scanInventory') is True and inventory and 'inventory' in secret.get('scopes',[]):
            try:
                inventory.set(True)
            except (OSError, ValueError):
                report('Paired. Enable inventory sharing locally to discover tools.')
    else:
        secret = strict_json(protect(file.read_bytes(),True))
        if origin != secret['origin']:
            raise ValueError('Origin mismatch')
    if recovery:
        try:recovery.bind(secret)
        except (OSError,ValueError,TypeError,RuntimeError):
            recovery=None
            report('Reconnect identity unavailable. Existing pairing retained.')
    scopes=secret.get('scopes',['studio','inventory','qwen'])
    if 'studio' not in scopes:studio=None
    if 'inventory' not in scopes:inventory=None
    if studio:
        studio.bind(secret)
        report(('paired',studio.enabled.is_set(),studio.phone.is_set()))
    worker = Worker(folder, secret['id'], ['qwen'], LocalTransport())
    while not stop.is_set():
        try:
            ready = 'qwen' in scopes and worker.handle(dict(nodeId=worker.node_id,protocol=PROTOCOL,
                operation='health'))['result']['capabilities']['qwen']['ready']
        except Exception:
            ready = False
        try:
            if stop.is_set():
                break
            revision=os.environ.get('FLASHHOOK_WORKER_REVISION','')
            caps=studio.capability() if studio else None
            started=time.monotonic()
            report_inventory=inventory.report() if inventory else None
            reply=post(origin,'poll',secret,ready=ready,revision=revision,studio=caps,
                       inventory=report_inventory, performance=worker.performance if report_inventory else None,
                       follow=bool(follow and follow.is_set() and revision),agent=agent() if agent else None,
                       **dict(sample(),**({'recoveryId':recovery.proof()} if recovery else {})))
            if not isinstance(reply,dict) or 'task' not in reply:
                raise ValueError('Invalid poll response')
            if reply.get('rescan') is True and inventory:
                inventory.refresh()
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
                    threading.Thread(target=heartbeat, args=(origin, secret, task['id'], done, inventory, worker), daemon=True).start()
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
            report('Connected · Qwen ready' if ready else 'Connected · Qwen disabled by owner'
                   if 'qwen' not in scopes else 'Connected · start Ollama and check qwen3:4b')
            stop.wait(3)
        except Problem as e:
            if e.status==403 and recovery and not stop.is_set():
                # Old token is rejected. Only a separate, explicitly approved identity can reconnect.
                try:
                    replacement=recovery.request(post)
                except Problem as refused:
                    if refused.status==403:raise
                    report('Reconnect unavailable. Retrying privately…')
                    stop.wait(10)
                    continue
                except (OSError,ValueError,http.client.HTTPException):
                    report('Reconnect unavailable. Retrying privately…')
                    stop.wait(10)
                    continue
                if replacement is None:
                    report('Previously paired · waiting for approval on your phone')
                    stop.wait(10)
                    continue
                atomic(file,protect(canonical(replacement).encode()))
                recovery.complete(replacement)
                report(('reconnected',))
                secret=replacement
                scopes=secret['scopes']
                if inventory and 'inventory' in scopes:
                    try:inventory.set(True)
                    except (OSError,ValueError):pass
                if 'studio' not in scopes:studio=None
                if studio:
                    studio.bind(secret)
                    report(('paired',studio.enabled.is_set(),studio.phone.is_set()))
                worker=Worker(folder,secret['id'],['qwen'],LocalTransport())
                report('Reconnected with a fresh credential.')
                continue
            if e.status in (401,403):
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
    from agent_tray import AgentTray
    folder = Path(os.environ['LOCALAPPDATA'])/'FlashHookQwen'
    folder.mkdir(exist_ok=True)
    file = folder/'pair.dpapi'
    app = tk.Tk()
    app.withdraw()
    app.title('My AI Cloud Agent · '+AGENT_VERSION)
    app.resizable(True,True)
    app.minsize(380,320)
    header=tk.Frame(app,bg='#12212c',padx=16,pady=11)
    header.pack(fill='x')
    tk.Label(header,text='MY AI CLOUD AGENT     /     v'+AGENT_VERSION,font=('Segoe UI',9,'bold'),
             bg='#12212c',fg='#bbf479').pack(anchor='w')
    tk.Label(header,text='Personal Distributed AI',font=('Segoe UI',15,'bold'),
             bg='#12212c',fg='white').pack(anchor='w')
    tk.Label(header,text=socket.gethostname(),bg='#12212c',fg='#c2d6e2').pack(anchor='w')
    # Keep the two main actions reachable on shorter laptop screens.
    actions = ttk.Frame(app,padding=(14,8,14,12))
    actions.pack(side='bottom',fill='x')
    def label(value):
        ttk.Label(box,text=value,wraplength=415).pack(anchor='w',pady=2)
    canvas = tk.Canvas(app,highlightthickness=0,width=465)
    bar=ttk.Scrollbar(app,orient='vertical',command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    bar.pack(side='right',fill='y')
    canvas.pack(fill='both',expand=True)
    box = ttk.Frame(canvas,padding=(14,10,14,4))
    frame=canvas.create_window((0,0),window=box,anchor='nw')
    box.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(frame,width=e.width))
    def scroll(event):
        if canvas.yview()!=(0.,1.) and event.delta:
            canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
    app.bind('<MouseWheel>',scroll)
    status = tk.StringVar(value='Ready to pair')
    ttk.Label(box,textvariable=status,wraplength=412,font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(0,5))
    label('Private coordinator URL')
    label('Connect to Tailscale, then use the same four-digit workspace PIN you created on the coordinator. Hardware and apps are discovered automatically.')
    address = ttk.Entry(box,width=49)
    address.pack(fill='x')
    address.insert(0,os.environ.get('FLASHHOOK_ORIGIN',''))
    code_label = ttk.Label(box,text='4-digit workspace PIN')
    pin = ttk.Entry(box,show='*')
    label('Shares Qwen 3 · 4B, load and battery status. Pause stops new work until you resume.')
    managed = bool(os.environ.get('FLASHHOOK_WORKER_REVISION'))
    prefs = Preferences(folder)
    login = LoginEntry(folder)
    startup = tk.BooleanVar(value=False)
    automatic = tk.BooleanVar(value=prefs.resume)
    flags = dict(version=AGENT_VERSION, startup=False, resume=False, tray=False)
    def update_flags():
        # Only the Tk thread reads widgets. The poller gets a plain data copy.
        flags.update(startup=startup.get(),resume=prefs.resume and not prefs.paused,
                     tray=tray.available)
    def login_change():
        try:
            login.set(startup.get())
        except (ValueError,OSError):
            startup.set(not startup.get())
            messagebox.showerror('My AI Cloud Agent','Could not change your Windows sign-in setting. '
                                 'Check the managed installation and Windows Startup Apps.')
        update_flags()
    def resume_change():
        try:
            prefs.save(resume=automatic.get())
        except (ValueError,OSError):
            automatic.set(prefs.resume)
            messagebox.showerror('My AI Cloud Agent','Could not save sharing preferences for this pairing.')
        update_flags()
    def section(title):
        ttk.Separator(box).pack(fill='x',pady=(9,5))
        ttk.Label(box,text=title,font=('Segoe UI',10,'bold')).pack(anchor='w')
    section('On this device')
    register = ttk.Checkbutton(box,text='Start at Windows sign-in',variable=startup,command=login_change)
    register.pack(anchor='w')
    try:
        if managed:
            startup.set(login.enabled())
        else:
            register.config(state='disabled')
            label('Open Start-Managed-Worker.cmd to configure sign-in and OTA updates.')
    except (ValueError,OSError):
        register.config(state='disabled')
        label('Could not verify the existing Windows sign-in entry.')
    auto = ttk.Checkbutton(box,text='Resume sharing automatically',variable=automatic,command=resume_change)
    auto.pack(anchor='w')
    inventory = discovery.Permission(folder)
    from recovery_identity import Identity
    recovery=Identity(folder,protect=protect)
    shareTools = tk.BooleanVar(value=inventory.enabled())
    def toggle_inventory():
        try:
            inventory.set(shareTools.get())
        except (OSError, ValueError):
            shareTools.set(inventory.enabled())
            messagebox.showerror('My AI Cloud Agent','Could not save inventory sharing for this pairing.')
    inventoryCheck = ttk.Checkbutton(box,text='Share hardware and supported tool inventory',
                                     variable=shareTools,command=toggle_inventory)
    inventoryCheck.pack(anchor='w')
    stop = threading.Event()
    events = queue.Queue()
    follow=threading.Event()
    enabled=folder/'follow-releases'
    if managed:
        def toggle():
            try:
                if option.get():
                    atomic(enabled,b'yes')
                    follow.set()
                else:
                    enabled.unlink(missing_ok=True)
                    follow.clear()
            except OSError:
                option.set(follow.is_set())
                messagebox.showerror('My AI Cloud Agent','Could not save the update setting.')
        option=tk.BooleanVar(value=enabled.exists())
        if option.get():follow.set()
        ttk.Checkbutton(box,text='Auto-update from GitHub after the coordinator updates',
                        variable=option,command=toggle).pack(anchor='w')
        if os.environ.get('FLASHHOOK_NOTICE'):label(os.environ['FLASHHOOK_NOTICE'])
    section('Bambu Studio')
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
    exiting=False
    def show():
        if not exiting:
            app.deiconify()
            app.lift()
    def exit_agent():
        nonlocal exiting
        exiting=True
        stop.set()
        if str(pause['state'])=='normal':
            status.set('Finishing work before exiting…')
            app.after(250,exit_agent)
        else:
            app.quit()
    tray=AgentTray(app,show,exit_agent)
    def pause_agent():
        stop.set()
        status.set('Pausing after current work…')
        if file.exists():
            try:
                prefs.save(paused=True)
            except (OSError,ValueError):
                messagebox.showerror('My AI Cloud Agent','Could not save Pause. Disable automatic startup before signing out.')
        update_flags()
    def close_window():
        if tray.available:
            app.withdraw()
        else:
            app.iconify()
    def check_window():
        try:
            (folder/'agent-show').unlink()
        except OSError:
            pass
        else:
            show()
        update_flags()
        tray.status(status.get())
        app.after(1000,check_window)

    def reset():
        automatic.set(prefs.resume)
        shareTools.set(inventory.enabled())
        inventoryCheck.config(state='normal' if file.exists() else 'disabled')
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
        auto.config(state='normal' if file.exists() else 'disabled')
        readable=True
        if file.exists():
            pin.pack_forget()
            code_label.pack_forget()
            address.delete(0,'end')
            try:
                address.insert(0,strict_json(protect(file.read_bytes(),True))['origin'])
            except Exception:
                auto.config(state='disabled')
                readable=False
                status.set('Cannot open this pairing. Check your Windows account.')
            address.config(state='disabled')
            pin.config(state='disabled')
        else:
            code_label.pack(after=address,anchor='w',pady=(4,0))
            pin.pack(after=code_label,fill='x')
        start.config(state='normal' if readable else 'disabled',text='Resume sharing' if file.exists() else 'Pair device')
        forget.config(state='normal' if file.exists() else 'disabled')
        pause.config(state='disabled')
    def run(origin,code):
        done=threading.Event()
        threading.Thread(target=sample_gpu,args=(done,),daemon=True).start()
        try:
            if share(folder,origin,code,stop,events.put,follow,studio,flags.copy,inventory,recovery):
                events.put('switch-release')
                return
            events.put('Paused')
        except Problem as e:
            events.put(('attention','Pairing refused (HTTP '+str(e.status)+'): '+e.message))
        except Exception:
            events.put(('attention','Connection failed. Check the private address, Tailscale and pairing.'))
        finally:
            done.set()
            events.put(None)
    def connect():
        if exiting or str(start['state'])=='disabled':
            return
        try:
            origin = origin_for(address.get())
        except ValueError:
            status.set('Enter the full https:// device URL ending in .ts.net')
            return
        code = pin.get().strip().upper().replace('-','').replace(' ','')
        if not file.exists() and not re.fullmatch(r'(?:[0-9]{4}|[0-9]{6}|[0-9A-F]{12})',code):
            status.set('Enter your four-digit workspace PIN.')
            return
        if file.exists() and prefs.paused:
            try:
                prefs.save(paused=False)
            except (OSError,ValueError):
                status.set('Cannot save Resume. Check your pairing and profile folder.')
                return
        update_flags()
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
                inventory.set(False)
                prefs.forget()
                automatic.set(False)
                update_flags()
                recovery.forget()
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
                if value[0]=='attention':
                    status.set(value[1])
                    show()
                if value[0]=='reconnected':
                    prefs.forget()
                    automatic.set(False)
                    update_flags()
                if value[0]=='paired':
                    shareTools.set(inventory.enabled())
                    inventoryCheck.config(state='normal')
                    auto.config(state='normal')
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
                if stop.is_set() or not follow.is_set():
                    events.put('Paused')
                    continue
                switching=True
                app.quit()
                return
            if value is None:
                reset()
            else:
                status.set(value)
        app.after(200,tick)
    def add_linux():
        try:
            origin=origin_for(address.get())
            script=Path(__file__).resolve().with_name('headless_wizard.py')
            subprocess.Popen([sys.executable,'-I','-B',str(script),origin],
                             creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except (OSError,ValueError):
            messagebox.showerror('Add Linux device','Enter your coordinator private HTTPS address and check the local agent installation.')
    ttk.Button(box,text='Add Linux device (SSH setup)',command=add_linux).pack(anchor='w',pady=(8,0))
    forget = ttk.Button(box,text='Forget local pairing',command=remove)
    forget.pack(anchor='w',pady=(8,0))
    start = ttk.Button(actions,command=connect)
    pause = ttk.Button(actions,text='Pause sharing',command=pause_agent)
    quit_button = ttk.Button(actions,text='Exit agent',command=exit_agent)
    for control in (start,pause,quit_button):
        control.pack(side='left',fill='x',expand=True,padx=2)
    app.protocol('WM_DELETE_WINDOW',close_window)
    try:
        has_tray=tray.start()
        label('Close to keep sharing in the Windows tray. Use Exit agent to stop.' if has_tray else
              'Close minimizes to the taskbar. Use Exit agent to stop.')
        if prefs.paused:
            status.set('Paused · Choose Resume sharing to reconnect.')
        elif file.exists():
            status.set('Paired · Choose Resume sharing to connect.')
        reset()
        tick()
        check_window()
        app.update_idletasks()
        canvas.configure(width=max(466, box.winfo_reqwidth()),
                         height=min(box.winfo_reqheight()+4,max(220,app.winfo_screenheight()-246)))
        if managed:
            atomic(folder/'worker-ready',b'yes')
        if str(start['state'])=='normal' and prefs.should_connect(managed and os.environ.get('FLASHHOOK_RESUME')=='1'):
            connect()
        if (not has_tray or os.environ.get('FLASHHOOK_SIGNIN')!='1'
                or str(pause['state'])!='normal' or os.environ.get('FLASHHOOK_NOTICE')):
            show()
        app.mainloop()
    finally:
        tray.close()
        app.destroy()
    if switching:raise SystemExit(73)


if __name__ == '__main__':
    main()
