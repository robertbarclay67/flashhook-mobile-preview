"""Optional private device grants. Older coordinators cannot read these credentials."""
import re
from common import Problem

SCOPES=frozenset({'qwen','studio','inventory'})


def approved(value):
    if (type(value) is not list or len(value)>len(SCOPES) or
        any(type(x) is not str or x not in SCOPES for x in value) or len(set(value))!=len(value)):
        raise Problem(400,'Select a supported permission once.')
    return sorted(value)


def member_summary(hub):
    with hub.lock:
        return [dict(id=n,label=hub.aliases.get(n,c.spec['label']),hostname=c.spec['label'],legacy=c.grants is None,
                     scopes=sorted(SCOPES if c.grants is None else c.grants))
                for n,c in hub.workers.items()]


def manage(server,data):
    hub=server.paired
    if not (hub and server.control and server.secure_browser and server.pin_mode and
            not getattr(server.coordinator,'demo',False)):
        raise Problem(403,'A managed private coordinator is required.')
    action=data.get('action')
    fields={'invite':{'name','scopes'},'invite-scan':set(),'cancel':set(),'revoke':{'id'}}
    if type(action) is not str or action not in fields or set(data)!=fields[action]|{'action','pin'}:
        raise Problem(400,'Invalid device request.')
    server.control.verify_desktop_pin(data['pin'])
    with hub.cloud._gate, hub.lock:
        if action=='invite-scan':
            if len(hub.cloud.config['nodes'])>=16:
                raise Problem(409,'The device list is full.')
            result=hub.manage({'action':'issue'},verified=True)
            hub.invitation=(None,sorted(SCOPES))
            return dict(result,expiresIn=300)
        if action=='invite':
            name=data['name']
            if type(name) is not str or not re.fullmatch('[A-Za-z0-9_.-]{1,63}',name):
                raise Problem(400,'Use the device name shown by its agent.')
            if len(hub.cloud.config['nodes'])>=16:
                raise Problem(409,'The device list is full.')
            if any(name.casefold() in (n['original'].casefold(),n['label'].casefold())
                   for n in hub.cloud.config['nodes']):
                raise Problem(409,'Device already enrolled or name in use.')
            grants=approved(data['scopes'])
            result=hub.manage({'action':'issue'},verified=True)
            hub.invitation=(name.casefold(),grants)
            return dict(result,expiresIn=300)
        if action=='revoke' and type(data['id']) is not str:
            raise Problem(400,'Invalid enrollment.')
        hub.manage(data,verified=True)
        return {'ok':True}
