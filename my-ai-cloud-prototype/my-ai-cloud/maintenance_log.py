"""Local, bounded event history. Logging must never block rollback on disk errors."""
import json
import os
import re
import secrets
import threading
import time

LOCK = threading.Lock()
EVENTS = {
    'ready':'Coordinator started', 'queued':'Update queued', 'rollback_wait':'Rollback queued',
    'install':'Update started', 'rollback':'Rollback started', 'restart':'Restart requested',
    'reboot':'Host restart requested', 'download':'Downloading release', 'test':'Running regression tests',
    'backup':'Creating backup', 'verified':'Backup verified', 'switch':'Starting selected release',
    'restored':'Startup failed · restored previous release', 'failed':'Maintenance failed · check active release',
    'cancel':'Queue cancelled', 'pause':'Automatic updates paused', 'enable':'Automatic updates enabled',
    'check_failed':'Release check failed', 'check_ok':'Release check recovered',
    'reboot_failed':'Host restart failed or disabled'
}

def history(home):
    path = home/'maintenance-events.json'
    if not path.exists():
        return []
    rows = json.loads(path.read_bytes())
    if not isinstance(rows,list):
        raise ValueError('Invalid history')
    return [dict(at=r['at'], event=r['event'], title=EVENTS[r['event']], revision=r['revision'])
            for r in rows[-60:] if isinstance(r,dict) and r.get('event') in EVENTS
            and type(r.get('at')) is int and 0 < r['at'] < 10**11
            and re.fullmatch('[0-9a-f]{0,12}',r.get('revision',''))]

def recent(home):
    try:
        return history(home)
    except (OSError,ValueError,TypeError,KeyError):
        return None

def record(home,event,revision=''):
    if event not in EVENTS:
        return
    with LOCK:
        rows = recent(home)
        if rows is None:
            return
        rev = revision[:12] if isinstance(revision,str) and re.fullmatch('[0-9a-f]{40}',revision) else ''
        rows.append(dict(at=int(time.time()),event=event,revision=rev))
        tmp = home/('events-'+secrets.token_hex(8)+'.tmp')
        try:
            tmp.write_text(json.dumps(rows[-60:]),encoding='ascii')
            os.replace(tmp,home/'maintenance-events.json')
        except OSError:
            try: tmp.unlink(missing_ok=True)
            except OSError: pass
