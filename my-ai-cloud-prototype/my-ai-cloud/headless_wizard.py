"""Local Windows setup wizard; native OpenSSH handles passwords and host keys."""
import base64
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import zipfile
import zlib

HERE=Path(__file__).resolve().parent
ORIGIN=re.compile(r'https://[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.ts\.net')
NETWORKS=tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10'))


def validate(host,user,origin):
    ip=ipaddress.IPv4Address(host)
    if not any(ip in n and ip not in (n.network_address,n.broadcast_address) for n in NETWORKS):
        raise ValueError('Enter a private LAN or Tailscale IPv4 address.')
    if not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_.-]{0,31}',user) or user.lower()=='root':
        raise ValueError('Enter the normal Linux SSH username (not root).')
    if not ORIGIN.fullmatch(origin):raise ValueError('Enter the coordinator’s private HTTPS Tailscale address.')
    return str(ip),user,origin


def ssh_args(executable,host,user,origin,source):
    host,user,origin=validate(host,user,origin)
    if not 0<len(source)<=16000:raise ValueError('Setup source is missing or too large.')
    payload=base64.b64encode(zlib.compress(source,9)).decode('ascii')
    program="import base64,zlib;exec(compile(zlib.decompress(base64.b64decode("+repr(payload)+")),'my-ai-cloud-setup','exec'))"
    command='python3 -I -B -c '+shlex.quote(program)+' '+shlex.quote(origin)
    return [str(executable),'-tt','-o','StrictHostKeyChecking=ask','-o','ConnectTimeout=15',
            '-o','NumberOfPasswordPrompts=2','-o','ForwardAgent=no','-o','ForwardX11=no',
            '-o','ClearAllForwardings=yes','-o','PermitLocalCommand=no','-o','ProxyCommand=none',
            '-o','ProxyJump=none','-l',user,host,command]


def windows_ssh():
    root=Path(os.environ.get('WINDIR',r'C:\Windows'))
    for folder in ('System32','Sysnative'):
        path=root/folder/'OpenSSH/ssh.exe'
        if path.is_file():return path
    raise ValueError('Windows OpenSSH Client is required. Enable it in Windows Optional Features.')


def wizard_archive(origin):
    if not ORIGIN.fullmatch(origin):raise ValueError('Invalid coordinator address.')
    command=r'''@echo off
cd /d "%~dp0"
where py.exe >nul 2>nul
if not errorlevel 1 (
  py -3 -I -B headless_wizard.py
  goto done
)
where python.exe >nul 2>nul
if not errorlevel 1 (
  python -I -B headless_wizard.py
  goto done
)
if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
  "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -I -B headless_wizard.py
  goto done
)
echo Python 3.11+ with Tk is needed. Use the installed My AI Cloud Agent's Add Linux device button or install Python.
:done
if errorlevel 1 pause
'''
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for f in ('headless_wizard.py','headless_remote.py'):
            z.writestr(f,(HERE/f).read_bytes())
        z.writestr('coordinator.json',json.dumps(dict(origin=origin)))
        z.writestr('Start-Headless-Setup.cmd',command.replace('\n','\r\n').encode('ascii'))
        z.writestr('START-HERE.txt','Extract all files. Double-click Start-Headless-Setup.cmd on Windows.\nUse a private IP and regular SSH username. Verify the host key, then enter your SSH password when prompted. Tailscale sign-in is performed by its official client; complete any account approval. Enter your existing workspace PIN only when requested. Never accept an unknown or changed host key without verifying it. Existing Linux installations use OTA instead.\n')
    return out.getvalue()


def show(origin=''):
    import tkinter as tk
    from tkinter import ttk,messagebox
    if sys.platform!='win32':raise ValueError('Run the SSH device wizard on Windows.')
    if not origin and (HERE/'coordinator.json').is_file():
        origin=json.loads((HERE/'coordinator.json').read_text()).get('origin','')
    app=tk.Tk()
    app.title('My AI Cloud · Add Linux device')
    app.minsize(470,360)
    frame=ttk.Frame(app,padding=20);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Add a Raspberry Pi or Linux PC',font=('Segoe UI',16,'bold')).pack(anchor='w')
    ttk.Label(frame,text='Connect through SSH, set up Tailscale, pair and enable automatic updates.',wraplength=430).pack(anchor='w',pady=(5,12))
    fields=[]
    for title,value in (('Device IP address',''),('Linux SSH username','admin'),('Private coordinator address',origin)):
        ttk.Label(frame,text=title).pack(anchor='w')
        entry=ttk.Entry(frame,width=50);entry.insert(0,value);entry.pack(fill='x',pady=(3,10));fields.append(entry)
    ttk.Label(frame,text='The SSH window asks for your existing device password and host-key confirmation. No commands to type. The one workspace PIN appears after Tailscale is connected.',wraplength=430).pack(anchor='w',pady=6)
    status=tk.StringVar(value='Ready for a fresh Linux device.')
    ttk.Label(frame,textvariable=status,wraplength=430).pack(anchor='w',pady=8)
    child=None
    def poll():
        if child is None:return
        result=child.poll()
        if result is None:app.after(500,poll);return
        status.set('Setup window closed. Check Devices for the new device.' if result==0 else 'Setup did not complete. Read the SSH window message and check the target.')
        button.config(state='normal')
    def start():
        nonlocal child
        try:
            params=[e.get().strip() for e in fields]
            args=ssh_args(windows_ssh(),*params,(HERE/'headless_remote.py').read_bytes())
            if not messagebox.askokcancel('Verify device','Connect to the specified private IP? Verify the SSH host-key fingerprint against the intended device. Existing agents are not overwritten.'):
                return
            child=subprocess.Popen(args,creationflags=subprocess.CREATE_NEW_CONSOLE)
            status.set('Complete SSH authentication and any Tailscale sign-in in the setup window.')
            button.config(state='disabled')
            app.after(500,poll)
        except (OSError,ValueError) as exc:status.set(str(exc))
    button=ttk.Button(frame,text='Connect and set up device',command=start);button.pack(fill='x',pady=4)
    fields[0].focus_set()
    app.mainloop()


if __name__=='__main__':
    try:show(sys.argv[1] if len(sys.argv)==2 else "")
    except (OSError,ValueError,ImportError) as exc:
        print('Setup unavailable:',str(exc))
        sys.exit(1)
