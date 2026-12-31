"""Local independent, persistent reconnect identity. No remote execution."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

HEX=re.compile('[a-f0-9]{64}')


def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


class Identity:
    def __init__(self,folder,protect=None):
        self.file=Path(folder)/('reconnect.dpapi' if protect else 'reconnect.json')
        self.protect=protect
        self.data=None

    def save(self):
        raw=json.dumps(self.data,separators=(',',':')).encode()
        if self.protect:raw=self.protect(raw)
        fd,path=tempfile.mkstemp(dir=self.file.parent)
        try:
            with os.fdopen(fd,'wb') as out:
                out.write(raw);out.flush();os.fsync(out.fileno())
            os.replace(path,self.file)
        finally:
            Path(path).unlink(missing_ok=True)

    def bind(self,credentials):
        old=None
        try:
            if self.file.is_symlink():raise ValueError('Unsafe reconnect identity.')
            raw=self.file.read_bytes()
            if len(raw)>4096:raise ValueError('Invalid reconnect identity.')
            if self.protect:raw=self.protect(raw,True)
            else:
                info=self.file.stat()
                if info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError('Unsafe reconnect identity.')
            old=json.loads(raw)
            if not isinstance(old,dict) or not HEX.fullmatch(old.get('key','')) or (old.get('candidate') is not None and not HEX.fullmatch(old['candidate'])):
                raise ValueError('Invalid reconnect identity.')
        except FileNotFoundError:
            pass
        node,origin=credentials['id'],credentials['origin']
        if old and old.get('origin')==origin and (old.get('node')==node or old.get('candidate')==credentials['token']):
            self.data=old
            if old['node']!=node:
                self.data.update(node=node,candidate=None)
                self.save()
        else:
            self.data=dict(node=node,origin=origin,key=secrets.token_hex(32),candidate=None)
            self.save()

    def proof(self):
        return digest(self.data['key'])

    def request(self,post):
        if not self.data['candidate']:
            self.data['candidate']=secrets.token_hex(32)
            self.save()
        token=self.data['candidate']
        reply=post(self.data['origin'],'recover',key=self.data['key'],candidate=digest(token))
        if reply.get('pending') is True:return None
        if not re.fullmatch(r'pull-[a-f0-9]{20}',reply.get('id','')):
            raise ValueError('Invalid reconnect response.')
        from enrollment import approved
        scopes=approved(reply.get('scopes'))
        return dict(id=reply['id'],origin=self.data['origin'],token=token,scopes=scopes)

    def complete(self,credentials):
        self.data.update(node=credentials['id'],candidate=None)
        self.save()

    def forget(self):
        self.file.unlink(missing_ok=True)
        self.data=None
